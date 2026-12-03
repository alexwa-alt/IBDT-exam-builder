// DT practice-paper builder: login, filters, question cards, paper list and the Auto-build button.
'use strict';

// Unit names, once the department has them, e.g. {1: 'Design fundamentals', 4: 'Packaging'}.
const UNIT_NAMES = {};
const DIFFICULTY = { 1: 'Foundation', 2: 'Standard', 3: 'Challenging' };
const SOURCE_TYPES = { 'original': 'Original', 'past-paper case study': 'Past-paper case study' };
const STATUS = { draft: 'Draft', reviewed: 'Reviewed', published: 'Published', rejected: 'Rejected' };
// Who wrote a question: tags.json 'generated' is the AI that wrote it ("gemini" or "claude"), blank for staff.
const ORIGIN = { staff: 'Staff', gemini: 'AI (Gemini)', claude: 'AI (Claude)' };
// Where a question's figures come from (build_bank.py image_sources); a question can have several.
const IMAGE_SOURCES = { 'past-paper': 'IB Past Papers', wikimedia: 'Wikimedia Commons', uploaded: 'User-uploaded',
                        none: 'No image', other: 'Other' };
const LEVEL_NAMES = { SL: 'SL', HL: 'HL' };
const KINDS = { short: 'Short question', challenge: 'Design challenge', mcq: 'Multiple choice',
                'mcq-set': 'Multiple-choice set' };
const PAPERS = { 1: 'Paper 1', 2: 'Paper 2' };
// Paper formats the Auto-build button can build, following the layout of the IB specimen papers (first assessment
// 2027): the papers the IB published to show what future papers will look like.
// HL Paper 2 uses SL and HL questions, but at least hl_min of its short questions must cite HL-only content
// (the specimen has four), then ends with one 30-mark design challenge (questions 8-10).
const FORMATS = {
  'SL-2': { label: 'SL Paper 2', level: 'SL', paper: 2,
            slots: [{ kind: 'short', marks: 6, count: 5 }, { kind: 'short', marks: 10, count: 2 }],
            summary: '50 marks · 1 hour 30 minutes',
            hint: 'Picks five 6-mark and two 10-mark questions from the filtered list.' },
  'HL-2': { label: 'HL Paper 2', level: 'HL', paper: 2, hl_min: 3,
            slots: [{ kind: 'short', marks: 6, count: 5 }, { kind: 'short', marks: 10, count: 2 },
                    { kind: 'challenge', marks: 30, count: 1 }],
            summary: '80 marks · 2 hours 30 minutes',
            hint: 'Picks five 6-mark and two 10-mark questions (at least three with HL content) and one design ' +
                  'challenge from the filtered list.' },
  // Paper 1: one-mark multiple-choice questions. Stand-alone questions first, then sets on a case study
  // (SL specimen: 5 stand-alone + sets of 5, 5, 3, 3, 9; HL: 7 stand-alone + sets of 5, 5, 5, 3, 6, 9).
  'SL-1': { label: 'SL Paper 1', level: 'SL', paper: 1, total: 30, singles_min: 5,
            summary: '30 marks · 1 hour',
            hint: 'Picks multiple-choice questions from the filtered list: at least five stand-alone questions, ' +
                  'then sets on a case study.' },
  'HL-1': { label: 'HL Paper 1', level: 'HL', paper: 1, total: 40, singles_min: 7, hl_min_marks: 8,
            summary: '40 marks · 1 hour 30 minutes',
            hint: 'Picks multiple-choice questions from the filtered list: at least seven stand-alone questions, ' +
                  'then sets on a case study, with at least eight questions on HL content.' },
};
const NUMBER_WORDS = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten'];
const MARK_WORDS = { 6: 'six-mark', 10: 'ten-mark' };
const GUIDE_FILE = 'guide.pdf';                        // the user guide's name inside the encrypted site
const GUIDE_NAME = 'DT_Paper_Builder_User_Guide.pdf';  // the name it is saved under
const PAPER_KEY = 'dt-paper-v1';
const LEVEL_KEY = 'dt-paper-level';
const PAPER_NO_KEY = 'dt-paper-number';

const $ = id => document.getElementById(id);
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') e.className = v;
    else if (k === 'text') e.textContent = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v === true) e.setAttribute(k, '');
    else if (v !== false && v != null) e.setAttribute(k, v);
  }
  for (const kid of kids.flat()) if (kid != null) e.append(kid);
  return e;
};
const store = {
  get(k) { try { return JSON.parse(localStorage.getItem(k)); } catch (e) { return null; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* not remembered */ } },
};

