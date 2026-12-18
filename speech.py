"""Optional, self-hosted English recognition. No audio or transcript persistence."""
import json
from functools import lru_cache
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool

router = APIRouter()
MODEL = Path(__file__).resolve().parent / "data" / "speech-model"
lock = Lock()


@lru_cache(maxsize=1)
def load_model():
    from vosk import Model
    return Model(str(MODEL))


def recognize(data):
    from vosk import KaldiRecognizer
    with lock:
        recognizer = KaldiRecognizer(load_model(), 16000)
    recognizer.AcceptWaveform(data)
    return json.loads(recognizer.FinalResult())["text"]


@router.post("/api/speech")
async def speech(request: Request):
    if request.headers.get("content-type") != "application/octet-stream":
        raise HTTPException(415, "Expected mono 16 kHz signed 16-bit PCM")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 960000:
            raise HTTPException(413, "Speak in segments of up to 30 seconds")
        data.extend(chunk)
    if not data or len(data) % 2:
        raise HTTPException(400, "Incomplete PCM")
    if not MODEL.is_dir():
        raise HTTPException(503, "Install the speech model to enable recognition")
    try:
        return {"text": await run_in_threadpool(recognize, bytes(data))}
    except Exception as exc:
        raise HTTPException(503, "Speech model unavailable") from exc
