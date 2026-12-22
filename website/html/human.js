// Does a little background work before a sign-up form can be sent, which makes mass sign-ups slow and costly.
// Call human.start() when a form opens, and spread (await human.proof()) into what it sends.
(() => {
  let work = null;
  // Google's check is only loaded once someone starts signing up, not for every visitor.
  let key = null, google = null;
  const loadGoogle = (site) => new Promise((ok, no) => {
    key = site;
    const script = document.createElement('script');
    script.src = 'https://www.google.com/recaptcha/enterprise.js?render=' + encodeURIComponent(site);
    script.onload = () => window.grecaptcha.enterprise.ready(ok);
    script.onerror = () => { google = null; no(); };
    document.head.append(script);
  });
  async function captcha() {
    if (!key) return {};
    const late = new Promise((_, no) => setTimeout(no, 15000));
    try {
      google = google || loadGoogle(key);
      await Promise.race([google, late]);
      return { captcha: await Promise.race([window.grecaptcha.enterprise.execute(key, { action: 'signup' }), late]) };
    } catch { throw new Error('Couldn’t check that you’re a person: Google’s spam check didn’t load. Turn off any blocker for this page and try again.'); }
  }
  async function solve() {
    const response = await fetch('/api/challenge', { cache: 'no-store' });
    if (!response.ok || !crypto.subtle) throw new Error();
    const { token, bits, recaptcha } = await response.json(), text = new TextEncoder(), got = Date.now();
    if (recaptcha && !google) { google = loadGoogle(recaptcha); google.catch(() => {}); }
    for (let answer = 0; ; answer++) {
      const hash = new DataView(await crypto.subtle.digest('SHA-256', text.encode(`${token}:${answer}`)));
      if (hash.getUint32(0) >>> (32 - bits) === 0) return { token, answer, got };
    }
  }
  const start = () => { if (!work) { work = solve(); work.catch(() => {}); } };
  window.human = {
    start,
    async proof() {
      start();
      let done;
      try {
        done = await work;
        if (Date.now() - done.got > 90 * 60e3) { work = null; start(); done = await work; } // the form was open a long time
      } catch { work = null; throw new Error('Couldn’t check that you’re a person. Please try again.'); }
      work = null; // each answer works once
      const wait = 3000 - (Date.now() - done.got);
      if (wait > 0) await new Promise((r) => setTimeout(r, wait));
      return { token: done.token, answer: done.answer, ...await captcha() };
    },
  };
})();
