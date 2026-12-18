# Line Learner operator and rehearsal guide

## First rehearsal

Follow the [installation instructions](../README.md). Open **Rehearsal studio** at the top of the library or visit `/studio.html`. A direct link such as `/studio.html?script=1` selects a local database ID. Selecting a scene updates the URL with its scene ID so you can bookmark a rehearsal or refresh after new voices arrive. Select a production, a scene and the role to practice. Changing the studio role only changes this rehearsal. In the main app, Characters & Settings changes saved role assignments.

![Desktop rehearsal showing the original demo](desktop.png)

[Phone-sized screenshot](mobile.png)

**Read** pairs each of your turns with the preceding dialogue and intervening directions. Listen plays the cue and response. Move through the cards with Back and Next. A scene-opening line may have a physical action instead of a spoken cue.

**Drill** reads your cue, then waits about 1.5 seconds plus 0.45 seconds per word, bounded to 2.5–45 seconds. No microphone is required. Enable confirmation to hear your line after the gap. Next during the gap requests the answer immediately.

**Run** plays other characters and hides your words. Choose Tap Next, Type a response, or Listen on my server under Microphone & playback. Typed and recognized attempts produce a session-only comparison at scene end. A match tolerates contractions, fillers, some homophones and restarts. Review possible mishearings against the source. It is possible to miss genuine differences. Use the library Quiz and Flashcards for persisted progress. The studio does not overwrite saved progress, line timings or recordings.

### Controls

| Input | Action |
| --- | --- |
| Start / Space | Start or pause. Starting again replays the current turn |
| Back / left arrow | Previous turn in the selected mode |
| Next / right arrow | Advance or end a drill gap |
| Line / P | First four words, then the full line on another request during Run |
| Stop / Escape | Cancel playback, clear a pending response and release the microphone |
| “Line”, “Line please”, “Give me my line”, “Please give me my line” | Prompt during your Run turn |
| “Repeat” | Step back one turn |
| “Pause” | Stop listening. Resume with Start or Space |
| “Resume” | Replay the current turn while input is active |

Commands must be the whole response. Spoken commands require Listen on my server. Typed responses accept the same commands. Short utterances are easily misheard. Tap Line when in doubt. The original library shortcuts are Space, P, N and B.

### Sound check

1. Use localhost or HTTPS. Give the browser microphone permission. Open Microphone & playback and choose Test microphone. Speak, watch the meter move, then end the test. A test does not send audio.
2. After permission, select a microphone and optionally an output for clips on browsers supporting output selection. Device speech follows system routing. Try echo cancellation both ways if Bluetooth switches outputs.
3. Run a short scene. Start with manual responses, then enable listening. While partners speak, input is ignored. The browser sends short mono 16 kHz PCM segments to the same server after a pause, with a limit of 30 seconds per request. The server uses Vosk and returns text. No cloud speech API or saved files are required for recognition. A longer pause tolerance helps with mid-line actions. Speech during long network delays may be missed.
4. If the microphone fails, use Next. If playback is silent, check device speech availability, output selection and browser autoplay permissions. Choose Device voice to bypass stored clips. Stop before changing hardware. Test wake lock, background interruptions and earbuds on actual devices.

## Install optional voice services

