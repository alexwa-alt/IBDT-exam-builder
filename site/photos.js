// The photo bank on the website: open-licence product photos (Drive photos/, catalogued in photos/catalogue) that
// the question generator can base questions on. photos.json and the small previews are built by
// scripts/photo_site.py and encrypted into the site like everything else.
//  - Generate dialog: "A photo from the photo bank" shows the approved photos to pick from (or "let the generator
//    choose"); staff.js sends the choice as bank_photo in the request.
//  - Find more photos: in the Generate dialog and as a tab in the Photo bank dialog (the same form moves between them).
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
    const approved = list.filter(usable);
    $('gen-bank-topic-field').hidden = !approved.length;
    if (!approved.length) {          // nothing to pick yet: say how to get photos
      const waiting = list.filter(p => inTab(p, 'candidate')).length;
      $('gen-bank-grid').replaceChildren(el('div', { class: 'empty-state photo-empty' },
        el('b', { text: 'The photo bank has no approved photos yet.' }),
        el('p', { class: 'small', text: waiting
          ? `${waiting} photo${waiting === 1 ? ' is' : 's are'} waiting for review: approve the good ones under Photo bank… ` +
            '(top right), and they appear here once the site updates (about 5 minutes).'
          : 'Find some with Find more photos for the photo bank (at the bottom of this dialog), then approve them ' +
            'under Photo bank… (top right).' }),
        el('div', { class: 'photo-actions' },
          waiting ? el('button', { type: 'button', text: 'Open the Photo bank', onclick: () => {
            $('gen-dialog').close(); $('open-photos').click(); } }) : null,
          el('button', { type: 'button', text: 'Find more photos', onclick: () => {
            $('collect-box').open = true; $('collect-box').scrollIntoView({ behavior: 'smooth', block: 'start' });
            $('collect-search').focus({ preventScroll: true }); } }))));
      return;
    }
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
    $('gen-mode-bank').hidden = false;        // always offered; renderPicker explains an empty bank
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

  // "Find more photos" is one form shared by two places: the Generate dialog (inside #collect-box) and the Photo
  // bank's Find more photos tab (#photos-find). Moving it, rather than copying it, keeps one progress bar for a search.
  function placeCollect(inBank) {
    const body = $('collect-body'), home = inBank ? $('photos-find') : $('collect-box');
    if (body.parentElement !== home) home.appendChild(body);
  }

  function render() {
    for (const t of ['candidate', 'approved', 'retired']) {
      const n = list.filter(p => inTab(p, t)).length;
      $(`photo-n-${t}`).textContent = `(${n})`;
    }
    const t = tab(), finding = t === 'find', shown = finding ? [] : list.filter(p => inTab(p, t));
    $('photos-find').hidden = !finding;
    if (finding) placeCollect(true);
    $('photos-grid').replaceChildren(...shown.map(card));
    $('photos-empty').hidden = finding || shown.length > 0;
    $('photos-empty').textContent = !list.length
      ? 'The photo bank is empty. Add photos and rows to the photos folder and catalogue Sheet in Drive (see the README).'
      : t === 'candidate' ? 'No photos are waiting for review.' : 'None.';
    const ids = Object.keys(pending).filter(id => byPid(id));
    $('photos-tray').hidden = !ids.length && !$('photos-msg').textContent && $('photos-progress').hidden;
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
    if (!photos.length || saveWatching) return;
    $('photos-send').disabled = true;
    Staff.status('photos-msg', '');
    $('photos-bar').value = 0;
    saveBar(2, 'Sending…');
    const since = Date.now();
    try {
      await Staff.dispatch('review.yml', { kind: 'review', by: name, items: [], photos });
      for (const p of photos) sent[p.id] = { status: p.status, at: since };
      pending = {}; save(); render();
      saveBar(5, 'Waiting for GitHub to start the job…');
      watchSave({ since });
    } catch (e) {
      endSave();
      Staff.status('photos-msg', e.message, 'bad');
    } finally { render(); }
  }

  // ---------------------------------------------------------------- Saving decisions: progress bar
  // Follows two GitHub jobs: Apply reviews (review.yml) saves the decisions in the catalogue, then starts Build and
  // publish (build.yml), which updates the site. GitHub reports each job's stage but not how far through a stage it
  // is, so the longer stages are estimated from the time taken.
  const SAVE_KEY = 'dt-photo-save-run';             // the save being watched: {since, buildSince}
  const SAVE_LIMIT = 30 * 60 * 1000;
  const BUILD_SECONDS = 240;                        // a typical site build and publish
  let saveWatching = false;

  function saveBar(value, text, kind) {
    $('photos-progress').hidden = false;
    $('photos-progress').classList.toggle('none', kind === 'none');
    $('photos-progress-hint').hidden = !!kind;
    $('photos-reload').hidden = kind !== 'done';
    const bar = $('photos-bar');
    bar.value = kind ? 100 : Math.max(bar.value, Math.round(value));       // never goes backwards
    $('photos-progress-text').replaceChildren(...(Array.isArray(text) ? text : [text]));
    $('photos-tray').hidden = false;
  }

  function endSave() {
    saveWatching = false;
    store.set(SAVE_KEY, null);
    $('photos-progress').hidden = true;
    $('photos-bar').value = 0;
    render();
  }

  const ageSeconds = (t, from) => Math.max(0, (Date.now() - new Date(t || from).getTime()) / 1000);
  const latestRun = async (workflow, after) => {
    const runs = await Staff.github(`actions/workflows/${workflow}/runs?event=workflow_dispatch&per_page=5`);
    return runs && runs.workflow_runs.find(x => new Date(x.created_at).getTime() >= after - 60000);
  };
  const jobSteps = async run => {
    const jobs = await Staff.github(`actions/runs/${run.id}/jobs`);
    return (jobs && jobs.jobs && jobs.jobs[0] && jobs.jobs[0].steps) || [];
  };

  function watchSave(run) {
    if (saveWatching) return;
    saveWatching = true;
    store.set(SAVE_KEY, run);
    const tick = async () => {
      if (!saveWatching) return;
      try {
        if (!run.buildSince) await checkReview(run); else await checkBuild(run);
      } catch (e) { /* network blip: try again */ }
      if (!saveWatching) return;
      if (Date.now() < run.since + SAVE_LIMIT) {
        setTimeout(tick, 10000);
      } else {
        saveWatching = false;
        store.set(SAVE_KEY, null);
        saveBar(100, [el('b', { text: 'Still not finished after 30 minutes. ' }), 'Your decisions may still be saved: ' +
          'reload the page later to check, or ask the site administrator.'], 'none');
      }
    };
    setTimeout(tick, 3000);
  }

  // Stage 1 (up to 45%): saving the decisions in the catalogue.
  async function checkReview(run) {
    const r = await latestRun('review.yml', run.since);
    if (!r || r.status === 'queued' || r.status === 'waiting' || r.status === 'pending') {
      return saveBar(5, 'Waiting for GitHub to start the job…');
    }
    const steps = await jobSteps(r);
    const saving = steps.find(x => /^Save the decisions/.test(x.name));
    const rebuild = steps.find(x => /^Rebuild the site/.test(x.name));
    if (r.status === 'completed') {
      if (r.conclusion !== 'success') {
        saveWatching = false;
        store.set(SAVE_KEY, null);
        return saveBar(100, [el('b', { text: 'The decisions could not be saved. ' }), 'Try sending them again, or ask ' +
          'the site administrator to check the Apply reviews job.'], 'none');
      }
      if (rebuild && rebuild.conclusion === 'skipped') {          // nothing in the catalogue changed
        saveWatching = false;
        store.set(SAVE_KEY, null);
        return saveBar(100, [el('b', { text: 'Done. ' }), 'Nothing needed changing in the catalogue.'], 'unchanged');
      }
    }
    if (rebuild && rebuild.started_at) {
      run.buildSince = new Date(rebuild.started_at).getTime();
      store.set(SAVE_KEY, run);
      return saveBar(45, 'Saved. Starting the site update…');
    }
    if (saving && saving.started_at) {
      const took = ageSeconds(saving.started_at);
      return saveBar(20 + 20 * Math.min(took / 60, 0.95), 'Saving your decisions in the photos catalogue…');
    }
    saveBar(10, 'Setting up…');
  }

  // Stage 2 (45% to 100%): the site build and publish, so the page shows the decisions once reloaded.
  async function checkBuild(run) {
    const b = await latestRun('build.yml', run.buildSince);
    if (!b || b.status !== 'in_progress' && b.status !== 'completed') {
      return saveBar(50, 'Saved. Waiting for the site update to start…');
    }
    if (b.status === 'completed') {
      saveWatching = false;
      store.set(SAVE_KEY, null);
      if (b.conclusion === 'success') {
        return saveBar(100, [el('b', { text: 'Finished. ' }), 'Your decisions are saved and the site is updated: ' +
          'reload the page to see them.'], 'done');
      }
      return saveBar(100, [el('b', { text: 'Your decisions are saved, ' }), 'but the site update stopped with a problem. ' +
        'They will show after the next update (every night), or ask the site administrator.'], 'none');
    }
    const took = ageSeconds(b.run_started_at, b.created_at);
    const left = Math.ceil((BUILD_SECONDS - took) / 60);
    saveBar(55 + 40 * Math.min(took / BUILD_SECONDS, 0.97), 'Saved. Updating the site… ' +
      (left > 0 ? `about ${left} minute${left === 1 ? '' : 's'} left.` : 'nearly there.'));
  }

  // ---------------------------------------------------------------- Find more photos (Generate dialog)
  // Starts the Collect photos workflow (collect-photos.yml) with an encrypted request, then follows the run with a
  // progress bar. GitHub reports the run's stage but not how far the search has got, so the searching stage is
  // estimated from the time taken against estimateSeconds().
  const COLLECT_KEY = 'dt-collect-run';             // the run being watched: {since, seconds, what}
  const COLLECT_LIMIT = 70 * 60 * 1000;             // the job's own limit is 60 minutes
  let collectCfg = { searches_per_run: 5, per_search: 3, searches: 0 };
  let collectWatching = false;

  // Wikimedia makes the job wait between requests: roughly 20 seconds per request, one search plus one per photo.
  const estimateSeconds = (searches, per) => 60 + searches * (per + 1) * 20;
  const minutes = s => Math.max(1, Math.round(s / 60));
  const one = () => $('collect-search').value.trim() !== '';

  function collectChoices() {
    const searches = one() ? 1 : Number($('collect-searches').value) || 1;
    const per = Number($('collect-per').value) || 1;
    return { searches, per, seconds: estimateSeconds(searches, per) };
  }

  function showCollectForm() {
    $('collect-one').hidden = !one();
    $('collect-searches-field').hidden = one();
    const c = collectChoices();
    $('collect-estimate').textContent = `Finds up to ${c.searches * c.per} photo${c.searches * c.per === 1 ? '' : 's'}` +
      ` in about ${minutes(c.seconds)} minute${minutes(c.seconds) === 1 ? '' : 's'}, then the site updates (about 5 more).`;
  }

  function collectBar(value, text, kind) {
    $('collect-submit').hidden = true;
    $('collect-progress').hidden = false;
    $('collect-progress').classList.toggle('none', kind === 'none');
    $('collect-progress-hint').hidden = !!kind;
    $('collect-again').hidden = !kind;
    const bar = $('collect-bar');
    bar.value = kind ? 100 : Math.max(bar.value, Math.round(value));      // never goes backwards
    $('collect-progress-text').replaceChildren(...(Array.isArray(text) ? text : [text]));
  }

  function endCollect() {
    collectWatching = false;
    store.set(COLLECT_KEY, null);
    $('collect-progress').hidden = true;
    $('collect-progress').classList.remove('none');
    $('collect-bar').value = 0;
    $('collect-submit').hidden = false;
    Staff.status('collect-msg', '');
  }

  async function startCollect() {
    if (collectWatching) return;
    const c = collectChoices();
    const payload = { kind: 'collect', by: store.get(Staff.NAME_KEY) || 'staff', per_search: c.per };
    if (one()) {
      payload.search = $('collect-search').value.trim();
      payload.product = $('collect-product').value.trim() || null;
      payload.topics = $('collect-topics').value.trim() || null;
    } else {
      payload.searches = c.searches;
    }
    const what = one() ? `photos of “${payload.search}”` : `photos for ${c.searches} product${c.searches === 1 ? '' : 's'}`;
    Staff.status('collect-msg', '');
    $('collect-bar').value = 0;
    collectBar(2, 'Sending the request…');
    const since = Date.now();
    try {
      await Staff.dispatch('collect-photos.yml', payload);
      collectBar(5, 'Waiting for GitHub to start the job…');
      watchCollect({ since, seconds: c.seconds, what });
    } catch (e) {
      endCollect();
      Staff.status('collect-msg', e.message, 'bad');
    }
  }

  function watchCollect(run) {
    if (collectWatching) return;
    collectWatching = true;
    store.set(COLLECT_KEY, run);
    const tick = async () => {
      if (!collectWatching) return;
      try {
        const runs = await Staff.github('actions/workflows/collect-photos.yml/runs?event=workflow_dispatch&per_page=5');
        const r = runs && runs.workflow_runs.find(x => new Date(x.created_at).getTime() >= run.since - 60000);
        if (r && r.status === 'completed') return finishCollect(r);
        if (!r || r.status !== 'in_progress') {
          collectBar(5, 'Waiting for GitHub to start the job…');
        } else {
          const jobs = await Staff.github(`actions/runs/${r.id}/jobs`);
          const steps = (jobs && jobs.jobs && jobs.jobs[0] && jobs.jobs[0].steps) || [];
          const find = steps.find(x => /^Find photos/.test(x.name));
          const rebuild = steps.find(x => /^Rebuild the site/.test(x.name));
          if (rebuild && rebuild.started_at && rebuild.status !== 'queued') {
            collectBar(95, 'Starting the site update…');
          } else if (find && find.status === 'completed') {
            collectBar(92, 'Finishing…');
          } else if (find && find.started_at) {
            const took = (Date.now() - new Date(find.started_at).getTime()) / 1000;
            const left = Math.ceil((run.seconds - took) / 60);
            collectBar(10 + 80 * Math.min(took / run.seconds, 0.97), `Searching Wikimedia Commons for ${run.what}… ` +
              (left > 0 ? `about ${left} minute${left === 1 ? '' : 's'} left.` : 'taking a little longer than usual ' +
               '(Wikimedia makes it wait between requests).'));
          } else {
            collectBar(10, 'Setting up…');
          }
        }
      } catch (e) { /* network blip: try again */ }
      if (Date.now() < run.since + COLLECT_LIMIT) {
        setTimeout(tick, 15000);
      } else {
        endCollect();
        Staff.status('collect-msg', 'Still not finished after 70 minutes. Ask the site administrator to check the ' +
          'Collect photos run.', 'bad');
      }
    };
    setTimeout(tick, 3000);
  }

  // The last step ("Rebuild the site") only runs when at least one photo was added.
  async function finishCollect(r) {
    collectWatching = false;
    store.set(COLLECT_KEY, null);
    let rebuilt = null;
    try {
      const jobs = await Staff.github(`actions/runs/${r.id}/jobs`);
      const steps = (jobs && jobs.jobs && jobs.jobs[0] && jobs.jobs[0].steps) || [];
      const step = steps.find(x => /^Rebuild the site/.test(x.name));
      rebuilt = step ? step.conclusion !== 'skipped' : null;
    } catch (e) { /* can't tell */ }
    const details = el('a', { href: r.html_url, target: '_blank', rel: 'noopener', text: 'See which photos' });
    if (r.conclusion === 'success' && rebuilt !== false) {
      collectBar(100, [el('b', { text: 'Finished. ' }), 'New photos appear under ', el('b', { text: 'Photo bank… → Waiting ' +
        'for review' }), ' once the site has updated (about 5 minutes): reload the page then. ', details, '.'], 'done');
    } else if (r.conclusion === 'success') {
      collectBar(100, [el('b', { text: 'No new photos found. ' }), 'Every photo Wikimedia offered was already in the ' +
        'bank, too small, or not under an allowed licence. Try other words, e.g. a more general name for the product.'], 'none');
    } else {
      collectBar(100, [el('b', { text: 'The job stopped with a problem. ' }), 'Try again later (Wikimedia may be busy), ' +
        'or ask the site administrator to check the run. ', details, '.'], 'none');
    }
  }

  function setupCollect(settings) {
    collectCfg = Object.assign(collectCfg, (settings && settings.photo_collect) || {});
    const pick = (id, v) => {
      const sel = $(id), opts = [...sel.options].map(o => Number(o.value));
      sel.value = String(opts.reduce((a, b) => (Math.abs(b - v) < Math.abs(a - v) ? b : a)));
    };
    pick('collect-searches', collectCfg.searches_per_run);
    pick('collect-per', collectCfg.per_search);
    $('collect-box').hidden = false;
    $('collect-search').addEventListener('input', showCollectForm);
    // These boxes sit inside the Generate form: Enter must not start a (paid) Gemini run.
    for (const id of ['collect-search', 'collect-product', 'collect-topics']) {
      $(id).addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); if (!collectWatching) startCollect(); } });
    }
    $('collect-searches').addEventListener('change', showCollectForm);
    $('collect-per').addEventListener('change', showCollectForm);
    $('collect-submit').onclick = startCollect;
    $('collect-again').onclick = endCollect;
    showCollectForm();
    const run = store.get(COLLECT_KEY);          // a search still running when the page was last open
    if (run && run.since && Date.now() - run.since < COLLECT_LIMIT) {
      $('collect-box').open = true;
      collectBar(5, 'Checking on your photo search…');
      watchCollect(run);
    }
  }

  // ---------------------------------------------------------------- start
  async function afterEnter() {
    if (typeof Staff === 'undefined' || !Staff.enabled) return;
    let settings = {};
    try { settings = await Vault.json('settings.json'); } catch (e) { /* defaults */ }
    maxPerPhoto = Number(settings.max_questions_per_photo) || 2;
    setupCollect(settings);       // Find more photos works even while the photo bank is empty
    list = [];
    if (Vault.has('photos.json')) {
      try { list = (await Vault.json('photos.json')).photos || []; } catch (e) { list = []; }
    }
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
    $('photos-dialog').addEventListener('close', () => placeCollect(false));   // back into the Generate dialog
    document.querySelectorAll('input[name=photo-tab]').forEach(r => r.addEventListener('change', render));
    $('photos-send').onclick = send;
    $('photos-reload').onclick = () => location.reload();
    const saving = store.get(SAVE_KEY);           // decisions still being saved when the page was last open
    if (saving && saving.since && Date.now() - saving.since < SAVE_LIMIT) {
      saveBar(5, 'Checking on your decisions…');
      watchSave(saving);
    }
  }

  return { afterEnter, chosen: () => pick, approved: () => list.filter(usable).length };
})();
