document.querySelectorAll('.flash').forEach(el => setTimeout(() => { el.style.opacity = '0'; el.style.transform = 'translateY(-6px)'; }, 3600));
