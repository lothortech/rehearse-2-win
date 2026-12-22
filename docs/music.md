# Music rehearsal

Open **Music** from Studio or Scenes on an owner installation with a matching production. The player opens at the first bass entrance. **From start** switches to the full vocal mix and begins at the first sounding measure. To include an instrumental introduction as silence, turn off **Skip rests**, select the first measure and press Play.

- **Bass only** isolates the assigned lower voice. **Bass prominent** retains quieter vocal cues. **All voices** plays the combined vocal pitches. **Choir bass only** isolates the separate choir assignment.
- **Bass staff** follows the current measure with up to three upcoming measures. Tap an upcoming measure to jump there. Use the printed system or full page for lyrics, other voices and dialogue cues.
- **Entrance** jumps to the next sounding passage or marked entrance. Select a speed or loop an inclusive range of printed measure numbers. Fixed repetitions are included in the timeline.
- Download the selected MP3, optional bass excerpts or multitrack MIDI. Speed and skip settings affect browser playback only.

## Configure an owner installation

Use a trusted private server. Files under static are accessible to anyone who can reach the owner service. Git exclusions prevent accidental commits and provide no access control. Keep the separate guest allowlist in place.

Place a local catalog in `static/private-music/catalog.json` mapping script IDs to directory names, for example `{"1":"demo"}`. Under that directory provide the following assets.

| File | Contents |
|---|---|
| settings.json | Title, part, assignment note, section map, optional entrance numbers and excerpt flag |
| timeline.json | Ordered rows of printed bar number, start seconds, first bar of printed system, page number, active groups |
| Bass.mp3, Guide.mp3, All.mp3, Choir.mp3 | Synchronized piano renders of identical duration, including rests |
| Parts.mid | Editable MIDI with tempo map and separate part tracks |
| Bass-excerpts.mp3 | Optional shortened audio when excerpts is true |
| b1.svg, s1.jpg, p1.jpg | Staff by sounding bass or choir bar, printed system by starting bar, and page by number |

Example settings and a two-bar timeline follow.

```json
{"title":"Demo","part":"Bass","note":"Lower staff","sections":{"1":"Opening"},"entrances":[2],"excerpts":false}
```

```json
[[1,0,1,1,["choir"]],[2,2,1,1,["bass","other"]]]
```

Use an empty array for a silent measure. Include notes sustained across barlines in each affected row. Repeat printed numbers in performance order. Each mix needs a matching active group. Bass and choir share one staff image slot per bar. The player reads prepared assets directly and requires no database migration or voice provider. Engraving, transcription and audio rendering are separate preparation steps.
