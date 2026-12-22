import {
  compareLine,
  detectCommand,
  stripDirections,
  promptText,
  thinkMs,
  lineEndHeard,
} from "./partner.mjs";
const $ = (id) => document.getElementById(id);
import { rolesFor } from "./roles.mjs?v=cast2";
let roles;
const form = $("answerForm");
let data,
  steps = [],
  pos = 0,
  mode = "Read",
  running = false,
  waiting = false,
  generation = 0,
  request = 0;
let clip,
  stream,
  context,
  wake,
  testing = false,
  hints = 0,
  history = [],
  partial = "",
  timer;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function choices(el, pairs, value) {
  el.replaceChildren(...pairs.map(([key, label]) => new Option(label, key)));
  if ([...el.options].some((o) => o.value === String(value))) el.value = value;
}
async function get(path) {
  const res = await fetch("/api/" + path);
  if (res.status === 401) location.replace("/login");
  if (!res.ok) throw Error("Could not load " + path);
  return res.json();
}
async function load() {
  stop();
  const id = ++request;
  const next = await get("scripts/" + $("show").value);
  if (id !== request) return;
  const resolved = await rolesFor(next);
  if (id !== request) return;
  roles = resolved;
  data = next;
  if (!data.guest) import("./music-link.mjs").then(({musicLink}) => musicLink($("show").value)).catch(() => {});
  $("ownerHome").hidden = !!data.guest;
  $("logout").hidden = $("password").hidden = !data.guest;
  $("show").parentElement.hidden = !!data.guest;
  const params = new URLSearchParams(location.search);
  const listening = params.has("listen");
  if (listening) mode = "Listen";
  choices(
    $("scene"),
    data.scenes.map((s) => [s.id, s.title]),
    new URLSearchParams(location.search).get("scene"),
  );
  choices(
    $("role"),
    [...roles.names.map(name => [name,name]), ["", "None — Listen"]],
    params.get("role") ?? (listening ? "" : data.characters.find(c => c.is_me)?.name),
  );
  const missing = data.lines.filter(l => l.kind === "dialogue" && !l.cast_audio && !l.recording_path);
  $("clipsOnly").checked = data.lines.some(l => l.cast_audio) &&
    missing.every(l => stripDirections(l.text) === stripDirections(l.text).toUpperCase());
  reset();
}
function reset() {
  const start = $("scene").value;
  stop();
  $("scene").value = start;
  const role = $("role").value;
  if (!role) mode = "Listen";
  const listen = mode === "Listen";
  document.querySelector("nav").hidden = !role;
  $("listenOptions").hidden = !listen;
  $("listenRole").textContent = listen && role
    ? "Your lines play aloud and are highlighted." : "";
  $("lineStyle").hidden = !role;
  $("hint").disabled = listen;
  pos = 0;
  history = [];
  $("results").replaceChildren();
  const url = new URL(location.href);
  url.searchParams.set("script", $("show").value);
  if ($("scene").value) url.searchParams.set("scene", $("scene").value);
  else url.searchParams.delete("scene");
  if (listen) url.searchParams.set("listen", "1");
  else url.searchParams.delete("listen");
  if (role) url.searchParams.set("role", role);
  else url.searchParams.delete("role");
  window.history.replaceState(null, "", url);
  $("openScenes").href = "/scenes.html?" + new URLSearchParams({script: $("show").value, scene: start, role});
  const sceneIds = data.scenes.map(s => s.id);
  const range = new Set(listen ? sceneIds.slice(sceneIds.indexOf(+start)) : [+start]);
  const lines = data.lines.filter(l => range.has(l.scene_id));
  const dialogue = lines.filter((l) => l.kind === "dialogue");
  const ready = dialogue.filter((l) => l.cast_audio);
  $("coverage").textContent = ready.length
    ? ready.length +
      " of " +
      dialogue.length +
      " turns have generated voices. Personal takes play first."
    : "Using recordings and speech synthesis.";
  const samples = new Map();
  for (const line of ready)
    if (!samples.has(line.character)) samples.set(line.character, line);
  $("samples").replaceChildren(
    ...Array.from(samples, ([name, line]) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = "▶ " + name;
      b.title = line.cast_voice;
      b.onclick = () => {
        stop();
        const a = (clip = new Audio(line.cast_audio));
        setClipSpeed(
          a,
          data.characters.find((c) => c.name === name)?.rate || 1,
        );
        a.play().catch(() => warn("Preview unavailable."));
      };
      return b;
    }),
  );
  steps = [];
  let actions = [],
    previous = null;
  for (const line of lines) {
    if (line.kind === "direction") {
      actions.push(line.text);
      continue;
    }
    if (listen) {
      if (!$("clipsOnly").checked || line.cast_audio || line.recording_path)
        steps.push({ line, mine: false, actions });
      actions = [];
      continue;
    }
    const mine = roles.has(line, role);
    if (mode === "Run" || mine) steps.push({ line, mine, previous, actions });
    previous = line;
    actions = [];
  }
  if (steps.length && actions.length) steps.at(-1).after = actions;
  document
    .querySelectorAll("[data-mode]")
    .forEach((b) => b.setAttribute("aria-pressed", b.dataset.mode === mode));
  draw();
}
function paint(el, who, text) {
  el.replaceChildren();
  if (!text) return;
  const tag = document.createElement("b");
  tag.textContent = who;
  el.append(tag, document.createTextNode(text));
}
function draw() {
  const step = steps[pos];
  if (mode === "Listen" && step && $("scene").value !== String(step.line.scene_id))
    $("scene").value = step.line.scene_id;
  $("go").textContent = running
    ? "Pause"
    : mode === "Read"
      ? "Listen"
      : "Start";
  $("status").textContent = !step
    ? steps.length
      ? mode === "Listen" ? "Show complete" : "Scene complete"
      : "No turns here"
    : waiting
      ? "Your turn"
      : running
        ? "Playing"
        : mode === "Read"
          ? "Study your cues"
          : "Ready";
  $("count").textContent =
    Math.min(pos + 1, steps.length) + " / " + steps.length;
  $("progress").max = steps.length || 1;
  $("progress").value = Math.min(pos + 1, steps.length);
  const highlighted = mode === "Listen" && !!$("role").value &&
    roles?.has(step?.line, $("role").value);
  $("line").classList.toggle("highlighted", highlighted);
  const cue = highlighted ? null : step?.mine ? step.previous : step?.line;
  paint($("cue"), cue?.character, cue?.text);
  $("action").textContent = step
    ? [
        ...step.actions,
        ...(step.mine && mode !== "Read"
          ? step.line.text.match(/\([^)]*\)/g) || []
          : []),
      ].join(" ")
    : steps.at(-1)?.after?.join(" ") || "";
  paint(
    $("line"),
    step?.line.character,
    highlighted ? step.line.text : step?.mine
      ? mode === "Read"
        ? step.line.text
        : hints
          ? promptText(stripDirections(step.line.text), hints)
          : "•••"
      : "",
  );
  form.hidden = !(waiting && mode === "Run" && $("response").value === "type");
  if (!form.hidden) $("typed").focus();
}
function release() {
  stream?.getTracks().forEach((t) => t.stop());
  stream = null;
  context?.close();
  context = null;
  testing = false;
  $("meter").value = 0;
  $("check").textContent = "Test microphone";
  wake?.release();
  wake = null;
}
function cancel() {
  generation++;
  waiting = false;
  clearTimeout(timer);
  partial = "";
  resetAudio();
  clip?.pause();
  clip = null;
  window.speechSynthesis?.cancel();
}
function stop() {
  cancel();
  running = false;
  hints = 0;
  release();
  draw();
}
function warn(msg) {
  $("note").textContent = msg;
}
function setClipSpeed(audio, rate) {
  audio.dataset.baseRate = String(rate);
  audio.preservesPitch = true;
  audio.playbackRate = rate * Number($("speed").value);
}
$("speed").onchange = () => {
  if (clip?.dataset.baseRate) setClipSpeed(clip, Number(clip.dataset.baseRate));
};
async function say(line, token) {
  if (!line || token !== generation) return;
  const text = stripDirections(line.text);
  if (!text) return;
  const character = data.characters.find((c) => c.name === line.character);
  const speed = +$("speed").value * (character?.rate || 1);
  const generated = $("voice").value === "auto" && line.cast_audio;
  const url = line.recording_path
    ? "/api/lines/" + line.id + "/audio"
    : generated
      ? line.cast_audio
      : character?.server_voice
        ? "/api/tts?" +
          new URLSearchParams({
            voice: character.server_voice,
            text,
            rate: speed,
          })
        : null;
  if (url && $("voice").value !== "device") {
    const audio = (clip = new Audio(url));
    if (line.recording_path || generated)
      setClipSpeed(audio, character?.rate || 1);
    try {
      if ($("output").value && audio.setSinkId)
        await audio.setSinkId($("output").value);
      if (token !== generation) return;
      await new Promise((ok, bad) => {
        audio.onended = ok;
        audio.onerror = bad;
        audio.onpause = ok;
        audio.play().catch(bad);
      });
      return;
    } catch {
      if (token !== generation) return;
      warn("Clip unavailable. Trying system speech.");
    }
  }
  if (!window.speechSynthesis) {
    warn("No system voice available. Use manual controls.");
    return;
  }
  const u = new SpeechSynthesisUtterance(text);
  u.rate = speed;
  u.pitch = character?.pitch || 1;
  u.voice =
    speechSynthesis.getVoices().find((v) => v.name === character?.voice) ||
    null;
  await new Promise((resolve) => {
    u.onend = resolve;
    u.onerror = () => {
      if (token === generation)
        warn("Device speech unavailable. Check your voice settings.");
      resolve();
    };
    speechSynthesis.speak(u);
  });
}
let blocks = [],
  silent = 0,
  voiced = false,
  pending = false;
