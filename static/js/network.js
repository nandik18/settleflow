(() => {
 const host = document.getElementById('network-canvas');
 if (host) {
   const edges = JSON.parse(host.dataset.edges || '[]'), banks = JSON.parse(host.dataset.banks || '[]');
   const w = Math.max(host.clientWidth, 620), h = 390, cx=w/2, cy=h/2, r=Math.min(w,h)*.34;
   const pos = {}; banks.forEach((b,i)=>{const a=(2*Math.PI*i/banks.length)-Math.PI/2;pos[b]={x:cx+r*Math.cos(a),y:cy+r*Math.sin(a)}});
   let svg=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Directed bank obligation graph"><defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="#8c9ab0"/></marker></defs>`;
   edges.forEach((e,i)=>{const a=pos[e.from],b=pos[e.to];if(!a||!b)return;const dx=b.x-a.x,dy=b.y-a.y,len=Math.hypot(dx,dy)||1,ux=dx/len,uy=dy/len,sx=a.x+ux*34,sy=a.y+uy*34,ex=b.x-ux*39,ey=b.y-uy*39,mx=(sx+ex)/2-uy*13,my=(sy+ey)/2+ux*13;svg+=`<path d="M${sx},${sy} Q${mx},${my} ${ex},${ey}" fill="none" stroke="#8c9ab0" stroke-width="2" marker-end="url(#arrow)"/><rect x="${mx-38}" y="${my-12}" width="76" height="22" rx="7" fill="#f0f4f8"/><text x="${mx}" y="${my+3}" text-anchor="middle" font-size="10" fill="#52627a">${e.display}</text>`;});
   banks.forEach(b=>{const p=pos[b];svg+=`<circle cx="${p.x}" cy="${p.y}" r="29" fill="#142d4e"/><text x="${p.x}" y="${p.y+4}" text-anchor="middle" font-size="11" font-weight="700" fill="#fff">${b.replace(/&/g,'&amp;').replace(/</g,'&lt;')}</text>`});
   svg+='</svg>';host.innerHTML=svg;
 }
 const $=id=>document.getElementById(id);
 $('find-path')?.addEventListener('click',async()=>{const a=$('path-from').value,b=$('path-to').value,out=$('path-result');if(!a||!b||a===b){out.textContent='Choose two different banks.';return;}const d=await (await fetch(`/api/path?from=${encodeURIComponent(a)}&to=${encodeURIComponent(b)}`)).json();out.innerHTML=d.path?`<b>Path found</b><div class="path-chain">${d.path.map(x=>`<span>${x}</span>`).join('<i>→</i>')}</div><small>${d.path.length-1} edge(s) · breadth-first search</small>`:'<b>No directed path found.</b><small>The selected destination is not reachable from this source.</small>';});
 $('find-flow')?.addEventListener('click',async()=>{const a=$('flow-from').value,b=$('flow-to').value,out=$('flow-result');if(!a||!b||a===b){out.textContent='Choose two different banks.';return;}const res=await fetch('/api/max-flow',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({source:a,sink:b})});const d=await res.json();if(!res.ok){out.textContent=d.error;return;}out.innerHTML=`<b>Maximum flow: ${d.value}</b>${d.paths.length?d.paths.map(p=>`<small>${p.path.join(' → ')} · ${p.amount}</small>`).join(''):'<small>No augmenting path exists in this direction.</small>'}`;});
})();