let bank = [], byId = new Map(), syllabus = null;
let paper = [];
let paperLevel = 'SL';   // the paper being built: 'SL' (SL questions only) or 'HL' (SL and HL questions)
let paperNo = 2;         // Paper 1 (multiple choice) or Paper 2 (short questions; HL adds a design challenge)
const F = {   // current filters; each Set holds ticked options (empty = no restriction)
  text: '', taught: '', rows: new Set(), marks: new Set(), difficulty: new Set(), terms: new Set(),
  units: new Set(), source: new Set(), status: new Set(), statements: new Set(), origin: new Set(),
  level: new Set(), kind: new Set(), paper: new Set(), images: new Set(),
};
const GROUPS = {   // how each checkbox group reads a question (a question may have several values)
  rows: q => q.rows, marks: q => [q.marks], difficulty: q => [q.difficulty], terms: q => q.command_terms,
  units: q => q.units, source: q => [q.sourceType], status: q => [q.status], statements: q => q.statements,
  origin: q => [q.generated === 'claude' ? 'claude' : q.generated ? 'gemini' : 'staff'], level: q => [q.level], kind: q => [q.kind], paper: q => [q.paper],
  images: q => q.image_sources || ['none'],
};
// Whether a question can go on the current paper: SL papers take SL short questions only.
const fitsPaper = q => q.paper === paperNo &&
  (paperLevel === 'HL' || (q.level === 'SL' && q.kind !== 'challenge'));
const whyNot = q => q.paper !== paperNo ? `A Paper ${q.paper} question: switch to Paper ${q.paper} to add it`
  : (q.kind === 'challenge' ? 'Design challenges are for HL Paper 2' : 'HL question') + ': switch the paper to HL to add it';
const formatKey = () => `${paperLevel}-${paperNo}`;

// ------------------------------------------------------------------ login
async function start() {
  if (!Vault.supported) {
    showLogin('This browser cannot open the question bank. Use an up-to-date browser and the https:// address.');
    return;
  }
  try {
    if (await Vault.resume()) return enter();
    showLogin();
  } catch (e) {
    showLogin(e.message);
  }
}

function showLogin(message) {
  $('app').hidden = true;
  $('login').hidden = false;
  const msg = $('login-msg');
  msg.textContent = message || '';
  msg.className = 'msg bad';
  $('password').focus();
}

$('login-form').addEventListener('submit', async ev => {
  ev.preventDefault();
  const btn = $('login-btn'), msg = $('login-msg');
  btn.disabled = true; btn.textContent = 'Checking…'; msg.textContent = '';
  try {
    if (await Vault.unlock($('password').value, $('remember').checked)) {
      $('password').value = '';
      await enter();
    } else {
      msg.textContent = 'Incorrect password'; msg.className = 'msg bad';
      $('password').select();
    }
  } catch (e) {
    msg.textContent = e.message; msg.className = 'msg bad';
  } finally {
    btn.disabled = false; btn.textContent = 'Open';
  }
});

$('logout').addEventListener('click', ev => {
  ev.preventDefault();
  Vault.logout();
  location.reload();
});

async function enter() {
  const [questions, tags, syl] = await Promise.all(
    ['questions.json', 'tags.json', 'syllabus.json'].map(n => Vault.json(n)));
  syllabus = syl;
  bank = questions.filter(q => tags[q.id]).map(q => ({
    ...q, ...tags[q.id], sourceType: (q.source && q.source.type) || 'original',
    kind: tags[q.id].kind || q.kind || 'short', level: q.level || tags[q.id].level || 'SL',
  })).sort((a, b) => a.title.localeCompare(b.title));
  byId = new Map(bank.map(q => [q.id, q]));
  paper = (store.get(PAPER_KEY) || []).filter(id => byId.has(id));
  paperNo = paper.length ? byId.get(paper[0]).paper : (store.get(PAPER_NO_KEY) === 1 ? 1 : 2);
  paperLevel = store.get(LEVEL_KEY) === 'HL' || paper.some(id => byId.get(id).level === 'HL' ||
    byId.get(id).kind === 'challenge') ? 'HL' : 'SL';
  paper = paper.filter(id => fitsPaper(byId.get(id)));
  setupLevelSwitch();

  const built = Vault.built ? new Date(Vault.built).toLocaleDateString('en-GB',
    { day: 'numeric', month: 'short', year: 'numeric' }) : '';
  const live = bank.filter(q => q.status !== 'rejected').length;
  $('bank-info').textContent = `${live} question${live === 1 ? '' : 's'} in the bank` +
    (built ? ` · updated ${built}` : '');
  $('download-guide').hidden = !Vault.has(GUIDE_FILE);
  buildFilters();
  showPaperFilter();
  $('login').hidden = true;
  $('app').hidden = false;
  refresh();
  renderPaper();
  if (typeof Staff !== 'undefined') await Staff.afterEnter();
  if (typeof Photos !== 'undefined') await Photos.afterEnter();
}

// ------------------------------------------------------------------ filters
function matches(q, skip) {
  // Rejected questions stay hidden unless the Rejected box under Status is ticked.
  if (skip !== 'status' && q.status === 'rejected' && !F.status.has('rejected')) return false;
  if (F.text) {
    const hay = (q.title + ' ' + q.text).toLowerCase();
    if (!F.text.toLowerCase().split(/\s+/).filter(Boolean).every(w => hay.includes(w))) return false;
  }
  if (F.taught !== '' && q.taught_by != null && q.taught_by > Number(F.taught)) return false;
  for (const [g, read] of Object.entries(GROUPS)) {
    if (g === skip || !F[g].size) continue;
    if (!read(q).some(v => F[g].has(String(v)))) return false;
  }
  return true;
}