function resetAudio() {
  blocks = [];
  silent = 0;
  voiced = false;
  pending = false;
}
function sample(block) {
  const rms =
    Math.sqrt(block.reduce((s, v) => s + v * v, 0) / block.length) / 32768;
  $("meter").value = Math.min(1, rms * 10);
  if (!waiting || mode !== "Run" || $("response").value !== "mic") return;
  if (blocks.length < 580) blocks.push(block);
  if (rms > 0.012) {
    voiced = true;
    silent = 0;
    clearTimeout(timer);
  } else silent += 50;
  if (!voiced && blocks.length > 5) blocks.shift();
  if (!pending && voiced && (silent >= 550 || blocks.length >= 560))
    transcribe();
}
async function transcribe() {
  const token = generation;
  const pcm = new Int16Array(blocks.length * 800);
  blocks.forEach((b, i) => pcm.set(b, i * 800));
  resetAudio();
  pending = true;
  try {
    const res = await fetch("/api/speech", {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body: pcm,
    });
    if (!res.ok) throw Error();
    const { text } = await res.json();
    if (token !== generation) return;
    pending = false;
    if (!text && partial && !voiced) {
      timer = setTimeout(() => answer(partial), +$("gap").value);
      return;
    }
    if (!text) {
      warn("Nothing recognized. Try again or tap Next.");
      return;
    }
    const cmd = detectCommand(text);
    if (cmd) return command(cmd);
    partial = (partial + " " + text).trim();
    const expected = steps[pos].line.text;
    const delay = lineEndHeard(expected, partial)
      ? 100
      : +$("gap").value + (expected.includes("(") ? 1200 : 0);
    if (!voiced) timer = setTimeout(() => answer(partial), delay);
  } catch {
    if (token !== generation) return;
    release();
    $("response").value = "manual";
    warn("Recognition unavailable. Tap Next to continue.");
  }
}
async function mic(token) {
  if (stream) return;
  const s = await navigator.mediaDevices.getUserMedia({
    audio: {
      echoCancellation: $("echo").checked,
      deviceId: $("input").value ? { exact: $("input").value } : undefined,
    },
  });
  if (token !== generation) {
    s.getTracks().forEach((t) => t.stop());
    return;
  }
  stream = s;
  const ctx = (context = new AudioContext({ sampleRate: 16000 }));
  await ctx.audioWorklet.addModule("mic.js");
  if (token !== generation) return;
  const node = new AudioWorkletNode(ctx, "capture");
  node.port.onmessage = (e) => {
    if (context === ctx) sample(e.data);
  };
  ctx.createMediaStreamSource(s).connect(node).connect(ctx.destination);
  await ctx.resume();
  const devices = await navigator.mediaDevices.enumerateDevices();
  if (token !== generation) return;
  for (const key of ["input", "output"])
    choices(
      $(key),
      [
        ["", "System default"],
        ...devices
          .filter((d) => d.kind === "audio" + key)
          .map((d) => [d.deviceId, d.label]),
      ],
      $(key).value,
    );
}
function answer(text) {
  if (!waiting) return;
  const expected = stripDirections(steps[pos].line.text);
  const result = compareLine(expected, text);
  history.push([
    result.match ? "Matched" : result.likelyMishearing ? "Check" : "Needs work",
    expected,
    text,
  ]);
  move(1);
}
function command(cmd) {
  if (cmd === "line") return hint();
  if (cmd === "pause") {
    stop();
    warn("Paused. Press Start or Space to resume.");
    return;
  }
  if (cmd === "repeat") return move(-1);
  if (cmd === "resume") return play();
}
async function play() {
  cancel();
  warn("");
  const token = generation,
    step = steps[pos];
  if (!step) {
    stop();
    $("results").replaceChildren(
      ...history.map(([grade, line, heard]) => {
        const p = document.createElement("p");
        p.textContent = grade + " · " + line + " — Heard “" + heard + "”";
        return p;
      }),
    );
    return;
  }
  running = true;
  draw();
  if (mode === "Run" && $("response").value === "mic" && !stream) {
    try {
      await mic(token);
    } catch {
      if (token !== generation) return;
      release();
      $("response").value = "manual";
      warn("Microphone unavailable. Use Next or check permission and HTTPS.");
    }
  }
  if (token !== generation) return;
  if (!wake && navigator.wakeLock)
    navigator.wakeLock
      .request("screen")
      .then((w) => {
        if (running && !wake) wake = w;
        else w.release();
      })
      .catch(() => {});
  if (mode !== "Run" && mode !== "Listen") await say(step.previous, token);
  if (token !== generation) return;
  if (mode === "Read") {
    await say(step.line, token);
    if (token === generation) stop();
    return;
  }
  if (!step.mine) await say(step.line, token);
  else {
    await sleep(180);
    if (token !== generation) return;
    waiting = true;
    draw();
    if (mode === "Run") return;
    await sleep(thinkMs(step.line.text));
    if (token !== generation) return;
    waiting = false;
    if ($("confirm").checked) await say(step.line, token);
  }
  if (token === generation) move(1);
}
async function hint() {
  const step = steps[pos];
  if (!step?.mine) return;
  cancel();
  const token = generation;
  hints++;
  draw();
  await say(
    {
      ...step.line,
      recording_path: null,
      cast_audio: hints >= 2 ? step.line.cast_audio : null,
      text: promptText(stripDirections(step.line.text), hints),
    },
    token,
  );
  if (token !== generation || !running) return;
  if (mode === "Run") {
    waiting = true;
    draw();
  } else if (mode === "Drill") {
    waiting = true;
    draw();
    timer = setTimeout(() => move(1), thinkMs(step.line.text));
  } else stop();
}
async function nextTurn() {
  if (mode === "Drill" && waiting && running) {
    cancel();
    const token = generation;
    await say(steps[pos].line, token);
    if (token !== generation) return;
  }
  move(1);
}
function move(delta) {
  cancel();
  hints = 0;
  pos = Math.max(0, Math.min(steps.length, pos + delta));
  if (running) play();
  else draw();
}
$("go").onclick = () => {
  if (running) return stop();
  if (testing) release();
  if (pos === steps.length) {
    pos = 0;
    history = [];
    $("results").replaceChildren();
  }
  play();
};
$("stop").onclick = stop;
$("hint").onclick = hint;
$("prev").onclick = () => move(-1);
$("next").onclick = nextTurn;
$("check").onclick = async () => {
  if (testing) {
    stop();
    warn("");
    return;
  }
  stop();
  testing = true;
  const token = generation;
  try {
    await mic(token);
    if (token === generation) {
      $("check").textContent = "End test";
      warn("Speak and watch the meter. No test audio is sent.");
    }
  } catch {
    if (token === generation) {
      stop();
      warn("Check microphone access and HTTPS.");
    }
  }
};
form.onsubmit = (e) => {
  e.preventDefault();
  const t = $("typed").value.trim();
  $("typed").value = "";
  if (t) {
    const c = detectCommand(t);
    if (c) command(c);
    else answer(t);
  }
};
$("show").onchange = () => load().catch((e) => warn(e.message));
$("clipsOnly").onchange = $("scene").onchange = reset;
$("role").onchange = () => {
  if (document.querySelector("nav").hidden && $("role").value) mode = "Read";
  reset();
};
for (const key of ["response", "input", "echo"]) $(key).onchange = stop;
document.querySelectorAll("[data-mode]").forEach(
  (b) =>
    (b.onclick = () => {
      mode = b.dataset.mode;
      reset();
    }),
);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") return stop();
  if (/INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) return;
  const key = { " ": "go", p: "hint", ArrowLeft: "prev", ArrowRight: "next" }[
    e.key
  ];
  if (key) {
    e.preventDefault();
    $(key).click();
  }
});
for (const id of ["lineSize", "lineWeight"]) {
  const control = $(id);
  const key = "studio." + id;
  try {
    const saved = localStorage.getItem(key);
    if ([...control.options].some(o => o.value === saved)) control.value = saved;
  } catch { /* Storage may be disabled in private browsing. */ }
  const apply = () => $("line").style.setProperty("--" + id, control.value);
  apply();
  control.onchange = () => {
    apply();
    try { localStorage.setItem(key, control.value); } catch { /* Session only. */ }
  };
}
window.addEventListener("pagehide", stop);
window.addEventListener("pageshow",e=>{if (e.persisted && data?.guest) location.reload();});
try {
  const shows = await get("scripts");
  choices(
    $("show"),
    shows.map((s) => [s.id, s.title]),
    new URLSearchParams(location.search).get("script"),
  );
  if (shows.length) await load();
  else warn("Import a script from Line Learner first.");
} catch (e) {
  warn(e.message);
}
