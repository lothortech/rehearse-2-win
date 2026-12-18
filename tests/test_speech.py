from fastapi.testclient import TestClient
import app
import speech


def test_speech_bounds(monkeypatch, tmp_path):
    client = TestClient(app.app)
    headers = {"content-type": "application/octet-stream"}
    assert client.post("/api/speech", content=b"aa").status_code == 415
    for size, code in [(0, 400), (1, 400), (960002, 413)]:
        assert client.post("/api/speech", content=bytes(size), headers=headers).status_code == code
    monkeypatch.setattr(speech, "MODEL", tmp_path / "missing")
    assert client.post("/api/speech", content=b"aa", headers=headers).status_code == 503
    monkeypatch.setattr(speech, "MODEL", tmp_path)
    monkeypatch.setattr(speech, "recognize", lambda data: "line")
    assert client.post("/api/speech", content=b"aa", headers=headers).json() == {"text": "line"}