function checkbox(group, value, label, title) {
  const input = el('input', { type: 'checkbox', value: String(value) });
  input.addEventListener('change', () => {
    input.checked ? F[group].add(input.value) : F[group].delete(input.value);
    refresh();
  });
  const count = el('span', { class: 'count', 'data-group': group, 'data-value': String(value) });
  return el('label', { class: 'check', title: title || false }, input, el('span', {}, label, ' ', count));
}

function fillChecks(id, group, options) {
  const box = $(id);
  box.replaceChildren(...options.map(([v, label, title]) => checkbox(group, v, label, title)));
  box.closest('fieldset').hidden = options.length === 0;
}

const uniq = (list) => [...new Set(list)];
const present = read => uniq(bank.flatMap(read));

function buildFilters() {
  const sel = $('f-taught');
  sel.replaceChildren(el('option', { value: '', text: 'Any time (whole course)' }),
    ...syllabus.terms.map((t, i) => el('option', { value: String(i), text: 'By the end of ' + t })));
  sel.onchange = () => { F.taught = sel.value; refresh(); };
  $('f-text').oninput = e => { F.text = e.target.value.trim(); refresh(); };

  const rowNames = Object.values(syllabus.rows);
  // Both levels and both types are always listed (with their counts, which may be 0), so it is clear that HL
  // questions and design challenges exist even before the bank has any.
  fillChecks('f-paper', 'paper', Object.entries(PAPERS));
  fillChecks('f-level', 'level', Object.entries(LEVEL_NAMES));
  fillChecks('f-kind', 'kind', Object.entries(KINDS));
  fillChecks('f-rows', 'rows', rowNames.map(r => [r, r]));
  fillChecks('f-marks', 'marks', present(q => [q.marks]).sort((a, b) => a - b).map(m => [m, m + ' marks']));
  fillChecks('f-difficulty', 'difficulty', [1, 2, 3].map(d => [d, `${d} ${DIFFICULTY[d]}`]));
  const terms = present(q => q.command_terms).sort();
  const ctInfo = new Map(syllabus.command_terms.map(c => [c.term, c]));
  fillChecks('f-terms', 'terms', terms.map(t => [t, t, ctInfo.get(t) ? `${ctInfo.get(t).ao}: ${ctInfo.get(t).include}` : '']));
  fillChecks('f-units', 'units', present(q => q.units).sort((a, b) => a - b)
    .map(u => [u, UNIT_NAMES[u] ? `Unit ${u}: ${UNIT_NAMES[u]}` : `Unit ${u}`]));
  fillChecks('f-images', 'images', Object.entries(IMAGE_SOURCES));   // all five, with counts (which may be 0)
  fillChecks('f-source', 'source', Object.entries(SOURCE_TYPES).filter(([k]) => bank.some(q => q.sourceType === k)));
  fillChecks('f-status', 'status', Object.entries(STATUS).filter(([k]) => bank.some(q => q.status === k)));
  fillChecks('f-origin', 'origin', bank.some(q => q.generated) ? Object.entries(ORIGIN) : []);
  buildTree();

  $('clear-filters').onclick = () => {
    for (const g of Object.keys(GROUPS)) F[g].clear();
    F.text = ''; F.taught = '';
    $('f-text').value = ''; sel.value = '';
    document.querySelectorAll('.filters input[type=checkbox]').forEach(c => { c.checked = false; c.indeterminate = false; });
    refresh();
  };
}

// Topic -> statement tree. Ticking a topic ticks all its statements.
function buildTree() {
  const used = new Set(bank.flatMap(q => q.statements));
  const byTopic = new Map();
  for (const s of syllabus.statements) {
    if (!byTopic.has(s.topic)) byTopic.set(s.topic, []);
    byTopic.get(s.topic).push(s);
  }
  const tree = $('f-topics');
  tree.replaceChildren();
  for (const [topic, title] of Object.entries(syllabus.topics)) {
    const sts = byTopic.get(topic);
    if (!sts) continue;
    const hlOnly = sts.every(s => s.level === 'HL');
    const topicBox = el('input', { type: 'checkbox' });
    const boxes = sts.map(s => {
      const label = checkbox('statements', s.id, s.id + ' ' + shorten(s.text, 60), s.text);
      if (!used.has(s.id)) label.classList.add('empty');
      return label;
    });
    const inputs = boxes.map(b => b.querySelector('input'));
    const sync = () => {
      const n = inputs.filter(i => i.checked).length;
      topicBox.checked = n === inputs.length; topicBox.indeterminate = n > 0 && n < inputs.length;
    };
    inputs.forEach(i => i.addEventListener('change', sync));
    topicBox.addEventListener('change', () => {
      inputs.forEach(i => { i.checked = topicBox.checked; topicBox.checked ? F.statements.add(i.value) : F.statements.delete(i.value); });
      topicBox.indeterminate = false;
      refresh();
    });
    topicBox.addEventListener('click', e => e.stopPropagation());   // ticking doesn't open/close the list
    const count = el('span', { class: 'count', 'data-topic': topic });
    const summary = el('summary', {}, el('label', { class: 'check', onclick: e => e.stopPropagation() },
      topicBox, el('span', {}, `${topic} ${title} `, hlOnly ? el('span', { class: 'tag hl', text: 'HL' }) : null,
        ' ', count)));
    tree.append(el('details', { class: used.size && sts.some(s => used.has(s.id)) ? '' : 'empty' },
      summary, el('div', { class: 'statements' }, boxes)));
  }
}

