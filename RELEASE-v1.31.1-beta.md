A fix on top of 1.31.0: drawing a box around the shooter on drone footage only answered that it couldn't find one.

## What was wrong

The box was fine and so was the tracker — the box never reached it. Which tracker gets a drawn box was decided by the stage's *mode*, but a single-video stage is in HUD mode whether you filmed it from a chest cam or from a drone hovering over the bay. The camera is a setting on the clip itself, and that is what should have been asked.

So every drone clip inside a HUD stage was handed to the person detector, which cannot see anybody from straight above. You drew the box, nothing was found in it, and the trace never reached the tracker built for exactly that picture.

The clip's own camera setting decides now. That also fixes the quieter failure in the other direction: a chest-cam clip inside a top-down stage was being sent to the top-down tracker.

**If you are re-testing:** check the clip's camera is set to "Drone / fixed camera (top-down)". With it set to head-cam the box still goes to the person detector, which is correct for that setting.

Everything in 1.31.0 — the rebuilt top-down tracking, the bottom-bar layout, the Shoot'n Score It division and club fixes, snapping and per-element styling in the overlay editor, and the Linux packages — is unchanged and included.

## Before you install

A beta, so there will still be bugs. If something misbehaves, turn on verbose logging under Help and send the log.

**Windows** will say "Windows protected your PC" — the installer isn't signed. Click More info, then Run anyway.

**macOS** will say the app is from an unidentified developer. Right-click the app and choose Open, or go to System Settings → Privacy & Security → Open anyway. Take the arm64 file for Apple Silicon and the intel file for older Macs.

**Linux**: install the deb with `sudo apt install ./ipsc-shot-analyzer_*.deb` so its dependencies come with it, or make the AppImage executable and run it. Sound needs `libportaudio2`; without it the app runs silently.

Builds attach to this release automatically a few minutes after publishing.
