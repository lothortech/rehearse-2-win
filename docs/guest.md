# Read-only cast access

One guest instance serves one account and one exported production. It runs independently of the owner server. An authenticated reader can read and save the entire snapshot, including generated audio. Only export material you are authorized to share. The default role is a display preference. The guest service has no owner database, personal recordings, progress or editing endpoints. Choose Studio from Scenes to open Read, Drill, Run and Listen. Guest Run can use the microphone with permission, typed responses or manual advancement.

## Build a private snapshot

Run in the owner checkout with a new destination outside the repository. Use your own script ID and exact role label.

```sh
python guest_snapshot.py "$HOME/cast-release" --script 1 --role OTIS --user actor
```

This reads SQLite in read-only mode. The output contains show.json, audio/, account.json with a salted scrypt hash, and a private credentials.txt. Share the login securely. Never deploy the plaintext file. Snapshot contents stay fixed until replaced. Changes to owner edits, progress and recordings do not sync.

## Linux service

Use a dedicated host directory under /opt/linelearner-guest with guest.py, speech.py and a static/ directory containing scenes.html, scenes.css, scenes.js, studio.html, studio.css, studio.js, roles.mjs, role-groups.json, partner.mjs, mic.js, password.html and login.html. Create a virtual environment in env/ with fastapi, uvicorn and python-multipart. For speech, install vosk and place the English model in data/speech-model under the guest directory. The guest instance transcribes in memory without saving audio. The proxy allows up to 960000 bytes on /api/speech and keeps the smaller request limit for forms. Create a system group named llcastread. Install show.json, account.json and audio/ under /var/lib/linelearner-cast owned by root with group llcastread. Give the group read and directory traversal permissions only. Deny access to other users. Keep the service code root-owned.

Install deploy/guest.service as /etc/systemd/system/linelearner-guest.service. Supply /etc/linelearner-guest.env with these values, replacing the example host and addresses.

```ini
GUEST_STORE=/var/lib/linelearner-cast
GUEST_HOST=cast.example.org
GUEST_BIND=100.64.0.10
GUEST_PROXY=100.64.0.11
```

Run `sudo systemctl daemon-reload` and `sudo systemctl enable --now linelearner-guest`. Use one worker. Sessions live in process memory for up to 12 hours. Restarting logs everyone out. Sign-out revokes the session. The server limits login attempts across the instance to 12 per minute. Restrict network access to your proxy. The app checks its actual peer address and the hostname, so keep Uvicorn proxy header processing disabled.

## HTTPS at the proxy

Render deploy/guest.nginx with the guest hostname, backend address and an existing TLS configuration snippet. The upstream connection uses HTTP inside the encrypted private network. Point the new virtual host exclusively at the guest port. Preserve the browser Origin and Host. Keep the owner port private. Validate the config before enabling the new site. If using a CDN, use authenticated TLS to the origin and bypass caching for the entire hostname. Do not cache login, scripts or audio.

Test an incorrect password, a valid login, playback and sign-out. Signed-out API and audio requests must return 401. Other scripts and owner APIs return 404 after login. Run `python -m pytest tests/test_guest.py` with pytest and httpx installed for automated checks.

## Update or revoke

Stop the service before replacing the snapshot. Rebuild into a fresh private directory and replace the three deployed items with the same permissions. After a user changes their password, the persistent hash in the systemd state directory takes precedence over account.json. To reset a forgotten password, stop the service, replace account.json with the new account hash and move any /var/lib/linelearner-guest/password.json override into a protected backup outside the service before restarting. Restart the service to apply changes and invalidate sessions. To revoke access immediately, stop the service and disable the guest virtual host.


## Change a password

Choose Change password from Scenes or Studio. Enter the current password and repeat a new password of 12–128 characters. Saving writes a salted hash atomically and signs out every session. Sign in again with the new password. The original credentials file does not update. The production snapshot remains read-only. The guest instance uses a single account, so everyone using it shares the change.

## Role view in Scenes

Signed-in actors see the preceding dialogue cue and their own turn, with all stage directions in the selected scene shown in italics. Parentheticals remain visible even when their surrounding dialogue is hidden. Consecutive turns appear once. Playback skips standalone directions. Select **All lines** for the entire scene. The owner role view retains its following line.
