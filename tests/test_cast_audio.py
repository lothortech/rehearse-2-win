import sqlite3

from fastapi import FastAPI
from fastapi.testclient import TestClient
import cast_audio as cast


def test_take_tracks_dialogue_and_voice(tmp_path, monkeypatch):
    monkeypatch.setattr(cast, "ROOT", tmp_path)
    path = tmp_path / "test.db"
    def connect():
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        return conn
    db = connect()
    db.execute("create table lines(id,script_id,character,text,kind,recording_path)")
    db.execute("insert into lines values(1,1,'MIRA','Hello (waves) again','dialogue','mine.webm')")
    db.commit()
    line = dict(db.execute("select * from lines").fetchone())
    manifest = tmp_path / "1.json"
    manifest.write_text('{"MIRA":"ll_test"}')
    key = cast.key_for(line, "ll_test")
    assert cast.spoken(line["text"]) == "Hello again"
    assert key == cast.key_for(dict(line, text="Hello (turns) again"), "ll_test")
    assert key != cast.key_for(dict(line, character="OTIS"), "ll_test")
    assert "cast_audio" not in cast.decorate([line], 1)[0]
    (tmp_path / (key + ".wav")).write_bytes(b"sample")
    url = cast.decorate([line], 1)[0]["cast_audio"]
    assert line["recording_path"] == "mine.webm"
    app = FastAPI()
    app.include_router(cast.cast_router(connect))
    client = TestClient(app)
    assert client.get(url).content == b"sample"
    manifest.write_text('{"MIRA":"ll_other"}')
    assert client.get(url).status_code == 404
    manifest.write_text('{"MIRA":"ll_test"}')
    db.execute("update lines set text='Goodbye'")
    db.commit()
    assert client.get(url).status_code == 404
    db.close()
