"""Guest tests run with a fictional, in-memory production."""
import hashlib
import importlib.util
import json
from pathlib import Path

from fastapi.testclient import TestClient


def test_guest_boundary(tmp_path, monkeypatch):
    host = "cast.example.org"
    monkeypatch.setenv("GUEST_HOST", host)
    monkeypatch.setenv("GUEST_PROXY", "testclient")
    monkeypatch.setenv("GUEST_STORE", str(tmp_path))
    salt = b"test fixture salt"
    digest = hashlib.scrypt(b"test only", salt=salt, n=2**15, r=8, p=3, maxmem=64*1024**2)
    (tmp_path / "account.json").write_text(json.dumps(dict(name="actor", salt=salt.hex(), hash=digest.hex())))
    (tmp_path / "show.json").write_text(json.dumps({
        "script": {"id": 7}, "lines": [{"id": 8, "cast_audio": "/api/takes/8"}]
    }))
    (tmp_path / "audio").mkdir()
    (tmp_path / "audio/8.wav").write_bytes(b"fixture")
    spec = importlib.util.spec_from_file_location("guest", Path(__file__).parents[1] / "guest.py")
    guest = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guest)
    origin = "https://" + host
    client = TestClient(guest.app, base_url=origin, follow_redirects=False)
    assert client.get("/").status_code == 303
    assert client.get("/login", headers={"Host":"other.example.org"}).status_code == 403
    for url in ["/api/scripts/7", "/api/takes/8", "/scenes.js"]:
        assert client.get(url).status_code == 401
    fields = dict(username="actor", password="test only")
    assert client.post("/login", data=fields).status_code == 403
    client.headers.update({"Origin":origin})
    assert client.post("/login", data={**fields,"password":"invalid"}).headers["location"] == "/login#invalid"
    login = client.post("/login", data=fields)
    assert login.headers["location"] == "/scenes.html"
    assert "HttpOnly" in login.headers["set-cookie"] and "Secure" in login.headers["set-cookie"]
    assert client.get("/api/scripts/7").status_code == 200
    audio = client.get("/api/takes/8", headers={"Range":"bytes=0-2"})
    assert audio.content == b"fix" and "no-store" in audio.headers["cache-control"]
    for url in ["/api/scripts/1", "/api/takes/9", "/api/lines/8/audio", "/docs", "/studio.html"]:
        assert client.get(url).status_code == 404
    assert client.delete("/api/scripts/7").status_code == 405
    saved = client.cookies.get(guest.cookie)
    assert client.post("/logout").status_code == 303
    client.cookies.set(guest.cookie, saved)
    assert client.get("/api/takes/8").status_code == 401
