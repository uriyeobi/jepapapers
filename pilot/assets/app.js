(() => {
  // Links to the old single page still land in the right place.
  if (location.hash === '#methods') {
    location.replace('methods.html');
    return;
  }
  const $ = selector => document.querySelector(selector);
  const all = selector => [...document.querySelectorAll(selector)];
  const list = $('#list');
  if (!list || !window.JEPA) return;
  const {papers, colors, diamond, week} = window.JEPA;
  const BATCH = 25;
  const byId = new Map(papers.map(p => [p.id, p]));
  const facets = all('.facet');
  const search = $('#q');
  const canvas = $('#dots');
  const plot = $('#plot');
  const tip = $('#tip');
  const compact = matchMedia('(max-width: 760px)');
  const still = matchMedia('(prefers-reduced-motion: reduce)');
  const normalize = text => text.normalize('NFKD').replace(/\p{M}/gu, '')
    .toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
  for (const p of papers) {
    p.titleKey = normalize(`${p.id} ${p.name} ${p.title}`);
    p.key = `${p.titleKey} ${normalize([p.authors, p.venue, p.extra, p.question, ...p.bullets, p.abstract, ...p.modalities, p.modality_text, ...Object.values(p.g)].join(' '))}`;
  }
  let params;
  let pool = papers;
  let shown = BATCH;
  let matches = papers;
  let eligible = papers;
  const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
  const dayName = iso => new Date(`${iso}T12:00:00Z`)
    .toLocaleDateString('en-GB', {day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC'});

  /* Months */
  const EARLY = 'before-2025';
  const monthName = (key, style = 'long') => key === EARLY ? 'Before 2025'
    : new Date(`${key}-15T12:00:00Z`).toLocaleDateString('en-GB', {month: style, year: 'numeric', timeZone: 'UTC'});
  const inMonth = (p, key) => !key || (key === EARLY ? p.date < '2025' : p.date.startsWith(key));
  const lastMonth = papers[0].date.slice(0, 7);
  const everyMonth = [];
  for (let [y, m] = papers[papers.length - 1].date.split('-').map(Number); ;) {
    const key = `${y}-${String(m).padStart(2, '0')}`;
    everyMonth.push(key);
    if (key === lastMonth) break;
    if (++m > 12) { m = 1; y++; }
  }

  /* Chart */
  const context = canvas.getContext('2d');
  const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
  const css = getComputedStyle(document.documentElement); const named = n => css.getPropertyValue('--' + n).trim();
  const GREY = rgb(named('faint'));
  const dots = papers.map(p => ({p, x: 0, y: 0, c: GREY, a: 0, tx: 0, ty: 0, tc: GREY, ta: 0, bucket: 0, off: true}));
  const dotOf = new Map(dots.map(d => [d.p, d]));
  let buckets = [];
  let width = 0;
  let height = 0;
  let step = 8;
  let motion = null;
  let hovered = null;
  let counts = [];
  const stamp = p => p.added.length === 10 ? `${p.added}T00:00:00Z` : p.added;
  const unseen = p => Boolean(window.JEPA_VISIT?.isNew(p.added));
  const thisWeek = p => Boolean(p.recent && week && p.added.slice(0, 10) >= week);
  // The one outline marks this week's papers, or everything since the last visit when that reaches further back.
  const away = papers.some(p => unseen(p) && !thisWeek(p));
  const isNew = away ? unseen : thisWeek;
  const outline = away ? window.JEPA_VISIT.from : week;
  const STAMP = /^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}Z)?$/;
  const realDay = s => STAMP.test(s) && !isNaN(Date.parse(s)) && new Date(s.slice(0, 10)).toISOString().startsWith(s.slice(0, 10));
  const anyNew = papers.some(isNew);

  const grouping = () => colors[params.get('group')] ? params.get('group') : 'use';

  function buildMonths() {
    buckets = compact.matches ? [EARLY, ...everyMonth.filter(k => k >= '2025')] : everyMonth;
    $('#months').replaceChildren(...buckets.map(key => {
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.month = key;
      button.id = `month-${key}`;
      button.tabIndex = -1;
      button.textContent = key === EARLY ? '←' : monthName(key)[0];
      return button;
    }));
    const years = $('#years');
    years.replaceChildren();
    buckets.forEach((key, i) => {
      if (key !== EARLY && i && !key.endsWith('-01')) return;
      if (!compact.matches && i === 0) return;
      const label = document.createElement('span');
      label.textContent = key === EARLY ? 'Pre-2025' : key.slice(0, 4);
      // On phones the 2025 label moves right to clear the one for earlier years.
      label.style.left = `${(compact.matches && key === '2025-01' ? 7 : i) / buckets.length * 100}%`;
      if (key === EARLY) label.className = 'early';
      years.append(label);
    });
    const now = document.createElement('span');
    now.className = 'now';
    now.textContent = `${monthName(lastMonth, 'short').split(' ')[0]} so far`;
    years.append(now);
  }

  function measure() {
    width = plot.clientWidth;
    height = plot.clientHeight;
    const ratio = Math.min(devicePixelRatio || 1, 3);
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    const discovery = $('#discovery');
    if (discovery) document.documentElement.style.setProperty('--discovery-h', `${getComputedStyle(discovery).position === 'sticky' ? discovery.offsetHeight : 0}px`);
  }

  function inGroup(p, group, value) {
    return group === 'modality' ? p.modalities.includes(value) : p.g[group] === value;
  }

  function groupOrder(group, set = papers) {
    const keys = Object.keys(colors[group]).filter(v => v !== 'Action');
    return keys
      .filter(v => pool.some(p => inGroup(p, group, v)))
      .sort((a, b) => set.filter(p => inGroup(p, group, b)).length - set.filter(p => inGroup(p, group, a)).length
        || a.localeCompare(b));
  }

  function place() {
    const group = grouping();
    const order = groupOrder(group);
    const column = width / buckets.length;
    const open = new Set(pool);
    for (const d of dots) if ((d.off = !open.has(d.p))) d.ta = 0;
    const stacks = buckets.map(key => dots.filter(d => !d.off && inMonth(d.p, key)));
    const most = Math.max(...stacks.map(s => s.length));
    const room = height - 26;
    let across = 1;
    step = 0;
    for (let k = 1; k <= 6; k++) {
      const size = Math.min(column * .92 / k, room / Math.ceil(most / k));
      if (size > step) [step, across] = [size, k];
    }
    const active = new Set(eligible);
    const chosen = new Set(matches);
    const pick = params.get('pick');
    counts = [];
    stacks.forEach((stack, i) => {
      const tone = p => (group === 'modality' && pick && inGroup(p, group, pick) ? pick : p.g[group]);
      const rank = d => active.has(d.p) ? order.indexOf(tone(d.p)) : 99;
      stack.sort((a, b) => rank(a) - rank(b) || a.p.date.localeCompare(b.p.date) || a.p.id.localeCompare(b.p.id));
      const left = column * (i + .5) - (across - 1) * step / 2;
      stack.forEach((d, n) => {
        d.bucket = i;
        d.order = n;
        d.tx = left + (n % across) * step;
        d.ty = height - 3 - step / 2 - Math.floor(n / across) * step;
        d.tc = active.has(d.p) ? rgb(colors[group][tone(d.p)]) : GREY;
        d.diamond = active.has(d.p) && tone(d.p) === diamond;
        d.ta = active.has(d.p) && !chosen.has(d.p) ? .22 : 1;
      });
      const n = stack.filter(d => active.has(d.p)).length;
      counts.push({n, x: column * (i + .5), y: height - 3 - Math.ceil(n / across) * step, some: stack.length});
    });
  }

  function paint(labels = 1) {
    context.clearRect(0, 0, width, height);
    context.fillStyle = named('edge');
    context.fillRect(0, height - 1, width, 1);
    const radius = step * .43;
    for (const d of dots) {
      if (d.a <= 0) continue;
      context.globalAlpha = d.a;
      context.fillStyle = `rgb(${d.c.map(Math.round)})`;
      context.beginPath();
      if (d.diamond) {
        // A diamond, so this group differs from the grey one by shape.
        const r = radius * 1.15;
        context.moveTo(d.x, d.y - r);
        context.lineTo(d.x + r, d.y);
        context.lineTo(d.x, d.y + r);
        context.lineTo(d.x - r, d.y);
      } else context.arc(d.x, d.y, radius, 0, 7);
      context.fill();
    }
    // Papers added this week get an outline; colour already means the group.
    context.strokeStyle = named('ink');
    context.lineWidth = 1.5;
    for (const d of dots) {
      if (d.a <= 0 || d.tc === GREY || !isNew(d.p)) continue;
      context.globalAlpha = d.a;
      context.beginPath();
      context.arc(d.x, d.y, radius + 1.5, 0, 7);
      context.stroke();
    }
    context.globalAlpha = labels;
    context.fillStyle = named('muted');
    context.textAlign = 'center';
    context.font = `500 ${compact.matches ? 10 : 11}px "IBM Plex Mono", monospace`;
    const top = Math.max(...counts.map(c => c.n));
    const keep = new Set();
    if (compact.matches) {
      const taken = [];
      const order = counts.map((c, i) => i).filter(i => counts[i].n).sort((a, b) => (b === 0 || b === counts.length - 1) - (a === 0 || a === counts.length - 1) || counts[b].n - counts[a].n);
      for (const i of order) {
        const c = counts[i], w = context.measureText(c.n).width;
        const clash = taken.some(o => Math.abs(o.x - c.x) < w + 4 && Math.abs(o.y - c.y) < 14) || counts.some((o, j) => j !== i && Math.abs(o.x - c.x) < w && o.y < c.y - 4);
        if (!clash) { taken.push(c); keep.add(i); }
      }
    }
    counts.forEach((c, i) => {
      if (!c.n || (compact.matches && !keep.has(i))) return;
      const x = Math.min(width - 10, Math.max(8, c.x));
      if (c.n < c.some) {
        // Clear the grey dots behind the number.
        const half = context.measureText(c.n).width / 2 + 2;
        context.fillStyle = named('paper');
        context.fillRect(x - half, c.y - 16, half * 2, 14);
        context.fillStyle = named('muted');
      }
      // A white outline keeps the number readable beside a taller column.
      context.lineWidth = 4;
      context.strokeStyle = named('paper');
      context.strokeText(c.n, x, c.y - 5);
      context.fillText(c.n, x, c.y - 5);
    });
    context.globalAlpha = 1;
    const focus = hovered || dotOf.get(byId.get(params.get('paper')));
    if (focus && !motion) {
      context.strokeStyle = named('ink');
      context.lineWidth = 2;
      context.beginPath();
      context.arc(focus.x, focus.y, radius + 2.5, 0, 7);
      context.stroke();
    }
  }

  function settleDots() {
    motion = null;
    for (const d of dots) [d.x, d.y, d.c, d.a] = [d.tx, d.ty, d.tc, d.ta];
    headline();
    paint();
  }

  const ease = t => 1 - (1 - t) ** 3;

  function animate(frame) {
    const mine = motion = {start: performance.now()};
    const tick = now => {
      if (motion !== mine) return;
      if (frame(Math.max(0, now - mine.start))) settleDots();
      else requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  function move() {
    if (still.matches || document.hidden) return settleDots();
    for (const d of dots) d.from = d.a > 0 ? [d.x, d.y, d.c, d.a] : [d.tx, d.ty, d.tc, 0];
    headline();
    animate(time => {
      let done = true;
      for (const d of dots) {
        const t = Math.min(1, Math.max(0, time - d.bucket * 4) / 520);
        const e = ease(t);
        if (t < 1) done = false;
        d.x = d.from[0] + (d.tx - d.from[0]) * e;
        d.y = d.from[1] + (d.ty - d.from[1]) * e;
        d.c = d.from[2].map((v, i) => v + (d.tc[i] - v) * e);
        d.a = d.from[3] + (d.ta - d.from[3]) * e;
      }
      paint();
      return done;
    });
  }

  // The opening: papers arrive month by month while the total counts up.
  function play() {
    if (still.matches || document.hidden) return settleDots();
    const pace = compact.matches ? 80 : 50;
    const size = counts.map(c => c.some);
    const falling = dots.filter(d => !d.off);
    for (const d of falling) {
      d.at = d.bucket * pace + d.order / size[d.bucket] * pace * 1.2;
      d.a = 0;
      d.c = d.tc;
      d.x = d.tx;
    }
    animate(time => {
      let landed = 0;
      for (const d of falling) {
        const t = Math.min(1, Math.max(0, time - d.at) / 280);
        d.a = t ? d.ta * Math.min(1, t * 3) : 0;
        d.y = d.ty * ease(t) - 12 * (1 - ease(t));
        if (t === 1) landed++;
      }
      const current = buckets[Math.min(buckets.length - 1, Math.floor(time / pace))];
      $('#total').textContent = landed;
      $('#story').textContent = `by ${monthName(current)}`;
      paint(0);
      return landed === falling.length;
    });
  }

  function headline() {
    const recent = matches.filter(p => p.date.startsWith(lastMonth.slice(0, 4))).length;
    const whole = matches.length === pool.length;
    $('#total').textContent = matches.length;
    $('#story').textContent = !matches.length ? `No papers match, out of ${pool.length}.`
      : whole ? `${recent} of them, ${Math.round(recent / matches.length * 100)}%, appeared in ${lastMonth.slice(0, 4)}.`
        : `match, out of ${pool.length}. ${recent} of these are from ${lastMonth.slice(0, 4)}.`;
  }

  function dotAt(event) {
    const box = canvas.getBoundingClientRect();
    const [x, y] = [event.clientX - box.left, event.clientY - box.top];
    let best = null;
    let near = Math.max(7, step * .75);
    for (const d of dots) {
      if (d.off) continue;
      const distance = Math.hypot(d.tx - x, d.ty - y);
      if (distance < near) [near, best] = [distance, d];
    }
    return {dot: best, month: buckets[Math.min(buckets.length - 1, Math.max(0, Math.floor(x / width * buckets.length)))]};
  }

  function hover(dot) {
    if (dot === hovered) return;
    hovered = dot;
    canvas.style.cursor = dot ? 'pointer' : '';
    tip.hidden = !dot;
    if (dot) {
      const {p} = dot;
      const venue = document.createElement('b');
      venue.textContent = p.venue || p.g.published;
      const title = document.createElement('span');
      title.textContent = p.title;
      const foot = document.createElement('small');
      foot.textContent = `${p.g[grouping()]} · ${monthName(p.date.slice(0, 7), 'short')} · ${p.at}`;
      tip.replaceChildren(venue, title, foot);
      const left = Math.min(width - tip.offsetWidth, Math.max(0, dot.tx - tip.offsetWidth - 14));
      tip.style.left = `${dot.tx < tip.offsetWidth + 14 ? dot.tx + 14 : left}px`;
      tip.style.top = `${Math.min(height - tip.offsetHeight, Math.max(0, dot.ty - tip.offsetHeight / 2))}px`;
    }
    if (!motion) paint();
  }

  /* List */
  function rowFor(p) {
    const li = document.createElement('li');
    li.className = 'paper';
    li.id = `p-${p.id}`;
    li.dataset.id = p.id;
    // Markup below is escaped when the site is built.
    li.innerHTML = `${p.tags}<h3><a class="open" id="open-${p.id}" href="?paper=${p.id}" role="button" aria-controls="note-${p.id}"></a></h3>
<p class="teaser"></p><div id="note-${p.id}" class="note" hidden></div>
<div class="links"><time datetime="${p.date}"></time>${p.links}<button type="button" class="close btn" hidden>Close ↑</button></div>`;
    li.querySelector('.open').textContent = p.title;
    if (unseen(p)) {
      const tags = li.querySelector('.tags');
      const late = Date.parse(stamp(p)) - Date.parse(p.date) > 30 * 864e5;
      const text = late ? `Added ${dayName(p.added.slice(0, 10)).replace(/ \d{4}$/, '')}` : 'New';
      tags.querySelector('.tag.added')?.remove();
      tags.prepend(Object.assign(document.createElement('span'), {id: `new-${p.id}`, className: late ? 'tag added' : 'tag new', textContent: text}));
      li.querySelector('.open').setAttribute('aria-describedby', `new-${p.id}`);
    }
    li.querySelector('.teaser').textContent = p.question || p.abstract;
    li.querySelector('.teaser').classList.toggle('raw', !p.card);
    li.querySelector('time').textContent = dayName(p.date);
    return li;
  }
  const rows = new Map();
  const row = p => {
    if (!rows.has(p)) rows.set(p, rowFor(p));
    return rows.get(p);
  };

  function drawList() {
    const selected = matches.find(p => p.id === params.get('paper'));
    const visible = matches.slice(0, shown);
    // A paper from further down opens at the top instead of loading every row before it.
    if (selected && !visible.includes(selected)) visible.unshift(selected);
    const wanted = new Set(visible.map(row));
    for (const item of [...list.children]) if (!wanted.has(item)) item.remove();
    visible.forEach((p, i) => {
      const item = row(p);
      if (list.children[i] !== item) list.insertBefore(item, list.children[i] || null);
      const open = p === selected;
      const note = item.querySelector('.note');
      if (open && !note.firstChild) {
        note.innerHTML = p.note;
        const abstract = note.querySelector('.abstract');
        if (abstract) abstract.textContent = p.abstract;
      }
      note.hidden = !open;
      item.querySelector('.teaser').hidden = open;
      item.querySelector('.close').hidden = !open;
      item.querySelector('.open').setAttribute('aria-expanded', open);
    });
    $('#more').hidden = matches.length <= shown;
    $('#more').textContent = `Show ${Math.min(BATCH, matches.length - shown)} more of ${matches.length - shown} remaining`;
    return selected;
  }

  function drawTable() {
    if (!$('#numbers').open) return;
    const group = grouping();
    const names = groupOrder(group, eligible);
    const cell = (tag, text, scope) => {
      const item = document.createElement(tag);
      item.textContent = text;
      if (scope) item.scope = scope;
      return item;
    };
    const line = (label, set) => {
      const tr = document.createElement('tr');
      tr.append(cell('th', label, 'row'), ...names.map(v => cell('td', set.filter(p => inGroup(p, group, v)).length)), cell('td', set.length));
      return tr;
    };
    const head = document.createElement('tr');
    head.append(...['Month', ...names, 'All'].map(v => cell('th', v, 'col')));
    $('#numbers thead').replaceChildren(head);
    $('#numbers tbody').replaceChildren(line('Total', eligible), ...everyMonth.slice().reverse()
      .map(key => line(monthName(key, 'short') + (key === lastMonth ? ' so far' : ''), eligible.filter(p => inMonth(p, key)))));
  }

  function drawLegend(base) {
    const group = grouping();
    const pick = params.get('pick');
    document.body.dataset.group = group;
    const focused = document.activeElement?.dataset?.pick;
    $('#legend').replaceChildren(...groupOrder(group, base).map(value => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = value === diamond ? 'btn diamond' : 'btn';
      button.id = `pick-${normalize(value).replace(/ /g, '-')}`;
      button.dataset.pick = value;
      button.style.setProperty('--c', colors[group][value]);
      button.setAttribute('aria-pressed', pick === value);
      const n = document.createElement('span');
      n.textContent = base.filter(p => inGroup(p, group, value)).length;
      button.append(value, ' ', n);
      const mini = group === 'use' && $(`.mini[data-use="${value}"] svg`);
      if (mini) n.before(mini.cloneNode(true));
      return button;
    }));
    if (anyNew) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'btn outlined';
      button.id = 'added-week';
      button.setAttribute('aria-pressed', params.get('added') === outline);
      const n = document.createElement('span');
      n.textContent = matches.filter(isNew).length;
      button.append(away ? 'Added since your last visit ' : 'Added in the last 7 days ', n);
      $('#legend').append(button);
    }
    if (focused) $(`#legend [data-pick="${focused}"]`)?.focus({preventScroll: true});
  }

  function choosePool() {
    pool = papers;
    const tops = all('.mini').map(mini => {
      const months = new Map();
      for (const p of pool) if (p.g.use === mini.dataset.use) months.set(p.date.slice(0, 7), (months.get(p.date.slice(0, 7)) || 0) + 1);
      return [mini, months];
    });
    const top = Math.max(1, ...tops.flatMap(([, months]) => [...months.values()]));
    for (const [mini, months] of tops) {
      mini.querySelector('span').textContent = [...months.values()].reduce((a, b) => a + b, 0);
      mini.querySelector('path').setAttribute('d', [...months].map(([key, n]) =>
        `M${everyMonth.indexOf(key)} 40h.8v-${(n / top * 40).toFixed(2)}h-.8z`).join(''));
    }
  }

  function render() {
    choosePool();
    const query = normalize(params.get('q') || '').replace(/^arxiv /, '').replace(/^(\d{4} \d{4,5})v\d+$/, '$1');
    const group = grouping();
    const labels = [];
    const tests = [];
    if (query) labels.push(`“${params.get('q')}”`);
    for (const menu of facets) {
      const values = [...menu.querySelectorAll(':checked')].map(box => box.value);
      menu.querySelector('summary').textContent = values.length
        ? values[0] + (values.length > 1 ? ` +${values.length - 1}` : '') : menu.dataset.label;
      menu.classList.toggle('selected', values.length > 0);
      if (!values.length) continue;
      labels.push(values.join(' or '));
      tests.push(p => values.some(v => menu.id === 'year' ? p.date.startsWith(v)
        : menu.id === 'modality' ? p.modalities.includes(v) : p.g[menu.id] === v));
    }
    const since = params.get('since');
    if (since) {
      labels.push(`New since ${dayName(since)}`);
      tests.push(p => p.date > since);
    }
    const added = params.get('added');
    if (added) {
      labels.push(`Added since ${dayName(added.slice(0, 10))}`);
      // A day includes that day and counts papers that joined after launch. An exact time, used by "Since your last visit", means after it.
      tests.push(added.length === 10 ? p => p.recent && p.added.slice(0, 10) >= added : p => stamp(p) > added);
    }
    const terms = query.split(' ');
    const base = pool.filter(p => terms.every(t => p.key.includes(t)) && tests.every(test => test(p)));
    const pick = params.get('pick');
    if (pick && !(pick in colors[group])) params.delete('pick');
    else if (pick) labels.push(pick);
    eligible = params.get('pick') ? base.filter(p => inGroup(p, group, pick)) : base;
    let month = params.get('month');
    if (month && month !== EARLY && !everyMonth.includes(month)) { params.delete('month'); month = null; }
    if (month) labels.push(monthName(month));
    matches = eligible.filter(p => inMonth(p, month));
    if (query) {
      const rank = p => (p.id === params.get('q') || normalize(p.name) === query || normalize(p.title) === query || normalize(p.id) === query) ? 2
        : terms.every(t => p.titleKey.includes(t)) ? 1 : 0;
      matches = matches.map(p => [rank(p), p]).sort((a, b) => b[0] - a[0]).map(([, p]) => p);
    }
    if (params.get('paper') && !matches.some(p => p.id === params.get('paper'))) params.delete('paper');
    const selected = drawList();
    drawLegend(base);
    drawTable();
    for (const button of all('[data-group]')) button.setAttribute('aria-pressed', button.dataset.group === group);
    let stop = null;
    for (const button of $('#months').children) {
      const key = button.dataset.month;
      const n = eligible.filter(p => inMonth(p, key)).length;
      button.setAttribute('aria-pressed', key === month);
      button.setAttribute('aria-label', `${monthName(key)}${key === lastMonth ? ' so far' : ''}: ${n} ${n === 1 ? 'paper' : 'papers'}`);
      button.tabIndex = -1;
      if (key === month || !stop) stop = button;
      if (key === lastMonth && !month) stop = button;
    }
    stop.tabIndex = 0;
    $('#count').textContent = `${matches.length}${labels.length ? ` of ${pool.length}` : ''}`;
    $('#empty').hidden = Boolean(matches.length);
    $('#active').hidden = !labels.length;
    $('#active span').textContent = labels.join(' · ');
    place();
    return selected;
  }

  /* State in the address bar */
  function focusRow(p) {
    const item = row(p);
    item.querySelector('.open').focus({preventScroll: true});
    item.scrollIntoView({block: 'start'});
  }

  function readParams() {
    params = new URLSearchParams(location.search);
    // Retired reader facets must not hide a shared paper selection.
    for (const key of ['idea', 'family', 'role', 'source']) params.delete(key);
    if (params.get('group') && !(params.get('group') in colors)) params.delete('group');
    if (params.has('since') && !(ISO_DAY.test(params.get('since')) && Date.parse(params.get('since')))) params.delete('since');
    if (params.has('added') && !realDay(params.get('added'))) params.delete('added');
    search.value = params.get('q') || '';
    // Links shared under old modality names still work.
    const legacy = {language: ['text'], unspecified: ['theory / no data'], 'not stated': ['theory / no data'], 'not labeled yet': ['other'],
      table: ['structured'], 'graph or molecule': ['structured'], 'state vector': ['structured'],
      action: []};
    for (const menu of facets) {
      const values = params.getAll(menu.id).map(v => v.toLowerCase())
        .flatMap(v => menu.id === 'modality' ? (legacy[v] || [v]) : [v]);
      for (const box of menu.querySelectorAll('input')) box.checked = values.includes(box.value.toLowerCase());
      menu.open = false;
    }
  }

  function restore() {
    readParams();
    shown = history.state?.shown || BATCH;
    const selected = render();
    if (history.state?.returnTo) {
      const target = document.getElementById(history.state.returnTo);
      (target?.querySelector('summary') || target)?.focus({preventScroll: true});
      window.scrollTo(0, history.state.y);
    } else if (selected) {
      focusRow(selected);
    }
  }

  function remember() {
    const focus = document.activeElement;
    // We save the position ourselves; the browser's own restore would override it.
    history.scrollRestoration = 'manual';
    history.replaceState({y: scrollY, shown, returnTo: focus.closest('.facet')?.id || focus.id || 'papers'}, '', location.href);
  }

  function update({replace = false, keep = false} = {}) {
    if (!replace) remember();
    if (!keep) shown = BATCH;
    const selected = render();
    move();
    const url = new URL(location.href);
    url.search = params.toString();
    url.hash = '';
    history[replace ? 'replaceState' : 'pushState'](null, '', url);
    return selected;
  }

  function reset() {
    for (const menu of facets) {
      params.delete(menu.id);
      for (const input of menu.querySelectorAll('input')) input.checked = false;
    }
    for (const key of ['month', 'pick', 'q', 'since', 'added']) params.delete(key);
    search.value = '';
  }

  const toggle = (key, value) => {
    if (params.get(key) === value) params.delete(key);
    else params.set(key, value);
    update();
  };

  function openPaper(p) {
    if (!matches.includes(p)) reset();
    params.set('paper', p.id);
    update({keep: true});
    focusRow(p);
  }

  /* Controls */
  for (const menu of facets) {
    menu.addEventListener('change', () => {
      params.delete(menu.id);
      for (const box of menu.querySelectorAll(':checked')) params.append(menu.id, box.value.toLowerCase());
      if (menu.id === 'year') params.delete('month');
      update();
    });
  }
  for (const event of ['click', 'focusin']) {
    document.addEventListener(event, e => {
      for (const menu of facets) if (!menu.contains(e.target)) menu.open = false;
    });
  }
  document.addEventListener('keydown', e => {
    const menu = e.target.closest?.('.facet');
    if (e.key === 'Escape' && menu?.open) {
      menu.open = false;
      menu.querySelector('summary').focus();
    }
  });
  for (const button of all('[data-group]')) button.addEventListener('click', () => {
    if (button.dataset.group === grouping()) return;
    params.delete('pick');
    if (button.dataset.group === 'use') params.delete('group');
    else params.set('group', button.dataset.group);
    update();
  });
  $('#legend').addEventListener('click', e => {
    if (e.target.closest('#added-week')) {
      toggle('added', outline);
      $('#added-week').focus({preventScroll: true});
      return;
    }
    const button = e.target.closest('[data-pick]');
    if (button) toggle('pick', button.dataset.pick);
  });
  $('#months').addEventListener('click', e => {
    const button = e.target.closest('[data-month]');
    if (button) toggle('month', button.dataset.month);
  });
  $('#months').addEventListener('keydown', e => {
    const buttons = [...$('#months').children];
    const i = buttons.indexOf(e.target);
    const next = {ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0, End: buttons.length - 1}[e.key];
    if (next === undefined || !buttons[next]) return;
    e.preventDefault();
    buttons[i].tabIndex = -1;
    buttons[next].tabIndex = 0;
    buttons[next].focus();
  });
  canvas.addEventListener('pointermove', e => { if (e.pointerType !== 'touch') hover(dotAt(e).dot); });
  canvas.addEventListener('pointerleave', () => hover(null));
  canvas.addEventListener('click', e => {
    const {dot, month} = dotAt(e);
    hover(null);
    // Phone dots are too small to hit reliably, so a tap picks the month.
    if (dot && !compact.matches && e.pointerType !== 'touch') openPaper(dot.p);
    else toggle('month', month);
  });
  $('#replay').onclick = () => play();
  $('#numbers').addEventListener('toggle', drawTable);
  $('#clear').onclick = () => {
    reset();
    update();
    search.focus();
  };
  let typing;
  search.oninput = () => {
    if (search.value.trim()) params.set('q', search.value.trim());
    else params.delete('q');
    clearTimeout(typing);
    typing = setTimeout(() => update({replace: true}), 120);
  };
  $('#more').onclick = () => {
    const next = matches[shown];
    shown += BATCH;
    drawList();
    row(next).querySelector('.open').focus({preventScroll: true});
  };
  list.addEventListener('keydown', e => {
    if (e.key !== ' ' || !e.target.matches('.open')) return;
    e.preventDefault();
    if (!e.repeat) e.target.click();
  });
  list.addEventListener('click', e => {
    const control = e.target.closest('.open, .close');
    if (!control || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    const p = byId.get(control.closest('.paper').dataset.id);
    if (params.get('paper') === p.id) params.delete('paper');
    else params.set('paper', p.id);
    update({keep: true});
    focusRow(p);
  });
  // A source link leaves the page, so keep the place for Back.
  addEventListener('pagehide', remember);
  addEventListener('popstate', () => { restore(); move(); });
  const resize = () => { measure(); place(); settleDots(); };
  compact.addEventListener('change', () => { buildMonths(); measure(); render(); settleDots(); });
  addEventListener('resize', resize);
  document.fonts?.ready.then(() => { if (!motion) paint(); });

  document.documentElement.classList.add('ready');
    buildMonths();
  measure();
  const fresh = !location.search && performance.getEntriesByType('navigation')[0]?.type !== 'back_forward';
  if (fresh) history.replaceState(null, '');
  restore();
  if (location.hash === '#papers' && performance.getEntriesByType('navigation')[0]?.type === 'navigate') $('#papers').scrollIntoView();
  if (fresh) play();
  else settleDots();
  // A small hook for checking the chart against the list and table.
  window.JEPA.state = () => ({matches: matches.map(p => p.id), eligible: eligible.length, counts: counts.map(c => c.n), dots: dots.map(d => ({id: d.p.id, x: d.tx, y: d.ty})), moving: Boolean(motion)});
})();
