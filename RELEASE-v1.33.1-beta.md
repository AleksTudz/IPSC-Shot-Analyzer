A single fix on top of 1.33.0-beta.

## The trace ends where the shooter is

The marker over the shooter and the line behind them were being placed two different ways. The
marker interpolates between tracking samples, so it lands on the exact moment being drawn. The
line was built from the samples alone and stopped at the newest one at or before that moment —
up to a whole sample behind, twelve times a second. On a shooter who is moving that is tens of
pixels: the marker sits on them and the line stops short of them.

Both now end in the same place.

Everything else is unchanged from 1.33.0-beta: the motion-first tracker, the fault lines and
the walked path, "Find fault lines", the splits fix and the new icon. Several other changes
were tried against this build's tracking and measured, and none of them earned their place, so
none of them are here.

## Known, with measurements

- The backward pass from a drawn box can lose the shooter and sit on bare ground for a second
  or two. Tracking forward from the box is solid. Issue #11.
- The tracked point sits consistently a little to one side of the shooter — about 15 to 20px
  on the footage measured. Issue #12, which records two attempted fixes that did not work.
- In side-by-side, the right panel's name plate does not line up with the name. Cosmetic.
  Issue #10.

## Before you install

A beta. If something misbehaves, turn on verbose logging under Help and send the log — it now
records whether fault lines and a path were set, and how much of the frame they left in play.

**Windows** will say "Windows protected your PC" — the installer isn't signed. Click More info,
then Run anyway.

**macOS** will say the app is from an unidentified developer. Right-click the app and choose
Open, or System Settings → Privacy & Security → Open anyway. arm64 for Apple Silicon, intel for
older Macs.

**Linux**: `sudo apt install ./ipsc-shot-analyzer_*.deb`, or make the AppImage executable and
run it. Sound needs `libportaudio2`; without it the app runs silently.
