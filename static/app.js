'use strict';
/* Line Learner Web — frontend. Rehearsal with TTS + gaps, quiz, flashcards, SRS. */

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));

const state = {
  scripts: [], scriptId: null, script: null,
  scenes: [], characters: {}, lines: [], selectedScene: null,
};
const settings = {
  gapDefault: 4, confirm: false, readDirections: false,
  loop: false, progressive: false, onlyMine: false,
};
const engine = { running: false, idx: 0, start: 0, end: null, count: 0, promptFlag: false, audio: null };
let voices = [];
let quiz = { queue: [], i: 0, correct: 0, total: 0 };

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

async function api(path, opts = {}) {
  const r = await fetch('/api' + path, opts);
  if (!r.ok) {
    const t = await r.text();
    throw new Error(t.slice(0, 300));
  }
  return r.json();
}

/* ---------------- voices / TTS ---------------- */
let piperVoices = [];
function loadVoices() {
  voices = speechSynthesis.getVoices();
  renderCharacterTable();
}
loadVoices();
if (speechSynthesis.onvoiceschanged) speechSynthesis.onvoiceschanged = loadVoices;
fetch('/api/voices').then(r => r.json()).then(d => {
  piperVoices = d.voices || (d.available || []).map(n => ({ name: n, gender: 'any' }));
  renderCharacterTable();
}).catch(() => {});

async function refreshVoices() {
  try {
    const d = await fetch('/api/voices').then(r => r.json());
    piperVoices = d.voices || (d.available || []).map(n => ({ name: n, gender: 'any' }));
  } catch (e) {}
}

function defaultServerVoice(charName) {
  if (!piperVoices.length) return null;
  let h = 0;
  for (const ch of String(charName)) h = (h * 31 + ch.charCodeAt(0)) % 997;
  return piperVoices[h % piperVoices.length].name;
}

function speak(text, charName, force = false) {
  if (!engine.running && !force) return Promise.resolve();
  const cfg = state.characters[charName] || {};
  const sv = cfg.server_voice || defaultServerVoice(charName || '');
  if (sv && piperVoices.some(v => v.name === sv)) {
    const url = `/api/tts?text=${encodeURIComponent(text)}&voice=${encodeURIComponent(sv)}&rate=${cfg.rate || 1}`;
    const a = new Audio(url);
    engine.audio = a;
    return new Promise((res) => { a.onended = res; a.onerror = res; a.play().catch(res); });
  }
  const u = new SpeechSynthesisUtterance(text);
  const v = pickVoice(charName || '');
  if (v) u.voice = v;
  if (cfg) { u.pitch = cfg.pitch || 1; u.rate = cfg.rate || 1; }
  else { u.pitch = 1; u.rate = 1; }
  return new Promise((res) => { u.onend = res; u.onerror = res; speechSynthesis.speak(u); });
}

function pickVoice(charName) {
  if (!voices.length) return null;
  const cfg = state.characters[charName];
  if (cfg && cfg.voice) {
    const v = voices.find(x => x.name === cfg.voice);
    if (v) return v;
  }
  const en = voices.filter(v => /^en/i.test(v.lang));
  const pool = en.length ? en : voices;
  let h = 0;
  for (const ch of String(charName)) h = (h * 31 + ch.charCodeAt(0)) % 997;
  return pool[h % pool.length];
}

function sleep(ms) {
  return new Promise((res) => {
    const step = 100;
    let left = ms;
    const tick = () => {
      if (!engine.running) { res(); return; }
      left -= step;
      if (left <= 0) res(); else setTimeout(tick, step);
    };
    setTimeout(tick, step);
  });
}

function autoGap(line) {
  if (line.gap_seconds != null) return line.gap_seconds;
  const words = line.text.split(/\s+/).length;
  return Math.min(40, Math.max(settings.gapDefault, 1.5 + 0.4 * words));
}

/* ---------------- rehearsal engine ---------------- */
async function runEngine() {
  engine.running = true;
  updatePlayButton();
  const end = engine.end !== null ? engine.end : state.lines.length - 1;
  while (engine.running && engine.idx <= end) {
    const line = state.lines[engine.idx];
    renderTicker();
    if (line.kind === 'direction') {
      if (line.recording_path) {
        await playRecording(line);
      } else if (settings.readDirections) {
        await speak(line.text, '_direction');
      }
    } else if (line.is_mine) {
      if (line.recording_path) {
        await playRecording(line);
      } else {
        await sleep(autoGap(line) * 1000);
        if (settings.confirm && engine.running && !engine.promptFlag) {
          await playDialogue(line);
        }
        engine.promptFlag = false;
      }
    } else if (line.recording_path) {
      // a stored take always wins over TTS, for any character
      await playRecording(line);
    } else {
      await playDialogue(line);
    }
    engine.count++;
    engine.idx++;
    if (engine.idx > end) {
      if (settings.loop) engine.idx = engine.start;
      else break;
    }
  }
  engine.running = false;
  updatePlayButton();
  if (engine.count > 0) {
    api(`/scripts/${state.scriptId}/session`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lines_rehearsed: engine.count }),
    }).catch(() => {});
    $('#rehearseStatus').textContent = `Rehearsed ${engine.count} lines. Session logged.`;
  } else {
    $('#rehearseStatus').textContent = 'Stopped.';
  }
  renderTicker();
}

