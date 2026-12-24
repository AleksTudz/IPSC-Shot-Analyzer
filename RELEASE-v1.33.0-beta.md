Tracking has been rebuilt around what actually separates a shooter from a stage: movement, and
the fact that a competitor is never outside the fault lines.

## The tracker asks "what moved?" first

Candidates used to come from colour, with movement worth a fifth of the score and explicitly
never allowed to decide on its own. On a shooter in a white shirt over sunlit grey gravel that
cannot work — every lit stone is "the pale thing", and once the trace settles on one it keeps
matching perfectly, because a rock is an extremely stable thing to look at.

Movement now generates the candidates and colour, size and shape choose between the things
that moved. A rock cannot be a candidate, because a rock does not move. Nothing moving in the
perimeter at all means the shooter is standing still to shoot, and the answer is to stay where
they are rather than go looking.

## Fault lines, and the path within them

A competitor is always inside the fault lines. That makes them the hardest constraint
available: nothing outside them can be the shooter, whatever it looks like, and it rules out
the berms, the spoil heaps and the next bay along before any matching is attempted.

Click round the inside of the fault lines to set the area, and along the line the shooter
walks to set the path — tighter again, and given a sensible width. Either can be drawn more
than once, for a stage that forks or has two shooting boxes. Both are drawn once per stage and
stored with it.

**Find fault lines** proposes the area for you. The markings are red on every stage, so they
can usually be found; check what it suggests and draw it by hand when it is wrong.

Measured on a marked-up still of a real stage: the trace holds the shooter centred from 6s to
20s and is 12% steadier over the same run. On a clip that already tracked, that is the honest
size of it — these limits are insurance against losing the shooter, not a transformation of a
run that was already working.

## Losing the shooter no longer hands the trace to the scenery

Two faults, compounding. Every frame the shooter was not found widened the search by half
again, with nothing capping it, so after about a second of misses the "perimeter" was the
entire frame. And distance was only a discount that never took a candidate below 0.35 of its
score, so a pale blob at the far edge still beat the acceptance threshold and the trace jumped
to it. Growth is now capped, and distance is a gate rather than a discount.

## Also in this build

- **The splits panel no longer jumps when "animate splits" is off.** Turning it off left the
  panel permanently part-way through the landing animation: a red bar across the top row, that
  row slid half a row down onto the one below it and dimmed to a third, on every frame of
  every export.
- **A new icon**: the IPSC target from the result screen, drawn from the same shapes and
  colours, with three hits in the A zone. The Setup .exe now carries it too, instead of Inno's
  generic installer icon.
- **"Find shooter (AI)" and "Click shooter (AI)" are gone.** On straight-down video they did
  nothing but open the draw-a-box tool. Drawing a box is unchanged and is still what says who
  the shooter is.

## Before you install

A beta. If something misbehaves, turn on verbose logging under Help and send the log.

**Windows** will say "Windows protected your PC" — the installer isn't signed. Click More info,
then Run anyway.

**macOS** will say the app is from an unidentified developer. Right-click the app and choose
Open, or System Settings → Privacy & Security → Open anyway. arm64 for Apple Silicon, intel for
older Macs.

**Linux**: `sudo apt install ./ipsc-shot-analyzer_*.deb`, or make the AppImage executable and
run it. Sound needs `libportaudio2`; without it the app runs silently.