const shorten = (t, n) => (t.length > n ? t.slice(0, n - 1).trimEnd() + '…' : t);

function updateCounts() {
  document.querySelectorAll('.filters .count[data-group]').forEach(c => {
    const g = c.dataset.group, v = c.dataset.value;
    const n = bank.filter(q => matches(q, g) && GROUPS[g](q).map(String).includes(v)).length;
    c.textContent = `(${n})`;
  });
  document.querySelectorAll('.filters .count[data-topic]').forEach(c => {
    const n = bank.filter(q => matches(q, 'statements') && q.topics.includes(c.dataset.topic)).length;
    c.textContent = `(${n})`;
  });
}

// ------------------------------------------------------------------ cards
let observer = null;

function refresh() {
  const shown = bank.filter(q => matches(q));
  updateCounts();
  const total = bank.filter(q => q.status !== 'rejected').length;
  $('result-count').textContent = shown.length === total
    ? `All ${total} questions`
    : `${shown.length} of ${total} questions match`;
  if (observer) observer.disconnect();
  observer = 'IntersectionObserver' in window ? new IntersectionObserver(loadPreviews, { rootMargin: '300px' }) : null;
  const cards = $('cards');
  if (!shown.length) {
    cards.replaceChildren(el('p', { class: 'empty-state', text: bank.length
      ? 'No questions match these filters. Try clearing some of them.'
      : 'The bank has no questions yet.' }));
    return;
  }
  cards.replaceChildren(...shown.map(card));
}

function card(q) {
  const inPaper = paper.includes(q.id);
  const img = el('img', { alt: `First page of ${q.title}`, 'data-src': q.pages[0] && q.pages[0].image, hidden: true });
  const preview = el('button', { class: 'preview', type: 'button', title: 'View the whole question',
    onclick: () => openViewer(q.id) }, el('span', { class: 'loading', text: 'Loading…' }), img);
  if (observer) observer.observe(preview); else showPreview(preview);
  const badge = q.status !== 'published'
    ? el('span', { class: 'badge ' + q.status, text: STATUS[q.status] || q.status }) : null;
  const fits = fitsPaper(q);
  const marks = q.kind === 'challenge' ? `[${q.marks}] · ${q.numbers || 3} questions`
    : q.kind === 'mcq-set' ? `[${q.marks}] · ${q.marks} multiple-choice` : `[${q.marks}]`;
  return el('article', { class: 'card' + (inPaper ? ' in-paper' : ''), 'data-id': q.id },
    preview,
    el('div', { class: 'card-body' },
      el('div', { class: 'card-title' }, el('h3', { text: q.title }), el('span', { class: 'marks', text: marks })),
      el('div', { class: 'meta' }, `${DIFFICULTY[q.difficulty] || ''} · ${q.rows.join(', ')}`,
        q.taught_by != null ? ` · taught by ${syllabus.terms[q.taught_by]}` : ''),
      el('div', { class: 'tags' }, badge,
        q.level === 'HL' ? el('span', { class: 'tag hl', text: 'HL', title: q.hl_content ? 'Uses HL-only content' : 'HL question' }) : null,
        q.kind === 'challenge' ? el('span', { class: 'tag challenge', text: 'Design challenge' }) : null,
        q.paper === 1 ? el('span', { class: 'tag p1', text: q.kind === 'mcq-set' ? 'Paper 1 set' : 'Paper 1' }) : null,
        typeof Staff !== 'undefined' ? Staff.cardExtras(q) : null, q.sourceType !== 'original' ? el('span', { class: 'tag', text: 'Past-paper case study' }) : null,
        q.topics.map(t => el('span', { class: 'tag', title: syllabus.topics[t] || '', text: t }))),
      el('div', { class: 'card-actions' },
        el('button', { type: 'button', class: inPaper ? '' : 'primary', text: inPaper ? 'Remove from paper' : 'Add to paper',
          disabled: !inPaper && !fits, title: !inPaper && !fits ? whyNot(q) : false,
          onclick: () => togglePaper(q.id) }))));
}

