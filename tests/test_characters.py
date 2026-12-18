"""Character rename/merge/delete tests for Line Learner."""
import sqlite3
import tempfile
from pathlib import Path

import app


def _fresh_db(tmpdir):
    conn = sqlite3.connect(Path(tmpdir, "chars.db"))
    conn.row_factory = sqlite3.Row
    conn.executescript(app.SCHEMA)
    for table, col, typ in app.MIGRATIONS:
        try:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
        except sqlite3.Error:
            pass
    conn.execute("INSERT INTO scripts (id, title, source) VALUES (1, 't', 'text')")
    conn.execute(
        "INSERT INTO characters (script_id, name) VALUES (1, 'MIRA'), (1, 'SOL'), (1, 'HOLD IT THERE,')"
    )
    conn.execute(
        "INSERT INTO lines (script_id, character, text, kind, order_idx) VALUES (1, 'MIRA', 'hi', 'dialogue', 1)"
    )
    conn.execute(
        "INSERT INTO lines (script_id, character, text, kind, order_idx) VALUES (1, 'HOLD IT THERE,', 'song', 'dialogue', 2)"
    )
    conn.commit()
    conn.close()


def test_rename_merges_into_existing(tmp_path):
    app.DB_PATH = Path(tmp_path, "chars.db")
    _fresh_db(tmp_path)
    app.rename_character(1, "HOLD IT THERE,", app.Rename(new_name="SOL"))
    conn = sqlite3.connect(app.DB_PATH)
    conn.row_factory = sqlite3.Row
    count = conn.execute("SELECT COUNT(*) AS n FROM characters WHERE script_id = 1").fetchone()["n"]
    assert count == 2, "merge should remove the duplicate character row"
    who = conn.execute("SELECT character FROM lines WHERE order_idx = 2").fetchone()["character"]
    assert who == "SOL", "lines should move to the merged character"
    conn.close()


def test_rename_plain(tmp_path):
    app.DB_PATH = Path(tmp_path, "chars.db")
    _fresh_db(tmp_path)
    app.rename_character(1, "MIRA", app.Rename(new_name="DWIGHT"))
    conn = sqlite3.connect(app.DB_PATH)
    conn.row_factory = sqlite3.Row
    names = {r["name"] for r in conn.execute("SELECT name FROM characters WHERE script_id = 1")}
    assert names == {"DWIGHT", "SOL", "HOLD IT THERE,"}
    who = conn.execute("SELECT character FROM lines WHERE order_idx = 1").fetchone()["character"]
    assert who == "DWIGHT"
    conn.close()


def test_delete_unassigns_lines(tmp_path):
    app.DB_PATH = Path(tmp_path, "chars.db")
    _fresh_db(tmp_path)
    app.delete_character(1, "MIRA")
    conn = sqlite3.connect(app.DB_PATH)
    conn.row_factory = sqlite3.Row
    n = conn.execute("SELECT COUNT(*) AS n FROM characters WHERE name = 'MIRA'").fetchone()["n"]
    assert n == 0
    who = conn.execute("SELECT character FROM lines WHERE order_idx = 1").fetchone()["character"]
    assert who == "?", "deleted character's lines should become unassigned (?)"
    conn.close()
