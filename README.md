# Line Learner

**[Rehearsal studio guide](docs/guide.md) · [Voice MCP](docs/voices.md) · [Changes](CHANGELOG.md)**

![Line Learner rehearsal studio](docs/desktop.png)

A self-hosted rehearsal app for actors. Pick a role, hear the rest of the cast through browser speech, and practice your lines in the gaps. Record a take, loop a scene, quiz yourself, or review flashcards.

## Try it locally

Use Python 3.11 or newer. From the repository root on macOS or Linux, run

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8090
```

Open [Line Learner](http://127.0.0.1:8090). An empty database loads **The Last Lantern**, an original two-act musical about five islanders trying to guide a boat home with a bicycle, a mirror and a very bright pear display.

1. Start in The Lamp Room as Mira. Listen for Otis to finish, then speak during the gap. Try Prompt if you forget the words.
2. Switch to Otis and replay the same exchange. Try recording a line and playing it back.
3. Jump to The Breakwater in Act II and loop the signaling sequence.
4. Try importing the [Markdown libretto](examples/the-last-lantern.md) or [plain text edition](examples/the-last-lantern.txt) under a new title. Both contain six scenes, six music cues and five roles. Music cues appear as directions and lyrics are spoken.

Browser voices require no API key. For optional server voices install `piper-tts` before downloading a voice. Scanned PDF import requires the Tesseract executable. The AI helper is disabled by default. Configuring `LINELEARNER_AI_API`, `LINELEARNER_AI_MODEL` and `LINELEARNER_AI_KEY` enables requests to your chosen provider, which can include script excerpts.

## Privacy

This version has no login. Keep it on localhost or a trusted private network. Microphone access requires localhost or HTTPS. Keep private source material outside the checkout. Local databases, recordings and voice caches live under ignored runtime directories. Review staged files before publishing changes.

## Tests

Run `python -m pip install pytest httpx` and then `python -m pytest -q`. The optional browser selection test also requires Playwright and Chromium.