function loadPreviews(entries) {
  for (const e of entries) {
    if (!e.isIntersecting) continue;
    observer.unobserve(e.target);
    showPreview(e.target);
  }
}

async function showPreview(button) {
  const img = button.querySelector('img');
  if (!img.dataset.src) return;
  try {
    img.src = await Vault.imageURL(img.dataset.src);
    img.hidden = false;
    button.querySelector('.loading').remove();
  } catch (e) {
    button.querySelector('.loading').textContent = 'Preview unavailable';
  }
}

// ------------------------------------------------------------------ viewer
let viewing = null, viewingMs = false;

async function openViewer(id, showMs = false) {
  const q = byId.get(id);
  viewing = id; viewingMs = showMs;
  $('viewer-title').textContent = `${q.title} [${q.marks}]`;
  $('viewer-toggle').textContent = showMs ? 'Show question' : 'Show markscheme';
  $('viewer-toggle').disabled = !q.ms.length;
  updateViewerButton();
  if (typeof Staff !== 'undefined') Staff.updateViewer();
  const body = $('viewer-body');
  const pages = showMs ? q.ms : q.pages;
  body.replaceChildren(el('h3', { text: showMs ? 'Markscheme' : 'Question' }),
    ...pages.map(p => el('img', { alt: '', 'data-src': p.image })));
  if (!$('viewer').open) $('viewer').showModal();
  for (const img of body.querySelectorAll('img')) {
    try { img.src = await Vault.imageURL(img.dataset.src); } catch (e) { img.alt = 'Image unavailable'; }
  }
}
function updateViewerButton() {
  const inPaper = paper.includes(viewing);
  const b = $('viewer-add');
  b.textContent = inPaper ? 'Remove from paper' : 'Add to paper';
  b.className = inPaper ? '' : 'primary';
  const fits = fitsPaper(byId.get(viewing));
  b.disabled = !inPaper && !fits;
  b.title = !inPaper && !fits ? whyNot(byId.get(viewing)) : '';
}
$('viewer-toggle').onclick = () => openViewer(viewing, !viewingMs);
$('viewer-add').onclick = () => { togglePaper(viewing); updateViewerButton(); };
$('viewer-close').onclick = () => $('viewer').close();
$('viewer').addEventListener('click', e => { if (e.target === $('viewer')) $('viewer').close(); });

// ------------------------------------------------------------------ paper list
function savePaper() { store.set(PAPER_KEY, paper); }

function togglePaper(id) {
  if (!paper.includes(id) && !fitsPaper(byId.get(id))) { setMsg('paper-msg', whyNot(byId.get(id)) + '.', 'bad'); return; }
  paper = paper.includes(id) ? paper.filter(x => x !== id) : paper.concat(id);
  setMsg('paper-msg', '');
  savePaper(); renderPaper(); syncCards();
}

function syncCards() {
  document.querySelectorAll('.card').forEach(c => {
    const inPaper = paper.includes(c.dataset.id);
    c.classList.toggle('in-paper', inPaper);
    const b = c.querySelector('.card-actions button');
    const q = byId.get(c.dataset.id), fits = fitsPaper(q);
    b.textContent = inPaper ? 'Remove from paper' : 'Add to paper';
    b.className = inPaper ? '' : 'primary';
    b.disabled = !inPaper && !fits;
    b.title = !inPaper && !fits ? whyNot(q) : '';
  });
}

function move(i, d) {
  const j = i + d;
  if (j < 0 || j >= paper.length) return;
  [paper[i], paper[j]] = [paper[j], paper[i]];
  savePaper(); renderPaper();
}

function renderPaper() {
  const list = $('paper-list');
  if (!paper.length) {
    list.replaceChildren(el('li', { class: 'empty', text: 'No questions yet. Add questions from the list, or press Auto-build.' }));
  } else {
    const qs = paper.map(id => byId.get(id));
    const firsts = DTPaper.firstNumbers(qs);
    list.replaceChildren(...paper.map((id, i) => {
      const q = qs[i];
      return el('li', {},
        el('span', { class: 'num', text: `${DTPaper.numberLabel(firsts[i], q)}.` }),
        el('span', {}, el('a', { href: '#', onclick: e => { e.preventDefault(); openViewer(id); }, text: q.title }), ` [${q.marks}]`,
          q.level === 'HL' ? el('span', { class: 'tag hl', text: 'HL' }) : null),
        el('span', { class: 'small-btns' },
          el('button', { type: 'button', title: 'Move up', 'aria-label': `Move ${q.title} up`, disabled: i === 0, onclick: () => move(i, -1), text: '↑' }),
          el('button', { type: 'button', title: 'Move down', 'aria-label': `Move ${q.title} down`, disabled: i === paper.length - 1, onclick: () => move(i, 1), text: '↓' }),
          el('button', { type: 'button', title: 'Remove', 'aria-label': `Remove ${q.title}`, onclick: () => togglePaper(id), text: '✕' })));
    }));
  }
  const marks = paper.reduce((s, id) => s + byId.get(id).marks, 0);
  const n = paper.reduce((s, id) => s + DTPaper.numbersIn(byId.get(id)), 0);
  $('paper-total').textContent = paper.length
    ? `${FORMATS[formatKey()].label} · ${n} question${n === 1 ? '' : 's'} · ${marks} marks · ${DTPaper.duration(marks, paperLevel, paperNo)}`
    : '';
  $('download').disabled = $('download-word').disabled = !paper.length;
}

