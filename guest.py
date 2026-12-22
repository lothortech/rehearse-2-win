"""Standalone read-only guest server. No imports from the owner application."""
import asyncio
import hashlib
import json
import os
import secrets
import time
from collections import deque
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from speech import router as speech_router
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response

BASE = Path(__file__).resolve().parent
STORE = Path(os.environ["GUEST_STORE"])
HOST = os.environ["GUEST_HOST"]
PROXY = os.environ["GUEST_PROXY"]
state = Path(os.environ.get("STATE_DIRECTORY", STORE))
credentials = state / "password.json"
account = json.loads((credentials if credentials.exists() else STORE / "account.json").read_text())
auth_lock = asyncio.Lock()
show = json.loads((STORE / "show.json").read_text())
audio_ids = {l["id"] for l in show["lines"] if l.get("cast_audio")}
cookie = "__Host-rehearsal"
ttl = 12 * 3600
sessions = {}
attempts = deque()
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


app.include_router(speech_router)


@app.middleware("http")
async def protect(request: Request, call_next):
    if (not request.client or request.client.host != PROXY or
            request.headers.get("host") != HOST):
        return Response(status_code=403)
    path = request.url.path
    now = time.monotonic()
    token = request.cookies.get(cookie)
    if request.method == "POST" and request.headers.get("origin") != "https://" + HOST:
        result = Response(status_code=403)
    elif path not in ("/login", "/scenes.css") and sessions.get(token, 0) <= now:
        result = (RedirectResponse("/login", 303) if request.method == "GET" and path in ("/", "/scenes.html", "/studio.html", "/password")
                  else Response(status_code=401))
    else:
        result = await call_next(request)
    result.headers.update({
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "same-origin",
        "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        "Permissions-Policy": "microphone=(self), camera=(), geolocation=()",
    })
    return result


@app.get("/login")
def login_page():
    return FileResponse(BASE / "static/login.html")


def throttle():
    now = time.monotonic()
    while attempts and attempts[0] <= now - 60:
        attempts.popleft()
    if len(attempts) >= 12:
        raise HTTPException(429, "Please wait a minute before trying again.",
                        headers={"Retry-After": "60"})
    attempts.append(now)


async def derive(password, salt):
    digest = await run_in_threadpool(
        hashlib.scrypt, password.encode(), salt=bytes.fromhex(salt),
        n=2**15, r=8, p=3, maxmem=64 * 1024**2)
    return digest.hex()


@app.post("/login")
async def login(request: Request, username: str = Form(...), password: str = Form(...)):
    throttle()
    async with auth_lock:
        digest = await derive(password, account["salt"])
        if not secrets.compare_digest(digest, account["hash"]) or username != account["name"]:
            return RedirectResponse("/login#invalid", 303)
    now = time.monotonic()
    sessions.pop(request.cookies.get(cookie), None)
    for old, expiry in list(sessions.items()):
        if expiry <= now:
            sessions.pop(old)
    token = secrets.token_urlsafe(32)
    sessions[token] = now + ttl
    response = RedirectResponse("/scenes.html", 303)
    response.set_cookie(cookie, token, max_age=ttl, secure=True, httponly=True, samesite="lax")
    return response


@app.get("/password")
def password_page():
    return FileResponse(BASE / "static/password.html")


@app.post("/password")
async def change_password(request: Request, current: str = Form(...),
                          new: str = Form(...), confirm: str = Form(...)):
    throttle()
    async with auth_lock:
        if sessions.get(request.cookies.get(cookie), 0) <= time.monotonic():
            raise HTTPException(401)
        if not secrets.compare_digest(await derive(current, account["salt"]), account["hash"]):
            return RedirectResponse("/password#incorrect", 303)
        if new != confirm:
            return RedirectResponse("/password#mismatch", 303)
        if not 12 <= len(new) <= 128 or not new.strip() or new == current:
            return RedirectResponse("/password#invalid", 303)
        salt = secrets.token_hex(16)
        updated = dict(name=account["name"], salt=salt, hash=await derive(new, salt))
        tmp = credentials.with_suffix(".tmp")
        tmp.write_text(json.dumps(updated))
        tmp.chmod(0o600)
        tmp.replace(credentials)
        account.update(updated)
        sessions.clear()
    response = RedirectResponse("/login#changed", 303)
    response.delete_cookie(cookie, secure=True, httponly=True, samesite="lax")
    return response


@app.post("/logout")
async def logout(request: Request):
    sessions.pop(request.cookies.get(cookie), None)
    response = RedirectResponse("/login", 303)
    response.delete_cookie(cookie, secure=True, httponly=True, samesite="lax")
    return response


@app.get("/")
@app.get("/scenes.html")
def reader():
    return FileResponse(BASE / "static/scenes.html")


@app.get("/scenes.css")
def styles():
    return FileResponse(BASE / "static/scenes.css")


@app.get("/scenes.js")
def javascript():
    return FileResponse(BASE / "static/scenes.js", media_type="text/javascript")


@app.get("/api/scripts")
def library():
    return [show["script"]]


@app.get("/api/scripts/{script_id}")
def script(script_id: int):
    if script_id != show["script"]["id"]:
        raise HTTPException(404)
    return show


@app.get("/api/takes/{line_id}")
def take(line_id: int):
    if line_id not in audio_ids:
        raise HTTPException(404)
    return FileResponse(STORE / "audio" / f"{line_id}.wav", media_type="audio/wav")

# Explicit allowlist keeps all owner tools and data outside the guest service.
@app.get("/{asset}")
def studio_asset(asset: str):
    if asset not in {"studio.html", "studio.js", "studio.css", "mic.js", "partner.mjs",
                     "roles.mjs", "role-groups.json"}:
        raise HTTPException(404)
    return FileResponse(BASE / "static" / asset,
                        media_type="text/javascript" if asset.endswith(".mjs") else None)
