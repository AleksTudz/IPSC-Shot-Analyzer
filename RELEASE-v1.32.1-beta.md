Shooter tracking has been rebuilt. It now follows what the box you draw is *made of*, instead of the exact pixels that were in it.

## Why it kept losing the shooter

The old tracker took a patch of pixels the moment you drew the box, and looked for that patch again in each frame. Seen from above — or from off to the side, as a lot of this footage is — a shooter turns constantly, and a patch of somebody facing north matches the same person facing east hardly at all. So the trace let go the first time they moved properly, and then either sat on the gravel or jumped to whatever happened to score best that second. That is a flaw in the method, not something that could be tuned out.

## What it does now

What does not change when a person turns is what they are made of.

**Colour proportions, measured against the whole bay.** The colours that identify the shooter are the ones common inside the box and rare both just outside it and across the entire frame. Whatever the ground is made of — gravel, grass, sand — the model loses interest in it, because there is so much of it everywhere.

**The box keeps its shape.** Its width, height and aspect set the search area and are compared against each candidate, rather than the box being reduced to a centre point and a radius. That matters on angled footage, where a person is much taller than wide.

**The parts are counted and watched.** A cap stays about so many pixels and a torso about so many more, each with its own shape. When those proportions change abruptly, the trace has been handed to something else — the ground, a shadow, the RO — and it stays where it was rather than following.

**Movement confirms, it does not decide.** In a tight perimeter the shooter is usually the only thing moving quickly, but they also stand still to shoot, so movement can support a candidate and is never required.

## How well it works

Measured by seeding on the Range Officer, whose red shirt can be found automatically and so scored without anyone's judgement in the loop: the trace stays on them for 82%, 93%, 79% and 73% of frames across four runs on three clips, against 30%, 13%, 79% and 71% for the old tracker. Better on two, level on two, worse on none.

Honest limit: that test follows a red shirt, which is the easiest case for a method built on colour, and the problem that prompted this was a black shirt on grey gravel. It is evidence the method is sound, not proof that any particular clip now works. The old patch matching is kept as a fallback for when the new tracker returns nothing at all.

## The splits panel no longer jumps

In exports — but not in the preview — the splits list retracted and slid back in on every
shot. It was caught in two animations meant for whole blocks of furniture: the intro slide,
because it sits in the band along the top of the picture, and a second pass that replayed
that same slide over the entire panel each time a split landed. It now holds one place from
the first frame to the last, and the splits animate into it, which is what a list that fills
up has to do to be readable.

Why only in the export: that slide lasts 250 ms. The preview drops frames while scrubbing and
rarely lands inside the window; an export renders every frame, so about seven in a row fall
inside it and the whole slide plays out on each shot.

"Animate splits" now governs the row that has just landed, which is what it was always meant
to mean.

## The cover picture is fitted on purpose, not by accident

A photograph is rarely the shape of the film it opens, and until now the app quietly cropped
to the middle. Pick a cover whose shape differs from the export format and it now shows you
that picture as it will actually come out, in both shapes a match can be exported as —
landscape and vertical — side by side, each with its frame edge marked and thirds drawn to
judge the crop against.

Crop to fill, fit inside, stretch, or position by hand, with zoom and a left-right and
up-down position for the part worth keeping. A wide team photo survives a landscape crop and
loses half its people at 9:16, which is the sort of thing only visible by looking — so the
question is asked when the picture is chosen rather than discovered after an export. A
picture already the right shape is not interrupted, and a "Fit…" button reopens the dialog
whenever you want it.

Panning is new: which part of an oversized picture survived used to be the middle, always.

## Also fixed since 1.31.0

- **A video that failed to decode reported nothing at all.** If the first frame did not come back, the app said it could not find the shooter, while ffmpeg's error went to /dev/null — and the preview kept playing the same file perfectly, because it decodes a different way. Decoding is now retried with hardware acceleration off, and failures are logged with ffmpeg's own words.
- **Turning verbose logging on from the Help menu raised an error** and silently left it off.
- **The self-test now decodes video and traces something through it**, so `--selftest` from a terminal tells you whether a build works on your machine.

## Before you install

A beta. If something misbehaves, turn on verbose logging under Help and send the log.

**Windows** will say "Windows protected your PC" — the installer isn't signed. Click More info, then Run anyway.

**macOS** will say the app is from an unidentified developer. Right-click the app and choose Open, or System Settings → Privacy & Security → Open anyway. arm64 for Apple Silicon, intel for older Macs.

**Linux**: `sudo apt install ./ipsc-shot-analyzer_*.deb`, or make the AppImage executable and run it. Sound needs `libportaudio2`; without it the app runs silently.