// SL / HL and Paper 1 / Paper 2 switches above the paper list.
function setupLevelSwitch() {
  document.querySelectorAll('input[name=paper-level]').forEach(r => {
    r.checked = r.value === paperLevel;
    r.onchange = () => { if (r.checked) setFormat(r.value, paperNo); };
  });
  document.querySelectorAll('input[name=paper-no]').forEach(r => {
    r.checked = Number(r.value) === paperNo;
    r.onchange = () => { if (r.checked) setFormat(paperLevel, Number(r.value)); };
  });
  showFormat();
}

function showSwitches() {
  document.querySelectorAll('input[name=paper-level]').forEach(r => { r.checked = r.value === paperLevel; });
  document.querySelectorAll('input[name=paper-no]').forEach(r => { r.checked = Number(r.value) === paperNo; });
}

function showFormat() {
  const f = FORMATS[formatKey()];
  $('auto-build').textContent = `Auto-build an ${f.label}`;      // "an SL", "an HL": read as letters
  $('auto-build-summary').textContent = f.summary;
  Help.set($('auto-build-help'), f.hint + ' Ticked filters still apply, so clear any you don\'t want first.');
  $('include-ms-label').lastChild.textContent = paperNo === 1 ? ' Include answer key' : ' Include markscheme';
}

// The Paper filter follows the Paper 1 / Paper 2 switch, so the list shows the questions that can go on the paper.
// (Staff can still untick it, or press Clear all, to see every question.)
function showPaperFilter() {
  F.paper = new Set([String(paperNo)]);
  document.querySelectorAll('#f-paper input[type=checkbox]').forEach(i => { i.checked = i.value === String(paperNo); });
}

function setFormat(level, number) {
  const before = paper, beforeLevel = paperLevel, beforeNo = paperNo;
  paperLevel = level; paperNo = number;
  store.set(LEVEL_KEY, level); store.set(PAPER_NO_KEY, number);
  if (number !== beforeNo) { showPaperFilter(); refresh(); }
  const removed = paper.filter(id => !fitsPaper(byId.get(id)));
  if (removed.length) {
    paper = paper.filter(id => fitsPaper(byId.get(id))); savePaper();
    const why = number !== beforeNo ? `they are not Paper ${number} questions`
      : 'an SL paper has SL questions only';
    setMsg('paper-msg', `Removed ${removed.length} question${removed.length === 1 ? '' : 's'}: ${why}.`, '',
      { label: 'Undo', run: () => { setFormat(beforeLevel, beforeNo); restore(before); showSwitches(); } });
  } else {
    setMsg('paper-msg', '');
  }
  showFormat(); renderPaper(); syncCards();
}

function setMsg(id, text, kind, action) {
  const m = $(id);
  m.replaceChildren(text);
  m.className = 'msg' + (kind ? ' ' + kind : '');
  if (action) m.append(' ', el('button', { type: 'button', class: 'link', text: action.label, onclick: action.run }));
}

$('clear-paper').onclick = () => {
  if (!paper.length) return;
  const before = paper;
  paper = []; savePaper(); renderPaper(); syncCards();
  setMsg('paper-msg', 'Paper cleared.', '', { label: 'Undo', run: () => restore(before) });
};

function restore(list) {
  paper = list.filter(id => byId.has(id)); savePaper(); renderPaper(); syncCards(); setMsg('paper-msg', '');
}

// ------------------------------------------------------------------ Auto-build
const count = (n, word) => `${n <= 10 ? NUMBER_WORDS[n] : n} ${word} question${n === 1 ? '' : 's'}`;

function shuffle(a) {
  a = a.slice();
  for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
  return a;
}

// Choose questions for each slot from the pool, keeping topic overlap low. Returns {ids} or {missing}.
// A slot is {kind, marks, count}. format.hl_min short questions must cite HL-only content (HL papers).
const inSlot = (q, s) => q.kind === s.kind && q.marks === s.marks;
const slotWord = s => s.kind === 'challenge' ? 'design-challenge' : (MARK_WORDS[s.marks] || `${s.marks}-mark`);