async function playDialogue(line, force=false) {
  if (line.cast_audio) {
    const audio = engine.audio = new Audio(line.cast_audio);
    try {
      await new Promise((done, reject) => {
        audio.onended = audio.onpause = done;
        audio.onerror = reject;
        audio.play().catch(reject);
      });
      return;
    } catch { /* stale take: fall through to synthesis */ }
  }
  return speak(line.text.replace(/\([^)]*\)/g, ' '), line.character, force);
}

function playRecording(line) {
  return new Promise((res) => {
    const a = new Audio(`/api/lines/${line.id}/audio?v=${encodeURIComponent(line.recording_path || "")}`);
    a.onended = res; a.onerror = res;
    engine.audio = a;
    a.play();
  });
}

function pauseEngine() {
  engine.running = false;
  speechSynthesis.cancel();
  if (engine.audio) engine.audio.pause();
  updatePlayButton();
}

function togglePlay() {
  if (engine.running) pauseEngine(); else runEngine();
}

function updatePlayButton() {
  const b = $('#playBtn');
  b.textContent = engine.running ? '⏸ Pause' : '▶ Play';
  b.classList.toggle('playing', engine.running);
}

async function promptLine() {
  let idx = -1;
  for (let i = engine.idx; i < state.lines.length; i++) {
    if (state.lines[i].is_mine && state.lines[i].kind === 'dialogue') { idx = i; break; }
  }
  if (idx < 0) return;
  speechSynthesis.cancel();
  if (engine.audio) engine.audio.pause();
  engine.promptFlag = true;
  engine.idx = idx;
  await playDialogue(state.lines[idx], true);
  renderTicker();
}

function shift(n) {
  engine.idx = Math.max(0, Math.min(state.lines.length - 1, engine.idx + n));
  renderTicker();
}

function setRange(kind, sceneId) {
  if (kind === 'all') {
    engine.start = 0; engine.end = state.lines.length - 1;
  } else if (kind === 'scene') {
    const idxs = state.lines.map((l, i) => l.scene_id === sceneId ? i : -1).filter(i => i >= 0);
    engine.start = idxs.length ? idxs[0] : 0;
    engine.end = idxs.length ? idxs[idxs.length - 1] : -1;
  } else { // fromHere
    engine.start = engine.idx; engine.end = state.lines.length - 1;
  }
  engine.idx = engine.start;
  renderTicker();
}

function renderTicker() {
  const t = $('#ticker');
  const end = engine.end !== null ? engine.end : state.lines.length - 1;
  const html = [];
  for (let i = engine.idx; i <= Math.min(end, engine.idx + 8); i++) {
    const line = state.lines[i];
    if (!line) continue;
    if (settings.onlyMine && !line.is_mine && line.kind !== 'direction') continue;
    if (line.kind === 'direction') {
      html.push(`<div class="ticker-line direction"><span class="who">direction</span>${esc(line.text)}</div>`);
    } else if (line.is_mine) {
      html.push(`<div class="ticker-line ${i === engine.idx ? 'current gap' : 'mine gap'}"><span class="who">${esc(line.character)} — YOUR LINE (silence)</span>${esc(line.text)}</div>`);
    } else {
      html.push(`<div class="ticker-line ${i === engine.idx ? 'current' : ''}"><span class="who">${esc(line.character)}</span>${esc(line.text)}</div>`);
    }
  }
  t.innerHTML = html.join('') || '<p class="hint">Nothing in range.</p>';
  $('#rehearseStatus').textContent = engine.running
    ? `Line ${engine.idx + 1} of ${end + 1} · loop: ${settings.loop ? 'on' : 'off'}`
    : $('#rehearseStatus').textContent;
}

