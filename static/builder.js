'use strict';

// The builder only sends explicit, per-item mutations; it never replaces a script.
const builder = { busy: false };
const builderNames = value => value.split(/[,\n]/).map(s => s.trim()).filter(Boolean);
const builderTitles = value => value.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
const builderOptions = (selected = '') => '<option value="">Choose a character</option>' +
  Object.keys(state.characters).map(name => `<option value="${esc(name)}" ${name === selected ? 'selected' : ''}>${esc(name)}</option>`).join('');

function renderBuilder() {
  const workspace = $('#builderWorkspace');
  workspace.hidden = !state.scriptId || !state.script;
  if (workspace.hidden) return;
  $('#builderTitle').textContent = `Editing: ${state.script.title}`;
  if (!state.scenes.some(s => s.id === state.selectedScene)) state.selectedScene = state.scenes[0]?.id ?? null;
  $('#builderScene').innerHTML = state.scenes.map(s => `<option value="${s.id}" ${s.id === state.selectedScene ? 'selected' : ''}>${esc(s.title)}</option>`).join('');
  const selected = state.scenes.find(s => s.id === state.selectedScene);
  $('#builderSceneHeading').textContent = selected ? `Editing scene: ${selected.title}` : 'No scene selected';
  const add = $('#builderAddLine');
  add.hidden = state.selectedScene == null;
  const oldCharacter = add.elements.character.value;
  add.elements.character.innerHTML = builderOptions(oldCharacter);
  const lines = state.lines.filter(line => line.scene_id === state.selectedScene);
  $('#builderLines').innerHTML = lines.map((line, i) => `
    <div class="builder-line" data-line="${line.id}">
      <div><strong>${esc(line.kind === 'direction' ? 'Stage direction' : line.character || 'Unassigned')}</strong><p>${esc(line.text)}</p></div>
      <div class="builder-controls">
        <button type="button" data-action="edit">Edit</button>
        <button type="button" data-action="up" ${i === 0 ? 'disabled' : ''} aria-label="Move line up">↑</button>
        <button type="button" data-action="down" ${i === lines.length - 1 ? 'disabled' : ''} aria-label="Move line down">↓</button>
        <button type="button" data-action="delete">Delete</button>
      </div>
    </div>`).join('') || `<p class="hint">${state.selectedScene == null ? 'Add a scene to start.' : 'No lines in this scene yet.'}</p>`;
}

async function builderAction(operation, success) {
  if (builder.busy) return false;
  builder.busy = true;
  const controls = $$('#tab-builder button, #scriptSelect');
  const disabled = controls.map(el => el.disabled);
  controls.forEach(el => el.disabled = true);
  $('#builderStatus').textContent = 'Saving…';
  try {
    await operation();
    $('#builderStatus').textContent = success;
    return true;
  } catch (error) {
    $('#builderStatus').textContent = `Could not save: ${error.message}. Your input has been retained. If the connection was interrupted, check the script before retrying.`;
    return false;
  } finally {
    controls.forEach((el, i) => el.disabled = disabled[i]);
    builder.busy = false;
  }
}
const builderPost = (path, body, method = 'POST') => api(path, {
  method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
});

$('#builderCreate').addEventListener('submit', async e => {
  e.preventDefault();
  const form = e.currentTarget;
  const title = form.elements.title.value.trim();
  if (!title) return;
  await builderAction(async () => {
    const result = await builderPost('/builder/scripts', { title, cast: builderNames(form.elements.cast.value), scenes: builderTitles(form.elements.scenes.value) });
    if (result.id == null) throw new Error('Server did not return a script ID');
    pauseEngine();
    state.scriptId = result.id; state.selectedScene = null;
    rememberScript(result.id);
    await reloadScripts(); await reloadScript(); setRange('all');
    form.reset();
  }, 'Script created.');
});

$('#builderCast').addEventListener('submit', async e => {
  e.preventDefault();
  const form = e.currentTarget, name = form.elements.name.value.trim();
  if (!name) return;
  await builderAction(async () => {
    await builderPost(`/builder/scripts/${state.scriptId}/characters`, { name });
    await reloadScript(); form.reset();
  }, 'Character added.');
});

$('#builderScenes').addEventListener('submit', async e => {
  e.preventDefault();
  const form = e.currentTarget, titles = builderTitles(form.elements.titles.value);
  if (!titles.length) return;
  await builderAction(async () => {
    await builderPost(`/builder/scripts/${state.scriptId}/scenes`, { titles });
    await reloadScript(); form.reset();
  }, 'Scenes added.');
});

$('#builderScene').addEventListener('change', e => {
  state.selectedScene = Number(e.target.value);
  $('#rangeSelect').value = 'scene';
  setRange('scene', state.selectedScene);
  renderSidebar(); renderBuilder();
  $('#quizSceneSelect').value = state.selectedScene;
});

$('#builderAddLine').addEventListener('submit', async e => {
  e.preventDefault();
  const form = e.currentTarget, kind = form.elements.kind.value;
  const character = form.elements.character.value, text = form.elements.text.value.trim();
  if (!text) return;
  if (kind === 'dialogue' && !character) { $('#builderStatus').textContent = 'Choose a character for dialogue.'; return; }
  await builderAction(async () => {
    await builderPost(`/builder/scenes/${state.selectedScene}/lines`, { character: kind === 'direction' ? '' : character, text, kind });
    await reloadScript(); form.elements.text.value = '';
  }, 'Line added.');
});

$('#builderLines').addEventListener('click', async e => {
  const button = e.target.closest('button[data-action]');
  if (!button || builder.busy) return;
  const row = button.closest('[data-line]');
  const line = state.lines.find(item => item.id === Number(row.dataset.line));
  if (!line) return;
  const action = button.dataset.action;
  if (action === 'edit') {
    row.innerHTML = `<form class="builder-edit"><label>Character <select name="character">${builderOptions(line.character)}</select></label><label>Text <textarea name="text" rows="3" required>${esc(line.text)}</textarea></label><button>Save</button> <button type="button" data-action="cancel">Cancel</button></form>`;
    row.querySelector('form').addEventListener('submit', async ev => {
      ev.preventDefault();
      const form = ev.currentTarget, text = form.elements.text.value.trim(), character = form.elements.character.value;
      if (!text) return;
      if (line.kind !== 'direction' && !character) { $('#builderStatus').textContent = 'Choose a character for dialogue.'; return; }
      await builderAction(async () => {
        await builderPost(`/lines/${line.id}`, { text, character: line.kind === 'direction' ? line.character : character }, 'PATCH');
        await reloadScript();
      }, 'Line saved.');
    });
  } else if (action === 'cancel') renderBuilder();
  else if (action === 'delete') {
    if (!confirm('Delete this line and its associated progress or recording? This cannot be undone.')) return;
    await builderAction(async () => { await api(`/builder/lines/${line.id}`, { method: 'DELETE' }); await reloadScript(); }, 'Line deleted.');
  } else if (action === 'up' || action === 'down') {
    await builderAction(async () => { await builderPost(`/builder/lines/${line.id}/move`, { direction: action }); await reloadScript(); }, 'Line moved.');
  }
});

renderBuilder();
