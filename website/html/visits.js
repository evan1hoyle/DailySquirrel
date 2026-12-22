// Visitor counts: visit(page) reports a page view, visitStats(data) draws the admin view of them.
(() => {
  let last = null;
  window.visit = (page) => {
    if (page === last) return;
    let from;
    if (last === null) { try { const u = new URL(document.referrer); if (u.host !== location.host) from = u.hostname; } catch { /* opened directly */ } }
    last = page;
    fetch('/api/visit', { method: 'POST', keepalive: true, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ page, from }) }).catch(() => {});
  };

  const make = (tag, name, ...kids) => { const e = document.createElement(tag); if (name) e.className = name; e.append(...kids); return e; };
  const num = (n) => n.toLocaleString();
  const date = (d) => new Date(d + 'T12:00').toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
  const count = (n, one) => `${num(n)} ${one}${n === 1 ? '' : 's'}`;
  const table = (heads, rows) => make('table', 'v-table', make('thead', '', make('tr', '', ...heads.map((h) => { const t = make('th', '', h); t.scope = 'col'; return t; }))),
    make('tbody', '', ...rows.map((r) => make('tr', '', ...r.map((c) => make('td', '', typeof c === 'number' ? num(c) : c))))));

  function chart(days) {
    const top = Math.max(1, ...days.map((d) => d.visitors)), tip = make('div', 'v-tip'), plot = make('div', 'v-plot');
    tip.hidden = true;
    plot.setAttribute('role', 'img');
    plot.setAttribute('aria-label', `Visitors each day. The busiest day had ${top}. The table below has every day.`);
    days.forEach((d, i) => {
      const bar = make('i'), col = make('div', 'v-col', bar);
      bar.style.height = d.visitors ? `max(3px, ${d.visitors / top * 100}%)` : '0';
      const show = () => {
        tip.replaceChildren(make('b', '', count(d.visitors, 'visitor')), make('br'), `${date(d.day)} · ${count(d.views, 'page view')}`);
        tip.hidden = false;
        const at = col.offsetLeft + col.offsetWidth / 2, half = tip.offsetWidth / 2;
        tip.style.left = Math.max(0, Math.min(at - half, plot.offsetWidth - half * 2)) + 'px';
      };
      col.addEventListener('pointerenter', show);
      col.addEventListener('pointerdown', show);
      plot.append(col);
    });
    plot.addEventListener('pointerleave', () => { tip.hidden = true; });
    return make('div', 'v-chart', make('div', 'v-top', `Busiest day: ${num(top)}`), plot, tip,
      make('div', 'v-axis', make('span', '', date(days[0].day)), days.length > 1 ? make('span', '', date(days[days.length - 1].day)) : ''));
  }

  window.visitStats = (data) => {
    const box = make('div', 'v-stats'), h = (t) => make('h4', '', t);
    box.append(table(['', 'Visitors', 'Page views'], data.periods.map(([name, p]) => [name, p.visitors, p.views])));
    if (data.accounts) box.append(make('p', 'v-note', `${count(data.accounts.total, 'account')}, ${num(data.accounts.recent)} made in the last 30 days.`));
    if (!data.since) { box.append(make('p', 'v-note', 'No visits counted yet.')); return box; }
    box.append(h('Visitors each day'), chart(data.days));
    const more = make('details', '', make('summary', '', 'Show as a table'), table(['Day', 'Visitors', 'Page views'], [...data.days].reverse().map((d) => [date(d.day), d.visitors, d.views])));
    box.append(more, h('Most viewed, last 30 days'), table(['Page', 'Views'], data.pages));
    box.append(h('Where people came from'), data.from.length ? table(['Site', 'Visits'], data.from) : make('p', 'v-note', 'No links from other sites yet.'));
    box.append(make('p', 'v-note', `Counting since ${date(data.since)}. Someone who comes back on another day counts again. Admins and known bots aren’t counted, and no IP addresses are saved.`));
    return box;
  };
})();
