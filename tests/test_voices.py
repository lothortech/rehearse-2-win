"""Voice pool and auto-assignment tests for Line Learner."""
import sqlite3
import tempfile
from pathlib import Path

import app


FAKE_VOICES = [
    "en_US-ryan-high", "en_US-lessac-medium",          # male
    "en_US-kristin-medium", "en_US-amy-medium",        # female
    "en_US-kathleen-medium", "en_GB-jenny_dioco-medium",  # female
]


def _fake_voice_dir(tmpdir):
    for name in FAKE_VOICES:
        Path(tmpdir, name + ".onnx").touch()
    return Path(tmpdir)


def _fresh_db(tmpdir):
    conn = sqlite3.connect(Path(tmpdir, "test.db"))
    conn.row_factory = sqlite3.Row
    conn.executescript(app.SCHEMA)
    for table, col, typ in app.MIGRATIONS:
        try:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
        except sqlite3.Error:
            pass
    conn.execute("INSERT INTO scripts (id, title, source) VALUES (1, 't', 'text')")
    conn.commit()
    return conn


def test_voice_gender_mapping():
    assert app._voice_gender("en_US-ryan") == "male"
    assert app._voice_gender("en_GB-jenny_dioco") == "female"
    assert app._voice_gender("en_xx-someone_female") == "female"
    assert app._voice_gender("en_xx-someone") == "any"


def test_round_robin_disperses_across_pool():
    with tempfile.TemporaryDirectory() as tmp:
        app.VOICE_DIR = _fake_voice_dir(tmp)
        conn = _fresh_db(tmp)
        for i in range(6):
            conn.execute("INSERT INTO characters (script_id, name) VALUES (1, ?)", (f"CHAR{i}",))
        conn.commit()
        app.auto_assign_voices(conn, 1)
        voices = [r["server_voice"] for r in conn.execute(
            "SELECT server_voice FROM characters ORDER BY rowid")]
        conn.close()
        assert set(voices) == set(FAKE_VOICES), voices


def test_gender_pools_filter_assignment():
    with tempfile.TemporaryDirectory() as tmp:
        app.VOICE_DIR = _fake_voice_dir(tmp)
        conn = _fresh_db(tmp)
        conn.execute("INSERT INTO characters (script_id, name, gender) VALUES (1, 'M', 'male')")
        conn.execute("INSERT INTO characters (script_id, name, gender) VALUES (1, 'F', 'female')")
        conn.commit()
        app.auto_assign_voices(conn, 1)
        got = {r["name"]: r["server_voice"] for r in conn.execute(
            "SELECT name, server_voice FROM characters")}
        conn.close()
        assert app._voice_gender(got["M"]) == "male"
        assert app._voice_gender(got["F"]) == "female"


def test_manual_voice_choice_is_preserved():
    with tempfile.TemporaryDirectory() as tmp:
        app.VOICE_DIR = _fake_voice_dir(tmp)
        conn = _fresh_db(tmp)
        conn.execute(
            "INSERT INTO characters (script_id, name, server_voice, voice_manual) "
            "VALUES (1, 'KEEPME', 'en_US-ryan-high', 1)")
        conn.execute("INSERT INTO characters (script_id, name) VALUES (1, 'AUTOONE')")
        conn.commit()
        app.auto_assign_voices(conn, 1)
        got = {r["name"]: r["server_voice"] for r in conn.execute(
            "SELECT name, server_voice FROM characters")}
        conn.close()
        assert got["KEEPME"] == "en_US-ryan-high"
        assert got["AUTOONE"] in FAKE_VOICES
