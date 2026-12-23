# Changes

## Guest scene rehearsal

- Show only preceding cues and selected turns in guest role playback. Keep stage directions in script order and style parentheticals separately.

## Music rehearsal

- Added optional owner music links, synchronized score views, piano mixes, entrance navigation, tempo control, measure loops and downloads.
- Excluded private music assets from version control.

## Phase 5 · Private cast playback

- Fine-tune studio speed in 5% steps during clip playback. Previews now use the character rate too.

- Added two MCP actions for saved Qwen3 profiles and a resumable batch renderer.
- Added scene voice previews and generated clip playback, with a standard-speech bypass.
- Kept personal recordings separate and invalidated stale dialogue when the script or voice changes.

## Phase 1 · Rehearsal studio preview

- Added a separate responsive studio with role switching, Read, Drill, Run, staged hints, manual advancement, typed responses and end-of-scene comparison.
- Adapted Line Runner comparison and timing logic. Added optional self-hosted Vosk transcription, microphone meter, device selectors, echo cancellation and pause settings.
- Added an optional Qwen3 ComfyUI MCP adapter, operator guides, screenshots and tests. The adapter is separate from playback.
- Preserved the original library, SQLite schema, saved roles and recordings. No user migration is required.

## Initial public baseline

- Published the library, editor, rehearsal controls, quiz and spaced review with The Last Lantern in Markdown and plain text.

## Scene reader and guest access

- Added continuous, scrollable rehearsal, adjacent dialogue filtering, tap-to-play and scene navigation.
- Added an isolated read-only cast export, authenticated reader, NGINX and systemd templates, and guest boundary tests.

## Cast Studio and role membership

- Enabled all four rehearsal modes and optional server speech recognition for authenticated cast users.
- Added password changes with persistent salted hashes and session revocation.
- Shared dialogue now appears under participating roles in Scenes and Studio. Original credits and audio references are preserved.
