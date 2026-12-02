// Staff tools: generate new questions with Gemini and review drafts, without opening the Drive folder.
// Both start a GitHub Actions workflow (generate.yml / review.yml) through GitHub's "run workflow" API, using
// a limited token stored encrypted in the site (dispatch.json). Each request is itself encrypted with the
// bank key (Vault.seal), because workflow inputs are visible on this public repository's Actions page.
// The Generate dialog can also send a product photo: it is shrunk to fit GitHub's limit on workflow inputs
// (65,535 characters for all of them together), encrypted, and sent as a second input beside the request.
// Uses app.js globals: $, el, store, bank, byId, syllabus, refresh, openViewer, viewing, shorten.
'use strict';

const Staff = (() => {
  const PENDING_KEY = 'dt-reviews-pending-v1';   // decisions not yet sent
  const SENT_KEY = 'dt-reviews-sent-v1';         // decisions sent, waiting for the site to rebuild
  const NAME_KEY = 'dt-reviewer-name';
  const GEN_RUN_KEY = 'dt-generate-run';         // the Generate request being watched: {since, count}
  const MINUTES_PER_QUESTION = 5;                // rough time Gemini takes per question (writing + checks + review)
  const WATCH_LIMIT = 40 * 60 * 1000;            // stop watching after 40 minutes (the job's own limit is 45)
  const LABEL = { reviewed: 'Approve', published: 'Publish', rejected: 'Reject', draft: 'Back to draft' };
  const INPUT_LIMIT = 65000;          // GitHub: 65,535 characters across all of a run's inputs
  const PHOTO_MAX_BYTES = 45000;      // JPEG size that, encrypted and in base64, leaves room for the request
  const MAX_TERMS = 3, MAX_STATEMENTS = 4;       // match scripts/generator/coverage.py
  const BANNED_TERMS = ['Discuss', 'Determine']; // never used in generated questions (extra_checks.py)
  const SL_TOPICS = ['A1.1', 'A2.1', 'A2.2', 'A3.1', 'B1.1', 'B2.1', 'B2.2', 'B3.1', 'C1.1', 'C1.2', 'C2.1', 'C2.2', 'C3.1'];
  const HL_TOPICS = ['A3.2', 'A3.3', 'A3.4', 'A4.1', 'B3.2', 'B3.3', 'B3.4', 'B4.1', 'C1.3', 'C3.2', 'C4.1'];
  const TYPE_HINTS = {
    SL: 'An SL question uses SL content only.',
    HL: 'An HL question (one of HL questions 1–7) assesses at least one HL-only statement; one is added if you choose none.',
    'HL-challenge': 'The 30-mark design challenge (HL questions 8–10): product analysis, a problem statement, ' +
      'design specifications, a design drawing and an evaluation. Its marks and command terms are fixed.',
    'SL-mcq-set': 'A Paper 1 set: a case study followed by one-mark multiple-choice questions (a), (b), (c)… on SL content.',
    'HL-mcq-set': 'A Paper 1 set on a case study, with at least one question on HL-only content.',
    'SL-mcq': 'Stand-alone Paper 1 multiple-choice questions on SL content (like specimen questions 1–5), written ' +
      '5 at a time: much cheaper per question than one at a time. Each one is reviewed and kept or dropped on its own.',
    'HL-mcq': 'Stand-alone Paper 1 multiple-choice questions on HL-only content (like HL specimen questions 6–7), ' +
      'written 5 at a time. Each one is reviewed and kept or dropped on its own.',
  };
  // Type value -> what the request asks for.
  const TYPES = {
    SL: { level: 'SL', type: 'short' }, HL: { level: 'HL', type: 'short' }, 'HL-challenge': { level: 'HL', type: 'challenge' },
    'SL-mcq-set': { level: 'SL', type: 'mcq-set' }, 'HL-mcq-set': { level: 'HL', type: 'mcq-set' },
    'SL-mcq': { level: 'SL', type: 'mcq' }, 'HL-mcq': { level: 'HL', type: 'mcq' },
  };
  // Cost estimates. Real figures come from costs.json (the generator's record of recent paid attempts, encrypted
  // into the site by the nightly build); these rough figures per attempt (US dollars, from the first runs on
  // 30 Nov 2026) are used for a type with fewer than MIN_ATTEMPTS records. A set costs about the same whatever
  // its size (3- and 5-question sets both cost about $0.42): most of the cost is the prompt and the specimen.
  // Stand-alone MCQs are written in batches of MCQ_BATCH (generator.yaml mcq_batch): one batch is one "attempt".
  const COST_DEFAULTS = { short: 0.45, challenge: 0.90, mcq: 0.27, 'mcq-set': 0.42 };
  const MCQ_BATCH = 5;
  const MIN_ATTEMPTS = 2;
  let costs = [];       // [{type: 'HL-mcq-set', size, added, usd, calls, date}]
  let thb = 0;          // baht per US dollar (settings.json), 0 = show dollars only
  let photo = null;     // {blob, w, h} after shrinking
  let cfg = null;
  let pending = {};     // id -> {status, reason}
  let sent = {};        // id -> {status, at}

  const enabled = () => !!cfg;

  // ---------------------------------------------------------------- GitHub
  // extra: more workflow inputs (already encrypted), e.g. {photo}.
  async function dispatch(workflow, payload, extra = {}) {
    const request = await Vault.seal({ ...payload, sent: Date.now() });
    const inputs = { request, ...extra };
    if (Object.values(inputs).reduce((n, v) => n + v.length, 0) > INPUT_LIMIT)
      throw new Error('The request is too large for GitHub. Try a smaller or simpler photo.');
    const r = await fetch(`https://api.github.com/repos/${cfg.repo}/actions/workflows/${workflow}/dispatches`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${cfg.token}`, Accept: 'application/vnd.github+json',
                 'X-GitHub-Api-Version': '2022-11-28' },
      body: JSON.stringify({ ref: cfg.ref || 'main', inputs }),
    });
    if (r.status === 401 || r.status === 403) throw new Error('GitHub refused the request: the site\'s token may have expired. Ask the site administrator to renew GEN_DISPATCH_TOKEN.');
    if (!r.ok) throw new Error(`GitHub could not start the job (error ${r.status}).`);
  }

  // ---------------------------------------------------------------- Saving decisions: progress bar
  // Used by Send reviews (questions) and Send decisions (Photo bank). Follows two GitHub jobs: Apply reviews
  // (review.yml) saves the decisions in Drive, then starts Build and publish (build.yml), which updates the site.
  // GitHub reports each job's stage but not how far through a stage it is, so the longer stages are estimated from
  // the time taken. The run being followed is remembered (opts.key), so the bar picks up again after a reload.
  // opts: {prefix, key, tray, saving, what, onEnd}; the page has #<prefix>-progress, -bar, -progress-text,
  // -progress-hint and -reload.
  const SAVE_LIMIT = 30 * 60 * 1000;
  const BUILD_SECONDS = 240;                        // a typical site build and publish
  const ageSeconds = (t, from) => Math.max(0, (Date.now() - new Date(t || from).getTime()) / 1000);
  const latestRun = async (workflow, after) => {
    const runs = await github(`actions/workflows/${workflow}/runs?event=workflow_dispatch&per_page=5`);
    return runs && runs.workflow_runs.find(x => new Date(x.created_at).getTime() >= after - 60000);
  };
  const jobSteps = async run => {
    const jobs = await github(`actions/runs/${run.id}/jobs`);
    return (jobs && jobs.jobs && jobs.jobs[0] && jobs.jobs[0].steps) || [];
  };

  function saveTracker(opts) {
    const id = suffix => $(`${opts.prefix}-${suffix}`);
    let watching = false;

    function bar(value, text, kind) {
      id('progress').hidden = false;
      id('progress').classList.toggle('none', kind === 'none');
      id('progress-hint').hidden = !!kind;
      id('reload').hidden = kind !== 'done';
      const b = id('bar');
      b.value = kind ? 100 : Math.max(b.value, Math.round(value));       // never goes backwards
      id('progress-text').replaceChildren(...(Array.isArray(text) ? text : [text]));
      $(opts.tray).hidden = false;
    }
    function stop(value, text, kind) {             // the last message: stop following
      watching = false;
      store.set(opts.key, null);
      bar(value, text, kind);
    }
    function end() {                               // hide the bar again (the request could not be sent)
      watching = false;
      store.set(opts.key, null);
      id('progress').hidden = true;
      id('bar').value = 0;
      if (opts.onEnd) opts.onEnd();
    }

    // Stage 1 (up to 45%): saving the decisions in Drive.
    async function checkReview(run) {
      const r = await latestRun('review.yml', run.since);
      if (!r || r.status === 'queued' || r.status === 'waiting' || r.status === 'pending') {
        return bar(5, 'Waiting for GitHub to start the job…');
      }
      const steps = await jobSteps(r);
      const saving = steps.find(x => /^Save the decisions/.test(x.name));
      const rebuild = steps.find(x => /^Rebuild the site/.test(x.name));
      if (r.status === 'completed') {
        if (r.conclusion !== 'success') {
          return stop(100, [el('b', { text: `${opts.what} could not be saved. ` }), 'Try sending them again, or ask ' +
            'the site administrator to check the Apply reviews job.'], 'none');
        }
        if (rebuild && rebuild.conclusion === 'skipped') {          // nothing in Drive changed
          return stop(100, [el('b', { text: 'Done. ' }), 'Nothing needed changing.'], 'unchanged');
        }
      }
      if (rebuild && rebuild.started_at) {
        run.buildSince = new Date(rebuild.started_at).getTime();
        store.set(opts.key, run);
        return bar(45, 'Saved. Starting the site update…');
      }
      if (saving && saving.started_at) {
        return bar(20 + 20 * Math.min(ageSeconds(saving.started_at) / 60, 0.95), opts.saving);
      }
      bar(10, 'Setting up…');
    }

    // Stage 2 (45% to 100%): the site build and publish, so the page shows the decisions once reloaded.
    async function checkBuild(run) {
      const b = await latestRun('build.yml', run.buildSince);
      if (!b || b.status !== 'in_progress' && b.status !== 'completed') {
        return bar(50, 'Saved. Waiting for the site update to start…');
      }
      if (b.status === 'completed') {
        if (b.conclusion === 'success') {
          return stop(100, [el('b', { text: 'Finished. ' }), `${opts.what} are saved and the site is updated: ` +
            'reload the page to see them.'], 'done');
        }
        return stop(100, [el('b', { text: `${opts.what} are saved, ` }), 'but the site update stopped with a ' +
          'problem. They will show after the next update (every night), or ask the site administrator.'], 'none');
      }
      const took = ageSeconds(b.run_started_at, b.created_at);
      const left = Math.ceil((BUILD_SECONDS - took) / 60);
      bar(55 + 40 * Math.min(took / BUILD_SECONDS, 0.97), 'Saved. Updating the site… ' +
        (left > 0 ? `about ${left} minute${left === 1 ? '' : 's'} left.` : 'nearly there.'));
    }

    function follow(run) {
      if (watching) return;
      watching = true;
      store.set(opts.key, run);
      const tick = async () => {
        if (!watching) return;
        try {
          if (!run.buildSince) await checkReview(run); else await checkBuild(run);
        } catch (e) { /* network blip: try again */ }
        if (!watching) return;
        if (Date.now() < run.since + SAVE_LIMIT) setTimeout(tick, 10000);
        else stop(100, [el('b', { text: 'Still not finished after 30 minutes. ' }), `${opts.what} may still be ` +
          'saved: reload the page later to check, or ask the site administrator.'], 'none');
      };
      setTimeout(tick, 3000);
    }

    id('reload').onclick = () => location.reload();
    return {
      busy: () => watching,
      sending() { id('bar').value = 0; bar(2, 'Sending…'); },
      watch(since) { bar(5, 'Waiting for GitHub to start the job…'); follow({ since }); },
      end,
      resume() {                                   // a save still running when the page was last open
        const run = store.get(opts.key);
        if (run && run.since && Date.now() - run.since < SAVE_LIMIT) { bar(5, 'Checking on your decisions…'); follow(run); }
      },
    };
  }

  // ---------------------------------------------------------------- Generate progress bar
  // GitHub reports the run's stage (queued, setting up, writing, updating the site) but not how many questions are
  // done, so the writing stage is estimated from the time taken against MINUTES_PER_QUESTION per question.
  let genWatching = false;
  let lastRequest = null;   // {payload, extra}: the last Generate request, for "Try again with the same settings"

  function showProgress(value, text) {
    $('gen-submit').hidden = true;
    $('gen-progress').hidden = false;
    $('gen-progress').classList.remove('none');
    $('gen-retry').hidden = true;
    $('gen-progress-hint').hidden = false;
    $('gen-bar').value = Math.max($('gen-bar').value, Math.round(value));   // never goes backwards
    $('gen-progress-text').textContent = text;
  }

  function endProgress() {
    $('gen-progress').hidden = true;
    $('gen-progress').classList.remove('none');
    $('gen-retry').hidden = true;
    $('gen-submit').hidden = false;
    $('gen-bar').value = 0;
    store.set(GEN_RUN_KEY, null);
    genWatching = false;
  }

  async function github(path) {
    const r = await fetch(`https://api.github.com/repos/${cfg.repo}/${path}`,
      { headers: { Authorization: `Bearer ${cfg.token}`, Accept: 'application/vnd.github+json' } });
    return r.ok ? r.json() : null;
  }

  const started = step => step && step.started_at && step.status !== 'queued' && step.status !== 'pending';
  const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

  // What a request will write, for the progress text: "5 stand-alone questions", "2 sets", ...
  function whatFor(payload) {
    const n = payload.count || 1, type = payload.question_type;
    return type === 'mcq' ? `${n * MCQ_BATCH} stand-alone questions` : type === 'mcq-set' ? plural(n, 'set')
      : type === 'challenge' ? plural(n, 'design challenge') : plural(n, 'question');
  }

  // Send a Generate request (from the Generate button, or "Try again with the same settings") and watch it.
  async function sendRequest(payload, extra = {}) {
    if (genWatching) return;          // one request at a time (the button is hidden while one runs)
    lastRequest = { payload, extra };
    status('gen-msg', '');
    $('gen-bar').value = 0;
    showProgress(2, 'Sending the request…');
    const since = Date.now();
    try {
      await dispatch('generate.yml', payload, extra);
      showProgress(5, 'Waiting for GitHub to start the job…');
      watchGenerate(since, payload.count || 1, whatFor(payload), payload);
    } catch (e) {
      endProgress();
      status('gen-msg', e.message, 'bad');
    }
  }

  function watchGenerate(since, count, what, payload) {
    if (genWatching) return;
    genWatching = true;
    what = what || plural(count, 'question');
    // The request itself is remembered too (without a photo, which is too big to keep), so a retry still works
    // after the page is reloaded.
    store.set(GEN_RUN_KEY, { since, count, what, payload: payload || null });
    const expected = count * MINUTES_PER_QUESTION * 60000;        // a batch of stand-alone MCQs takes about as long as one question
    const tick = async () => {
      try {
        const runs = await github('actions/workflows/generate.yml/runs?event=workflow_dispatch&per_page=5');
        const run = runs && runs.workflow_runs.find(x => new Date(x.created_at).getTime() >= since - 60000);
        if (run && run.status === 'completed') return finishGenerate(run);
        if (!run || run.status !== 'in_progress') {
          showProgress(5, 'Waiting for GitHub to start the job…');
        } else {
          const jobs = await github(`actions/runs/${run.id}/jobs`);
          const steps = (jobs && jobs.jobs && jobs.jobs[0] && jobs.jobs[0].steps) || [];
          const write = steps.find(x => /^Write questions/.test(x.name));
          const rebuild = steps.find(x => /^Rebuild the site/.test(x.name));
          if (started(rebuild)) {
            showProgress(95, 'Starting the site update…');
          } else if (write && write.status === 'completed') {
            showProgress(92, 'Finishing…');
          } else if (started(write)) {
            const done = (Date.now() - new Date(write.started_at).getTime()) / expected;
            const left = Math.ceil((expected - (Date.now() - new Date(write.started_at).getTime())) / 60000);
            showProgress(10 + 80 * Math.min(done, 0.97), `Writing ${what} with Gemini… ` +
              (left > 0 ? `about ${plural(left, 'minute')} left.` : 'taking a little longer than usual.'));
          } else {
            showProgress(10, 'Setting up…');
          }
        }
      } catch (e) { /* network blip: try again */ }
      if (Date.now() < since + WATCH_LIMIT) {
        setTimeout(tick, 15000);
      } else {
        endProgress();
        status('gen-msg', 'Still not finished after 40 minutes. New drafts will appear on the site if it finishes; ' +
          'ask the site administrator if they don\'t.', 'bad');
      }
    };
    setTimeout(tick, 3000);
  }

  // The workflow's last step, "Rebuild the site now (whenever a question was added)", only runs when at least one
  // question was added: if it was skipped, the run wrote nothing.
  async function nothingAdded(run) {
    try {
      const jobs = await github(`actions/runs/${run.id}/jobs`);
      const steps = (jobs && jobs.jobs && jobs.jobs[0] && jobs.jobs[0].steps) || [];
      const rebuild = steps.find(x => /^Rebuild the site/.test(x.name));
      return !!rebuild && rebuild.conclusion === 'skipped';
    } catch (e) {
      return false;             // can't tell: report it as finished
    }
  }

  async function finishGenerate(run) {
    const saved = store.get(GEN_RUN_KEY) || {};
    if (!lastRequest && saved.payload) lastRequest = { payload: saved.payload, extra: {} };   // after a reload
    if (run.conclusion === 'success' && !(await nothingAdded(run))) {
      showProgress(100, 'Finished.');
      setTimeout(() => {
        endProgress();
        status('gen-msg', 'Finished. New drafts appear after the site rebuilds (about 5 minutes): reload then, and ' +
          'tick "Draft" under Status.', 'good');
      }, 1500);
    } else if (run.conclusion === 'success') {
      showRetry('No questions were written this time.', ' Gemini\'s drafts didn\'t pass the automatic checks or the ' +
        'review (this happens, especially with HL questions; the attempt still cost money).');
    } else {
      showRetry('The job stopped with a problem.', ' Try again, or ask the site administrator to check the Generate ' +
        'questions run if it keeps happening.');
    }
  }

  // The bar stays (full, amber) with the message, "Try again with the same settings" and "Change settings".
  function showRetry(headline, detail) {
    genWatching = false;
    store.set(GEN_RUN_KEY, null);
    $('gen-submit').hidden = true;
    $('gen-progress').hidden = false;
    $('gen-progress').classList.add('none');
    $('gen-bar').value = 100;
    $('gen-progress-text').replaceChildren(el('b', { text: headline }), el('span', { text: detail }));
    $('gen-progress-hint').hidden = true;
    $('gen-retry').hidden = false;
    const btn = $('gen-retry-btn');
    const needsPhoto = lastRequest && lastRequest.payload.photo && !lastRequest.extra.photo;
    if (!lastRequest || needsPhoto) {
      btn.textContent = needsPhoto ? 'Choose the photo again' : 'Set up a new request';
      btn.onclick = () => endProgress();
      return;
    }
    const p = lastRequest.payload, type = p.question_type;
    const price = type && p.level && COST_DEFAULTS[type] != null
      ? ` (about ${money(costFor(`${p.level}-${type}`).perAttempt * (p.count || 1))})` : '';
    btn.textContent = `Try again with the same settings${price}`;
    btn.onclick = () => sendRequest({ ...p }, lastRequest.extra);
  }

  function status(id, text, kind) {
    const m = $(id);
    m.replaceChildren(text);
    m.className = 'msg' + (kind ? ' ' + kind : '');
  }

  // ---------------------------------------------------------------- reviews
  function save() { store.set(PENDING_KEY, pending); store.set(SENT_KEY, sent); }

  function decide(id, decision, reason) {
    const q = byId.get(id);
    if (!q) return;
    if (decision === q.status && !pending[id]) return;
    if (decision === q.status) delete pending[id];
    else pending[id] = { status: decision, reason: reason || '' };
    save(); renderTray(); refresh(); updateViewer();
  }

  function renderTray() {
    const ids = Object.keys(pending).filter(id => byId.has(id));
    $('review-tray').hidden = !ids.length && $('review-progress').hidden && !$('review-msg').textContent;
    $('send-reviews').disabled = !ids.length;
    $('review-list').replaceChildren(...ids.map(id => el('li', {},
      el('span', {}, el('a', { href: '#', text: byId.get(id).title,
        onclick: e => { e.preventDefault(); openViewer(id); } }), ` → ${LABEL[pending[id].status]}`,
        pending[id].reason ? el('span', { class: 'muted small', text: ` (“${pending[id].reason}”)` }) : null),
      el('span', { class: 'small-btns' }, el('button', { type: 'button', text: '✕', title: 'Undo',
        'aria-label': `Undo the decision for ${byId.get(id).title}`, onclick: () => { delete pending[id]; save(); renderTray(); refresh(); updateViewer(); } })))));
    $('review-count').textContent = ids.length ? `(${ids.length})` : '';
  }

  let reviewTracker = null;          // the progress bar under Send reviews (saveTracker)

  async function sendReviews() {
    const name = $('reviewer-name').value.trim();
    if (!name) { status('review-msg', 'Type your name first, so the bank records who reviewed.', 'bad'); $('reviewer-name').focus(); return; }
    store.set(NAME_KEY, name);
    const items = Object.entries(pending).filter(([id]) => byId.has(id))
      .map(([id, d]) => ({ id, status: d.status, reason: d.reason }));
    if (!items.length || reviewTracker.busy()) return;
    const btn = $('send-reviews');
    btn.disabled = true;
    status('review-msg', '');
    reviewTracker.sending();
    const since = Date.now();
    try {
      await dispatch('review.yml', { kind: 'review', by: name, items });
      for (const it of items) sent[it.id] = { status: it.status, at: since };
      pending = {}; save(); renderTray(); refresh();
      reviewTracker.watch(since);
    } catch (e) {
      reviewTracker.end();
      status('review-msg', e.message, 'bad');
    } finally { btn.disabled = !Object.keys(pending).some(id => byId.has(id)); }
  }

  // Badges on a card: "AI draft", and a decision waiting to be sent or saved.
  function cardExtras(q) {
    const out = [];
    if (q.generated) out.push(el('span', { class: 'tag ai', title: `Written by ${q.generated === 'claude' ? 'Claude' : 'Gemini'}; check before use`, text: 'AI-written' }));
    if (pending[q.id]) out.push(el('span', { class: 'tag pending', text: `To send: ${LABEL[pending[q.id].status]}` }));
    else if (sent[q.id]) out.push(el('span', { class: 'tag pending', text: `Saving: ${LABEL[sent[q.id].status]}` }));
    return out;
  }

  // Review buttons in the question viewer.
  function updateViewer() {
    const box = $('viewer-review');
    if (!box) return;
    const q = byId.get(viewing);
    box.hidden = !enabled() || !q;
    $('reject-row').hidden = true;
    if (!q) return;
    const current = (pending[q.id] && pending[q.id].status) || q.status;
    const btn = (decision, cls) => el('button', { type: 'button', class: (current === decision ? 'chosen ' : '') + (cls || ''),
      text: LABEL[decision], 'aria-pressed': String(current === decision),
      onclick: () => {
        if (decision === 'rejected') { $('reject-row').hidden = false; $('reject-reason').focus(); return; }
        decide(q.id, decision);
      } });
    const review = q.review ? el('span', { class: 'muted small',
      text: `Last review: ${q.review.status} by ${q.review.by}, ${q.review.date}` }) : null;
    box.replaceChildren(...[el('span', { class: 'small', text: 'Review: ' }),
      q.status !== 'draft' ? btn('draft') : null,
      q.status !== 'reviewed' ? btn('reviewed') : null,
      q.status !== 'published' ? btn('published') : null,
      q.status !== 'rejected' ? btn('rejected', 'danger') : null, review].filter(Boolean));
  }

  // ---------------------------------------------------------------- generate
  const mode = () => $('gen-form').elements['gen-mode'].value;

  function showMode() {
    const m = mode();
    $('gen-photo-box').hidden = m !== 'photo';
    $('gen-bank-box').hidden = m !== 'bank';
    $('gen-case-field').hidden = m !== 'case' || (TYPES[$('gen-type').value] || {}).type === 'mcq';
  }

  // Checkboxes for command terms and syllabus statements, with how often the bank already uses each.
  function limit(box, max, countEl, text) {
    const boxes = [...box.querySelectorAll('input[type=checkbox]')];
    const n = boxes.filter(b => b.checked).length;
    boxes.forEach(b => { b.disabled = !b.checked && n >= max; });
    countEl.textContent = n ? `(${n} of ${max} chosen)` : text;
  }

  function buildPickers() {
    const live = bank.filter(q => q.status !== 'rejected');
    const termUse = new Map(), stUse = new Map();
    for (const q of live) {
      for (const t of q.command_terms || []) termUse.set(t, (termUse.get(t) || 0) + 1);
      for (const st of q.statements || []) stUse.set(st, (stUse.get(st) || 0) + 1);
    }
    const termsText = $('gen-terms-count').textContent, stText = $('gen-statements-count').textContent;
    const terms = (syllabus.command_terms || []).filter(c => !BANNED_TERMS.includes(c.term))
      .sort((a, b) => a.term.localeCompare(b.term));
    $('gen-terms').replaceChildren(...terms.map(c => el('label', { class: 'check',
      title: [c.ao, c.include].filter(Boolean).join(': ') + (c.marks && c.marks.length ? ` (usually ${c.marks.join(' or ')} marks)` : '') },
      el('input', { type: 'checkbox', name: 'gen-term', value: c.term,
        onchange: () => limit($('gen-terms'), MAX_TERMS, $('gen-terms-count'), termsText) }),
      `${c.term} `, el('span', { class: 'muted', text: `(${termUse.get(c.term) || 0})` }))));

    const groups = [];
    for (const topic of SL_TOPICS.concat(HL_TOPICS)) {
      const hlTopic = HL_TOPICS.includes(topic);
      const sts = syllabus.statements.filter(x => x.topic === topic && (hlTopic || x.level === 'SL'));
      if (!sts.length) continue;
      const used = sts.reduce((n, x) => n + (stUse.get(x.id) || 0), 0);
      groups.push(el('details', { 'data-topic': topic, 'data-hl': hlTopic ? '1' : null },
        el('summary', {}, `${topic} ${(syllabus.topics || {})[topic] || ''} `,
          hlTopic ? el('span', { class: 'tag hl', text: 'HL' }) : null, ` (${used})`),
        ...sts.map(x => el('label', { class: 'check', title: x.text, 'data-search': `${x.id} ${x.text}`.toLowerCase() },
          el('input', { type: 'checkbox', name: 'gen-statement', value: x.id,
            onchange: () => limit($('gen-statements'), MAX_STATEMENTS, $('gen-statements-count'), stText) }),
          el('span', {}, el('b', { text: x.id }), ` ${shorten(x.text, 90)} `,
            el('span', { class: 'muted', text: `(${stUse.get(x.id) || 0})` }))))));
    }
    $('gen-statements').replaceChildren(...groups);
    showType();
    $('gen-statement-search').oninput = e => {
      const words = e.target.value.toLowerCase().split(/\s+/).filter(Boolean);
      for (const d of $('gen-statements').querySelectorAll('details')) {
        let any = false;
        for (const l of d.querySelectorAll('label')) {
          const hit = words.every(w => l.dataset.search.includes(w));
          l.hidden = !hit; any = any || hit;
        }
        d.hidden = !any;
        d.open = words.length > 0 && any;
      }
    };
  }

  // "What to write" radios -> the type key the rest of the dialog uses ('' = let the generator choose).
  function chosenType() {
    const f = $('gen-form');
    const paper = f.elements['gen-paper'].value, level = f.elements['gen-level'].value;
    if (!paper) return '';
    if (paper === '1') return `${level}-${f.elements['gen-p1kind'].value}`;
    return f.elements['gen-p2kind'].value === 'challenge' ? 'HL-challenge' : level;
  }

  function showWhat() {
    const f = $('gen-form');
    const paper = f.elements['gen-paper'].value, level = f.elements['gen-level'].value;
    $('gen-level-row').hidden = !paper;
    $('gen-p1-row').hidden = paper !== '1';
    $('gen-p2-row').hidden = paper !== '2';
    // A design challenge is HL only: choosing it makes the level HL; choosing SL goes back to a short question.
    const challenge = f.querySelector('input[name=gen-p2kind][value=challenge]');
    if (paper === '2' && challenge.checked && level === 'SL') {
      f.querySelector('input[name=gen-p2kind][value=short]').checked = true;
    }
    $('gen-type').value = chosenType();
    const kind = (TYPES[$('gen-type').value] || {}).type;
    $('gen-count-label').textContent = kind === 'mcq-set' ? 'How many sets' : kind === 'challenge' ? 'How many challenges'
      : kind === 'mcq' ? `How many batches of ${MCQ_BATCH}` : 'How many';
    // A stand-alone multiple-choice question needs no case study.
    $('gen-case-field').hidden = mode() !== 'case' || kind === 'mcq';
    showType();
  }

  // Start "What to write" on the paper and level chosen above Your paper.
  function presetWhat() {
    const f = $('gen-form');
    const no = typeof paperNo !== 'undefined' ? String(paperNo) : '2';
    const lvl = typeof paperLevel !== 'undefined' ? paperLevel : 'SL';
    f.querySelectorAll('input[name=gen-paper]').forEach(r => { r.checked = r.value === no; });
    f.querySelectorAll('input[name=gen-level]').forEach(r => { r.checked = r.value === lvl; });
    showWhat();
  }

  // SL / HL / design challenge: HL topics are offered unless SL is chosen; a challenge has fixed marks and terms.
  function showType() {
    const t = $('gen-type').value, kind = (TYPES[t] || {}).type;
    const p1 = kind === 'mcq' || kind === 'mcq-set';
    $('gen-marks-field').hidden = kind === 'challenge' || p1;
    $('gen-terms-field').hidden = kind === 'challenge' || p1;      // multiple-choice items have no command terms
    $('gen-set-field').hidden = kind !== 'mcq-set';
    Help.set($('gen-type-help'), TYPE_HINTS[t] || 'Choose the paper, the level and the type of question to write.');
    for (const d of $('gen-statements').querySelectorAll('details[data-hl]')) {
      const slOnly = (TYPES[t] || {}).level === 'SL';
      d.classList.toggle('off', slOnly);
      if (slOnly) d.querySelectorAll('input:checked').forEach(i => { i.checked = false; });
    }
    limit($('gen-statements'), MAX_STATEMENTS, $('gen-statements-count'), '(up to 4)');
  }

  // ---------------------------------------------------------------- cost estimate
  const money = usd => {
    const d = '$' + usd.toFixed(2);
    return thb ? `${d} (฿${Math.max(1, Math.round(usd * thb)).toLocaleString('en-GB')})` : d;
  };

  // {perAttempt, perAdded, attempts, added, rough} for one type key such as 'HL-mcq-set'.
  function costFor(key) {
    const rows = costs.filter(e => e.type === key);
    if (rows.length >= MIN_ATTEMPTS) {
      const usd = rows.reduce((t, e) => t + e.usd, 0);
      const added = rows.reduce((t, e) => t + Number(e.added || 0), 0);        // a batch can add several
      const tried = rows.reduce((t, e) => t + (e.batch ? (e.size || 1) : 1), 0);
      return { perAttempt: usd / rows.length, perAdded: added ? usd / added : null, attempts: tried, added, rough: false };
    }
    return { perAttempt: COST_DEFAULTS[key.slice(3)], perAdded: null, attempts: 0, added: 0, rough: true };
  }

  function showCost() {
    const box = $('gen-cost');
    const f = $('gen-form');
    const n = Number(f.elements['gen-count'].value) || 1;
    const chosen = TYPES[$('gen-type').value];
    const what = { short: 'question', challenge: 'design challenge', mcq: 'question', 'mcq-set': 'set' };
    const batches = chosen && chosen.type === 'mcq';
    const attempts = batches ? `${n} batch${n === 1 ? '' : 'es'} of ${MCQ_BATCH} questions`
      : `${n} attempt${n === 1 ? '' : 's'}`;
    let main, detail;
    if (chosen) {
      const c = costFor(`${chosen.level}-${chosen.type}`);
      main = `Estimated cost: about ${money(c.perAttempt * n)} for ${attempts}` +
        (n > 1 ? ` (about ${money(c.perAttempt)} each)` : '') +
        (c.rough ? ', a rough estimate until there are more runs of this type.' : '.');
      if (!c.rough) {
        detail = c.perAdded != null
          ? `On average ${money(c.perAdded)} per ${what[chosen.type]} that passes review (${c.added} of the last ` +
            `${c.attempts}${batches ? ' questions' : ''} passed): rejected drafts still cost money.`
          : `None of the last ${c.attempts} attempts of this type passed review yet; rejected drafts still cost money.`;
      }
    } else {   // Any: the generator picks the type, so give the range
      const all = Object.values(TYPES).map(t => costFor(`${t.level}-${t.type}`).perAttempt);
      main = `Estimated cost: about ${money(Math.min(...all) * n)} to ${money(Math.max(...all) * n)} for ${attempts}, ` +
        'depending on the type the generator chooses.';
    }
    const photoNote = mode() !== 'case' ? ' A photo adds a few cents.' : '';
    box.replaceChildren(...[el('b', { text: main }),
      detail ? el('span', { text: ' ' + detail }) : null,
      el('span', { class: 'muted', text: `Uses the paid Gemini key; estimates from recent runs at Google's prices.${photoNote}` })]
      .filter(Boolean));
  }

  // Shrink a photo to a JPEG of at most PHOTO_MAX_BYTES, as large as possible.
  async function decode(file) {
    try { return await createImageBitmap(file, { imageOrientation: 'from-image' }); } catch (e) { /* try <img> */ }
    const url = URL.createObjectURL(file);
    try {
      return await new Promise((ok, fail) => {
        const im = new Image();
        im.onload = () => ok(im);
        im.onerror = () => fail(new Error('This browser cannot open that file. Use a JPEG or PNG photo (iPhone HEIC photos open only in Safari).'));
        im.src = url;
      });
    } finally { setTimeout(() => URL.revokeObjectURL(url), 1000); }
  }

  async function shrink(file) {
    const src = await decode(file);
    const w0 = src.width, h0 = src.height;
    if (!w0 || !h0) throw new Error('That file is not a picture.');
    const canvas = document.createElement('canvas');
    for (const side of [1024, 900, 800, 700, 600, 500, 400]) {
      const s = Math.min(1, side / Math.max(w0, h0));
      canvas.width = Math.round(w0 * s); canvas.height = Math.round(h0 * s);
      const g = canvas.getContext('2d');
      g.fillStyle = '#fff'; g.fillRect(0, 0, canvas.width, canvas.height);   // transparent PNGs -> white
      g.drawImage(src, 0, 0, canvas.width, canvas.height);
      for (const quality of [0.85, 0.75, 0.65]) {
        const blob = await new Promise(ok => canvas.toBlob(ok, 'image/jpeg', quality));
        if (blob && blob.size <= PHOTO_MAX_BYTES) return { blob, w: canvas.width, h: canvas.height };
      }
    }
    throw new Error('This photo has too much detail to send, even when shrunk. Try cropping it to the product.');
  }

  async function choosePhoto() {
    const file = $('gen-photo').files[0];
    photo = null;
    $('gen-preview').hidden = true;
    status('gen-msg', '');
    if (!file) return;
    status('gen-msg', 'Preparing the photo…');
    try {
      photo = await shrink(file);
      const old = $('gen-preview-img').src;
      if (old.startsWith('blob:')) URL.revokeObjectURL(old);
      $('gen-preview-img').src = URL.createObjectURL(photo.blob);
      $('gen-photo-info').textContent = `Will be sent as ${photo.w} × ${photo.h} pixels (${Math.round(photo.blob.size / 1024)} KB).`;
      $('gen-preview').hidden = false;
      status('gen-msg', '');
    } catch (e) {
      $('gen-photo').value = '';
      status('gen-msg', e.message, 'bad');
    }
  }

  async function sha256Hex(bytes) {
    const d = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
    return [...d].map(b => b.toString(16).padStart(2, '0')).join('');
  }

  async function generate(ev) {
    ev.preventDefault();
    const f = ev.target;
    const name = f.elements['gen-name'].value.trim();
    if (name) store.set(NAME_KEY, name);
    const ticked = n => [...f.querySelectorAll(`input[name=${n}]:checked`)].map(i => i.value);
    const isPhoto = mode() === 'photo';
    if (mode() === 'bank' && typeof Photos !== 'undefined' && !Photos.approved()) {
      status('gen-msg', 'The photo bank has no approved photos yet: approve some under Photo bank… first, or choose ' +
        'another option under "Base the questions on".', 'bad');
      return;
    }
    if (isPhoto && !photo) {
      status('gen-msg', 'Choose a photo of the product first.', 'bad');
      $('gen-photo').focus();
      return;
    }
    const chosen = TYPES[f.elements['gen-type'].value] || {};
    const p1 = chosen.type === 'mcq' || chosen.type === 'mcq-set', fixed = chosen.type === 'challenge' || p1;
    const payload = {
      kind: 'generate', by: name || 'staff', count: Number(f.elements['gen-count'].value) || 1,
      level: chosen.level || null, question_type: chosen.type || null,
      // marks: 6 or 10 for a Paper 2 question; the number of questions for a multiple-choice set
      marks: chosen.type === 'mcq-set' ? (f.elements['gen-set-size'].value || null)
        : fixed ? null : (f.elements['gen-marks'].value || null),
      difficulty: f.elements['gen-difficulty'].value || null,
      statements: ticked('gen-statement').join(',') || null,
      command_terms: fixed ? null : (ticked('gen-term').join(',') || null),
      case_study: mode() === 'case' ? (f.elements['gen-case'].value.trim() || null) : null,
    };
    // A photo from the photo bank (photos.js): its id, or "any" to let the generator choose.
    if (mode() === 'bank') payload.bank_photo = (typeof Photos !== 'undefined' && Photos.chosen()) || 'any';
    if (genWatching) return;          // one request at a time (the button is hidden while one runs)
    const extra = {};
    if (isPhoto) {
      try {
        const bytes = new Uint8Array(await photo.blob.arrayBuffer());
        payload.photo = { sha256: await sha256Hex(bytes), note: f.elements['gen-note'].value.trim() || null,
                          credit: f.elements['gen-credit'].value.trim() || null };
        extra.photo = await Vault.sealBytes(bytes);
      } catch (e) {
        status('gen-msg', e.message, 'bad');
        return;
      }
    }
    await sendRequest(payload, extra);
  }

  // ---------------------------------------------------------------- start
  async function afterEnter() {
    pending = store.get(PENDING_KEY) || {};
    sent = store.get(SENT_KEY) || {};
    const day = 24 * 3600 * 1000;
    for (const [id, s] of Object.entries(sent)) {         // forget decisions the bank now shows, or old ones
      const q = byId.get(id);
      if (!q || q.status === s.status || Date.now() - s.at > day) delete sent[id];
    }
    save();
    try {
      cfg = Vault.has('dispatch.json') ? await Vault.json('dispatch.json') : null;
      if (cfg && !(cfg.token && cfg.repo)) cfg = null;
    } catch (e) { cfg = null; }
    $('open-generate').hidden = !enabled();
    try { costs = Vault.has('costs.json') ? ((await Vault.json('costs.json')).entries || []) : []; } catch (e) { costs = []; }
    try { thb = Vault.has('settings.json') ? Number((await Vault.json('settings.json')).usd_to_thb) || 0 : 0; } catch (e) { thb = 0; }
    if (enabled()) { buildPickers(); showCost(); }
    const run = store.get(GEN_RUN_KEY);          // a Generate request still running when the page was last open
    if (enabled() && run && run.since && Date.now() - run.since < WATCH_LIMIT) {
      showProgress(5, 'Checking on your request…');
      watchGenerate(run.since, run.count || 1, run.what, run.payload);
    }
    $('reviewer-name').value = store.get(NAME_KEY) || '';
    reviewTracker.resume();
    $('gen-name').value = store.get(NAME_KEY) || '';
    renderTray();
    if (Object.keys(pending).length || Object.keys(sent).length) refresh();
  }

  $('send-reviews').onclick = sendReviews;
  reviewTracker = saveTracker({ prefix: 'review', key: 'dt-review-save-run', tray: 'review-tray',
    saving: 'Saving your reviews in the question bank…', what: 'Your reviews', onEnd: () => renderTray() });
  $('open-generate').onclick = () => {
    if (!$('gen-name').value) $('gen-name').value = store.get(NAME_KEY) || '';
    presetWhat(); showCost();
    $('gen-dialog').showModal();
  };
  $('gen-close').onclick = () => $('gen-dialog').close();
  $('gen-form').addEventListener('submit', generate);
  $('gen-form').querySelectorAll('input[name=gen-mode]').forEach(r => r.addEventListener('change', showMode));
  $('gen-photo').addEventListener('change', choosePhoto);
  $('gen-change').onclick = () => endProgress();            // "Change settings": back to the Generate button
  $('gen-form').querySelectorAll('input[name=gen-paper], input[name=gen-level], input[name=gen-p1kind], input[name=gen-p2kind]')
    .forEach(r => r.addEventListener('change', () => { showWhat(); showCost(); }));
  $('gen-challenge-option').addEventListener('click', () => {      // the design challenge is HL only
    $('gen-form').querySelectorAll('input[name=gen-level]').forEach(r => { r.checked = r.value === 'HL'; });
  });
  $('gen-form').addEventListener('change', showCost);     // type, how many, set size or photo/case study
  $('reject-confirm').onclick = () => {
    const reason = $('reject-reason').value.trim();
    if (!reason) { $('reject-reason').focus(); return; }
    decide(viewing, 'rejected', reason);
    $('reject-reason').value = '';
  };

  // dispatch, saveTracker and status are shared with the Photo bank dialog (photos.js).
  return { afterEnter, cardExtras, updateViewer, dispatch, saveTracker, status, github, NAME_KEY, showCost,
           get enabled() { return enabled(); } };
})();
