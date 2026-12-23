**Still an alpha.** It does a lot more than the last one and it is still rough in places. Please
break it and tell me how.

### Which file do I want?

| File | For |
|---|---|
| `IPSC-Shot-Analyzer-1.30.0-Setup.exe` | Windows — the normal installer |
| `IPSC-Shot-Analyzer-portable.exe` | Windows — one file, no install, run it from a stick |
| `IPSC-Shot-Analyzer-arm64.dmg` | Mac with Apple Silicon (M1 and later) |
| `IPSC-Shot-Analyzer-intel.dmg` | Intel Mac, or Apple Silicon if the other one will not open |

Neither Mac build is signed yet, so the first launch needs right-click ▸ Open rather than a
double-click. Windows SmartScreen will also want "More info ▸ Run anyway".

---

## Matches: several stages as one film

The big addition since the last release. Analyse your stages one at a time as before, save each
one, then open **Match ▸ New match** (Ctrl+M) and put them together into a single film.

- **A timeline** you can actually see: every clip is a block as wide as it is long, with a ruler
  and a playhead. Drag to reorder, drag an edge to trim, click to scrub.
- **A music lane underneath it**, showing the track as a waveform. Drag the green block to move
  where the music starts, pull either edge to cut the head or the tail.
- **Play the whole film before exporting**, with sound — the stages' own audio at the levels you
  set, plus the music where you put it.
- **A title card you can design**: size, exact position and font for the title and subtitle, a
  dozen animations, and a picture behind them with its own fit, size, darkening and slow zoom
  or pan.
- **Sponsor logos** in a row on the card. Add as many as you like; they are laid out for you,
  each keeping its own shape.
- **Extra clips** that are not stages — an outro, bloopers — anywhere in the order you want.
- **Audio levels** as sliders: every clip's sound together, the music, and the finished film's
  output level.
- **Export presets** for YouTube and Instagram (vertical 1080×1920, with the HUD intact), a
  frame-rate choice limited to what your footage can actually produce, and named quality
  settings instead of a bare number.

## The overlay

- **The match name and the stage** are on screen, as two objects you can place where you like.
- **A placing box** showing where you came on that stage in your division, with your combined
  placing beneath — filled in automatically when you fetch results from Shoot'n Score It.
- **Shots fired against the stage minimum**, so make-up shots are obvious on the end screen.
- **Stage win** marking, with something rather flashier on the end screen.
- **Club names are written out in full.** They used to be cut short with an ellipsis.
- **The splits panel holds still** for the whole run instead of appearing partway through and
  growing at every shot.
- **The name tag sits further from the shooter**, with a leader line, and you can choose when it
  shows: always, before the beep, during the course, or at both ends only.

## Tracking

Top-down tracking has been rebuilt. The old one scored candidates on colour alone, which is how
a line of fault tape — large, bright, permanently there — could win and keep the trace for the
rest of the run. It now picks person-shaped lumps and holds on to the shooter's own patch, which
carries them through standing on the mark where they stop differing from the empty bay
altogether. On the test footage the error went from a median of 14 px (worst 67) to a median of
5 px (worst 6), with no swaps onto the RO even when he is dressed almost identically.

It also remembers a shooter between stages, so pointing at them on stage one helps on stage two.

## DMR

Full support for DMR as shot in Sweden: points rather than hit factor, the divisions from the
rulebook, par-time points rounded the way the rules say, and categories.

## Not losing work

- **Autosave**, with recovery if the app stops unexpectedly.
- **Undo for everything**, kept in both the autosave and the saved file.
- **It asks before closing** with an unsaved stage or match.
- **Every export is checked before it is handed to you.** A cancelled one deletes its half-written
  file instead of leaving something that will not play.

## When something goes wrong

- The version is in the window title, so you can say which build you are on.
- **Help ▸ Copy diagnostics** puts your versions, ffmpeg, screens and scaling on the clipboard.
- **Help ▸ Verbose logging** writes a detailed log; **Help ▸ Open log folder** finds it. Turn it
  on, reproduce the problem, and send me the file.

---

### Known rough edges

- The Mac builds are unsigned, and the macOS side has had far less testing than Windows.
- Sound in the match preview is new. If it is out of step with the picture, tell me roughly by how
  much and whether it drifts over the film or stays constant — they are different causes.
- Shoot'n Score It gives time, points, division, club and placings, but not the A/C/D breakdown.
  For hits, open the stage page and use **Paste a row** instead.
- Sponsor logos are one centred row. Corners and second rows are not a thing yet.
- Top-down tracking still wants you to click the shooter once to start it off.