/* ---------------- script view / editor ---------------- */
function renderScriptView() {
  const out = [];
  let lastScene = null;
  const sceneById = Object.fromEntries(state.scenes.map(s => [s.id, s]));
  state.lines.forEach((line, idx) => {
    if (settings.onlyMine && !line.is_mine && line.kind !== 'direction') return;
    if (line.scene_id !== lastScene) {
      out.push(`<h3 class="scene-head">${esc(sceneById[line.scene_id]?.title || 'Scene')}</h3>`);
      lastScene = line.scene_id;
    }
    if (line.kind === 'direction') {
      out.push(`<div class="line-row direction" data-idx="${idx}"><div class="line-text">${esc(line.text)}</div><div class="line-controls"><button data-edit="${idx}">✎</button></div></div>`);
      return;
    }
    const lvl = line.level || 0;
    let text = line.text;
    if (settings.progressive && line.is_mine) {
      if (lvl >= 5) text = '🎭 ???';
      else if (lvl >= 4) text = (line.text[0] || '') + '…';
      else if (lvl >= 3) text = line.text.split(/\s+/)[0] + '…';
    }
    const badge = line.is_mine
      ? `<span class="badge L${lvl}">L${lvl}</span>${isDue(line) ? '<span class="badge due">due</span>' : ''}`
      : '';
    const recBtn = line.recording_path
      ? `<button data-play="${idx}" title="Play your recording">▶</button>` +
        `<button data-replace="${idx}" title="Re-record over this take">↻</button>` +
        `<button data-delete-rec="${idx}" title="Delete this recording">✕</button>`
      : (isSecure() ? `<button data-record="${idx}" title="Record this line">🎤</button>` : '');
    out.push(`<div class="line-row ${line.is_mine ? 'mine' : ''}" data-idx="${idx}">
      <div class="line-char">${esc(line.character || '?')}</div>
      <div class="line-text">${esc(text)}</div>
      ${badge}
      <div class="line-controls">
        <button data-mine="${idx}">${line.is_mine ? '✓ me' : 'set me'}</button>
        ${recBtn}
        <button data-edit="${idx}">✎</button>
      </div>
    </div>`);
  });
  const view = $('#scriptView');
  view.innerHTML = out.join('') || '<p class="hint">No lines yet — import a script.</p>';
  wireScriptView(view);
}

function isSecure() {
  return window.isSecureContext || ['localhost', '127.0.0.1'].includes(location.hostname);
}

function isDue(line) {
  if (!line.is_mine) return false;
  if ((line.level || 0) >= 5) return false;
  return !line.due_at || new Date(line.due_at) <= new Date();
}

function wireScriptView(root) {
  $$('[data-edit]', root).forEach(btn => btn.addEventListener('click', () => openEditor(+btn.dataset.idx, btn)));
  $$('[data-mine]', root).forEach(btn => btn.addEventListener('click', async () => {
    const line = state.lines[+btn.dataset.mine];
    await api(`/lines/${line.id}`, {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ is_mine: !line.is_mine }),
    });
    await reloadScript();
  }));
  // Proper handlers below (single loop to avoid confusion)
  $$('[data-record]', root).forEach(btn => btn.addEventListener('click', () => recordLine(+btn.dataset.record, btn)));
  $$('[data-play]', root).forEach(btn => btn.addEventListener('click', () => {
    const line = state.lines[+btn.dataset.play];
    new Audio(`/api/lines/${line.id}/audio?v=${encodeURIComponent(line.recording_path || "")}`).play();
  }));
  $$('[data-replace]', root).forEach(btn => btn.addEventListener('click', () => recordLine(+btn.dataset.replace, btn)));
  $$('[data-delete-rec]', root).forEach(btn => btn.addEventListener('click', () => deleteRecording(+btn.dataset.deleteRec, btn)));
}

