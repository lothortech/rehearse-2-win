"""Builder API integration tests, always against an isolated SQLite database."""
import sqlite3

import pytest
from fastapi.testclient import TestClient
import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(app, 'DB_PATH', tmp_path / 'builder.db')
    app.init_db()
    with TestClient(app.app) as client:
        yield client


def test_builder_flow_and_relationships(client):
    r = client.post('/api/builder/scripts', json={'title': 'Play', 'cast': ['Alice', 'Bob'], 'scenes': ['One', 'Two']})
    assert r.status_code == 200, r.text
    sid = r.json()['id']
    data = client.get(f'/api/scripts/{sid}').json()
    assert [c['name'] for c in data['characters']] == ['ALICE', 'BOB']
    first, second = [s['id'] for s in data['scenes']]
    assert client.post(f'/api/builder/scripts/{sid}/scenes', json={'titles': ['Three', 'Four']}).status_code == 200
    assert client.post(f'/api/builder/scripts/{sid}/characters', json={'name': 'Carol'}).json() == {'name': 'CAROL'}
    assert client.post(f'/api/builder/scripts/{sid}/characters', json={'name': 'carol'}).status_code == 409
    def add(scene, text, character='ALICE'):
        r = client.post(f'/api/builder/scenes/{scene}/lines', json={'character': character, 'text': text, 'kind': 'dialogue'})
        assert r.status_code == 200, r.text
        return r.json()['id']
    a = add(first, 'a')
    c = add(second, 'c')
    b = add(first, 'b')
    assert client.patch(f'/api/lines/{a}', json={'text': 'edited'}).status_code == 200
    with sqlite3.connect(app.DB_PATH) as db:
        db.execute("UPDATE characters SET is_me=1 WHERE script_id=? AND name='BOB'", (sid,))
    assert client.patch(f'/api/lines/{a}', json={'character': 'BOB'}).status_code == 200
    assert client.get(f'/api/lines/{a}').json()['is_mine'] == 1
    assert client.patch(f'/api/lines/{a}', json={'character': 'ALICE'}).status_code == 200
    assert client.get(f'/api/lines/{a}').json()['is_mine'] == 0
    assert client.post(f'/api/builder/lines/{b}/move', json={'direction': 'up'}).status_code == 200
    data = client.get(f'/api/scripts/{sid}').json()
    assert [l['id'] for l in data['lines']] == [b, a, c]
    assert data['lines'][1]['text'] == 'edited'
    # Line progress survives moves and scene reordering.
    with sqlite3.connect(app.DB_PATH) as db:
        db.execute('INSERT INTO progress (line_id, reps) VALUES (?, 7)', (a,))
    ids = [s['id'] for s in data['scenes']]
    assert client.post(f'/api/builder/scripts/{sid}/scenes/reorder', json={'scene_ids': [second, first, *ids[2:]]}).status_code == 200
    data = client.get(f'/api/scripts/{sid}').json()
    assert [l['id'] for l in data['lines']] == [c, b, a]
    assert data['lines'][2]['reps'] == 7
    assert client.post(f'/api/builder/scripts/{sid}/scenes/reorder', json={'scene_ids': [first, first, *ids[2:]]}).status_code == 400
    assert client.delete(f'/api/builder/lines/{a}').status_code == 200
    with sqlite3.connect(app.DB_PATH) as db:
        assert db.execute('SELECT count(*) FROM progress WHERE line_id = ?', (a,)).fetchone()[0] == 0
    assert client.delete(f'/api/builder/lines/{a}').status_code == 404


def test_validation_atomicity_and_cross_script_safety(client):
    r = client.post('/api/builder/scripts', json={'title': 'broken', 'cast': [], 'scenes': ['valid', '  ']})
    assert r.status_code == 400
    assert client.get('/api/scripts').json() == []
    a = client.post('/api/builder/scripts', json={'title': 'A', 'cast': ['ONE'], 'scenes': ['A']}).json()['id']
    b = client.post('/api/builder/scripts', json={'title': 'B', 'cast': ['TWO'], 'scenes': ['B']}).json()['id']
    sa = client.get(f'/api/scripts/{a}').json()['scenes'][0]['id']
    sb = client.get(f'/api/scripts/{b}').json()['scenes'][0]['id']
    assert client.post(f'/api/builder/scenes/{sa}/lines', json={'character': 'TWO', 'text': 'x'}).status_code == 400
    lid = client.post(f'/api/builder/scenes/{sa}/lines', json={'character': 'ONE', 'text': 'x'}).json()['id']
    assert client.patch(f'/api/lines/{lid}', json={'character': 'NEW', 'scene_id': sb}).status_code == 400
    assert [c['name'] for c in client.get(f'/api/scripts/{a}').json()['characters']] == ['ONE']
    assert client.post(f'/api/builder/scripts/{a}/scenes/reorder', json={'scene_ids': [sb]}).status_code == 400
    assert client.post(f'/api/builder/lines/{lid}/move', json={'direction': 'sideways'}).status_code == 422
    assert client.post('/api/builder/scenes/99999/lines', json={'text': 'x'}).status_code == 404
    assert client.post('/api/builder/scripts/99999/scenes', json={'titles': ['x']}).status_code == 404