function chooseP2(pool, format) {
  const missing = [];
  for (const s of format.slots) {
    const n = pool.filter(q => inSlot(q, s)).length;
    if (n < s.count) {
      missing.push(`${n ? 'only ' : ''}${count(n, slotWord(s))} match${n === 1 ? 'es' : ''} these filters (${s.count} needed)`);
    }
  }
  const hlMin = format.hl_min || 0;
  const shortSlots = format.slots.filter(s => s.kind === 'short');
  const hlPool = pool.filter(q => q.hl_content && shortSlots.some(s => inSlot(q, s)));
  if (hlMin && hlPool.length < hlMin) {
    missing.push(`${hlPool.length ? 'only ' : ''}${count(hlPool.length, 'short')} with HL content match` +
                 `${hlPool.length === 1 ? 'es' : ''} these filters (${hlMin} needed)`);
  }
  if (missing.length) return { missing };

  // Try many random orders; keep every distinct paper. Then pick at random among the papers whose topic
  // overlap is at most one more than the best, so repeated presses give different (but still varied) papers.
  const papers = new Map();
  const shortTotal = shortSlots.reduce((t, s) => t + s.count, 0);
  for (let attempt = 0; attempt < 400; attempt++) {
    const chosen = [], topics = new Map();
    let overlap = 0, hl = 0, shortLeft = shortTotal, failed = false;
    for (const s of shuffle(format.slots)) {      // random slot order, so every combination can be reached
      const options = shuffle(pool.filter(q => inSlot(q, s)));
      for (let k = 0; k < s.count; k++) {
        // Once the remaining short picks are only just enough to reach the HL minimum, they must have HL content.
        const mustHL = s.kind === 'short' && hlMin - hl >= shortLeft;
        let pick = null, pickScore = Infinity;
        for (const q of options) {
          if (chosen.includes(q) || (mustHL && !q.hl_content)) continue;
          let score = q.topics.reduce((t, x) => t + (topics.get(x) || 0), 0);
          if (s.kind === 'short' && hl < hlMin && q.hl_content) score -= 0.5;   // reach the minimum early
          if (score < pickScore) { pick = q; pickScore = score; }
        }
        if (!pick) { failed = true; break; }
        chosen.push(pick);
        overlap += pick.topics.reduce((t, x) => t + (topics.get(x) || 0), 0);
        pick.topics.forEach(x => topics.set(x, (topics.get(x) || 0) + 1));
        if (s.kind === 'short') { shortLeft--; if (pick.hl_content) hl++; }
      }
      if (failed) break;
    }
    if (failed || hl < hlMin) continue;
    const key = chosen.map(q => q.id).sort().join(' ');
    if (!papers.has(key) || papers.get(key).overlap > overlap) papers.set(key, { chosen, overlap });
  }
  if (!papers.size) return { missing: ['the filtered questions cannot make a complete paper'] };
  const all = [...papers.values()];
  const lowest = Math.min(...all.map(p => p.overlap));
  const good = all.filter(p => p.overlap <= lowest + 1);
  const pick = good[Math.floor(Math.random() * good.length)];
  const slotOrder = q => format.slots.findIndex(s => inSlot(q, s));   // 6-mark, 10-mark, then the challenge
  const ordered = pick.chosen.slice().sort((a, b) => slotOrder(a) - slotOrder(b));
  return { ids: ordered.map(q => q.id), overlap: pick.overlap };
}

// Paper 1: sets (lowest topic overlap) while they fit, then stand-alone questions to make the total exactly.
const hlMarks = q => q.hl_marks != null ? q.hl_marks : (q.hl_content ? q.marks : 0);

function chooseP1(pool, format) {
  const singles = pool.filter(q => q.kind === 'mcq'), sets = pool.filter(q => q.kind === 'mcq-set');
  const hlMin = format.hl_min_marks || 0;
  const missing = [];
  if (singles.length < format.singles_min) {
    missing.push(`${singles.length ? 'only ' : ''}${count(singles.length, 'stand-alone multiple-choice')} match` +
                 `${singles.length === 1 ? 'es' : ''} these filters (${format.singles_min} needed)`);
  }
  const available = singles.length + sets.reduce((t, q) => t + q.marks, 0);
  if (available < format.total) {
    missing.push(`the filtered questions add up to only ${available} marks (${format.total} needed)`);
  }
  const hlAvailable = pool.reduce((t, q) => t + hlMarks(q), 0);
  if (hlMin && hlAvailable < hlMin) {
    missing.push(`only ${hlAvailable} multiple-choice question${hlAvailable === 1 ? '' : 's'} with HL content ` +
                 `match these filters (${hlMin} needed)`);
  }
  if (missing.length) return { missing };

  const papers = new Map();
  for (let attempt = 0; attempt < 400; attempt++) {
    const chosen = [], topics = new Map();
    let overlap = 0, marks = 0;
    const score = q => q.topics.reduce((t, x) => t + (topics.get(x) || 0), 0);
    const take = q => { chosen.push(q); overlap += score(q); marks += q.marks; q.topics.forEach(x => topics.set(x, (topics.get(x) || 0) + 1)); };
    const room = format.total - format.singles_min;
    const target = room - Math.floor(Math.random() * 3);    // a little variety in how many stand-alone questions
    for (const q of shuffle(sets).sort((a, b) => score(a) - score(b))) {
      if (marks + q.marks <= target) take(q);
    }
    const need = format.total - marks;
    const hlSoFar = chosen.reduce((t, q) => t + hlMarks(q), 0);
    const options = shuffle(singles);
    // HL content first (if the minimum isn't met yet), then the least topic overlap.
    for (let k = 0; k < need; k++) {
      let pick = null, best = Infinity;
      const hlShort = hlSoFar + chosen.filter(q => q.kind === 'mcq').reduce((t, q) => t + hlMarks(q), 0) < hlMin;
      for (const q of options) {
        if (chosen.includes(q)) continue;
        const sc = score(q) - (hlShort && hlMarks(q) ? 10 : 0);
        if (sc < best) { pick = q; best = sc; }
      }
      if (!pick) break;
      take(pick);
    }
    if (marks !== format.total || chosen.reduce((t, q) => t + hlMarks(q), 0) < hlMin) continue;
    const key = chosen.map(q => q.id).sort().join(' ');
    if (!papers.has(key) || papers.get(key).overlap > overlap) papers.set(key, { chosen, overlap });
  }
  if (!papers.size) return { missing: ['the filtered questions cannot make exactly ' + format.total + ' marks'] };
  const all = [...papers.values()];
  const lowest = Math.min(...all.map(p => p.overlap));
  const good = all.filter(p => p.overlap <= lowest + 1);
  const pick = good[Math.floor(Math.random() * good.length)];
  // Stand-alone questions first, then the sets, smallest to largest.
  const ordered = pick.chosen.slice().sort((a, b) => (a.kind === b.kind ? a.marks - b.marks : a.kind === 'mcq' ? -1 : 1));
  return { ids: ordered.map(q => q.id), overlap: pick.overlap };
}

