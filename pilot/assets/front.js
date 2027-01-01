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
      try {
        const raw = JSON.parse(localStorage.getItem(KEY) || '[]');
        return Array.isArray(raw) ? raw : [];
      } catch { return []; }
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
      $('#guess-setup-text').textContent = card.setup;
      $('#guess-ask').textContent = card.ask;
      reveal.hidden = true;
      $('#guess-quote').open = false;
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
        // A problem in the address would win over the card on reload, so it goes.
        history.replaceState(null, '', url.pathname + url.search);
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
      $('#guess-quote').querySelector('blockquote').textContent = current.quote;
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

  // ---- Problems: every paper is a dot --------------------------------------
  const words = all('.word'), debates = all('.debate');
  const problems = $('#problems');
  const still = matchMedia('(prefers-reduced-motion: reduce)');
  const address = id => {
    const url = new URL(location.href);
    url.searchParams.delete('card');
    history.replaceState(null, '', url.pathname + url.search + '#' + id);
  };
  // When the page scrolls under a resting mouse, a new dot arrives at the pointer. That is not a hover.
  let mouse = '';
  const spot = e => `${e.screenX},${e.screenY}`;
  for (const type of ['mousemove', 'click']) addEventListener(type, e => { mouse = spot(e); });
  const make = (tag, text) => Object.assign(document.createElement(tag), {textContent: text});

  // The box under the dots shows a hint, a preview, or the one open paper. A preview covers the
  // open paper without removing it, so pointing at dots never changes the height of the page.
  const setup = debate => {
    const box = debate.querySelector('.finding'), peek = box.querySelector('.peek'), opened = box.querySelector('.opened');
    const hint = peek.textContent;
    const lanes = all('.lane', debate);
    let chosen = null;
    const preview = dot => {
      box.classList.toggle('peeking', !!dot && dot !== chosen);
      if (dot) peek.replaceChildren(make('b', dot.dataset.title), make('span', dot.dataset.finding));
      else peek.textContent = hint;
    };
    const choose = dot => {
      if (chosen) { chosen.classList.remove('on'); chosen.removeAttribute('aria-current'); }
      chosen = dot;
      if (dot) { dot.classList.add('on'); dot.setAttribute('aria-current', 'true'); }
      opened.hidden = !dot;
      opened.replaceChildren();
      preview(null);
    };
    const close = back => {
      const dot = chosen;
      if (!dot) return false;
      choose(null);
      address(debate.id);
      if (back) { dot.focus({preventScroll: true}); preview(null); }
      return true;
    };
    const list = (lane, open) => {
      debate.classList.toggle('listing', open);
      for (const l of lanes) {
        const on = open && l === lane, button = l.querySelector('.show-all');
        l.classList.toggle('listing', on);
        if (!button) continue;
        button.setAttribute('aria-expanded', String(on));
        button.textContent = on ? 'Hide papers' : button.dataset.all;
      }
    };
    const open = (item, focus) => {
      list(null, false);
      choose(debate.querySelector(`.dot[data-show="${item.id}"]`));
      const [summary, ...rest] = item.querySelector('details').children;
      const button = make('button', 'Close');
      button.type = 'button';
      button.className = 'btn';
      button.addEventListener('click', () => close(true));
      const head = document.createElement('div');
      head.className = 'opened-head';
      head.append(make('h4', summary.querySelector('b').textContent), button);
      opened.append(head, make('p', summary.querySelector('span').textContent), ...rest.map(el => el.cloneNode(true)));
      opened.scrollTop = 0;
      address(item.id);
      if (focus) opened.focus({preventScroll: true});
      opened.scrollIntoView({block: 'nearest', behavior: still.matches ? 'auto' : 'smooth'});
    };
    for (const lane of lanes) {
      const button = lane.querySelector('.show-all'), dots = all('.dot', lane);
      if (button) button.addEventListener('click', () => {
        const on = !lane.classList.contains('listing'), top = button.getBoundingClientRect().top;
        close(false);
        list(lane, on);
        // The other sides come and go around it, so keep the button where the reader pressed it.
        scrollBy({top: button.getBoundingClientRect().top - top, behavior: 'instant'});
      });
      // Each side is one Tab stop; the arrow keys move between its dots.
      dots.forEach((dot, i) => {
        dot.tabIndex = i ? -1 : 0;
        dot.addEventListener('mouseenter', e => { if (spot(e) !== mouse) preview(dot); });
        dot.addEventListener('mouseleave', () => preview(null));
        dot.addEventListener('focus', () => {
          for (const d of dots) d.tabIndex = d === dot ? 0 : -1;
          preview(dot);
        });
        dot.addEventListener('blur', () => preview(null));
        // A key press counts no clicks, so only the keyboard moves on to the paper.
        dot.addEventListener('click', e => open(document.getElementById(dot.dataset.show), !e.detail));
        dot.addEventListener('keydown', e => {
          const row = dots.filter(d => d.offsetTop === dots[0].offsetTop).length;
          const to = {ArrowRight: i + 1, ArrowLeft: i - 1, ArrowDown: i + row, ArrowUp: i - row, Home: 0, End: dots.length - 1}[e.key];
          if (to === undefined || e.altKey || e.ctrlKey || e.metaKey) return;
          e.preventDefault();
          if (dots[to]) dots[to].focus();
        });
      });
    }
    return {open, close, reset: () => { choose(null); list(null, false); }};
  };
  const parts = new Map(debates.map(d => [d, setup(d)]));
  const pick = id => {
    for (const w of words) w.setAttribute('aria-pressed', String(w.dataset.pick === id));
    for (const d of debates) {
      parts.get(d).reset();
      d.hidden = d.id !== id;
    }
  };
  for (const w of words) w.addEventListener('click', () => { pick(w.dataset.pick); address(w.dataset.pick); });
  if (words.length) pick(words[0].dataset.pick);

  const route = moved => {
    let id = '';
    try { id = decodeURIComponent(location.hash.slice(1)); } catch { id = ''; }
    const target = id && document.getElementById(id);
    if (!target) return;
    const debate = target.closest('.debate');
    if (debate) {
      pick(debate.id);
      debate.scrollIntoView();
      if (target !== debate && target.matches('.lane-papers > li')) parts.get(debate).open(target, moved);
      else if (moved) debate.focus({preventScroll: true});
    } else {
      target.scrollIntoView();
      if (moved) target.focus({preventScroll: true});
    }
  };
  const closeOpen = back => debates.some(d => !d.hidden && parts.get(d).close(back));
  addEventListener('keydown', e => { if (e.key === 'Escape' && closeOpen(true)) e.preventDefault(); });
  addEventListener('hashchange', () => route(true));
  route(false);

  if (problems) {
    // The dots fall once, when the reader first gets there.
    new IntersectionObserver((seen, watch) => {
      if (!seen.some(s => s.isIntersecting)) return;
      problems.classList.add('seen', 'falling');
      setTimeout(() => problems.classList.remove('falling'), 700);
      watch.disconnect();
    }, {rootMargin: '0px 0px -25% 0px'}).observe(problems);
    // On a phone the open paper is fixed to the screen, so it closes when the reader leaves the problems.
    let here = false;
    new IntersectionObserver(seen => {
      const now = seen[seen.length - 1].isIntersecting;
      if (here && !now && matchMedia('(max-width: 760px)').matches) closeOpen(false);
      here = now;
    }).observe(problems);
  }
  // A shared card opens at the game. This runs last, once the page above it has its final height.
  if (sharedCard && !location.hash) $('#guess').scrollIntoView();
})();
