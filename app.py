from flask import Flask, render_template, request, jsonify, redirect, url_for, flash
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from collections import defaultdict, deque
import json
import sqlite3
from pathlib import Path

app = Flask(__name__)
app.secret_key = "change-this-key-before-deployment"
DB_PATH = Path(__file__).with_name("settlements.db")


def money_to_paise(value):
    try:
        amount = Decimal(str(value).strip()).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, AttributeError):
        raise ValueError("Enter a valid amount.")
    if amount <= 0:
        raise ValueError("Amounts must be greater than zero.")
    return int(amount * 100)


def fmt(paise):
    return f"₹{paise / 100:,.2f}"


def init_db():
    with sqlite3.connect(DB_PATH) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            debtor TEXT NOT NULL, creditor TEXT NOT NULL,
            amount INTEGER NOT NULL, note TEXT DEFAULT ''
        )""")
        con.commit()


def load_transactions():
    with sqlite3.connect(DB_PATH) as con:
        rows = con.execute("SELECT id, debtor, creditor, amount, note FROM transactions ORDER BY id").fetchall()
    return [{"id": r[0], "debtor": r[1], "creditor": r[2], "amount": r[3], "note": r[4]} for r in rows]


def calculate_balances(transactions):
    balances = defaultdict(int)
    banks = set()
    for tx in transactions:
        banks.update([tx["debtor"], tx["creditor"]])
        balances[tx["debtor"]] -= tx["amount"]
        balances[tx["creditor"]] += tx["amount"]
    return banks, balances


def greedy_settlement(balances):
    debtors = [[name, -amount] for name, amount in balances.items() if amount < 0]
    creditors = [[name, amount] for name, amount in balances.items() if amount > 0]
    debtors.sort(key=lambda x: x[1], reverse=True)
    creditors.sort(key=lambda x: x[1], reverse=True)
    result, i, j = [], 0, 0
    while i < len(debtors) and j < len(creditors):
        amount = min(debtors[i][1], creditors[j][1])
        if amount:
            result.append({"from": debtors[i][0], "to": creditors[j][0], "amount": amount})
        debtors[i][1] -= amount
        creditors[j][1] -= amount
        if debtors[i][1] == 0: i += 1
        if creditors[j][1] == 0: j += 1
    return result


def exact_minimum_settlement(balances):
    """Backtracking zero-sum grouping; minimum transfers for small instances."""
    values = [(name, amount) for name, amount in balances.items() if amount]
    if len(values) <= 1:
        return []
    if len(values) > 16:
        return None
    # A zero-sum group of k participants can be settled in k-1 transfers.
    # Maximise the number of zero-sum groups using bitmask DP.
    n = len(values)
    sums = [0] * (1 << n)
    for mask in range(1, 1 << n):
        bit = mask & -mask
        idx = bit.bit_length() - 1
        sums[mask] = sums[mask ^ bit] + values[idx][1]
    dp = [-10**9] * (1 << n)
    dp[0] = 0
    for mask in range(1, 1 << n):
        if sums[mask] != 0:
            continue
        # Enumerate zero-sum subgroups containing the first set bit to avoid duplicates.
        first = mask & -mask
        sub = mask
        best = -10**9
        while sub:
            if (sub & first) and sums[sub] == 0 and dp[mask ^ sub] > -10**8:
                best = max(best, dp[mask ^ sub] + 1)
            sub = (sub - 1) & mask
        dp[mask] = best
    full = (1 << n) - 1
    if dp[full] < 0:
        return None
    # Reconstruct groups.
    groups, mask = [], full
    while mask:
        first = mask & -mask
        sub = mask
        chosen = None
        while sub:
            if (sub & first) and sums[sub] == 0 and dp[mask ^ sub] > -10**8 and dp[mask] == dp[mask ^ sub] + 1:
                chosen = sub
                break
            sub = (sub - 1) & mask
        if chosen is None:
            return None
        groups.append([values[i] for i in range(n) if chosen & (1 << i)])
        mask ^= chosen
    # Greedy within each zero-sum group uses exactly group_size - 1 transfers
    transfers = []
    for group in groups:
        local = {name: amount for name, amount in group}
        transfers.extend(greedy_settlement(local))
    return transfers


def shortest_path(graph, start, end):
    queue = deque([(start, [start])])
    seen = {start}
    while queue:
        node, path = queue.popleft()
        if node == end:
            return path
        for nxt in graph.get(node, {}):
            if nxt not in seen:
                seen.add(nxt)
                queue.append((nxt, path + [nxt]))
    return None


def max_flow(capacity, source, sink):
    residual = defaultdict(dict)
    nodes = set(capacity)
    for u, edges in capacity.items():
        nodes.add(u)
        for v, cap in edges.items():
            nodes.add(v)
            residual[u][v] = residual[u].get(v, 0) + cap
            residual[v].setdefault(u, 0)
    flow, paths = 0, []
    while True:
        parent = {source: None}
        q = deque([source])
        while q and sink not in parent:
            u = q.popleft()
            for v, cap in residual[u].items():
                if cap > 0 and v not in parent:
                    parent[v] = u
                    q.append(v)
        if sink not in parent:
            break
        bottleneck, v = 10**30, sink
        while parent[v] is not None:
            u = parent[v]
            bottleneck = min(bottleneck, residual[u][v])
            v = u
        v, path = sink, [sink]
        while parent[v] is not None:
            u = parent[v]
            residual[u][v] -= bottleneck
            residual[v][u] = residual[v].get(u, 0) + bottleneck
            v = u
            path.append(v)
        path.reverse()
        flow += bottleneck
        paths.append({"path": path, "amount": bottleneck})
    return flow, paths


def build_payload():
    txs = load_transactions()
    banks, balances = calculate_balances(txs)
    greedy = greedy_settlement(balances)
    exact = exact_minimum_settlement(balances)
    chosen = exact if exact is not None else greedy
    total_volume = sum(t["amount"] for t in txs)
    original_count = len(txs)
    netted_count = len(chosen)
    graph = defaultdict(dict)
    for tx in txs:
        graph[tx["debtor"]][tx["creditor"]] = graph[tx["debtor"]].get(tx["creditor"], 0) + tx["amount"]
    nodes = sorted(banks)
    edges = []
    for u, outgoing in graph.items():
        for v, amount in outgoing.items():
            edges.append({"from": u, "to": v, "amount": amount})
    return {
        "transactions": [{**t, "amount_display": fmt(t["amount"]), "amount_rupees": t["amount"] / 100} for t in txs],
        "banks": nodes,
        "balances": [{"bank": n, "balance": balances[n], "display": fmt(abs(balances[n])), "status": "receives" if balances[n] > 0 else "pays" if balances[n] < 0 else "settled"} for n in nodes],
        "settlement": [{**t, "display": fmt(t["amount"])} for t in chosen],
        "greedy": [{**t, "display": fmt(t["amount"])} for t in greedy],
        "exact_available": exact is not None,
        "edges": [{**e, "display": fmt(e["amount"])} for e in edges],
        "stats": {"banks": len(banks), "transactions": original_count, "settlement_count": netted_count,
                  "gross": fmt(total_volume), "net_volume": fmt(sum(x["amount"] for x in chosen)),
                  "saved": max(0, original_count - netted_count)}
    }


@app.route("/")
def dashboard():
    return render_template("dashboard.html", data=build_payload())


@app.route("/transactions")
def transactions_page():
    return render_template("transactions.html", data=build_payload())


@app.route("/add-transaction", methods=["POST"])
def add_transaction():
    debtor = request.form.get("debtor", "").strip()
    creditor = request.form.get("creditor", "").strip()
    note = request.form.get("note", "").strip()
    if not debtor or not creditor or debtor == creditor:
        flash("Choose two different bank names.", "error")
        return redirect(url_for("transactions_page"))
    try:
        amount = money_to_paise(request.form.get("amount", ""))
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("transactions_page"))
    with sqlite3.connect(DB_PATH) as con:
        con.execute("INSERT INTO transactions (debtor, creditor, amount, note) VALUES (?, ?, ?, ?)",
                    (debtor, creditor, amount, note))
        con.commit()
    flash("Obligation added to the network.", "success")
    return redirect(url_for("transactions_page"))


@app.route("/delete-transaction/<int:tx_id>", methods=["POST"])
def delete_transaction(tx_id):
    with sqlite3.connect(DB_PATH) as con:
        con.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))
        con.commit()
    flash("Transaction removed.", "success")
    return redirect(url_for("transactions_page"))


@app.route("/clear", methods=["POST"])
def clear_transactions():
    with sqlite3.connect(DB_PATH) as con:
        con.execute("DELETE FROM transactions")
        con.commit()
    flash("The workspace has been cleared.", "success")
    return redirect(url_for("transactions_page"))


@app.route("/load-demo", methods=["POST"])
def load_demo():
    demo = [("Bank A", "Bank B", 200000000, "Inter-bank settlement"),
            ("Bank B", "Bank C", 150000000, "Clearing obligation"),
            ("Bank C", "Bank A", 100000000, "Treasury transfer"),
            ("Bank A", "Bank C", 50000000, "Service settlement")]
    with sqlite3.connect(DB_PATH) as con:
        con.execute("DELETE FROM transactions")
        con.executemany("INSERT INTO transactions (debtor, creditor, amount, note) VALUES (?, ?, ?, ?)", demo)
        con.commit()
    flash("Sample network loaded.", "success")
    return redirect(url_for("dashboard"))


@app.route("/optimize")
def optimize_page():
    return render_template("optimize.html", data=build_payload())


@app.route("/network")
def network_page():
    return render_template("network.html", data=build_payload())


@app.route("/algorithms")
def algorithms_page():
    return render_template("algorithms.html", data=build_payload())


@app.route("/api/data")
def api_data():
    return jsonify(build_payload())


@app.route("/api/path")
def api_path():
    data = build_payload()
    start, end = request.args.get("from", ""), request.args.get("to", "")
    graph = defaultdict(dict)
    for edge in data["edges"]:
        graph[edge["from"]][edge["to"]] = edge["amount"]
    path = shortest_path(graph, start, end) if start and end else None
    return jsonify({"path": path})


@app.route("/api/max-flow", methods=["POST"])
def api_max_flow():
    payload = request.get_json(silent=True) or {}
    source, sink = payload.get("source"), payload.get("sink")
    data = build_payload()
    capacity = defaultdict(dict)
    for edge in data["edges"]:
        capacity[edge["from"]][edge["to"]] = capacity[edge["from"]].get(edge["to"], 0) + edge["amount"]
    if not source or not sink or source == sink:
        return jsonify({"error": "Select two different banks."}), 400
    value, paths = max_flow(capacity, source, sink)
    return jsonify({"value": fmt(value), "paths": [{"path": p["path"], "amount": fmt(p["amount"])} for p in paths]})


init_db()

if __name__ == "__main__":
    app.run(debug=True)
