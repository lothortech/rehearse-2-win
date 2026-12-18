#!/usr/bin/env python3
"""Line Learner Web — learn and memorize your lines, over Tailscale.

Features
- Import scripts: paste text, or upload .txt/.md/.fountain/.pdf/.docx
- Automatic scene + character parsing, fully editable afterwards
- Pick your role; other characters get TTS voices (voice/pitch/rate per character)
- Rehearsal engine: others' lines spoken, YOUR lines left as silent gaps you fill,
  with an optional confirmation playback and a prompt button when you forget
- Optional per-line microphone recording (overrides TTS for that line)
- Quiz mode (type your line from the cue) and flashcards with spaced repetition
- Loop ranges, rewind, skip, gap length control (per line and global)
- Progress dashboard: mastery levels, due cards, per-scene progress, sessions

Run: uvicorn app:app --host 0.0.0.0 --port 8090
"""
import asyncio
import hashlib
import json
import os
import re
import sqlite3
import urllib.request
import wave
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, List

from fastapi import FastAPI, UploadFile, File, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

BASE = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("LINELEARNER_DB_PATH", BASE / "data" / "linelearner.db"))
UPLOAD_DIR = Path(os.environ.get("LINELEARNER_UPLOAD_DIR", BASE / "uploads"))
DEMO_FILE = BASE / "examples" / "the-last-lantern.md"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