Run from the checkout with the virtual environment active. Download the [Vosk English model](https://alphacephei.com/vosk/models) once on the application server.

```sh
python -m pip install vosk
mkdir -p data
curl -fL https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip -o data/speech.zip
unzip data/speech.zip -d data
ln -s vosk-model-small-en-us-0.15 data/speech-model
python -m pip install piper-tts
```

Restart the server. Install a Piper voice from Characters & Settings. If a character has a take, the studio plays it first, then tries matching generated dialogue or the assigned server voice. Failed clips fall back to device speech. Studio speed ranges from 0.80× to 1.40× in 0.05× steps. It multiplies the character rate. Changes apply immediately to recorded and generated clips, including previews, and on the next turn for synthesized speech. Response windows are independent of playback speed. Device speech also uses character pitch. Piper caches WAVs by voice, rate and text. Voice models and sidecar JSON live in `voices/`. Browser voices vary by device and may use their vendor's online services. Piper requests contain dialogue in query strings. Disable access logging at both the application and proxy for private scripts.

## Library and editing

- Script displays parsed lines and supports editing, recording or removing a take. Recordings are distinct from ephemeral recognition. A successful retake replaces the previous one.
- Builder creates scripts, cast, scenes and entries. Review speaker attribution, headings, lyric groups and parentheticals after import. Automatic parsing can combine adjacent turns. Music is represented as directions and spoken lyrics in this release.
- Rehearse provides ranges, loops, confirmation and gap controls. Quiz compares typed recall. Flashcards schedule reviews. Progress summarizes performance.
- The optional AI helper uses an OpenAI-compatible chat completions endpoint. Set LINELEARNER_AI_API to the API base, LINELEARNER_AI_MODEL to a served model and LINELEARNER_AI_KEY through the server environment. Leave unset for the public default. Requested analysis, context and scene suggestions can transmit excerpts. This integration is separate from speech recognition and TTS.

## Database and files

SQLite uses WAL and foreign keys. LINELEARNER_DB_PATH overrides `data/linelearner.db`. LINELEARNER_UPLOAD_DIR overrides `uploads/`. See [schema and additive migrations](../app.py) for types and defaults.

| Table | Key and data |
| --- | --- |
| scripts | id, title, source, created_at |
| scenes | id, script_id, title, order_idx, summary |
| lines | id, script_id, scene_id, character, text, kind, order_idx, is_mine, gap_seconds, recording_path, hint |
| characters | composite script_id + name, is_me, voice, server_voice, pitch, rate, gender, voice_manual |
| progress | line_id, level, reps, lapses, due_at, last_seen |
| sessions | id, script_id, lines_rehearsed, started_at |

Deleting a script cascades to its dependent rows. Character names on lines are text. The application handles rename and merge. Reviews use levels 0–5 with intervals of about 29 minutes, 1, 3, 7 and 14 days after advancement. This is a single-user schema. Studio results are in memory until a new run, selection change or reload.

Use the SQLite backup API for a live snapshot. For a consistent recording set, suspend edits and recording during backup. Keep backups outside the checkout with restricted permissions.

```sh
umask 077
dest="$HOME/line-learner-$(date +%Y%m%d-%H%M%S)"
mkdir "$dest"
sqlite3 data/linelearner.db ".backup '$dest/library.db'"
sqlite3 "$dest/library.db" 'PRAGMA integrity_check;'
cp -a uploads "$dest/"
```

Adapt paths for overrides. To restore, stop the service, retain the current DB including WAL and SHM companions and uploads separately, then restore the snapshot and matching uploads into clean paths. Verify a scene and recording before resuming. JSON export is useful for inspection but does not bundle media.

## API, checks and development

Run locally with `python -m uvicorn app:app --host 127.0.0.1 --port 8090 --no-access-log`. Inspect `/docs` for the interactive OpenAPI specification. There is no authentication. Restrict the whole service, including API and docs, to trusted users.

```sh
curl -fsS http://127.0.0.1:8090/api/health
curl -fsS http://127.0.0.1:8090/api/scripts
curl -fsS http://127.0.0.1:8090/api/voices
python -m pip install pytest httpx playwright
python -m pytest -q
node --test tests/partner.test.mjs
python -m playwright install chromium
```

Generate screenshots only from a clean demo database. In a dedicated demo checkout start the server on port 8317, then run `python tests/studio_browser.py` in another terminal. Set CHROMIUM_PATH if needed. The test runs with simulated capture at two viewport sizes. It cannot establish real microphone quality or physical device compatibility.

Studio playback uses a generation counter to discard stale speech results on navigation. [Partner logic](../static/partner.mjs) adapts Thomas Bailey’s [Line Runner](https://github.com/tvbailey/line-learner) with permission. [Speech endpoint](../speech.py) loads a shared model on demand and creates a recognizer per request. [Voice MCP](voices.md) is an independent operator tool. Generated cast clips are supported through the [private voice cache](voices.md). Accounts, offline sync and singing synthesis are still outside this release.
