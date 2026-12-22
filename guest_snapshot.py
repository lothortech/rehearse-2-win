"""Build a new, non-public guest export outside static/. Never copies actor recordings."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3

from cast_audio import ROOT, decorate

parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
parser.add_argument("--script", type=int, required=True)
parser.add_argument("--role", required=True)
parser.add_argument("--user", required=True)
parser.add_argument("--database", type=Path, default=ROOT.parent / "linelearner.db")
args = parser.parse_args()
os.umask(0o077)
out = args.output.resolve()
if (Path(__file__).resolve().parent / "static") in [out, *out.parents]:
    parser.error("Use a private directory outside static")
db = sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True)
db.row_factory = sqlite3.Row
db.execute("BEGIN")
def rows(sql):
    return [dict(r) for r in db.execute(sql, (args.script,))]
script, = rows("SELECT id,title FROM scripts WHERE id=?")
scenes = rows("SELECT id,title FROM scenes WHERE script_id=? ORDER BY order_idx")
lines = rows("SELECT id,script_id,scene_id,kind,character,text FROM lines WHERE script_id=? ORDER BY order_idx")
db.close()
names = sorted({l["character"] for l in lines if l["kind"] == "dialogue"})
if args.role not in names:
    parser.error("Unknown role")
out.mkdir(parents=True, exist_ok=False)
(out / "audio").mkdir()
for line in decorate(lines, args.script):
    if line.get("cast_audio"):
        key = line.pop("cast_audio").split("/")[-1]
        line.pop("cast_voice")
        shutil.copyfile(ROOT / (key + ".wav"), out / "audio" / f"{line['id']}.wav")
        line["cast_audio"] = f"/api/takes/{line['id']}"
show = dict(guest=True, script=script, scenes=scenes, lines=lines,
            characters=[dict(name=name, is_me=name == args.role) for name in names])
(out / "show.json").write_text(json.dumps(show))
password = secrets.token_urlsafe(20)
salt = secrets.token_bytes(16)
digest = hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024**2)
(out / "account.json").write_text(json.dumps(dict(name=args.user, salt=salt.hex(), hash=digest.hex())))
(out / "credentials.txt").write_text(f"Username: {args.user}\nPassword: {password}\n")
print(f"Exported {len(scenes)} scenes. Keep credentials.txt private and outside the deployment.")
