// The Follow button. Without scripts it stays a plain link to the feed.
(() => {
  const box = document.querySelector('.follow');
  if (!box) return;
  const link = box.querySelector('a');
  const panel = document.getElementById('follow-panel');
  const field = panel.querySelector('code');
  const copy = panel.querySelector('button');
  const said = panel.querySelector('[role=status]');
  const button = Object.assign(document.createElement('button'), {type: 'button', id: 'follow', className: 'btn', innerHTML: link.innerHTML});
  button.setAttribute('aria-expanded', 'false');
  button.setAttribute('aria-controls', panel.id);
  link.replaceWith(button);

  const show = open => {
    panel.hidden = !open;
    button.setAttribute('aria-expanded', String(open));
  };
  button.addEventListener('click', () => show(panel.hidden));
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape' || panel.hidden) return;
    show(false);
    button.focus();
  });
  for (const event of ['click', 'focusin']) document.addEventListener(event, e => {
    if (!panel.hidden && !box.contains(e.target)) show(false);
  });

  let timer;
  copy.addEventListener('click', async () => {
    let done = true;
    try { await navigator.clipboard.writeText(field.textContent); } catch {
      getSelection().selectAllChildren(field);
      try { done = document.execCommand('copy'); } catch { done = false; }
      if (done) getSelection().removeAllRanges();
    }
    clearTimeout(timer);
    copy.textContent = done ? 'Copied' : 'Copy';
    said.textContent = done ? 'Copied' : 'Could not copy. Select the address and copy it yourself.';
    said.classList.toggle('sr', done);
    timer = setTimeout(() => {
      copy.textContent = 'Copy';
      if (done) said.textContent = '';
    }, 2000);
  });
})();
