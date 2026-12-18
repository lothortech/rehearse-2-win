"""Generate a private rehearsal cache. Run from the application directory."""
import argparse
import os
import sqlite3
import subprocess
import time
import tempfile
import wave
from pathlib import Path

from cast_audio import ROOT, key_for, profiles, spoken
from tools import voice_mcp as api


def wait(job, timeout=300):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        info = api.voice_result(job)
        if info["status"] == "success":
            return info["audio"]
        if info["status"] != "pending or unavailable":
            raise RuntimeError(f"{job}: {info['status']}")
        time.sleep(1)
    raise TimeoutError(job)


def fetch_wav(file, target):
    response = api.httpx.get(api.base + "/view", params=file, trust_env=False, timeout=60)
    response.raise_for_status()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        output = Path(tmp) / "take.wav"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", "pipe:0",
                        "-map_metadata", "-1", "-ac", "1", "-ar", "24000",
                        "-af", "loudnorm=I=-19:TP=-2:LRA=9", str(output)],
                       input=response.content, check=True)
        with wave.open(str(output), "rb") as wav:
            if wav.getnframes() < 2400:
                raise ValueError("Short audio")
        os.replace(output, target)


def turns(db, script_id, scene=None):
    cast = profiles(script_id)
    db.row_factory = sqlite3.Row
    rows = db.execute("""SELECT * FROM lines WHERE script_id=? AND kind='dialogue'
        AND (? IS NULL OR scene_id=?) ORDER BY is_mine, order_idx""", (script_id, scene, scene))
    for line in rows:
        profile = cast.get(line["character"])
        if profile and spoken(line["text"]) and not line["recording_path"]:
            yield line, profile, ROOT / (key_for(line, profile) + ".wav")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("script", type=int)
    parser.add_argument("--scene", type=int)
    parser.add_argument("--render", action="store_true", help="Submit missing clips")
    args = parser.parse_args()
    path = Path(os.getenv("LINELEARNER_DB_PATH", "data/linelearner.db"))
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    for line, profile, target in turns(db, args.script, args.scene):
        if target.exists():
            continue
        print(line["id"], profile, flush=True)
        if args.render:
            job = api.render_profile(spoken(line["text"]), profile)
            fetch_wav(wait(job)[0], target)


if __name__ == "__main__":
    main()
