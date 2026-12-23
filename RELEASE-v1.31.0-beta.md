First beta. The top-down tracker stays on the shooter you box, the bottom of the frame is laid out as one piece, two Shoot'n Score It bugs that put wrong numbers on a video are fixed, and the overlay editor can align and style every element individually.

## Tracking

On a clip where the shooter wore a black shirt the trace left them within two seconds and followed the Range Officer for the rest of the stage. Three faults were behind it.

**The app searched the stage for a person.** Seen from straight above there is no reliable way to tell the shooter from the RO standing a metre behind them, and a wrong guess costs the whole trace. The box you drag is now the only thing that decides who the shooter is; on straight-down video, "Find shooter" and "Click shooter" open the box tool rather than guessing.

**Matching compared whole patches.** From above, a shooter is a small part of a patch that is mostly the gravel they stand on, so the patch matched bare ground about as well as it matched them — which is how a trace came to sit on an empty spot, scoring well, while the shooter ran off. Only the body pixels inside your box are compared now, and a match has to be clearly better than its surroundings to count at all.

**Nothing preferred staying put.** One frame whose best match landed in the corner of the search window threw the trace a body-length sideways, where it sat for the rest of the stage. The search now prefers the middle, and the appearance model is frozen at the moment you drew the box.

The loop follows the rule a shooter obeys: hold the point until something moves inside it, then look wider, and only for something that still looks like the shooter. Standing still on the mark is not a reason to go hunting.

Synthetic scenes: 2 px median error, 3 px worst, 0 of 130 frames on the RO, including a scene where the RO wears nearly the same colour. What a shooter is wearing no longer steers the result. The remaining hard case is two people who genuinely look alike from above passing close together. If it does lose someone it parks rather than following the wrong person, so a lost trace looks like a marker sitting still.

## Wrong numbers on the video

**A stage win in Optics came out as second, behind Production Optics.** When a stage has no combined results page the app reads every division's page and pools the rows — and those pages name the division in a heading rather than in a column, so every row arrived with no division and the shooter was ranked against the whole field. The link that led to each page is the division and now goes onto its rows. A row that still has no division gets no division placing at all rather than borrowing the overall one.

**A club name cut short by Shoot'n Score It overwrote one typed by hand.** A results cell that has run out of room ends in an ellipsis and there is nowhere to recover the rest from, so a name in that state is now treated as no answer, and a club already filled in is left alone.

**The match name** came through as "Ssi results for smedjans xmas - 3" — the page's own browser-tab title. The boilerplate and the trailing stage number come off. **The stage number** was also printed twice, once in its tab and again inside a name like "Stage 3 - Jingle all the steel".

## The overlay

The bottom of the frame is laid out as one piece: match and stage stacked at the left, the bar narrowed in the middle, the stage placing at the right, each scaled to the bar's own height. They sit against the bar's edges rather than at fixed coordinates, so they stay with it as the picture changes size.

Element sizes used to stop shrinking below a floor, so a preview composed small carried a heavier overlay than the export it was previewing. Preview and export now match to about 1/255.

## The overlay editor

**Snapping.** A dragged element lines its edges and its centre up with every other element in the picture and with the frame's edges, centre and margin, with a guide showing what it caught. Hold Alt to place it freely.

**Colours and text size per element**, for every element rather than the few kinds that had them. Text size is a multiplier on the lettering, and the box around it grows to match. Dragging one of the blocks that ride on the stats bar detaches it and leaves it where you put it.

## Before you install

A beta, so there will still be bugs. If something misbehaves, turn on verbose logging under Help and send the log.

**Windows** will say "Windows protected your PC" — the installer isn't signed. Click More info, then Run anyway.

**macOS** will say the app is from an unidentified developer. Right-click the app and choose Open, or go to System Settings → Privacy & Security → Open anyway. Take the arm64 file for Apple Silicon and the intel file for older Macs.

Builds attach to this release automatically a few minutes after publishing.
