// Loaded in the head so the right theme is set before the page appears.
(() => {
    let saved = null;
    try { saved = localStorage.getItem('chester-theme'); } catch { /* storage can be blocked */ }
    const hour = new Date().getHours();
    document.documentElement.classList.toggle('moonlight', saved ? saved === 'dark' : hour >= 18 || hour < 6);
})();
