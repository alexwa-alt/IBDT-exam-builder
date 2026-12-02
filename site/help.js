// Help popovers: a small "?" button that shows a short explanation when clicked, so the page doesn't need
// explanatory text that is always visible.
//
// Markup (index.html):
//   <button type="button" class="help" aria-label="About …">?</button>
//   <template class="help-text">The explanation. <b>Bold</b> and other simple HTML are fine.</template>
// The <template> must come straight after the button. Help text that changes (set from JavaScript) goes in the
// button's data-help attribute instead, as plain text: Help.set(button, 'text').
//
// One shared popover shows the text. It uses the browser's Popover API, so it sits above everything (open dialogs
// included), and closes on Escape or a click elsewhere. Browsers without the Popover API show the text as the
// button's tooltip instead.
const Help = (() => {
  const supported = typeof HTMLElement !== 'undefined' && 'showPopover' in HTMLElement.prototype;
  let pop = null;          // the shared popover element, made on first use
  let owner = null;        // the button whose help is showing
  let closedAt = 0, closedOwner = null;   // so a second click on the same button closes rather than reopens

  const textOf = btn => {
    if (btn.dataset.help) return { text: btn.dataset.help };
    const t = btn.nextElementSibling;
    return t && t.matches('template.help-text') ? { html: t.innerHTML } : { text: '' };
  };

  function make() {
    pop = document.createElement('div');
    pop.id = 'help-pop';
    pop.className = 'help-pop';
    pop.setAttribute('popover', 'auto');
    pop.setAttribute('role', 'note');
    pop.addEventListener('toggle', e => {
      if (e.newState !== 'closed' || !owner) return;
      owner.setAttribute('aria-expanded', 'false');
      owner.removeAttribute('aria-describedby');
      closedAt = performance.now(); closedOwner = owner; owner = null;
    });
    return pop;
  }

  // Below the button, or above it when there isn't room; kept 16px inside the window's edges.
  function place(btn) {
    const r = btn.getBoundingClientRect(), gap = 6, edge = 16;
    const w = pop.offsetWidth, h = pop.offsetHeight;
    const left = Math.min(Math.max(edge, r.left + r.width / 2 - w / 2), window.innerWidth - w - edge);
    const below = r.bottom + gap + h <= window.innerHeight - edge || r.top - gap - h < edge;
    pop.style.left = Math.max(edge, left) + 'px';
    pop.style.top = (below ? r.bottom + gap : r.top - gap - h) + 'px';
  }

  function show(btn) {
    if (!pop) make();
    // Inside an open modal dialog everything outside it is inert, so the popover moves into the dialog.
    const home = btn.closest('dialog') || document.body;
    if (pop.parentElement !== home) {
      if (pop.matches(':popover-open')) pop.hidePopover();
      home.append(pop);
    }
    if (owner && owner !== btn) { owner.setAttribute('aria-expanded', 'false'); owner.removeAttribute('aria-describedby'); }
    const { text, html } = textOf(btn);
    if (html != null) pop.innerHTML = html; else pop.textContent = text;
    owner = btn;
    btn.setAttribute('aria-expanded', 'true');
    btn.setAttribute('aria-describedby', 'help-pop');
    if (!pop.matches(':popover-open')) pop.showPopover();
    place(btn);
  }

  function hide() { if (pop && pop.matches(':popover-open')) pop.hidePopover(); }

  // Plain-text fallback for browsers without popovers.
  function fallback(btn) {
    const { text, html } = textOf(btn);
    if (html == null) { btn.title = text; return; }
    const d = document.createElement('div'); d.innerHTML = html; btn.title = d.textContent.replace(/\s+/g, ' ').trim();
  }

  document.addEventListener('click', e => {
    const btn = e.target.closest && e.target.closest('button.help');
    if (!btn) return;
    e.preventDefault();          // inside a <summary> or <label>: don't also open the section or tick the box
    e.stopPropagation();
    if (!supported) return;
    // Clicking the button that is showing its help: the popover has already closed itself (a click outside it).
    if (btn === owner || (btn === closedOwner && performance.now() - closedAt < 300)) { hide(); closedOwner = null; return; }
    show(btn);
  }, true);

  if (supported) {
    // Keep the popover beside its button when the page or a dialog scrolls, or the window changes size; close it
    // once the button is out of sight.
    let frame = 0;
    const follow = () => {
      if (frame || !owner) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        if (!owner) return;
        const r = owner.getBoundingClientRect();
        if (r.bottom < 0 || r.top > window.innerHeight || (!r.width && !r.height)) hide(); else place(owner);
      });
    };
    window.addEventListener('resize', follow);
    document.addEventListener('scroll', follow, true);
  }

  function init(root = document) {
    root.querySelectorAll('button.help').forEach(btn => {
      btn.setAttribute('aria-expanded', 'false');
      btn.setAttribute('aria-controls', 'help-pop');
      if (!supported) fallback(btn);
    });
  }

  // Change a button's help text (text, not HTML). Updates the popover if it is showing.
  function set(btn, text) {
    btn.dataset.help = text;
    if (!supported) btn.title = text;
    if (owner === btn) { pop.textContent = text; place(btn); }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => init());
  else init();
  return { init, set, hide };
})();
