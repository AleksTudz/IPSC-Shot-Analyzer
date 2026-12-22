# v1.19.0 — alpha

First published build. Everything here works and is covered by tests, but it has had no use outside
development: expect rough edges, and keep a copy of anything you care about.

**Windows:** download `IPSC-Shot-Analyzer-Setup.exe` below. It installs per-user, so it needs no admin
rights. Nothing else to download — Python and ffmpeg are inside it. SmartScreen will warn on first run
because the build is not code-signed: *More info* → *Run anyway*.
`IPSC-Shot-Analyzer-portable.exe` is the same app as a single file; it unpacks on every launch, so it
takes a few seconds to start.

**macOS:** `IPSC-Shot-Analyzer.dmg`.

## What it does

Analyses IPSC shooting video and renders it with an overlay: a run timer, a shot timeline, splits, and a
result screen. Three ways of looking at a stage — head-cam (HUD), top-down, and side by side, which can
mix a head-cam and a drone clip of the same stage.

### Finding the shots
- The start beep and every shot found from the audio, with the gun's movement used to reject false
  positives on head-cam footage.
- Manual correction of any shot, with the time measured from the nearest bang to the beep.
- A learning model that improves from your corrections, kept **per shooter**, so it adapts to how each
  person shoots.
- Bang-stepping (`.` / `,`), playback from 5 % to 200 %, and a waveform seek bar for checking shots quickly.

### Scoring
- IPSC, USPSA, IDPA, SRA and **DMR** (SDSSF). DMR is scored on points with par-time points rounded to a
  tenth, checked row by row against a published stage.
- Hits, penalties, power factor, hit factor, and a Category field (Lady / Junior / Senior / Super Senior).
- **Minimum shots** per stage, so the result screen shows whether make-ups were needed.
- **Stage win** marks a card with a sight-picture treatment: range rings, a radar sweep, lock-on brackets.

### Output
- Presets for YouTube, web, messaging and **Instagram** — 1080×1920 vertical, fitted across the full width
  over a blurred backdrop rather than cropping the sides off the bay.
- Trim, result-screen effects, animated bullet holes, intro animations, a customisable overlay.
- **Matches**: several stages in order, plus extra clips such as an outro or bloopers, with a title card and
  a music bed. Exported by joining the parts without re-encoding, so nothing is compressed twice.

### Keeping your work
- **Autosave**, atomic writes, crash recovery, and *Revert to opened version*.
- **Undo and redo** across everything that changes a stage or a match, kept in the file so it survives
  closing the app.

## Known gaps

- Tracking can still lose a shooter under conditions I have not been able to reproduce. If it happens,
  the clip is the useful thing to report.
- The DMR par-time **factor** defaults to 0.05. That reproduces the stage it was checked against, but one
  stage cannot separate 0.05 from anything between 0.038 and 0.051 once the result is rounded. It is a
  per-stage setting, so set it to whatever your match uses.
- Reordering a match is Up/Down buttons, not drag and drop. Fine for six stages, tedious for twenty.
- Not code-signed on either platform.

Full history in [CHANGELOG.md](CHANGELOG.md).
