"""Private, content-addressed dialogue takes. Never modify actor recordings."""
import hashlib
import json
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

ROOT = Path(__file__).resolve().parent / "data" / "cast-audio"


def spoken(text):
    return " ".join(re.sub(r"\([^)]*\)", " ", text).split())


def key_for(line, profile):
    parts = [line["script_id"], line["character"], profile, spoken(line["text"])]
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def profiles(script_id):
    path = ROOT / f"{int(script_id)}.json"
    return json.loads(path.read_text()) if path.exists() else {}


def decorate(lines, script_id):
    cast = profiles(script_id)
    for line in lines:
        voice = cast.get(line["character"])
        if voice and line["kind"] == "dialogue" and spoken(line["text"]):
            key = key_for(line, voice)
            if (ROOT / f"{key}.wav").is_file():
                line["cast_audio"] = f"/api/cast-audio/{line['id']}/{key}"
                line["cast_voice"] = voice
    return lines


def cast_router(get_db):
    router = APIRouter()

    @router.get("/api/cast-audio/{line_id}/{key}")
    def audio(line_id: int, key: str):
        db = get_db()
        try:
            line = db.execute("SELECT * FROM lines WHERE id=?", (line_id,)).fetchone()
        finally:
            db.close()
        if line and re.fullmatch("[0-9a-f]{64}", key):
            info = decorate([dict(line)], line["script_id"])[0]
            if info.get("cast_audio") == f"/api/cast-audio/{line_id}/{key}":
                return FileResponse(ROOT / f"{key}.wav", media_type="audio/wav",
                                    headers={"Cache-Control": "private, no-cache"})
        raise HTTPException(404, "Cast take unavailable")

    return router