$('auto-build').onclick = () => {
  const format = FORMATS[formatKey()];
  const pool = bank.filter(q => matches(q) && q.paper === format.paper && fitsPaper(q));
  const result = format.paper === 1 ? chooseP1(pool, format) : chooseP2(pool, format);
  if (result.missing) {
    const text = result.missing.join('; ');
    setMsg('paper-msg', `Can't build a full ${format.label}: ${text}. Try widening the filters.`, 'bad');
    return;
  }
  const before = paper;
  paper = result.ids; savePaper(); renderPaper(); syncCards();
  const total = paper.reduce((s, id) => s + byId.get(id).marks, 0);
  const note = result.overlap ? ' Some topics appear twice: the filtered bank is too small to avoid it.' : '';
  setMsg('paper-msg', `Built ${/^8/.test(String(total)) || total === 11 || total === 18 ? "an" : "a"} ${total}-mark ${format.label}.${note}`, 'good',
    before.length ? { label: 'Undo', run: () => restore(before) } : null);
};

// ------------------------------------------------------------------ downloads (PDF and Word)
const FORMATS_OUT = {
  pdf: { button: 'download', label: 'PDF', make: async opts => (await DTPaper.build(opts)).output('blob'),
         name: DTPaper.fileName },
  docx: { button: 'download-word', label: 'Word document', make: opts => DTWord.build(opts), name: DTWord.fileName },
};

function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = el('a', { href: url, download: name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

async function download(kind) {
  const f = FORMATS_OUT[kind];
  const buttons = Object.values(FORMATS_OUT).map(x => $(x.button));
  buttons.forEach(b => { b.disabled = true; });
  setMsg('pdf-msg', `Preparing the ${f.label}…`);
  try {
    const qs = paper.map(id => byId.get(id));
    const opts = { questions: qs, level: paperLevel, paper: paperNo, markscheme: $('include-ms').checked,
      loadImage: n => Vault.bytes(n),
      onProgress: (d, t) => setMsg('pdf-msg', `Preparing the ${f.label}… (${d} of ${t} images)`) };
    const blob = await f.make(opts);
    const marks = qs.reduce((s, q) => s + q.marks, 0);
    saveBlob(blob, f.name(opts, marks));
    setMsg('pdf-msg', `${f.label[0].toUpperCase() + f.label.slice(1)} downloaded.`, 'good');
  } catch (e) {
    console.error(e);
    setMsg('pdf-msg', `Sorry, the ${f.label} could not be made: ${e.message}`, 'bad');
  } finally {
    buttons.forEach(b => { b.disabled = !paper.length; });
  }
}
$('download').onclick = () => download('pdf');
$('download-word').onclick = () => download('docx');

// The user guide: a PDF in the Drive folder guide/, encrypted into the site by the nightly build (it shows real
// questions, so it is never committed to this public repository). Hidden when the build found no guide.
$('download-guide').onclick = async () => {
  const b = $('download-guide');
  b.disabled = true; b.textContent = 'Preparing…';
  try {
    saveBlob(new Blob([await Vault.bytes(GUIDE_FILE)], { type: 'application/pdf' }), GUIDE_NAME);
  } catch (e) {
    console.error(e);
    alert('Sorry, the user guide could not be downloaded. Please reload the page and try again.');
  } finally {
    b.disabled = false; b.textContent = 'Download guide';
  }
};

start();
