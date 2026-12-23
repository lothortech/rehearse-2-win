import { rolesFor } from "./roles.mjs?v=cast2";
let roles;
const $ = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
const player = new Audio();
let data, scenes = [], tracks = [], position = 0, playing = false, ticket = 0, request = 0;
let follow = true, active, guest = false, wake;
const spoken = l => l.text.replace(/\([^)]*\)/g, " ").trim();
const source = l => l.recording_path ? "/api/lines/" + l.id + "/audio" : l.cast_audio;
const role = () => $("role").value;
const isMine = l => roles.has(l,role());
function choices(id, pairs, wanted) {
  const el = $(id);
  el.replaceChildren(...pairs.map(([v,t]) => new Option(t, v)));
  if ([...el.options].some(o => o.value === String(wanted))) el.value = wanted;
}
async function get(path) {
  const res = await fetch("/api/" + path, {cache:"no-store"});
  if (res.status === 401) location.replace("/login");
  if (!res.ok) throw Error("Could not open this production. Please reload.");
  return res.json();
}
function fail(e) {
  stop();
  $("status").textContent = e.message;
}
function cancel() {
  ticket++;
  player.onended = player.onerror = null;
  player.pause();
  window.speechSynthesis?.cancel();
}
function stop() {
  cancel();
  playing = false;
  wake?.release();
  wake = null;
  $("play").textContent = "Play";
}
function setFollow(on) {
  follow = on;
  $("follow").textContent = on ? "Follow on" : "Follow off";
  $("follow").setAttribute("aria-pressed", String(on));
}
function focusTurn(force = false) {
  if (!active || !follow) return;
  const rect = active.getBoundingClientRect();
  if (force || rect.top < 130 || rect.bottom > innerHeight - 20)
    active.scrollIntoView({block:"start"});
}
function mark() {
  active?.removeAttribute("aria-current");
  active = tracks[position]?.node;
  active?.setAttribute("aria-current", "true");
  $("status").textContent = !tracks.length ? "No playable audio here" :
    !active ? "Scene complete" :
    (playing ? "Playing " : "Turn ") + (position + 1) + " / " + tracks.length;
  $("play").textContent = playing ? "Pause" : (active ? "Play" : "Replay");
  $("play").disabled = !tracks.length;
}
function render() {
  stop();
  position = 0;
  tracks = [];
  const id = +$("scene").value;
  const index = $("scene").selectedIndex;
  $("back").disabled = index <= 0;
  $("next").disabled = index < 0 || index >= scenes.length - 1;
  const url = new URL(location.href);
  url.search = new URLSearchParams({script:data.script.id,scene:id,role:role()});
  history.replaceState(null,"",url);
  $("home").href = "/studio.html?script=" + data.script.id + "&scene=" + id + (role() ? "&role=" + encodeURIComponent(role()) : "&listen=1");
  const lines = data.lines.filter(l => l.scene_id === id);
  const dialogue = lines.filter(l => l.kind === "dialogue");
  const selected = new Set();
  dialogue.forEach((l,i) => {
    if (!isMine(l)) return;
    if (i) selected.add(dialogue[i-1]);
    selected.add(l);
    if (!guest && dialogue[i+1]) selected.add(dialogue[i+1]);
  });
  const fragment = document.createDocumentFragment();
  let gap = false;
  for (const l of lines) {
    const hiddenTurn = role() && !selected.has(l);
    const inline = guest && l.kind === "dialogue" ? l.text.split(/(\([^()]*\))/g) : [l.text];
    if (hiddenTurn) {
      if (l.kind === "dialogue" && fragment.childElementCount) gap = true;
      if (!guest || (l.kind === "dialogue" && inline.length === 1)) continue;
    }
    if (gap) {
      const divider = document.createElement("div");
      divider.className = "gap";
      fragment.append(divider);
      gap = false;
    }
    if (l.kind !== "dialogue" || hiddenTurn) {
      const p = document.createElement("div");
      p.className = "direction";
      p.textContent = l.kind === "dialogue" ? inline.filter((_,i) => i % 2).join(" ") : l.text;
      fragment.append(p);
      continue;
    }
    const node = document.createElement("button");
    node.className = isMine(l) ? "turn mine" : "turn";
    const tag = document.createElement("b");
    tag.textContent = l.character;
    node.append(tag);
    inline.forEach((text,i) => {
      if (i % 2 === 0) return node.append(text);
      const direction = document.createElement("em");
      direction.className = "inline-direction";
      direction.textContent = text;
      node.append(direction);
    });
    fragment.append(node);
    if (!spoken(l) || (!source(l) && $("clips").checked)) {
      node.disabled = true;
      continue;
    }
    const offset = tracks.length;
    node.onclick = () => { position = offset; play(); };
    tracks.push({line:l,node});
  }
  $("pages").replaceChildren(fragment);
  $("help").textContent = !id ? "No scenes for this role." :
    (role() ? dialogue.filter(isMine).length + " turns for " + role() +
      (guest ? " with preceding cues and all stage directions. " : " with one line before and after. ") : "Full scene with stage directions. ") +
    "Tap a line to play from there.";
  mark();
}
function filterScenes(prefer) {
  const ids = new Set(data.lines.filter(isMine).map(l => l.scene_id));
  scenes = data.scenes.filter(s => !role() || ids.has(s.id));
  choices("scene", scenes.map(s => [s.id,s.title]), prefer);
  render();
}
function sceneBy(delta, resume = playing) {
  const i = $("scene").selectedIndex + delta;
  if (!scenes[i]) return;
  $("scene").selectedIndex = i;
  render();
  if (resume && tracks.length) play();
  else if (resume) finish();
  else $("pages").scrollIntoView({block:"start"});
}
function finish() {
  if ($("continue").checked && !$("next").disabled) return sceneBy(1,true);
  stop();
  mark();
}
function play() {
  cancel();
  const current = ticket;
  if (!tracks[position]) return finish();
  playing = true;
  if (!wake && navigator.wakeLock) navigator.wakeLock.request("screen").then(w => {
    if (playing && !wake) wake = w; else w.release();
  }).catch(()=>{});
  mark();
  focusTurn();
  const {line} = tracks[position];
  const done = () => {
    if (current !== ticket) return;
    position++;
    if (position < tracks.length) play(); else finish();
  };
  const error = async () => {
    if (current !== ticket) return;
    fail(Error("Audio unavailable. Press Play to retry or tap another line."));
    if (guest) await get("scripts").catch(()=>{});
  };
  if (source(line)) {
    player.src = source(line);
    player.playbackRate = +$("speed").value;
    player.onended = done;
    player.onerror = error;
    player.play().catch(error);
  } else if (window.speechSynthesis) {
    const u = new SpeechSynthesisUtterance(spoken(line));
    u.rate = +$("speed").value;
    u.onend = done;
    u.onerror = error;
    speechSynthesis.speak(u);
  } else error();
}
async function load(initial) {
  stop();
  const seq = ++request;
  const script = await get("scripts/" + $("show").value);
  if (seq !== request) return;
  const resolved = await rolesFor(script);
  if (seq !== request) return;
  data = script;
  if (!data.guest) import("./music-link.mjs").then(({musicLink}) => musicLink($("show").value)).catch(() => {});
  roles = resolved;
  guest = !!data.guest;
  $("pages").classList.toggle("guest", guest);
  $("logout").hidden = !guest;
  $("password").hidden = !guest;
  $("brand").hidden = guest;
  $("production").hidden = guest;
  const preferred = data.characters.find(c => c.is_me)?.name;
  choices("role", [["","All lines"],...roles.names.map(name=>[name,name])],
    initial ? params.get("role") ?? preferred : preferred);
  const dialogue = data.lines.filter(l => l.kind === "dialogue");
  $("clips").checked = dialogue.some(source) && dialogue.filter(l=>!source(l))
    .every(l => spoken(l) === spoken(l).toUpperCase());
  filterScenes(initial ? params.get("scene") : null);
}
$("play").onclick = () => {
  if (playing) { stop(); mark(); return; }
  if (position >= tracks.length) position = 0;
  play();
};
$("back").onclick = () => sceneBy(-1);
$("next").onclick = () => sceneBy(1);
$("scene").onchange = $("clips").onchange = render;
$("role").onchange = () => filterScenes($("scene").value);
$("show").onchange = () => load(false).catch(fail);
$("speed").onchange = () => { player.playbackRate = +$("speed").value; };
$("follow").onclick = () => { setFollow(!follow); focusTurn(true); };
for (const event of ["wheel","touchmove"]) addEventListener(event,()=>{
  if (playing && follow) setFollow(false);
},{passive:true});
for (const id of ["lineSize","lineWeight"]) {
  const el=$(id), key="studio."+id;
  try {
    const value = localStorage.getItem(key);
    if ([...el.options].some(o=>o.value===value)) el.value=value;
  } catch {}
  el.onchange = () => {
    $("pages").style.setProperty("--"+id,el.value);
    try {localStorage.setItem(key,el.value);} catch {}
  };
  el.onchange();
}
addEventListener("pagehide",stop);
addEventListener("pageshow",e=>{ if (guest && e.persisted) location.reload(); });
try {
  const shows=await get("scripts");
  choices("show", shows.map(s=>[s.id,s.title]),params.get("script"));
  if (shows.length) await load(true);
  else fail(Error("No productions available."));
} catch (e) { fail(e); }
