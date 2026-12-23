Alpha 1.30.1 — the top-down tracker now stays on the shooter you draw a box around.

## What changed

On a clip where the shooter wore a black shirt, the trace left them within two seconds and followed the Range Officer for the rest of the stage. Three separate faults were behind it, and all three are fixed.

**The app searched the stage for a person.** Seen from straight above there is no reliable way to tell the shooter from the RO standing a metre behind them, and a wrong guess costs the whole trace. The box you drag is now the only thing that decides who the shooter is. On straight-down video, "Find shooter" and "Click shooter" open the box tool rather than guessing.

**Matching compared whole patches.** From above, a shooter is a small part of a patch that is mostly the gravel they are standing on, so the patch matched bare ground about as well as it matched them — which is how a trace came to sit on an empty spot, scoring well, while the shooter ran off. Only the body pixels inside your box are compared now, and a match has to be clearly better than its surroundings to count at all.

**Nothing preferred staying put.** One frame whose best match landed in the corner of the search window threw the trace a body-length sideways, where it then sat contentedly for the rest of the stage. The search now prefers the middle, and the appearance model is frozen at the moment you drew the box instead of drifting towards whatever it last matched.

The loop now follows the rule a shooter actually obeys: hold the point until something moves inside it, then look wider, and only for something that still looks like the shooter. Standing still on the mark is not a reason to go hunting.

## How well it works

Synthetic scenes: 2 px median error, 3 px worst, 0 of 130 frames on the RO — including a scene where the RO wears nearly the same colour. On the reported black-shirt clip the trace stays on the shooter for the whole run with the RO in frame.

What a shooter is wearing no longer steers the result. The remaining hard case is two people who genuinely look alike from above passing close together; there the perimeter and the hold rule are what separate them, and that case is not yet covered by a test clip. If it does lose someone it now parks rather than following the wrong person, so a lost trace looks like a marker sitting still.

Everything else is unchanged from 1.30.0.

## Before you install

This is an alpha. There will be bugs. If something misbehaves, turn on verbose logging under Help and send the log.

**Windows** will say "Windows protected your PC" — the installer isn't signed. Click More info, then Run anyway.

**macOS** will say the app is from an unidentified developer. Right-click the app and choose Open, or go to System Settings → Privacy & Security → Open anyway. Take the arm64 file for Apple Silicon and the intel file for older Macs.

Builds attach to this release automatically a few minutes after publishing.
