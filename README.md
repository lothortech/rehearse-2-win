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

### Listen through the show

Keep your character selected, choose a starting scene, and press **Listen** in the mode row, then **Start**. Every voice plays, including yours. Your lines appear on a gold background with your chosen size and weight. Playback continues through scene changes without waiting for a response. The studio link preserves the selected role in Listen mode.

For playback without highlighting, choose the starting scene in Rehearsal Studio, select **None — Listen** under **My role**, and press **Start**. Playback continues through the remaining scenes without requesting a microphone or waiting for responses. Stage directions appear on screen. Back and Next cross scene boundaries. Pause and resume replay the current turn. Choose a character to return to Read mode.

**Only turns with cast audio or recordings** skips turns without saved audio. It starts checked when the show has generated voices and all uncovered lines are uppercase, a common musical script convention. Uncheck it to include uncovered turns using speech synthesis. The filter checks audio availability, so an unvoiced spoken line can also be skipped. Add `&listen=1` to a studio link that already contains a script and scene to open in listening mode.

### Make your lines easier to read

Select a role and open **My line appearance** below the practice modes. Choose 100%, 125%, 150%, or 200% and Regular or Bold. Your lines and revealed hints default to 125% bold. Cue text and stage directions keep their original styling. Settings are stored in this browser when local storage is available.

### Scroll and rehearse a scene

Open **Scenes** from the studio. Choose **All lines** to see a full scene with directions. A selected role shows its individual dialogue turns, each with the preceding and following dialogue in the same scene. The reader merges shared cues, marks gaps with a dashed rule and highlights the selected role in gold. Group parts keep their own speaker labels.

Tap **Play** or any playable line to start there. Playback automatically reads your lines too. Scroll to read ahead and press **Follow off** to resume following the active line. Previous and Next scene skip scenes without the chosen role. Playback & text lets you stop at the scene boundary, change speed, or include unvoiced text using browser speech. The audio-only filter skips unrecorded turns during playback while keeping them visible.

### Separate guest access

See [Guest deployment](docs/guest.md) for the standalone read-only service, account creation, NGINX configuration and revocation. Keep the owner service off the public internet.

### Shared lines and rehearsal roles

Scenes and Studio use the same role list. A combined speaker label keeps its text, line ID, speaker credit and audio. Each participating actor sees that turn once in their own part. Read, Drill, Run and Listen all use the same assignments. The full scene still plays each turn once. Group membership changes which turns are highlighted, including unvoiced music. It does not create a separate vocal track for each singer.

Named lists accept commas, ampersands, plus signs, standalone “and” and period-space separators. Configure production-specific assignments in a private copy of `static/role-groups.json` on each host. Use the production ID as a key. Example for a fictional production follows.

```json
{
  "1": {
    "groups": {
      "GIRLS": ["MIRA", "KAY", "FEMALE ENSEMBLE"],
      "THE GIRLS": ["MIRA", "KAY", "FEMALE ENSEMBLE"],
      "ALL GIRLS": ["MIRA", "KAY", "FEMALE ENSEMBLE"]
    },
    "labels": {"MIRA KAY": ["MIRA", "KAY"]},
    "ensemble": ["FEMALE ENSEMBLE", "MALE ENSEMBLE"],
    "all": "scene"
  }
}
```

Groups map exact labels to individual names. Labels can correct ambiguous OCR speaker tags before group expansion. With scene scope, ALL includes roles identified in that scene and the configured ensemble. ALL BUT excludes the named role. The reader cannot infer a silent entrance or an actor doubling in a second part. Check ensemble assignments against your own blocking. Keep show-specific configuration outside public commits.

## Music rehearsal

The owner studio supports synchronized piano mixes, a phone-sized bass staff, original score pages, loops and MIDI downloads. See the [music setup and controls](docs/music.md). Production materials stay outside the repository.
