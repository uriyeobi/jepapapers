// What is new since the last visit. Runs before the page is drawn, so nothing moves afterwards.
// The browser remembers the newest time a page carried, never the clock, and sends nothing anywhere.
(() => {
  const KEY = 'jepa_visit';
  const GAP = 30 * 60 * 1000;
  const STAMP = /^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}Z)?$/;
  const full = s => s.length === 10 ? `${s}T00:00:00Z` : s;
  const me = document.currentScript;
  const data = JSON.parse(me.dataset.visit);
  const later = (a, b) => a > b ? a : b;
  const real = s => typeof s === 'string' && STAMP.test(s) && !isNaN(Date.parse(s)) && new Date(s.slice(0, 10)).toISOString().startsWith(s.slice(0, 10));
  const exact = s => real(s) && s.length > 10;

  const read = () => {
    const r = JSON.parse(localStorage.getItem(KEY) || 'null');
    return r && exact(r.seen) && exact(r.from) && r.from <= r.seen && Number.isFinite(r.at) ? r : null;
  };
  const write = r => localStorage.setItem(KEY, JSON.stringify(r));

  let from = data.newest;
  try {
    localStorage.removeItem('jepa_last_visit');
    let r = null;
    try { r = read(); } catch { /* Damaged: start again. */ }
    const now = Date.now();
    if (!r) r = {seen: data.newest, from: data.newest, at: now};
    else if (now - r.at > GAP) r.from = r.seen;
    r.seen = later(r.seen, data.newest);
    r.at = now;
    write(r);
    from = r.from;
    // Reading on one page for a long time is still the same visit.
    let last = now;
    const touch = () => {
      if (Date.now() - last < 60000) return;
      last = Date.now();
      try {
        const now = read();
        if (now && last - now.at <= GAP) write({...now, at: last});
      } catch { /* As below. */ }
    };
    for (const e of ['scroll', 'pointerdown', 'keydown']) addEventListener(e, touch, {passive: true});
  } catch { /* Storage is blocked: treat this as a first visit. */ }

  const isNew = s => Boolean(s) && full(s) > from;
  window.JEPA_VISIT = {from, isNew};

  const count = list => Object.entries(list).reduce((n, [s, k]) => n + (isNew(s) ? k : 0), 0);
  const link = (href, text) => Object.assign(document.createElement('a'), {href, textContent: text});
  const asked = new URLSearchParams(location.search).get('added');
  const valid = real(asked);

  const line = document.getElementById('since');
  if (line) {
    const news = count(data.news), papers = count(data.papers);
    const parts = [];
    if (news) parts.push(link(`news.html?added=${from}`, `${news} in Latest`));
    if (papers) parts.push(link(`papers.html?added=${from}#papers`, `${papers} ${papers === 1 ? 'paper' : 'papers'}`));
    if (parts.length) {
      line.append('Since your last visit: ', parts[0]);
      if (parts[1]) line.append(', ', parts[1]);
      line.hidden = false;
      document.documentElement.classList.add('returning');
    }
  }

  if (document.getElementById('news')) {
    const rows = [...document.querySelectorAll('.story[data-shown]')];
    rows.forEach((row, k) => {
      if (isNew(row.dataset.shown)) {
        row.querySelector('.line').before(Object.assign(document.createElement('span'), {id: `new-${k}`, className: 'tag new', textContent: 'New'}), ' ');
        row.querySelector('.line').setAttribute('aria-describedby', `new-${k}`);
      }
      const s = full(row.dataset.shown);
      if (valid && (asked.length === 10 ? s < full(asked) : s <= asked)) row.hidden = true;
    });
    const bar = document.getElementById('only-new');
    if (valid && bar) {
      const n = rows.filter(r => !r.hidden).length;
      const day = new Date(full(asked)).toLocaleDateString('en-GB', {day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC'});
      bar.append(`${n ? `${n} ${n === 1 ? 'item' : 'items'}` : 'Nothing'} added since ${day} `, Object.assign(link('news.html', 'Show all'), {className: 'btn'}));
      bar.hidden = false;
    }
  }
})();