function openEditor(idx, btn) {
  const row = btn.closest('.line-row');
  const line = state.lines[idx];
  const area = document.createElement('div');
  area.className = 'edit-area';
  area.innerHTML = `
    <textarea>${esc(line.text)}</textarea>
    <div class="edit-row">
      <input type="text" value="${esc(line.character)}" placeholder="character">
      <input type="number" min="1" max="60" value="${line.gap_seconds ?? autoGap(line)}" title="gap seconds">
      <label class="chk"><input type="checkbox" ${line.is_mine ? 'checked' : ''}> this is my line</label>
      <button class="action" data-save>Save</button>
      <button data-cancel>Cancel</button>
    </div>`;
  row.querySelector('.line-text').replaceWith(area);
  area.querySelector('[data-save]').addEventListener('click', async () => {
    const payload = {
      text: area.querySelector('textarea').value,
      character: area.querySelector('input[type=text]').value,
      gap_seconds: parseFloat(area.querySelector('input[type=number]').value) || null,
      is_mine: area.querySelector('[type=checkbox]').checked,
    };
    await api(`/lines/${line.id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
    await reloadScript();
  });
  area.querySelector('[data-cancel]').addEventListener('click', renderScriptView);
}

async function recordLine(idx, btn) {
  const line = state.lines[idx];
  if (!navigator.mediaDevices) { alert('Mic not available in this browser'); return; }
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (e) {
    alert('Microphone access denied or unavailable.');
    return;
  }
  const rec = new MediaRecorder(stream);
  const chunks = [];
  rec.ondataavailable = e => chunks.push(e.data);
  rec.onstop = async () => {
    const blob = new Blob(chunks, { type: 'audio/webm' });
    const fd = new FormData();
    fd.append('file', blob, `line_${line.id}.webm`);
    await fetch(`/api/lines/${line.id}/record`, { method: 'POST', body: fd });
    stream.getTracks().forEach(t => t.stop());
    await reloadScript();
  };
  btn.textContent = '⏺ recording… click to stop';
  btn.classList.add('recording');
  btn.onclick = () => rec.stop();
  rec.start();
}

async function deleteRecording(idx, btn) {
  const line = state.lines[idx];
  if (!confirm('Delete this recording? The line will fall back to its TTS voice.')) return;
  btn.disabled = true;
  try {
    await api(`/lines/${line.id}/recording`, { method: 'DELETE' });
    await reloadScript();
  } catch (e) {
    btn.disabled = false;
    alert('Could not delete the recording: ' + e.message);
  }
}

/* ---------------- sidebar ---------------- */
function renderSidebar() {
  const sceneById = Object.fromEntries(state.scenes.map(s => [s.id, s]));
  const perScene = {};
  state.lines.forEach(l => {
    const s = perScene[l.scene_id] = perScene[l.scene_id] || { mine: 0, solid: 0 };
    if (l.is_mine) { s.mine++; if ((l.level || 0) >= 3) s.solid++; }
  });
  $('#sceneList').innerHTML = state.scenes.map(s => {
    const p = perScene[s.id] || { mine: 0, solid: 0 };
    const pct = p.mine ? Math.round(100 * p.solid / p.mine) : 0;
    return `<div class="scene-item ${state.selectedScene === s.id ? 'selected' : ''}" data-scene="${s.id}">
      <div class="scene-title">${esc(s.title)}</div>
      <div class="scene-meta">${p.mine} of my lines · ${pct}% solid</div>
      <div class="pbar"><span style="width:${pct}%"></span></div>
    </div>`;
  }).join('');
  $$('#sceneList .scene-item').forEach(el => el.addEventListener('click', () => {
    state.selectedScene = +el.dataset.scene;
    $('#rangeSelect').value = 'scene';
    setRange('scene', state.selectedScene);
    renderSidebar();
    if (typeof renderBuilder === 'function') renderBuilder();
    $('#quizSceneSelect').value = state.selectedScene;
  }));
  const me = Object.entries(state.characters).filter(([n, c]) => c.is_me).map(([n]) => n);
  $('#roleChip').textContent = me.length ? `You are: ${me.join(', ')}` : 'Pick your role in Settings';
}

/* ---------------- quiz ---------------- */
function normalize(s) {
  return s.toLowerCase().replace(/[^a-z0-9' ]/g, '').replace(/\s+/g, ' ').trim();
}
function levenshtein(a, b) {
  const m = a.length, n = b.length;
  if (!m) return n;
  let prev = Array.from({ length: n + 1 }, (_, j) => j);
  for (let i = 1; i <= m; i++) {
    const cur = [i];
    for (let j = 1; j <= n; j++) {
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    }
    prev = cur;
  }
  return prev[n];
}
function similarity(a, b) {
  return 1 - levenshtein(a, b) / Math.max(a.length, b.length, 1);
}

function buildQuiz() {
  const sceneId = +$('#quizSceneSelect').value;
  const inScene = state.lines.filter(l => l.scene_id === sceneId);
  quiz.queue = []; quiz.i = 0; quiz.correct = 0; quiz.total = 0;
  inScene.forEach((l, i) => {
    if (l.kind === 'dialogue' && l.is_mine) {
      const cue = inScene.slice(0, i).reverse().find(x => x.kind === 'dialogue' && !x.is_mine);
      quiz.queue.push({ line: l, cue });
    }
  });
  if (!quiz.queue.length) {
    $('#quizCard').innerHTML = '<p class="hint">No lines assigned to you in this scene.</p>';
    return;
  }
  showQuizCard();
}

function showQuizCard() {
  const q = quiz.queue[quiz.i];
  if (!q) {
    $('#quizCard').innerHTML = `<p class="feedback right">Quiz complete: ${quiz.correct}/${quiz.total} correct.</p>`;
    return;
  }
  $('#quizCard').innerHTML = `
    <div class="cue-box"><em>Cue (${esc(q.cue ? q.cue.character : 'the scene')}):</em><br>${esc(q.cue ? q.cue.text : '')}</div>
    <textarea id="quizAnswer" placeholder="Type your line from memory…"></textarea>
    <button class="action" id="quizCheckBtn">Check my line</button>
    <button class="action ghost" id="quizHintBtn">💡 Context hint</button>
    <div class="feedback" id="quizFeedback"></div>`;
  $('#quizHintBtn').addEventListener('click', async () => {
    $('#quizHintBtn').textContent = 'Thinking…';
    const d = await api(`/api/ai/context/${q.line.id}`, { method: 'POST' });
    const aid = d.aid;
    $('#quizHintBtn').textContent = '💡 Context hint';
    if (aid) {
      $('#quizFeedback').innerHTML = `<strong>${esc(aid.meaning || '')}</strong><br>
        Beat: ${esc(aid.beat || '')} · Memory hook: <em>${esc(aid.mnemonic || '')}</em>`;
    } else {
      $('#quizFeedback').innerHTML = 'AI hint unavailable right now.';
    }
  });
  $('#quizCheckBtn').addEventListener('click', async () => {
    const typed = normalize($('#quizAnswer').value);
    const target = normalize(q.line.text);
    const sim = similarity(typed, target);
    const right = sim >= 0.85;
    quiz.total++; if (right) quiz.correct++;
    $('#quizScore').textContent = `${quiz.correct}/${quiz.total} correct`;
    await api(`/lines/${q.line.id}/review`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ result: right ? 'got_it' : 'again' }),
    });
    $('#quizFeedback').className = 'feedback ' + (right ? 'right' : 'wrong');
    $('#quizFeedback').innerHTML = right
      ? `✓ nailed it (${Math.round(sim * 100)}% match). Level up!`
      : `✗ off by ${Math.round((1 - sim) * 100)}%. The line is: <strong>${esc(q.line.text)}</strong>`;
    quiz.i++;
    setTimeout(showQuizCard, right ? 700 : 2200);
  });
}

/* ---------------- flashcards ---------------- */
async function renderCards() {
  const due = await api(`/scripts/${state.scriptId}/due`);
  if (!due.length) {
    $('#cardArea').innerHTML = '<p class="hint">Nothing due right now — everything is on schedule. 🎉</p>';
    return;
  }
  let i = 0;
  const show = () => {
    const d = due[i];
    const idx = state.lines.findIndex(l => l.id === d.id);
    const cue = idx > 0 ? [...state.lines.slice(0, idx)].reverse().find(x => x.kind === 'dialogue' && !x.is_mine) : null;
    $('#cardArea').innerHTML = `
      <div class="cue-box"><em>Cue (${esc(cue ? cue.character : 'start')}):</em><br>${esc(cue ? cue.text : '')}</div>
      <p class="hint">Card ${i + 1} of ${due.length} · mastery L${d.level || 0}</p>
      <button class="action" id="revealBtn">Reveal my line</button>
      <div id="cardAnswer" style="display:none">
        <p style="font-size:16px">${esc(d.text)}</p>
        <button class="action" data-result="got_it">Got it ✓</button>
        <button class="action" data-result="again" style="background:var(--danger);color:#fff">Again ✗</button>
      </div>`;
    $('#revealBtn').addEventListener('click', () => $('#cardAnswer').style.display = 'block');
    $$('#cardAnswer [data-result]').forEach(b => b.addEventListener('click', async () => {
      await api(`/lines/${d.id}/review`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ result: b.dataset.result }),
      });
      i++; show();
    }));
  };
  show();
}

/* ---------------- progress ---------------- */
async function renderProgress() {
  const s = await api(`/scripts/${state.scriptId}/stats`);
  const levelChips = Object.entries(s.levels).map(([lvl, n]) =>
    `<div>Level ${lvl}: <strong>${n}</strong></div>`).join('');
  const scenes = s.per_scene.map(sc => {
    const pct = sc.mine ? Math.round(100 * sc.solid / sc.mine) : 0;
    return `<div class="stat-card"><div class="label">${esc(sc.title)}</div>
      <div class="pbar"><span style="width:${pct}%"></span></div>
      <div class="label">${sc.mine} of my lines solid (${pct}%)</div></div>`;
  }).join('');
  $('#progressArea').innerHTML = `
    <div class="stat-grid">
      <div class="stat-card"><div class="num">${s.my_lines}</div><div class="label">your lines</div></div>
      <div class="stat-card"><div class="num">${s.mastered}</div><div class="label">mastered (L4+)</div></div>
      <div class="stat-card"><div class="num">${s.due_now}</div><div class="label">due for review now</div></div>
      <div class="stat-card"><div class="num">${s.sessions}</div><div class="label">rehearsal sessions · last: ${s.last_session ? new Date(s.last_session).toLocaleString() : '—'}</div></div>
    </div>
    <div class="level-bar">${levelChips}</div>
    <div class="stat-grid" style="margin-top:14px">${scenes}</div>`;
}

/* ---------------- characters & settings ---------------- */
function renderCharacterTable() {
  const gl = { male: '♂', female: '♀', any: '○' };
  const isJunk = (name) => /[,]/.test(name) || name.split(/\s+/).length > 3 || /&/.test(name);
  const rows = state.scenes.length ? Object.entries(state.characters).map(([name, cfg]) => {
    const voiceOpts = voices.map(v => `<option value="${esc(v.name)}" ${cfg.voice === v.name ? 'selected' : ''}>${esc(v.name)} (${esc(v.lang)})</option>`).join('');
    const serverOpts = piperVoices.map(v => `<option value="${esc(v.name)}" ${(cfg.server_voice || defaultServerVoice(name)) === v.name ? 'selected' : ''}>⚡ ${esc(v.name)} ${gl[v.gender] || ''}</option>`).join('');
    const genderOpts = ['any', 'female', 'male'].map(g => `<option value="${g}" ${(cfg.gender || 'any') === g ? 'selected' : ''}>${g}</option>`).join('');
    return `<div class="char-row" data-char="${esc(name)}">
      <div><strong>${esc(name)}</strong>${isJunk(name) ? ' <span class="junk-flag" title="Looks like a mis-parsed line, not a person — rename, merge, or delete">⚠</span>' : ''}</div>
      <label class="chk"><input type="checkbox" ${cfg.is_me ? 'checked' : ''} data-me> me</label>
      <select data-gender title="Voice gender for this character">${genderOpts}</select>
      ${serverOpts ? `<select data-server title="Server voice (Piper neural)">${serverOpts}</select>` : ''}
      <select data-voice title="Browser fallback voice">${voiceOpts}</select>
      <input type="range" min="0.5" max="2" step="0.1" value="${cfg.pitch ?? 1}" data-pitch title="pitch (browser voices only)">
      <input type="range" min="0.5" max="1.8" step="0.1" value="${cfg.rate ?? 1}" data-rate title="speed">
      <button data-save>Save voice</button>
      <button data-rename title="Rename — type an existing name to merge into it">✎</button>
      <button data-del title="Delete this character (its lines become unassigned)">✕</button>
    </div>`;
  }).join('') : '<p class="hint">No characters yet.</p>';
  $('#characterTable').innerHTML = rows;
  $$('#characterTable .char-row').forEach(row => {
    const save = async () => {
      const name = row.dataset.char;
      const cfg = state.characters[name] || {};
      const svSel = row.querySelector('[data-server]');
      const auto = cfg.server_voice || defaultServerVoice(name);
      const manualVoice = svSel && svSel.value && svSel.value !== auto ? svSel.value : null;
      await api(`/characters/${state.scriptId}/${encodeURIComponent(name)}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          voice: row.querySelector('[data-voice]').value || null,
          server_voice: manualVoice,
          gender: row.querySelector('[data-gender]') ? row.querySelector('[data-gender]').value : null,
          pitch: parseFloat(row.querySelector('[data-pitch]').value),
          rate: parseFloat(row.querySelector('[data-rate]').value),
          is_me: row.querySelector('[data-me]').checked,
        }),
      });
      await reloadScript();
    };
    row.querySelector('[data-save]').addEventListener('click', save);
    const gsel = row.querySelector('[data-gender]');
    if (gsel) gsel.addEventListener('change', save);
    row.querySelector('[data-del]').addEventListener('click', async () => {
      const name = row.dataset.char;
      if (!confirm(`Delete character "${name}"? Its lines become unassigned ("?") so you can re-attribute them.`)) return;
      await api(`/characters/${state.scriptId}/${encodeURIComponent(name)}`, { method: 'DELETE' });
      await reloadScript();
    });
    row.querySelector('[data-rename]').addEventListener('click', async () => {
      const name = row.dataset.char;
      const nn = prompt(`Rename "${name}" — enter an existing character name to merge into it:`);
      if (!nn || nn.trim().toUpperCase() === name.toUpperCase()) return;
      await api(`/characters/${state.scriptId}/${encodeURIComponent(name)}/rename`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ new_name: nn.trim() }),
      });
      await reloadScript();
    });
  });
}

