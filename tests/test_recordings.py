"""Recording lifecycle: record, re-record (replace), and delete. Isolated DB + uploads."""
import pytest
from fastapi.testclient import TestClient
import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(app, 'DB_PATH', tmp_path / 'rec.db')
    monkeypatch.setattr(app, 'UPLOAD_DIR', tmp_path / 'uploads')
    (tmp_path / 'uploads').mkdir(parents=True, exist_ok=True)
    app.init_db()
    with TestClient(app.app) as client:
        yield client


def _make_line(client):
    r = client.post('/api/builder/scripts', json={'title': 'Rec', 'cast': ['ME'], 'scenes': ['S1']})
    assert r.status_code == 200, r.text
    sid = r.json()['id']
    data = client.get(f'/api/scripts/{sid}').json()
    scene = data['scenes'][0]['id']
    r = client.post(f'/api/builder/scenes/{scene}/lines',
                    json={'character': 'ME', 'text': 'hello', 'kind': 'dialogue'})
    assert r.status_code == 200, r.text
    return sid, r.json()['id']


def test_recording_replace_and_delete(client):
    sid, lid = _make_line(client)

    # Nothing recorded yet: audio 404s and delete 404s.
    assert client.get(f'/api/lines/{lid}/audio').status_code == 404
    assert client.delete(f'/api/lines/{lid}/recording').status_code == 404

    # Record a first take.
    r = client.post(f'/api/lines/{lid}/record', files={'file': ('a.webm', b'AAAA', 'audio/webm')})
    assert r.status_code == 200, r.text
    first = r.json()['recording_path']
    assert (app.UPLOAD_DIR / first).exists()
    assert client.get(f'/api/lines/{lid}/audio').status_code == 200

    # Re-record (replace): new file stored, old file removed, path updated.
    r = client.post(f'/api/lines/{lid}/record', files={'file': ('b.webm', b'BBBB', 'audio/webm')})
    assert r.status_code == 200, r.text
    second = r.json()['recording_path']
    assert second != first
    assert (app.UPLOAD_DIR / second).exists()
    assert not (app.UPLOAD_DIR / first).exists(), 'previous take should be removed on replace'
    assert client.get(f'/api/lines/{lid}/audio').status_code == 200

    # Delete: path cleared, file removed, audio 404s again.
    assert client.delete(f'/api/lines/{lid}/recording').status_code == 200
    assert not (app.UPLOAD_DIR / second).exists()
    assert client.get(f'/api/lines/{lid}/audio').status_code == 404
    line = next(l for l in client.get(f'/api/scripts/{sid}').json()['lines'] if l['id'] == lid)
    assert line['recording_path'] in (None, '')


def test_delete_recording_unknown_line_404(client):
    assert client.delete('/api/lines/99999/recording').status_code == 404