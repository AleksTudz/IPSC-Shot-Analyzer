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

## Also fixed since 1.31.0

- **A video that failed to decode reported nothing at all.** If the first frame did not come back, the app said it could not find the shooter, while ffmpeg's error went to /dev/null — and the preview kept playing the same file perfectly, because it decodes a different way. Decoding is now retried with hardware acceleration off, and failures are logged with ffmpeg's own words.
- **Turning verbose logging on from the Help menu raised an error** and silently left it off.
- **The self-test now decodes video and traces something through it**, so `--selftest` from a terminal tells you whether a build works on your machine.

## Before you install

A beta. If something misbehaves, turn on verbose logging under Help and send the log.

**Windows** will say "Windows protected your PC" — the installer isn't signed. Click More info, then Run anyway.

**macOS** will say the app is from an unidentified developer. Right-click the app and choose Open, or System Settings → Privacy & Security → Open anyway. arm64 for Apple Silicon, intel for older Macs.

**Linux**: `sudo apt install ./ipsc-shot-analyzer_*.deb`, or make the AppImage executable and run it. Sound needs `libportaudio2`; without it the app runs silently.