# Leitner box intervals (days) for levels 1..5; level 0 means "review now"
INTERVALS = {1: 0.02, 2: 1, 3: 3, 4: 7, 5: 14}
MAX_LEVEL = 5


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS scripts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    source TEXT DEFAULT 'text',
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS scenes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    script_id INTEGER NOT NULL REFERENCES scripts(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    order_idx INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    script_id INTEGER NOT NULL REFERENCES scripts(id) ON DELETE CASCADE,
    scene_id INTEGER REFERENCES scenes(id) ON DELETE CASCADE,
    character TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'dialogue',   -- dialogue | direction
    order_idx INTEGER NOT NULL,
    is_mine INTEGER NOT NULL DEFAULT 0,
    gap_seconds REAL,
    recording_path TEXT
);
CREATE TABLE IF NOT EXISTS characters (
    script_id INTEGER NOT NULL REFERENCES scripts(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    is_me INTEGER NOT NULL DEFAULT 0,
    voice TEXT,
    pitch REAL NOT NULL DEFAULT 1.0,
    rate REAL NOT NULL DEFAULT 1.0,
    PRIMARY KEY (script_id, name)
);
CREATE TABLE IF NOT EXISTS progress (
    line_id INTEGER PRIMARY KEY REFERENCES lines(id) ON DELETE CASCADE,
    level INTEGER NOT NULL DEFAULT 0,
    reps INTEGER NOT NULL DEFAULT 0,
    lapses INTEGER NOT NULL DEFAULT 0,
    due_at TEXT,
    last_seen TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    script_id INTEGER NOT NULL REFERENCES scripts(id) ON DELETE CASCADE,
    lines_rehearsed INTEGER NOT NULL DEFAULT 0,
    started_at TEXT DEFAULT (datetime('now'))
);
"""


MIGRATIONS = (
    ("characters", "server_voice", "TEXT"),
    ("characters", "gender", "TEXT"),
    ("characters", "voice_manual", "INTEGER"),
    ("lines", "hint", "TEXT"),
    ("scenes", "summary", "TEXT"),
)


def init_db():
    conn = get_db()
    conn.executescript(SCHEMA)
    for table, col, typ in MIGRATIONS:
        try:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
        except sqlite3.Error:
            pass
    conn.commit()
    conn.close()


# ---------------------------------------------------------------- parser ----

NAME_RE = re.compile(r"^[A-Z][A-Z0-9 ,&'\-]*$")
CUE_RE = re.compile(r"^([A-Z][A-Z0-9 ,&'\-]{1,38}):\s*(.+)$")
SCENE_HEAD_RE = re.compile(r"^\s*(scene\s+\d+[a-z]?|act\s+[ivxl\d]+)\b", re.IGNORECASE)
MUSIC_RE = re.compile(r"^\s*(music|song)\s*\d", re.IGNORECASE)
PAGE_RE = re.compile(r"[IVX]+-\d+-\d+$")
DOT_LEADER_RE = re.compile(r"\.{3,}")
FONTS = [".fountain"]


def parse_script(text: str, cast: Optional[List[str]] = None) -> list:
    """Parse a stage/screenplay-ish script into scenes of items.

    Returns list of scenes: {title, items: [{kind, character, text}]}
    Heuristics cover: 'CHARACTER:' inline cues, standalone ALL CAPS name
    lines (Fountain/stage format), scene/act headings, parenthesized stage
    directions, music cues, and page-number junk.
    """
    text = text.replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    # A libretto may have credits and a cast list before the first act.
    act = re.search(r"(?mi)^#? *ACT +(?:I|1) *$", text)
    if act:
        text = text[act.start():]
    text = re.sub(r"(?m)^> +\*\*(\[MUSIC NO\..+?\])\*\*$", r"\1", text)
    text = re.sub(r"(?m)^\*\*([A-Z][A-Z0-9 ',-]*)\.\*\* *$", r"\1", text)
    text = re.sub(r"(?m)^([A-Z][A-Z0-9 ',-]*)\. *$", r"\1", text)
    cast_set = set()
    for c in (cast or []):
        c = c.strip().upper()
        if c:
            cast_set.add(c)

    scenes = []
    cur = {"title": "Scene 1", "items": []}
    cur_char = None
    dir_buf = None

    def add_item(kind, character, text_):
        text_ = text_.strip()
        if not text_:
            return
        if kind == "dialogue":
            if (cur["items"] and cur["items"][-1]["kind"] == "dialogue"
                    and cur["items"][-1]["character"] == (character or "")):
                cur["items"][-1]["text"] += " " + text_
            else:
                cur["items"].append({"kind": "dialogue",
                                    "character": character or "", "text": text_})
        else:
            cur["items"].append({"kind": "direction", "character": "", "text": text_})

    def close_direction():
        nonlocal dir_buf
        if dir_buf:
            add_item("direction", "", dir_buf)
            dir_buf = None

    for raw in text.splitlines():
        line = PAGE_RE.sub("", raw.strip()).strip()
        if not line:
            close_direction()
            continue
        if DOT_LEADER_RE.search(line) and not line.isupper():
            continue  # cast list / synopsis dot-leader junk
        if line.startswith("#"):  # Fountain scene heading
            close_direction()
            scenes.append(cur)
            cur = {"title": line.lstrip("# ").strip(), "items": []}
            cur_char = None
            continue
        if SCENE_HEAD_RE.match(line) and "SCENE CHANGE" not in line.upper() and len(line) < 120:
            close_direction()
            scenes.append(cur)
            cur = {"title": line, "items": []}
            cur_char = None
            continue
        if MUSIC_RE.match(line):
            close_direction()
            add_item("direction", "", line)
            continue
        # stage directions
        if line.startswith("(") or line.startswith("["):
            if line.endswith(")") or line.endswith("]"):
                close_direction()
                add_item("direction", "", line.strip("()[]"))
            else:
                dir_buf = (dir_buf + " " if dir_buf else "") + line.strip("([")
            continue
        if line.startswith("*") and line.endswith("*") and not line.startswith("**"):
            close_direction()
            add_item("direction", "", line.strip("*").strip("()"))
            continue
        # explicit inline cue: "MIRA: dialogue here"
        m = CUE_RE.match(line)
        if m and m.group(1).strip():
            close_direction()
            cur_char = m.group(1).strip()
            add_item("dialogue", cur_char, m.group(2))
            continue
        # standalone ALL-CAPS cue line
        if line.isupper() and NAME_RE.match(line) and len(line) <= 45:
            is_group = ("&" in line) or ("," in line and len(line.split()) <= 6)
            in_cast = line in cast_set or any(
                tok in cast_set for tok in re.split(r"[ ,&]+", line) if tok)
            short = len(line.split()) <= 3
            if in_cast or is_group or (not cast_set and short):
                close_direction()
                cur_char = line
                continue
        # otherwise it is dialogue belonging to the current character
        close_direction()
        add_item("dialogue", cur_char if cur_char else "?", line)

    close_direction()
    if cur["items"]:
        scenes.append(cur)
    return [s for s in scenes if s["items"]]


def create_script(title: str, text: str, cast: Optional[List[str]], me: Optional[str]) -> int:
    scenes = parse_script(text, cast)
    if not scenes:
        raise HTTPException(status_code=400, detail="Could not parse any lines from the text.")
    conn = get_db()
    order = 0
    sid = conn.execute("INSERT INTO scripts (title) VALUES (?)", (title,)).lastrowid
    characters = {}
    for s_idx, scene in enumerate(scenes):
        scn_id = conn.execute(
            "INSERT INTO scenes (script_id, title, order_idx) VALUES (?, ?, ?)",
            (sid, scene["title"], s_idx)).lastrowid
        for item in scene["items"]:
            conn.execute(
                "INSERT INTO lines (script_id, scene_id, character, text, kind, order_idx) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (sid, scn_id, item["character"], item["text"], item["kind"], order))
            order += 1
            if item["kind"] == "dialogue" and item["character"]:
                characters.setdefault(item["character"], False)
    if me:
        me_u = me.strip().upper()
        for name in characters:
            if name.upper() == me_u or me_u in name.upper():
                conn.execute("UPDATE lines SET is_mine = 1 WHERE script_id = ? AND character = ?",
                             (sid, name))
                characters[name] = True
    for name in characters:
        conn.execute("INSERT OR IGNORE INTO characters (script_id, name, is_me) VALUES (?, ?, ?)",
                     (sid, name, 1 if characters[name] else 0))
    auto_assign_voices(conn, sid)
    conn.commit()
    conn.close()
    return sid


# ---------------------------------------------------------------- models ----

class ScriptCreate(BaseModel):
    title: str
    text: str
    cast: Optional[List[str]] = None
    me: Optional[str] = None


class ScriptPatch(BaseModel):
    title: Optional[str] = None


class LinePatch(BaseModel):
    text: Optional[str] = None
    character: Optional[str] = None
    scene_id: Optional[int] = None
    kind: Optional[str] = None
    is_mine: Optional[bool] = None
    gap_seconds: Optional[float] = None


class AssignBulk(BaseModel):
    character: Optional[str] = None
    scene_id: Optional[int] = None
    is_mine: Optional[bool] = None


class VoiceConfig(BaseModel):
    voice: Optional[str] = None
    server_voice: Optional[str] = None
    gender: Optional[str] = None
    pitch: float = 1.0
    rate: float = 1.0
    is_me: Optional[bool] = None


class Rename(BaseModel):
    new_name: str


class VoiceDownload(BaseModel):
    name: str


class Review(BaseModel):
    result: str  # 'got_it' | 'again' | 'correct' | 'incorrect'


class SessionLog(BaseModel):
    lines_rehearsed: int


# --------------------------------------------------------------- endpoints ----

init_db()
app = FastAPI(title="Line Learner Web")

from builder import router_for
app.include_router(router_for(get_db))

# ------------------------------------------------------- server-side TTS ----

VOICE_DIR = BASE / "voices"  # *.onnx + *.onnx.json live here
HF_RAW = "https://huggingface.co/rhasspy/piper-voices/raw/main/voices.json"
HF_RESOLVE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"
REMOTE_CATALOG = BASE / "data" / "remote_voices.json"
TTS_CACHE = BASE / "data" / "tts_cache"
TTS_CACHE.mkdir(parents=True, exist_ok=True)

try:
    from piper import PiperVoice, SynthesisConfig
    _PIPER = True
except ImportError:
    _PIPER = False

_piper_voices = {}

VOICE_GENDER = {
    "en_US-ryan": "male", "en_US-lessac": "male", "en_US-joe": "male",
    "en_US-john": "male", "en_US-kusal": "male", "en_US-ljspeech": "male",
    "en_US-mike": "male", "en_US-norman": "male", "en_US-bryce": "male",
    "en_US-danny": "male", "en_US-arctic": "male", "en_US-l2arctic": "male",
    "en_US-reza_ibrahim": "male", "en_US-hfc_male": "male", "en_US-sam": "male",
    "en_GB-alan": "male", "en_GB-alba": "male", "en_GB-aru": "male",
    "en_GB-northern_english_male": "male", "en_GB-semaine": "male",
    "en_US-kristin": "female", "en_US-amy": "female", "en_US-kathleen": "female",
    "en_US-hfc_female": "female", "en_GB-jenny_dioco": "female",
    "en_GB-southern_english_female": "female", "en_GB-cori": "female",
}


def _voice_gender(name: str) -> str:
    for key, g in VOICE_GENDER.items():
        if name.startswith(key):
            return g
    if "female" in name:
        return "female"
    if "male" in name:
        return "male"
    return "any"


def _installed_voices() -> list:
    return sorted(p.stem for p in VOICE_DIR.glob("*.onnx"))


def _voice_pool(gender: Optional[str]) -> list:
    names = _installed_voices()
    if gender in ("male", "female"):
        pool = [n for n in names if _voice_gender(n) == gender]
        if pool:
            return pool
    return names


def auto_assign_voices(conn, script_id: int):
    """Round-robin the installed voice pool across characters, split by gender."""
    all_chars = conn.execute(
        "SELECT rowid AS id, gender, server_voice, voice_manual FROM characters "
        "WHERE script_id = ? ORDER BY rowid", (script_id,)).fetchall()
    for idx, c in enumerate(all_chars):
        if c["server_voice"] or c["voice_manual"]:
            continue
        pool = _voice_pool(c["gender"])
        if pool:
            conn.execute("UPDATE characters SET server_voice = ? WHERE rowid = ?",
                         (pool[idx % len(pool)], c["id"]))
    conn.commit()


def _get_piper(name: str):
    if name not in _piper_voices:
        _piper_voices[name] = PiperVoice.load(str(VOICE_DIR / f"{name}.onnx"))
    return _piper_voices[name]


@app.get("/api/voices")
def list_piper_voices():
    if not _PIPER:
        return {"available": [], "voices": []}
    names = _installed_voices()
    return {"available": names,
            "voices": [{"name": n, "gender": _voice_gender(n)} for n in names]}


def _remote_catalog():
    if not REMOTE_CATALOG.exists():
        with urllib.request.urlopen(HF_RAW, timeout=30) as r:
            REMOTE_CATALOG.write_bytes(r.read())
    return json.loads(REMOTE_CATALOG.read_text())


@app.get("/api/voices/remote")
def remote_catalog(query: str = "", limit: int = 120):
    try:
        data = _remote_catalog()
    except Exception as exc:
        raise HTTPException(502, f"Could not fetch voice catalog: {exc}")
    installed = set(_installed_voices())
    out = []
    for key, meta in data.items():
        if not key.startswith("en_"):
            continue
        if query and query.lower() not in key.lower():
            continue
        out.append({"name": key, "gender": _voice_gender(key),
                    "quality": meta.get("quality", ""), "installed": key in installed})
    return {"count": len(out), "voices": out[:limit]}


@app.post("/api/voices/download")
def download_voice(payload: VoiceDownload):
    name = payload.name.strip()
    try:
        catalog = _remote_catalog()
    except Exception as exc:
        raise HTTPException(502, f"Catalog fetch failed: {exc}")
    meta = catalog.get(name)
    if not meta:
        raise HTTPException(400, f"Voice not in catalog: {name}")
    files = meta.get("files", {})
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    for suffix in (".onnx", ".onnx.json"):
        path = next((p for p in files if p.endswith(suffix)), None)
        if not path:
            raise HTTPException(400, f"Catalog entry for {name} is missing {suffix}")
        url = f"{HF_RESOLVE}/{path}"
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                (VOICE_DIR / (name + suffix)).write_bytes(r.read())
        except Exception as exc:
            raise HTTPException(502, f"Download failed for {name}: {exc}")
    return {"ok": True, "name": name, "gender": _voice_gender(name)}


@app.get("/api/tts")
def tts(text: str, voice: str = "en_US-lessac-medium", rate: float = 1.0):
    if not _PIPER:
        raise HTTPException(503, "Piper not installed")
    if not (VOICE_DIR / f"{voice}.onnx").exists():
        raise HTTPException(400, f"Unknown voice: {voice}")
    rate = max(0.5, min(2.0, rate))
    key = hashlib.sha256(f"{voice}|{rate}|{text}".encode()).hexdigest()
    out = TTS_CACHE / f"{key}.wav"
    if not out.exists():
        chunks = _get_piper(voice).synthesize(text, SynthesisConfig(length_scale=1.0 / rate))
        buf = b"".join(c._audio_int16_bytes or (
            (c.audio_float_array.clip(-1, 1) * 32767).astype("int16").tobytes()) for c in chunks)
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(22050)
            w.writeframes(buf)
    return FileResponse(out, media_type="audio/wav")


# ------------------------------------------------------------ AI helper ----

AI_API = os.environ.get("LINELEARNER_AI_API", "").rstrip("/")
AI_MODEL = os.environ.get("LINELEARNER_AI_MODEL", "")
AI_KEY = os.environ.get("LINELEARNER_AI_KEY", "") if AI_API and AI_MODEL else ""


def ai_chat(prompt: str, max_tokens: int = 2000) -> Optional[str]:
    if not AI_KEY:
        return None
    body = json.dumps({"model": AI_MODEL, "messages": [{"role": "user", "content": prompt}],
                       "max_tokens": max_tokens}).encode()
    req = urllib.request.Request(
        f"{AI_API}/chat/completions", data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {AI_KEY}"})
    try:
        resp = json.loads(urllib.request.urlopen(req, timeout=120).read())
        return resp["choices"][0]["message"]["content"]
    except Exception:
        return None


def _json_from_text(text: str) -> Optional[dict]:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


@app.get("/api/ai/status")
def ai_status():
    return {"available": bool(AI_KEY)}


@app.post("/api/ai/analyze/{script_id}")
def ai_analyze(script_id: int):
    """AI pass over a freshly imported script: sanity-check the parse and
    suggest cast groupings / suspicious lines to fix. Returns suggestions."""
    data = get_script(script_id)
    lines = data["lines"]
    chars = {}
    for l in lines:
        if l["kind"] == "dialogue":
            chars[l["character"]] = chars.get(l["character"], 0) + 1
    sample = "\n".join(f"{i}: {l['character']} | {l['text'][:120]}"
                       for i, l in enumerate(lines[:40]))
    prompt = (
        "A stage script was auto-parsed. Characters and dialogue counts: "
        f"{json.dumps(chars)}\nLine sample (index: character | text):\n{sample}\n\n"
        "Find parsing problems: lines whose 'character' is actually a stage "
        "direction, title, or lyric fragment; duplicate spellings of the same "
        "character. Reply ONLY compact JSON: {\"cast_notes\": str, "
        "\"suspicious\": [{\"index\": int, \"why\": str}]} — max 10 entries, "
        "keep cast_notes under 400 characters."
    )
    out = ai_chat(prompt, max_tokens=4000)
    parsed = _json_from_text(out) if out else None
    return {"ok": bool(parsed), "suggestions": parsed, "raw": out if not parsed else None}


@app.post("/api/ai/context/{line_id}")
def ai_context(line_id: int):
    """Generate memorization aid: meaning, emotional beat, mnemonic cue."""
    conn = get_db()
    row = conn.execute("SELECT * FROM lines WHERE id = ?", (line_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, "Line not found")
    prev = conn.execute("SELECT character, text FROM lines WHERE script_id = ? AND order_idx < ? "
                        "ORDER BY order_idx DESC LIMIT 3", (row["script_id"], row["order_idx"])).fetchall()
    conn.close()
    prompt = (
        f"Theatrical line to memorize ({row['character']}): \"{row['text'][:400]}\"\n"
        f"Lines immediately before: {json.dumps([dict(p) for p in prev])[:1500]}\n"
        "Reply ONLY JSON: {\"meaning\": \"what the character wants here\", "
        "\"beat\": \"emotional/physical beat in one phrase\", \"mnemonic\": \"a short memory hook\"}"
    )
    out = ai_chat(prompt, max_tokens=500)
    return {"ok": bool(out), "aid": _json_from_text(out) if out else None}


@app.post("/api/ai/rename-scene/{scene_id}")
def ai_scene_summary(scene_id: int):
    conn = get_db()
    scene = conn.execute("SELECT * FROM scenes WHERE id = ?", (scene_id,)).fetchone()
    lines = conn.execute("SELECT character, text FROM lines WHERE scene_id = ? ORDER BY order_idx",
                         (scene_id,)).fetchall()
    conn.close()
    if not scene:
        raise HTTPException(404, "Scene not found")
    body = "\n".join(f"{l['character']}: {l['text'][:100]}" for l in lines[:120])[:6000]
    out = ai_chat(f"Summarize this stage scene in 2 sentences and list its setting:\n{body}\n"
                 "Reply ONLY JSON: {\"summary\": str, \"setting\": str}")
    return {"title": scene["title"], "aid": _json_from_text(out) if out else None}


@app.get("/api/health")
def health():
    return {"ok": True, "service": "linelearner-web"}


@app.get("/api/scripts")
def list_scripts():
    conn = get_db()
    rows = conn.execute(
        "SELECT s.*, (SELECT COUNT(*) FROM lines WHERE script_id = s.id) AS line_count "
        "FROM scripts s ORDER BY s.id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/scripts")
def create_script_api(payload: ScriptCreate):
    sid = create_script(payload.title, payload.text, payload.cast, payload.me)
    return {"id": sid}


def _pdf_text_via_pypdf(data: bytes) -> str:
    try:
        import io
        import pypdf
        reader = pypdf.PdfReader(io.BytesIO(data))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception:
        return ""


def _ocr_page_images(data: bytes) -> str:
    """OCR a scanned PDF via its embedded page images, without needing a
    usable page tree: image XObjects appear in file order, which for
    linearized/scanner-produced PDFs is page order. Works on truncated
    downloads — the last (partial) image still OCRs whatever it contains."""
    import shutil
    import subprocess
    import tempfile
    if not shutil.which("tesseract"):
        raise RuntimeError("PDF has no usable text layer and tesseract is not "
                           "installed, so scanned-page OCR is unavailable")
    chunks = []
    img_re = re.compile(
        rb"\d+\s+\d+\s+obj\s*<<(?:(?!endobj|stream).)*?/Subtype\s*/Image"
        rb"(?:(?!endobj|stream).)*?>>\s*stream\r?\n", re.S)
    with tempfile.TemporaryDirectory(prefix="ll-ocr-") as td:
        i = 0
        for m in img_re.finditer(data):
            st = m.end()
            end = data.find(b"endstream", st)
            body = data[st:] if end < 0 else data[st:end]
            if body.endswith(b"\r\n"):
                body = body[:-2]
            elif body.endswith(b"\n"):
                body = body[:-1]
            if len(body) < 1024:
                continue  # tiny image (mask/sprite), not a page
            i += 1
            suffix = ".jp2" if b"/JPXDecode" in m.group(0) else ".jpg"
            p = os.path.join(td, f"page_{i:04d}{suffix}")
            with open(p, "wb") as f:
                f.write(body)
            try:
                out = subprocess.run(["tesseract", p, "-", "-l", "eng"],
                                     capture_output=True, timeout=180)
                if out.stdout.strip():
                    chunks.append(out.stdout.decode("utf-8", "replace"))
            except subprocess.TimeoutExpired:
                continue
    return "\n\n".join(chunks)


def extract_pdf_text(data: bytes) -> str:
    """Text layer when present; fall back to OCR for scanned PDFs."""
    text = _pdf_text_via_pypdf(data)
    if len(text.strip()) >= 1000:
        return text
    ocr = _ocr_page_images(data)
    return ocr if len(ocr.strip()) > len(text.strip()) else text


@app.post("/api/scripts/import")
async def import_script(file: UploadFile = File(...), title: str = None,
                        cast: str = None, me: str = None):
    name = file.filename or "script"
    data = await file.read()
    ext = name.lower().rsplit(".", 1)[-1]
    if ext == "pdf":
        try:
            text = await asyncio.to_thread(extract_pdf_text, data)
        except RuntimeError as e:
            raise HTTPException(status_code=503, detail=str(e))
    elif ext == "docx":
        import docx
        import io
        d = docx.Document(io.BytesIO(data))
        text = "\n".join(p.text for p in d.paragraphs)
    else:
        text = data.decode("utf-8", errors="replace")
    cast_list = [c for c in re.split(r"[,\n]+", cast or "") if c.strip()]
    sid = create_script(title or Path(name).stem, text, cast_list or None, me)
    return {"id": sid}


@app.get("/api/scripts/{script_id}")
def get_script(script_id: int):
    conn = get_db()
    try:
        script = conn.execute("SELECT * FROM scripts WHERE id = ?", (script_id,)).fetchone()
        if not script:
            raise HTTPException(404, "Script not found")
        scenes = conn.execute("SELECT * FROM scenes WHERE script_id = ? ORDER BY order_idx",
                              (script_id,)).fetchall()
        auto_assign_voices(conn, script_id)
        chars = conn.execute("SELECT * FROM characters WHERE script_id = ? ORDER BY rowid", (script_id,)).fetchall()
        lines = conn.execute(
            "SELECT l.*, p.level, p.reps, p.lapses, p.due_at, p.last_seen FROM lines l "
            "LEFT JOIN progress p ON p.line_id = l.id WHERE l.script_id = ? ORDER BY l.order_idx",
            (script_id,)).fetchall()
    finally:
        conn.close()
    return {"script": dict(script), "scenes": [dict(s) for s in scenes],
            "characters": [dict(c) for c in chars], "lines": decorate([dict(l) for l in lines], script_id)}


@app.patch("/api/scripts/{script_id}")
def patch_script(script_id: int, payload: ScriptPatch):
    if payload.title:
        conn = get_db()
        conn.execute("UPDATE scripts SET title = ? WHERE id = ?", (payload.title, script_id))
        conn.commit()
        conn.close()
    return {"ok": True}


@app.delete("/api/characters/{script_id}/{name}")
def delete_character(script_id: int, name: str):
    conn = get_db()
    try:
        conn.execute("DELETE FROM characters WHERE script_id = ? AND name = ?", (script_id, name))
        conn.execute("UPDATE lines SET character = '?' WHERE script_id = ? AND character = ?",
                     (script_id, name))
        conn.commit()
    finally:
        conn.close()
    return {"ok": True}


@app.post("/api/characters/{script_id}/{name}/rename")
def rename_character(script_id: int, name: str, payload: Rename):
    new = payload.new_name.strip().upper()
    if not new:
        raise HTTPException(400, "Empty name")
    conn = get_db()
    try:
        exists = conn.execute("SELECT 1 FROM characters WHERE script_id = ? AND name = ?",
                              (script_id, new)).fetchone()
        if exists:  # merge into an existing character
            conn.execute("UPDATE lines SET character = ? WHERE script_id = ? AND character = ?",
                         (new, script_id, name))
            conn.execute("DELETE FROM characters WHERE script_id = ? AND name = ?", (script_id, name))
        else:
            conn.execute("UPDATE characters SET name = ? WHERE script_id = ? AND name = ?",
                         (new, script_id, name))
            conn.execute("UPDATE lines SET character = ? WHERE script_id = ? AND character = ?",
                         (new, script_id, name))
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "name": new}


@app.delete("/api/scripts/{script_id}")
def delete_script(script_id: int):
    conn = get_db()
    rows = conn.execute("SELECT recording_path FROM lines WHERE script_id = ?", (script_id,)).fetchall()
    for r in rows:
        if r["recording_path"]:
            p = UPLOAD_DIR / r["recording_path"]
            if p.exists():
                p.unlink()
    conn.execute("DELETE FROM scripts WHERE id = ?", (script_id,))
    conn.commit()
    conn.close()
    return {"ok": True}


@app.get("/api/lines/{line_id}")
def get_line(line_id: int):
    conn = get_db()
    row = conn.execute("SELECT * FROM lines WHERE id = ?", (line_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(404, "Line not found")
    return dict(row)


@app.patch("/api/lines/{line_id}")
def patch_line(line_id: int, payload: LinePatch):
    conn = get_db()
    row = conn.execute("SELECT * FROM lines WHERE id = ?", (line_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, "Line not found")
    updates, params = [], []
    if payload.text is not None:
        updates.append("text = ?"); params.append(payload.text)
    if payload.character is not None:
        updates.append("character = ?"); params.append(payload.character.strip())
        if payload.character.strip() and payload.character.strip() != '?':
            conn.execute("INSERT OR IGNORE INTO characters (script_id, name) VALUES (?, ?)",
                         (row["script_id"], payload.character.strip()))
        if payload.is_mine is None and payload.character.strip() != row['character']:
            role = conn.execute("SELECT is_me FROM characters WHERE script_id = ? AND name = ?",
                                (row['script_id'], payload.character.strip())).fetchone()
            updates.append("is_mine = ?"); params.append(role['is_me'] if role else 0)
    if payload.scene_id is not None:
        scene = conn.execute("SELECT 1 FROM scenes WHERE id = ? AND script_id = ?",
                             (payload.scene_id, row["script_id"])).fetchone()
        if not scene:
            conn.rollback()
            conn.close()
            raise HTTPException(400, "Scene does not belong to script")
        updates.append("scene_id = ?"); params.append(payload.scene_id)
    if payload.kind is not None:
        updates.append("kind = ?"); params.append(payload.kind)
    if payload.is_mine is not None:
        updates.append("is_mine = ?"); params.append(1 if payload.is_mine else 0)
        if row["character"]:
            conn.execute("UPDATE characters SET is_me = ? WHERE script_id = ? AND name = ?",
                         (1 if payload.is_mine else 0, row["script_id"], row["character"]))
    if payload.gap_seconds is not None:
        updates.append("gap_seconds = ?"); params.append(payload.gap_seconds)
    if updates:
        params.append(line_id)
        conn.execute(f"UPDATE lines SET {', '.join(updates)} WHERE id = ?", params)
        conn.commit()
    conn.close()
    return {"ok": True}


@app.post("/api/lines/{line_id}/assign")
def assign_bulk(line_id: int, payload: AssignBulk):
    """Assign character / mine-ness for an entire contiguous block starting at line_id
    forward through the same scene (bulk fixing of misparsed lines)."""
    conn = get_db()
    row = conn.execute("SELECT * FROM lines WHERE id = ?", (line_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, "Line not found")
    if payload.character:
        conn.execute("UPDATE lines SET character = ? WHERE script_id = ? AND order_idx >= ? AND scene_id = ?",
                     (payload.character.strip(), row["script_id"], row["order_idx"], row["scene_id"]))
        conn.execute("INSERT OR IGNORE INTO characters (script_id, name) VALUES (?, ?)",
                     (row["script_id"], payload.character.strip()))
    if payload.is_mine is not None:
        conn.execute("UPDATE lines SET is_mine = ? WHERE script_id = ? AND order_idx >= ? AND scene_id = ?",
                     (1 if payload.is_mine else 0, row["script_id"], row["order_idx"], row["scene_id"]))
    conn.commit()
    conn.close()
    return {"ok": True}


def _remove_recording(path):
    """Delete a stored recording file; a missing file is not an error."""
    if not path:
        return
    try:
        (UPLOAD_DIR / path).unlink()
    except OSError:
        pass


@app.post("/api/lines/{line_id}/record")
async def record_line(line_id: int, file: UploadFile = File(...)):
    conn = get_db()
    row = conn.execute("SELECT * FROM lines WHERE id = ?", (line_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, "Line not found")
    old = row["recording_path"]
    ext = (file.filename or "rec.webm").lower().rsplit(".", 1)[-1] or "webm"
    fname = f"line_{line_id}_{utcnow().strftime('%Y%m%d%H%M%S%f')}.{ext}"
    data = await file.read()
    (UPLOAD_DIR / fname).write_bytes(data)
    conn.execute("UPDATE lines SET recording_path = ? WHERE id = ?", (fname, line_id))
    conn.commit()
    conn.close()
    # Re-recording supersedes the old take: drop the previous file.
    if old and old != fname:
        _remove_recording(old)
    return {"ok": True, "recording_path": fname}


@app.delete("/api/lines/{line_id}/recording")
def delete_recording(line_id: int):
    conn = get_db()
    row = conn.execute("SELECT recording_path FROM lines WHERE id = ?", (line_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, "Line not found")
    if not row["recording_path"]:
        conn.close()
        raise HTTPException(404, "No recording for this line")
    old = row["recording_path"]
    conn.execute("UPDATE lines SET recording_path = NULL WHERE id = ?", (line_id,))
    conn.commit()
    conn.close()
    _remove_recording(old)
    return {"ok": True}


@app.get("/api/lines/{line_id}/audio")
def line_audio(line_id: int):
    conn = get_db()
    row = conn.execute("SELECT recording_path FROM lines WHERE id = ?", (line_id,)).fetchone()
    conn.close()
    if not row or not row["recording_path"]:
        raise HTTPException(404, "No recording for this line")
    path = UPLOAD_DIR / row["recording_path"]
    if not path.exists():
        raise HTTPException(404, "Recording file missing")
    # no-store: re-recording keeps the same URL, so a cached take would
    # otherwise play stale audio after a new recording supersedes it.
    return FileResponse(path, headers={"Cache-Control": "no-store"})


@app.post("/api/characters/{script_id}/{name}")
def set_character(script_id: int, name: str, cfg: VoiceConfig):
    conn = get_db()
    conn.execute(
    "INSERT INTO characters (script_id, name, voice, server_voice, pitch, rate, is_me, gender, voice_manual) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
    "ON CONFLICT(script_id, name) DO UPDATE SET voice = COALESCE(excluded.voice, characters.voice), "
    "server_voice = COALESCE(excluded.server_voice, characters.server_voice), pitch = excluded.pitch, "
    "rate = excluded.rate, is_me = excluded.is_me, "
    "gender = COALESCE(excluded.gender, characters.gender), "
    "voice_manual = CASE WHEN excluded.server_voice IS NOT NULL THEN 1 ELSE characters.voice_manual END",
    (script_id, name, cfg.voice, cfg.server_voice, cfg.pitch, cfg.rate, 1 if cfg.is_me else 0, cfg.gender,
     1 if cfg.server_voice else 0))
    if cfg.gender:
        row = conn.execute("SELECT rowid AS id, voice_manual FROM characters WHERE script_id = ? AND name = ?",
                           (script_id, name)).fetchone()
        if row and not row["voice_manual"]:
            idx = conn.execute("SELECT COUNT(*) AS c FROM characters WHERE script_id = ? AND rowid < ?",
                               (script_id, row["id"])).fetchone()["c"]
            pool = _voice_pool(cfg.gender)
            if pool:
                conn.execute("UPDATE characters SET server_voice = ? WHERE rowid = ?",
                             (pool[idx % len(pool)], row["id"]))
    if cfg.is_me is not None:
        conn.execute("UPDATE lines SET is_mine = ? WHERE script_id = ? AND character = ?",
                     (1 if cfg.is_me else 0, script_id, name))
    conn.commit()
    conn.close()
    return {"ok": True}


@app.post("/api/lines/{line_id}/review")
def review_line(line_id: int, payload: Review):
    conn = get_db()
    row = conn.execute("SELECT * FROM progress WHERE line_id = ?", (line_id,)).fetchone()
    level = row["level"] if row else 0
    correct = payload.result in ("got_it", "correct")
    if correct:
        new_level = min(MAX_LEVEL, level + 1)
    else:
        new_level = max(0, level - 1)
    interval_days = INTERVALS.get(new_level, 0)
    due = utcnow() + timedelta(days=interval_days)
    conn.execute(
        "INSERT INTO progress (line_id, level, reps, lapses, due_at, last_seen) VALUES (?, ?, 1, 0, ?, ?) "
        "ON CONFLICT(line_id) DO UPDATE SET level = excluded.level, reps = reps + 1, "
        "lapses = lapses + (CASE WHEN ? THEN 0 ELSE 1 END), due_at = excluded.due_at, "
        "last_seen = excluded.last_seen",
        (line_id, new_level, due.isoformat(), utcnow().isoformat(), 1 if correct else 0))
    conn.commit()
    conn.close()
    return {"level": new_level, "due_at": due.isoformat()}


@app.get("/api/scripts/{script_id}/due")
def due_lines(script_id: int):
    conn = get_db()
    rows = conn.execute(
        "SELECT l.id, l.text, l.character, l.order_idx, p.level, p.due_at FROM lines l "
        "LEFT JOIN progress p ON p.line_id = l.id WHERE l.script_id = ? AND l.is_mine = 1 "
        "AND (p.level IS NULL OR p.level < 5) AND (p.due_at IS NULL OR p.due_at <= ?) "
        "ORDER BY COALESCE(p.level, 0), l.order_idx", (script_id, utcnow().isoformat())).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/scripts/{script_id}/session")
def log_session(script_id: int, payload: SessionLog):
    conn = get_db()
    conn.execute("INSERT INTO sessions (script_id, lines_rehearsed) VALUES (?, ?)",
                 (script_id, payload.lines_rehearsed))
    conn.commit()
    conn.close()
    return {"ok": True}


@app.get("/api/scripts/{script_id}/stats")
def stats(script_id: int):
    conn = get_db()
    mine = conn.execute("SELECT COUNT(*) AS n FROM lines WHERE script_id = ? AND is_mine = 1",
                        (script_id,)).fetchone()["n"]
    total = conn.execute("SELECT COUNT(*) AS n FROM lines WHERE script_id = ?", (script_id,)).fetchone()["n"]
    levels = {lvl: 0 for lvl in range(MAX_LEVEL + 1)}
    rows = conn.execute(
        "SELECT COALESCE(p.level, 0) AS lvl, COUNT(*) AS n FROM lines l "
        "LEFT JOIN progress p ON p.line_id = l.id WHERE l.script_id = ? AND l.is_mine = 1 "
        "GROUP BY lvl", (script_id,)).fetchall()
    for r in rows:
        levels[r["lvl"]] = r["n"]
    due = conn.execute(
        "SELECT COUNT(*) AS n FROM lines l LEFT JOIN progress p ON p.line_id = l.id "
        "WHERE l.script_id = ? AND l.is_mine = 1 AND (p.level IS NULL OR p.level < 5) "
        "AND (p.due_at IS NULL OR p.due_at <= ?)", (script_id, utcnow().isoformat())).fetchone()["n"]
    mastered = levels[MAX_LEVEL] + levels[4]
    per_scene = conn.execute(
        "SELECT s.id, s.title, COUNT(l.id) AS total, "
        "SUM(CASE WHEN l.is_mine = 1 THEN 1 ELSE 0 END) AS mine, "
        "SUM(CASE WHEN l.is_mine = 1 AND COALESCE(p.level, 0) >= 3 THEN 1 ELSE 0 END) AS solid "
        "FROM scenes s LEFT JOIN lines l ON l.scene_id = s.id "
        "LEFT JOIN progress p ON p.line_id = l.id WHERE s.script_id = ? GROUP BY s.id, s.title "
        "ORDER BY s.order_idx", (script_id,)).fetchall()
    sessions = conn.execute(
        "SELECT COUNT(*) AS n, MAX(started_at) AS last FROM sessions WHERE script_id = ?",
        (script_id,)).fetchone()
    conn.close()
    return {"total_lines": total, "my_lines": mine, "levels": levels, "due_now": due,
            "mastered": mastered, "per_scene": [dict(r) for r in per_scene],
            "sessions": sessions["n"], "last_session": sessions["last"]}


@app.get("/api/scripts/{script_id}/export")
def export_script(script_id: int):
    data = get_script(script_id)
    return JSONResponse(data)


# ------------------------------------------------------------- demo seed ----

def seed_demo():
    conn = get_db()
    count = conn.execute("SELECT COUNT(*) AS n FROM scripts").fetchone()["n"]
    conn.close()
    if count or not DEMO_FILE.exists():
        return
    create_script("The Last Lantern", DEMO_FILE.read_text(encoding="utf-8"),
                  ["MIRA", "OTIS", "PIP", "NELL", "SOL"], "MIRA")



seed_demo()

from cast_audio import cast_router, decorate
app.include_router(cast_router(get_db))
from speech import router as speech_router
app.include_router(speech_router)

app.mount("/", StaticFiles(directory=BASE / "static", html=True), name="static")