async function loadRemoteVoices() {
  const q = ($('#voiceSearch') && $('#voiceSearch').value) || '';
  $('#remoteVoices').innerHTML = '<p class="hint">Loading catalog…</p>';
  try {
    const d = await api(`/voices/remote?query=${encodeURIComponent(q)}&limit=150`);
    const gl = { male: '♂', female: '♀', any: '○' };
    $('#remoteVoices').innerHTML = d.voices.map(v => `<div class="remote-voice">
      <span>${gl[v.gender] || '○'} <strong>${esc(v.name)}</strong> <small>${esc(v.quality)}</small>${v.installed ? ' <small>✓ installed</small>' : ''}</span>
      ${v.installed ? '' : `<button data-dl="${esc(v.name)}">Download</button>`}</div>`).join('') || '<p class="hint">No matches.</p>';
    $$('#remoteVoices [data-dl]').forEach(b => b.addEventListener('click', async () => {
      b.textContent = 'Downloading…'; b.disabled = true;
      try {
        await api('/voices/download', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: b.dataset.dl }) });
        b.textContent = '✓ installed';
        await refreshVoices();
        renderCharacterTable();
      } catch (e) { b.textContent = 'failed'; b.disabled = false; alert(e.message); }
    }));
  } catch (e) {
    $('#remoteVoices').innerHTML = `<p class="hint">${esc(e.message)}</p>`;
  }
}

