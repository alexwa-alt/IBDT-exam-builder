// The photo bank on the website: open-licence product photos (Drive photos/, catalogued in photos/catalogue) that
// the question generator can base questions on. photos.json and the small previews are built by
// scripts/photo_site.py and encrypted into the site like everything else.
//  - Generate dialog: "A photo from the photo bank" shows the approved photos to pick from (or "let the generator
//    choose"); staff.js sends the choice as bank_photo in the request.
//  - Photo bank dialog: anyone with the staff password can approve, reject or retire photos. Decisions collect
//    here and go to review.yml (scripts/review_apply.py -> photo_review.py), which saves them in the catalogue.
// Uses app.js globals ($, el, store, syllabus) and staff.js (Staff.dispatch, Staff.watch, Staff.status).
'use strict';

const Photos = (() => {
  const PENDING_KEY = 'dt-photo-decisions-v1';   // {id: {status, reason}} not yet sent
  const SENT_KEY = 'dt-photo-sent-v1';           // {id: {status, at}} sent, waiting for the site to rebuild
  const LABEL = { approved: 'Approve', rejected: 'Reject', retired: 'Retire', candidate: 'Back to review' };
  const NAMES = { approved: 'approved', rejected: 'rejected', retired: 'retired', candidate: 'waiting for review' };
  let list = [];           // photos.json "photos"
  let pick = '';           // the Generate dialog's choice ('' = let the generator choose)
  let pending = {}, sent = {};
  let maxPerPhoto = 2;

  const byPid = id => list.find(p => p.id === id);
  const usable = p => p.status === 'approved' && !p.problem;
  const save = () => { store.set(PENDING_KEY, pending); store.set(SENT_KEY, sent); };
  const tab = () => (document.querySelector('input[name=photo-tab]:checked') || {}).value || 'approved';
  const inTab = (p, t) => t === 'retired' ? (p.status === 'retired' || p.status === 'rejected')
    : t === 'candidate' ? (p.status === 'candidate' || !p.status) : p.status === 'approved';
  const topicName = t => `${t} ${((typeof syllabus !== 'undefined' && syllabus && syllabus.topics) || {})[t] || ''}`.trim();

  // A preview image, decrypted when it scrolls into view.
  function thumb(p, alt) {
    const img = el('img', { alt: alt || p.product || p.id, loading: 'lazy' });
    if (p.thumb && Vault.has(p.thumb)) Vault.imageURL(p.thumb).then(u => { img.src = u; }).catch(() => { img.alt = 'Preview unavailable'; });
    else img.alt = 'No preview';
    return img;
  }

  function credit(p) {
    return el('span', { class: 'muted small' }, p.licence ? `${p.licence}` : '', p.author ? ` · ${p.author}` : '',
      p.source_url ? [' · ', el('a', { href: p.source_url, target: '_blank', rel: 'noopener', text: 'source' })] : null);
  }

  // ---------------------------------------------------------------- Generate dialog picker
  function renderPicker() {
    const topic = $('gen-bank-topic').value;
    const shown = list.filter(usable).filter(p => !topic || !p.topics.length || p.topics.includes(topic));
    const tile = (id, kids, title) => {
      const input = el('input', { type: 'radio', name: 'gen-bank-photo', value: id,
        onchange: () => { pick = id; } });
      input.checked = pick === id;
      return el('label', { class: 'photo-tile', title: title || '' }, input, ...kids);
    };
    const any = tile('', [el('div', { class: 'photo-any', text: '?' }),
      el('b', { text: 'Let the generator choose' }),
      el('span', { class: 'muted small', text: 'The approved photo that best suits the syllabus statements.' })]);
    $('gen-bank-grid').replaceChildren(any, ...shown.map(p => tile(p.id, [thumb(p),
      el('b', { text: p.product || p.id }),
      el('span', { class: 'muted small', text: (p.topics.length ? p.topics.join(', ') : 'any topic') +
        ` · used ${p.uses}×` + (p.uses >= maxPerPhoto ? ' (already used a lot)' : '') })], p.note)));
    if (!shown.some(p => p.id === pick)) pick = '';
    $('gen-bank-grid').querySelector(`input[value="${CSS.escape(pick)}"]`).checked = true;
  }

  function buildPicker() {
    const topics = [...new Set(list.filter(usable).flatMap(p => p.topics))].sort();
    $('gen-bank-topic').replaceChildren(el('option', { value: '', text: 'Any topic' }),
      ...topics.map(t => el('option', { value: t, text: topicName(t) })));
    $('gen-bank-topic').onchange = renderPicker;
    $('gen-mode-bank').hidden = !list.some(usable);
    renderPicker();
  }

  // ---------------------------------------------------------------- Photo bank dialog
  function decide(id, status, reason) {
    const p = byPid(id);
    if (!p) return;
    if (status === p.status) delete pending[id];
    else pending[id] = { status, reason: reason || '' };
    save(); render();
  }

  function card(p) {
    const now = (pending[p.id] && pending[p.id].status) || p.status;
    const reasonRow = el('div', { class: 'reject-row', hidden: true });
    const ask = status => {
      const input = el('input', { type: 'text', maxlength: '300', 'aria-label': 'Why?',
        placeholder: status === 'rejected' ? 'Why reject it? e.g. blurry, a person in it' : 'Why retire it? (optional)' });
      reasonRow.replaceChildren(el('label', { class: 'field' }, input),
        el('button', { type: 'button', class: 'danger', text: LABEL[status], onclick: () => {
          if (status === 'rejected' && !input.value.trim()) { input.focus(); return; }
          decide(p.id, status, input.value.trim());
        } }));
      reasonRow.hidden = false;
      input.focus();
    };
    const btn = (status, cls) => el('button', { type: 'button', class: (now === status ? 'chosen ' : '') + (cls || ''),
      text: LABEL[status], 'aria-pressed': String(now === status),
      onclick: () => (status === 'rejected' || status === 'retired') && now !== status ? ask(status) : decide(p.id, status) });
    const buttons = p.status === 'approved' ? [btn('retired', 'danger')]
      : p.status === 'candidate' || !p.status ? [btn('approved'), btn('rejected', 'danger')]
      : [btn('approved')];
    const flag = pending[p.id] ? `To send: ${LABEL[pending[p.id].status]}`
      : sent[p.id] ? `Saving: ${LABEL[sent[p.id].status]}` : '';
    return el('article', { class: 'photo-card' },
      el('div', { class: 'photo-img' }, thumb(p)),
      el('div', { class: 'photo-info' },
        el('b', { text: p.product || p.id }), el('span', { class: 'muted small', text: ` ${p.file}` }),
        p.note ? el('p', { class: 'small', text: p.note }) : null,
        el('p', { class: 'small' }, credit(p)),
        el('p', { class: 'small muted', text: `Topics: ${p.topics.length ? p.topics.map(topicName).join('; ') : 'any'} · ` +
          `used in ${p.uses} question${p.uses === 1 ? '' : 's'}` }),
        p.problem ? el('p', { class: 'small photo-problem', text: `Can't be used yet: ${p.problem}. Fix the row in the ` +
          'catalogue Sheet in Drive.' }) : null,
        p.reviewed_by ? el('p', { class: 'small muted', text: `Last decision: ${NAMES[p.status] || p.status} by ` +
          `${p.reviewed_by}${p.reviewed_on ? ', ' + p.reviewed_on : ''}${p.review_note ? ` (“${p.review_note}”)` : ''}` }) : null,
        flag ? el('span', { class: 'tag pending', text: flag }) : null,
        el('div', { class: 'photo-actions' }, ...buttons),
        reasonRow));
  }

  function render() {
    for (const t of ['candidate', 'approved', 'retired']) {
      const n = list.filter(p => inTab(p, t)).length;
      $(`photo-n-${t}`).textContent = `(${n})`;
    }
    const t = tab(), shown = list.filter(p => inTab(p, t));
    $('photos-grid').replaceChildren(...shown.map(card));
    $('photos-empty').hidden = shown.length > 0;
    $('photos-empty').textContent = !list.length
      ? 'The photo bank is empty. Add photos and rows to the photos folder and catalogue Sheet in Drive (see the README).'
      : t === 'candidate' ? 'No photos are waiting for review.' : 'None.';
    const ids = Object.keys(pending).filter(id => byPid(id));
    $('photos-tray').hidden = !ids.length && !$('photos-msg').textContent;
    $('photos-count').textContent = ids.length ? `(${ids.length})` : '';
    $('photos-list').replaceChildren(...ids.map(id => el('li', {},
      el('span', {}, `${byPid(id).product || id} → ${LABEL[pending[id].status]}`,
        pending[id].reason ? el('span', { class: 'muted small', text: ` (“${pending[id].reason}”)` }) : null),
      el('span', { class: 'small-btns' }, el('button', { type: 'button', text: '✕', title: 'Undo',
        'aria-label': `Undo the decision for ${byPid(id).product || id}`,
        onclick: () => { delete pending[id]; save(); render(); } })))));
    $('photos-send').disabled = !ids.length;
  }

  async function send() {
    const name = $('photos-name').value.trim();
    if (!name) { Staff.status('photos-msg', 'Type your name first, so the catalogue records who decided.', 'bad'); $('photos-name').focus(); return; }
    store.set(Staff.NAME_KEY, name);
    const photos = Object.entries(pending).filter(([id]) => byPid(id))
      .map(([id, d]) => ({ id, status: d.status, reason: d.reason }));
    if (!photos.length) return;
    $('photos-send').disabled = true;
    Staff.status('photos-msg', 'Sending…');
    const since = Date.now();
    try {
      await Staff.dispatch('review.yml', { kind: 'review', by: name, items: [], photos });
      for (const p of photos) sent[p.id] = { status: p.status, at: since };
      pending = {}; save(); render();
      Staff.status('photos-msg', 'Sent. Saving to the catalogue…');
      Staff.watch('review.yml', since, (t, k, u) => Staff.status('photos-msg', t, k, u),
        'Saved. The site is rebuilding: reload in about 5 minutes to see the changes.');
    } catch (e) {
      Staff.status('photos-msg', e.message, 'bad');
    } finally { render(); }
  }

  // ---------------------------------------------------------------- start
  async function afterEnter() {
    if (typeof Staff === 'undefined' || !Staff.enabled || !Vault.has('photos.json')) return;
    try { list = (await Vault.json('photos.json')).photos || []; } catch (e) { list = []; }
    try { maxPerPhoto = Number((await Vault.json('settings.json')).max_questions_per_photo) || 2; } catch (e) { /* keep 2 */ }
    pending = store.get(PENDING_KEY) || {};
    sent = store.get(SENT_KEY) || {};
    for (const [id, s] of Object.entries(sent)) {          // forget decisions the catalogue now shows, or old ones
      const p = byPid(id);
      if (!p || p.status === s.status || Date.now() - s.at > 24 * 3600 * 1000) delete sent[id];
    }
    save();
    $('open-photos').hidden = false;
    buildPicker();
    $('open-photos').onclick = () => {
      if (!$('photos-name').value) $('photos-name').value = store.get(Staff.NAME_KEY) || '';
      const waiting = list.some(p => inTab(p, 'candidate'));
      document.querySelectorAll('input[name=photo-tab]').forEach(r => {
        r.checked = r.value === (waiting ? 'candidate' : 'approved');
      });
      render();
      $('photos-dialog').showModal();
    };
    $('photos-close').onclick = () => $('photos-dialog').close();
    document.querySelectorAll('input[name=photo-tab]').forEach(r => r.addEventListener('change', render));
    $('photos-send').onclick = send;
  }

  return { afterEnter, chosen: () => pick };
})();
