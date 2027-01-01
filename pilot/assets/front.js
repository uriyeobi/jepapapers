(() => {
  const $ = s => document.querySelector(s);
  const all = (s, root = document) => [...root.querySelectorAll(s)];
  if (!$('#front')) return;
  document.documentElement.classList.add('ready');

  // ---- Guess, then reveal ------------------------------------------------
  let sharedCard = false;
  const guessRoot = $('#guess');
  const guessData = $('#guess-data');
  if (guessRoot && guessData) {
    const deck = JSON.parse(guessData.textContent);
    const byId = new Map(deck.map(c => [c.id, c]));
    const KEY = 'jepa-guess-seen';
    const cardEl = $('#guess-card');
    const reveal = $('#guess-reveal');
    const choiceBox = $('#guess-choices');
    let current = null;
    const seen = () => {
      try { return JSON.parse(localStorage.getItem(KEY) || '[]'); }
      catch { return []; }
    };
    const remember = id => {
      try {
        const next = seen().filter(x => x !== id);
        next.push(id);
        localStorage.setItem(KEY, JSON.stringify(next));
      } catch { /* storage blocked: the draw stays random and may repeat */ }
    };
    const shuffle = items => {
      const out = items.slice();
      for (let i = out.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [out[i], out[j]] = [out[j], out[i]];
      }
      return out;
    };
    const draw = pinned => {
      if (pinned && byId.has(pinned)) return byId.get(pinned);
      let left = deck.filter(c => !seen().includes(c.id));
      if (!left.length) {
        try { localStorage.removeItem(KEY); } catch {}
        left = deck.slice();
      }
      const problems = [...new Set(left.map(c => c.problem))];
      const problem = problems[Math.floor(Math.random() * problems.length)];
      const pool = left.filter(c => c.problem === problem);
      return pool[Math.floor(Math.random() * pool.length)];
    };
    const show = (card, address = true) => {
      current = card;
      cardEl.hidden = false;
      cardEl.dataset.card = card.id;
      $('#guess-problem').textContent = card.problem.replace('-', ' ');
      $('#guess-setup').textContent = card.setup;
      $('#guess-ask b').textContent = card.ask;
      reveal.hidden = true;
      choiceBox.replaceChildren(...shuffle(card.choices).map(choice => {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn';
        button.dataset.choice = choice.id;
        button.textContent = choice.text;
        button.addEventListener('click', () => answer(choice.id));
        return button;
      }));
      if (address) {
        const url = new URL(location.href);
        url.searchParams.set('card', card.id);
        history.replaceState(null, '', url.pathname + url.search + url.hash);
      }
      $('#guess-share').href = `index.html?card=${card.id}`;
    };
    const answer = id => {
      if (!current || !reveal.hidden) return;
      remember(current.id);
      for (const button of choiceBox.querySelectorAll('button')) {
        button.disabled = true;
        button.classList.toggle('right', button.dataset.choice === current.answer);
        button.classList.toggle('wrong', button.dataset.choice === id && id !== current.answer);
      }
      $('#guess-verdict').textContent = id === current.answer ? 'Correct.' : 'Not quite.';
      $('#guess-result').textContent = current.result;
      $('#guess-caveat').textContent = current.caveat;
      $('#guess-quote').textContent = current.quote;
      $('#guess-source').replaceChildren();
      const arxiv = document.createElement('a');
      arxiv.href = current.href;
      arxiv.textContent = `arXiv ${current.paper} ↗`;
      const papers = document.createElement('a');
      papers.href = current.papers;
      papers.textContent = 'In Papers';
      $('#guess-source').append(arxiv, ` ${current.section} · `, papers);
      reveal.hidden = false;
    };
    const pinned = new URLSearchParams(location.search).get('card');
    // The first draw leaves the address alone, so reloading Home still opens at the top.
    show(draw(pinned), false);
    sharedCard = byId.has(pinned);
    $('#guess-next').addEventListener('click', () => show(draw()));
  }

  // ---- Problems ----------------------------------------------------------
  const words = all('.word'), views = all('.picked');
  const pick = id => {
    for (const w of words) w.setAttribute('aria-pressed', String(w.dataset.pick === id));
    for (const v of views) v.hidden = v.id !== `pick-${id}`;
  };
  for (const w of words) w.addEventListener('click', () => pick(w.dataset.pick));
  if (words.length) pick(words[0].dataset.pick);
  // The dots wait to fall until the reader gets there.
  const problems = $('#problems');
  if (problems) new IntersectionObserver((seen, watch) => {
    if (!seen.some(s => s.isIntersecting)) return;
    problems.classList.add('seen');
    watch.disconnect();
  }, {threshold: .3}).observe(problems);

  for (const view of views) {
    const note = view.querySelector('.paper-note');
    for (const dot of all('.fall', view)) dot.addEventListener('click', e => {
      e.preventDefault();
      for (const d of all('.fall', view)) d.classList.toggle('on', d === dot);
      const b = document.createElement('b');
      b.textContent = dot.dataset.title;
      note.replaceChildren(b, ` ${dot.dataset.finding}`);
    });
  }

  // ---- One question in full -----------------------------------------------
  const still = matchMedia('(prefers-reduced-motion: reduce)');
  const debates = all('.debate');
  const setLane = (lane, open) => {
    lane.classList.toggle('is-open', open);
    lane.querySelector('.lane-name').setAttribute('aria-expanded', String(open));
    const list = lane.querySelector('.lane-papers');
    if (list) list.hidden = !open;
  };
  const show = item => {
    setLane(item.closest('.lane'), true);
    const box = item.querySelector('details');
    box.open = true;
    box.querySelector('summary').focus({preventScroll: true});
    item.scrollIntoView({block: 'nearest', behavior: still.matches ? 'auto' : 'smooth'});
  };
  const route = focus => {
    const target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
    const active = target && target.closest('.debate');
    debates.forEach(d => { d.hidden = d !== active; });
    if ($('#debates')) $('#debates').hidden = !active;
    $('#front').hidden = !!active;
    if (active) {
      all('.lane', active).forEach(l => setLane(l, false));
      all('.ev[open]', active).forEach(e => { e.open = false; });
      scrollTo(0, 0);
      if (target.closest('.lane')) show(target);
      else if (focus) active.focus({preventScroll: true});
    } else if (target) {
      target.scrollIntoView();
      if (focus) target.focus({preventScroll: true});
    }
  };
  for (const lane of all('.lane')) {
    const name = lane.querySelector('.lane-name');
    name.addEventListener('click', () => setLane(lane, name.getAttribute('aria-expanded') !== 'true'));
    for (const dot of all('.dot', lane)) dot.addEventListener('click', () => show(document.getElementById(dot.dataset.show)));
  }
  addEventListener('hashchange', () => route(true));
  route(false);
  // A shared card opens at the game. This runs last, once the page above it has its final height.
  if (sharedCard && !location.hash) $('#guess').scrollIntoView();
})();