/* ---------------- imports / scripts ---------------- */
const selectedScriptKey = 'linelearner.selectedScriptId';
function rememberScript(id) {
  try {
    if (id == null) localStorage.removeItem(selectedScriptKey);
    else localStorage.setItem(selectedScriptKey, String(id));
  } catch (_) { /* Storage may be unavailable in private browsing. */ }
}
function rememberedScript() {
  try { return localStorage.getItem(selectedScriptKey); } catch (_) { return null; }
}

async function reloadScripts() {
  state.scripts = await api('/scripts');
  $('#scriptSelect').innerHTML = state.scripts.map(s =>
    `<option value="${s.id}" ${s.id === state.scriptId ? 'selected' : ''}>${esc(s.title)} (${s.line_count} lines)</option>`).join('');
}

async function reloadScript() {
  const d = await api(`/scripts/${state.scriptId}`);
  state.script = d.script; state.scenes = d.scenes;
  state.characters = Object.fromEntries(d.characters.map(c => [c.name, c]));
  state.lines = d.lines;
  if (!state.scenes.some(s => s.id === state.selectedScene)) state.selectedScene = state.scenes[0]?.id ?? null;
  engine.idx = Math.max(0, Math.min(engine.idx, state.lines.length - 1));
  if ($('#rangeSelect').value === 'all') engine.end = state.lines.length - 1;
  else if ($('#rangeSelect').value === 'scene') setRange('scene', state.selectedScene);
  else if (engine.end !== null) engine.end = Math.min(engine.end, state.lines.length - 1);
  renderSidebar(); renderScriptView(); renderCharacterTable(); renderTicker();
  renderSetupStats();
  if (typeof renderBuilder === 'function') renderBuilder();
}

function renderSetupStats() {
  const chars = Object.entries(state.characters);
  const mine = chars.filter(([n, c]) => c.is_me).map(([n]) => n);
  const unmarked = chars.filter(([n, c]) => !c.is_me && !c.server_voice && !c.voice);
  $('#setupStats').innerHTML = mine.length
    ? `You are <strong>${esc(mine.join(', '))}</strong>. ${chars.length - mine.length} other characters got voices auto-distributed from the pool — set a gender on any character to steer its voice. Scenes: ${state.scenes.length}, lines: ${state.lines.length}.`
    : `Detected ${chars.length} characters. Go to <em>Characters &amp; Settings</em>, check "me" next to your role — every other character gets a voice automatically, balanced across the pool. Setup is 3 clicks.`;
}

async function runAiCheck() {
  const btn = $('#aiCheckBtn');
  btn.textContent = 'AI is reading the script…';
  const d = await api(`/api/ai/analyze/${state.scriptId}`, { method: 'POST' });
  btn.textContent = 'Run AI script check';
  const res = $('#aiCheckResult');
  if (!d.ok) {
    res.innerHTML = '<p class="hint">AI check unavailable right now (offline or LLM unreachable). The script still works — just eyeball the character list in Settings.</p>';
    return;
  }
  const s = d.suggestions;
  let html = '';
  if (s.cast_notes) html += `<p class="hint">${esc(s.cast_notes)}</p>`;
  if (s.suspicious && s.suspicious.length) {
    html += '<ul class="suspect-list">' + s.suspicious.map(x => {
      const line = state.lines[x.index];
      return `<li><span>${esc(line ? (line.character || '?') + ': ' + line.text.slice(0, 80) : '?')}</span> — <em>${esc(x.why)}</em></li>`;
    }).join('') + '</ul>';
  }
  res.innerHTML = html || '<p class="hint">Parse looks clean. ✅</p>';
}

async function handleImport(e) {
  e.preventDefault();
  const title = $('#importTitle').value || 'Untitled script';
  const me = $('#importMe').value || null;
  const cast = $('#importCast').value || '';
  const file = $('#importFile').files[0];
  let sid;
  if (file) {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('title', title); fd.append('me', me); fd.append('cast', cast);
    sid = (await fetch('/api/scripts/import', { method: 'POST', body: fd }).then(r => r.json())).id;
  } else {
    const text = $('#importText').value;
    if (!text) { alert('Paste a script or upload a file.'); return; }
    sid = (await api('/scripts', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title, text, cast: cast ? cast.split(',') : null, me }),
    })).id;
  }
  state.scriptId = sid;
  state.selectedScene = null;
  rememberScript(sid);
  await reloadScripts();
  await reloadScript();
  setRange('all');
  alert('Script imported! Assign any mis-parsed lines via the ✎ editor.');
}

/* ---------------- boot ---------------- */
function switchTab(tab) {
  $$('.tab').forEach(t => t.classList.toggle('active', t.id === 'tab-' + tab));
  $$('.tab-btn').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
  if (tab === 'builder' && typeof renderBuilder === 'function') renderBuilder();
  if (tab === 'progress') renderProgress();
  if (tab === 'cards') renderCards();
  if (tab === 'quiz') {
    $('#quizSceneSelect').innerHTML = state.scenes.map(s => `<option value="${s.id}" ${s.id === state.selectedScene ? 'selected' : ''}>${esc(s.title)}</option>`).join('');
  }
}

document.addEventListener('keydown', (e) => {
  const typing = ['TEXTAREA', 'INPUT', 'SELECT'].includes(document.activeElement.tagName);
  if (typing) return;
  if (e.key === ' ') { e.preventDefault(); togglePlay(); }
  else if (e.key.toLowerCase() === 'p') promptLine();
  else if (e.key.toLowerCase() === 'n') shift(1);
  else if (e.key.toLowerCase() === 'b') shift(-1);
});

async function boot() {
  await reloadScripts();
  if (state.scripts.length) {
    state.scriptId = (state.scripts.find(s => String(s.id) === rememberedScript()) || state.scripts[0]).id;
    $('#scriptSelect').value = String(state.scriptId);
    rememberScript(state.scriptId);
    await reloadScript();
    setRange('all');
  }
  $$('.tab-btn').forEach(b => b.addEventListener('click', () => switchTab(b.dataset.tab)));
  $('#playBtn').addEventListener('click', togglePlay);
  $('#backBtn').addEventListener('click', () => shift(-1));
  $('#back10Btn').addEventListener('click', () => shift(-10));
  $('#nextBtn').addEventListener('click', () => shift(1));
  $('#promptBtn').addEventListener('click', promptLine);
  $('#rangeSelect').addEventListener('change', (e) => setRange(e.target.value, state.selectedScene));
  $('#loopChk').addEventListener('change', e => settings.loop = e.target.checked);
  $('#gapInput').addEventListener('change', e => settings.gapDefault = parseFloat(e.target.value) || 4);
  $('#confirmChk').addEventListener('change', e => settings.confirm = e.target.checked);
  $('#directionsChk').addEventListener('change', e => settings.readDirections = e.target.checked);
  $('#onlyMineFilter').addEventListener('change', e => { settings.onlyMine = e.target.checked; renderScriptView(); renderTicker(); });
  $('#progressiveReveal').addEventListener('change', e => { settings.progressive = e.target.checked; renderScriptView(); });
  $('#importForm').addEventListener('submit', handleImport);
  $('#voiceCatalog').addEventListener('click', loadRemoteVoices);
  $('#voiceSearch').addEventListener('keydown', (e) => { if (e.key === 'Enter') loadRemoteVoices(); });
  $('#aiCheckBtn').addEventListener('click', runAiCheck);
  $('#quizStartBtn').addEventListener('click', buildQuiz);
  $('#scriptSelect').addEventListener('change', async (e) => {
    state.scriptId = +e.target.value;
    state.selectedScene = null;
    rememberScript(state.scriptId);
    pauseEngine();
    await reloadScript();
    setRange('all');
  });
  $('#exportBtn').addEventListener('click', async () => {
    const d = await api(`/scripts/${state.scriptId}/export`);
    const blob = new Blob([JSON.stringify(d, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = (state.script.title || 'script') + '.json';
    a.click();
  });
  $('#deleteBtn').addEventListener('click', async () => {
    if (!confirm('Delete this script and all its progress?')) return;
    await api(`/scripts/${state.scriptId}`, { method: 'DELETE' });
    state.scriptId = null;
    await reloadScripts();
    state.selectedScene = null;
    if (state.scripts.length) {
      state.scriptId = state.scripts[0].id;
      rememberScript(state.scriptId);
      await reloadScript();
      setRange('all');
    } else {
      rememberScript(null);
      state.script = null; state.scenes = []; state.characters = {}; state.lines = [];
      renderSidebar(); renderScriptView(); renderCharacterTable(); renderTicker(); renderSetupStats();
      if (typeof renderBuilder === 'function') renderBuilder();
    }
  });
}

boot().catch(err => {
  document.body.innerHTML = `<p class="hint">Startup error: ${esc(err.message)}</p>`;
});
