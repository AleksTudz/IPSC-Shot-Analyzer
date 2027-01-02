# Changelog

All notable changes to **IPSC Shot Analyzer**.

> **About the history below.** The app was built in one long assisted development session and each build was
> delivered as a zip file rather than committed, so the file contents of the earlier builds no longer exist and
> cannot be pushed as real commits. This repository therefore starts at **1.0.0** with the complete current
> code. The entries for 0.1 – 0.13 are a written record of what changed at each step, in order, so the path to
> 1.0.0 is documented even though those trees aren't recoverable. From 1.0.0 onward every change is a real
> commit.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

---

## [1.59.0] - 2027-01-02 - Public beta

### Added
- **Match presets.** Save a match film's make-up and use it for the next match: title card, sponsor logos, transitions, stage cards,
  intro and outro clips, how the film ends, and the export choices, and the music if you tick it. Then only the stages are new. *Presets* in the match window.
- New stages get the preset's transition and card by themselves, and go in before its outro.
- A preset can be used on a match that is already made, and undone in one step.
- `{match}`, `{club}` and `{date}` in the title card are filled in from the match.

### Fixed
- In a match, a stage that took a clip's place in the list kept the clip's *From* and *To* boxes, and changing them trimmed the clip.

## [1.58.0] - 2027-01-02 - Public beta

Everything here is optional. Without it, your films and stages look as they did.

### Added
- **Transitions in the match film**, one for each clip and stage: crossfade, through a colour, flash, slide, cover, wipe, circle, zoom,
  blur, spin and blinds. You set how long, how large, how solid, which way and how it starts and stops, and whether the sound fades.
  The clips keep their lengths, so nothing else on the timeline moves. The film can also end with one.
- **A card that introduces a stage**, before it in the match film: its number and name over its own first picture, or your own text and
  picture, with animation. What you write can be filled in for each stage.
- **The result screen is yours**: keep the card, take it apart and put each piece where you want it, show only a picture of your own, or
  have no result screen. For one export, or for a stage in a match film, it can be left out without changing the stage.
- The target animation can be turned on and off where the result screen is set up.
- **Your own design as overlay**: put a picture over the whole video and drop the figures in its empty boxes. They are centred there in
  the size that fits.
- **An overlay for each export preset**, for example one for YouTube and one for Instagram. One for Instagram is laid out on the
  upright picture itself.
- **A folder for each saved shooter**, made by itself. The overlays and pictures in it are used by themselves: for new stages, and for
  the format you export to.
- **Export and import overlays as JSON**, with their pictures and all their formats in one file.
- Each element can be shown all the time, only before the beep, during the run, or after the last shot.

### Changed
- *Save theme* and *Load theme* are now *Export overlay* and *Import overlay*. Files you have saved before still open.
- Clicking in the overlay editor takes what lies on a panel before the panel.

## [1.57.0] - 2027-01-02 - Public beta

### Added
- **The discipline can be chosen in every sport**, and only its divisions are listed: USPSA has handgun, PCC, and rifle, shotgun and
  multigun. IDPA has handgun and PCC. SRA has SRA and TTS. DMR has the groups in its rulebook: Open, 5.56, 7.62, 22LR, Magnum and
  Service Rifle.
- New divisions: the six for USPSA multigun, the three for TTS, and DMR's 7.62 SA LPVO and 22LR SA LPVO.

### Changed
- SRA's divisions are Standard, Open, Military and TST. The list had weapons in it (pistol, rifle, shotgun, sniper), which aren't
  divisions. Which weapon was used is set on the shots.
- IDPA no longer lists Limited and Optics, which aren't in its rulebook.
- When you change sport, a division that the new sport doesn't have isn't kept. Changing back brings it back.

Saved stages and shooters keep the division they have, also one that is no longer listed.

## [1.56.0] - 2027-01-02 - Public beta

### Added
- **Choose the IPSC discipline** in the stage setup: handgun, PCC, rifle, shotgun, mini rifle, .22LR handgun, or Action Air handgun,
  rifle and PCC. The list of divisions then only has those that belong to it.
- The divisions that were missing: Rifle Manual Action Contemporary and Bolt, Shotgun Modified and Standard Manual, Mini Rifle Open and
  Standard, and all of .22LR handgun and Action Air.
- A saved shooter remembers one division for each discipline, so changing discipline brings back the one you use there.

### Changed
- Results from Shoot'n Score It get the division of the right discipline, when the other divisions in the match show which one it is. A
  shotgun match only says "Open".

Stages and shooters saved before this keep the division they have.

## [1.55.2] - 2027-01-02 - Public beta

### Added
- **The log says what went wrong.** It now always has the major things: crashes, a window that stops answering, errors you were
  shown, results that couldn't be fetched and why, analysis that didn't find the beep, the shots, the gun or the shooter, exports
  and other jobs that failed, and saved things that couldn't be read or written.
- **Verbose logging catches everything**: also each small error that the app works around without telling you, every message,
  every fetch and every ffmpeg command. Turn it on under *Help* when you want to find out why something fails.
- *Copy diagnostics* includes the latest warnings and errors from the log.
- When Shoot'n Score It can't be reached, the message points to *Help ▸ Check the connection…*.

### Changed
- The name of your home folder is left out of the log.

## [1.55.1] - 2027-01-02 - Public beta

### Added
- **Steel (E)** beside Alpha, Charlie and Delta under *Review*. One click says that the shot hit steel. It counts as an alpha, is
  shown as an S in the run, and goes into *Steel* in the score with *Use the marked hits as the result*.

## [1.55.0] - 2027-01-02 - Public beta

### Added
- **Steel in the analysis.** Say under *Review* whether a shot was at a paper target, a popper or a steel plate. Steel can't be
  a charlie or a delta, and it gets its own times under *Over time*.
- **The app finds steel by itself** in head camera videos: it sees poppers and plates fall after the shot, and credits the shot
  that was aimed at them. Small paper targets far away are found too. It can be turned off when you measure, since it takes time.
- The target is shown with its real outline: octagon, popper or plate. Say what it was and click it, and the outline is fitted
  there and remembered.
- **It remembers how you hold the gun.** Where the gun sits below the target is kept for each shooter and helps in the next run.
- **Steel in the scoring**: how many of the alphas were on steel. It can be shown on the overlay as *Steel* too.
- *Logos & sponsors* in the overlay editor says where each image is shown, or that it isn't shown anywhere yet.

### Changed
- The overlay editor only offers what fits the sport and the chosen target. With a steel target, for instance, alpha, charlie
  and delta are left out. What is already in use stays.
- The share of alphas under *Over time* no longer counts steel, where every hit is an alpha.

## [1.54.0] - 2027-01-01 - Public beta

### Added
- **What each shot was aimed at**, for head camera videos: which target, how large it is in the picture, and how long the aim
  was on it before the shot. Click on the gun once and it's all measured together with the transitions.
- It shows throughout the analysis: shot by shot under *Review*, in the table under *Transitions*, as a slider under *What
  if*, side by side under *Compare*, and from stage to stage under *Over time*, with large and small targets apart.
- **It learns from corrections.** Click the right target if the wrong one is ringed, or say that there wasn't one. The rest of
  the run is gone through again with that, and it helps in later videos too. You can make it forget.
- **Help ▸ Check the connection…** reads a match from Shoot'n Score It and shows whether the app can get match details, and if
  not, what stops it: no internet, the site, or a firewall on the computer that blocks this very app.

### Changed
- The shots in the main window decide: a shot that is taken away there has no target, and one that is moved takes its times
  with it. Only the time from the beep to the last shot is looked at.
- "On target before the shot" is now called "Gun still before the shot", which is what it measures.
- Measuring is faster, since the video is read once.
- The click on the gun doesn't have to be exact: if that spot is hard to follow, those next to it are tried.

## [1.53.0] - 2026-12-30 - Public beta

### Added
- **A loading screen**, up before the heavy parts are loaded. The sound wave shows how far the loading has come. The portable
  Windows file unpacks itself first, and the loading screen comes after that.

## [1.52.0] - 2026-12-30 - Public beta

### Added
- **Transitions in three parts**, for head camera videos: how long you stay on the target after the last shot, how long the
  gun is on its way, and how long it is on the next target before you fire. Click on the gun once under *Analysis ▸
  Transitions*, and the app follows it from shot to shot.
- The pictures from the two moments are shown beside each transition, so you can see if they are right, and drag them to
  where they belong if they aren't. What can't be measured says why.
- Your usual time for each part, the transitions that were slower than that, and what they cost.
- *Over time* has the three parts as well, and tells you if short times on target give you poorer hits.

## [1.51.0] - 2026-12-29 - Public beta

### Removed
- **The Shoot'n Score It API**: the API key, the login and their page in Settings. Time, points and placing still come from
  the match's public results, and the hits by pasting the Scores table from the stage page. No account is needed.
- An API key and login kept by an older version are cleared from the computer the first time this one starts.

## [1.50.0] - 2026-12-29 - Public beta

### Added
- **The app tells you when there is a new version.** It asks GitHub when it starts, and lets you open the download page, see
  what is new since your version, or ignore that version. Also under *Help ▸ Look for a new version*.
- **Mandatory updates.** A release can be marked as mandatory, and older versions, from this one on, then don't start until
  they have been updated.

### Fixed
- Secure connections use the computer's own certificates when a packaged app doesn't find any.

## [1.49.0] - 2026-12-28 - Public beta

### Added
- **More than one weapon on a stage**, for SRA and multigun. Say which weapon was used from which shot, under *Review* or
  by right-clicking a shot in the main window's list. There are pistol, rifle, shotgun, PCC, sniper rifle and mini rifle,
  and you can add your own.
- **The weapons on the video**, in a strip with silhouette and name under the shot timeline, once they have been marked.
- **The time to change weapon** is counted for itself, with a colour of its own (turquoise), in the analysis, *What if*, the
  training log and on the video.
- **Shots, average split and hits for each weapon** in the analysis window, and as a new overlay element, *Weapons*, that
  you can add under *Customize overlay*.

## [1.48.0] - 2026-12-27 - Public beta

### Added
- **Movements are blue on the video**, on the shot timeline and in the lists of splits, both those you mark and those the
  app finds. They used to be red or orange, like slow splits. A reload on the move is blue with violet in the middle.
  The colour is *Movement* under *Customize overlay*.

## [1.47.0] - 2026-12-27 - Public beta

### Added
- **Movement (F)**, beside split, transition, reload and malfunction under *Review*: mark the first shot from a new
  position. It replaces *Position starts at this shot*, and goes together with a reload.
- **Right-click a shot in the main window's list** to say what the time before it was, without opening the analysis
  window. The split times in the list have the colour of what they count as.

### Changed
- On the video, a marked reload has a colour of its own on the shot timeline and in the lists of splits. It used to be
  red, like a slow transition. The colour can be changed under *Customize overlay*.
- The shooter's name in the Result box can be read against the dark background.
- *No reload* is shown only where the app asks if there was one.
- Swedish: a bang in the sound is now called *skott*.

## [1.46.0] - 2026-12-26 - Public beta

### Added
- **Mark what the time before a shot was: split (S) or transition (T)**, beside reload (R) and malfunction (J), under
  *Review* in the analysis window. Until now the app told splits from transitions only by how long they were. It still
  does where you haven't said, but what you mark goes first: in the averages, where the time went, *What if*, the
  comparison, the training log and the colours on the video.
- A coloured line under each shot shows what the time before it counts as, faint where it is a guess.

### Changed
- A transition or a split marked where the app thought a new position started joins the two positions.
- *Neither* is now called *No reload*.

## [1.45.1] - 2026-12-26 - Public beta

### Changed
- Swedish: transitions are now called *målväxlingar*, and moving between positions *förflyttningar*, the words
  shooters use.

## [1.45.0] - 2026-12-26 - Public beta

### Added
- **Swedish, German, Italian, French and Spanish**, beside English: every window, menu, message and help text. The app
  follows the computer's language until you choose one under *Settings ▸ General*.
- **The text on the video has a language of its own**, also under *Settings ▸ General*. It is English until you change
  it, so videos look the same as before.
- The translations are a first version. Please say if something sounds wrong in your language.

### Fixed
- In lists of figures for the overlay, *A / C / D / M* was written *A / c / d / m*.

## [1.44.1] - 2026-12-26 - Public beta

### Added
- **Pictures in the README** of every part of the app, each with a short description.

### Fixed
- **Ghost:** the two name tags could still cover each other when the shooters stood close. The second one now
  slides over or under the first in good time.

## [1.44.0] - 2026-12-26 - Public beta

### Added
- **Training log**, a new *Over time* tab in the analysis window (Ctrl+J). It gathers your stages and matches and
  shows what would have given the most across all of them, how each figure develops, and habits, such as whether
  the first shot in a new position is more often a charlie. Habits only come from stages where you have marked
  every shot, and only when there is enough to go by. Read in stages you have already saved with *Read saved
  stages…*. The log is a file on your own computer and is sent nowhere.
- **Reloads.** Under *Review* the app marks pauses that could be a reload, and you say yes or no, with the mouse or
  R. Malfunctions can be marked as well (J). Both get their own place in where the time went, *What if*, the
  comparison and the training log. A reload on the way to the next position counts as part of the way. Enter how
  many rounds the gun holds and the suggestions get better.
- **Reload time** as an overlay element, and an R on the shot timeline where a reload was marked.

### Changed
- Saved and exported stages go into the training log by themselves. Turn it off under *Over time* if you don't
  want that.

---

## [1.43.0] - 2026-12-26 - Public beta

### Added
- **Analysis window** (*Analysis…* beside *Overlay…*, or Ctrl+J), for going through a run afterwards.
  - *Review*: every shot as a box, position by position. Say what each one was (A, C, D, miss, no-shoot, or extra
    for a make-up) by mouse or keyboard, and see it in the main window at the same time. Shots fired against shots
    needed in each position, splits, transitions, and where the time went. The marked hits are checked against the
    result you entered, and can become it.
  - *What if*: change single shots, take a shot away, or make the whole run faster, and see the hit factor, and
    the stage per cent and place when the results came from Shoot'n Score It. The changes that give the most are
    listed first. What-if runs can be saved. The real run is never changed.
  - *Compare*, for two shooters side by side: where each of them gains time, who leads through the stage, and how
    much of the difference in hit factor is time and how much is points.
- **The comparison on the video.** Five new overlay elements: who leads, where the time goes, figures you choose
  yourself, the lead as a curve, and shots by position with split times. Each can be moved, resized, coloured and
  filled as you like. *Add ▸ Comparison between shooters ▸ All of it, laid out* puts them all there. None of it is
  on from the start. *Shots by position* also works with a single shooter.

### Changed
- The hit factor gauge uses what you marked each shot as, where you have, instead of spreading the hits evenly.

---

## [1.42.0] - 2026-12-26 - Public beta

### Added
- **The hit factor gauge can show the pace.** *Pace now* goes up at every hit, sinks while you move, and settles
  on your hit factor after the last shot. A white mark shows where that is. Averaged over the run, the pace is
  exactly the hit factor. It works in all five styles, and the graph also draws the hit factor so far as a
  dashed line. Choose it under *Shows* on the gauge in the overlay editor. *Average so far* is still the
  standard, and the gauge itself is still off until you tick it.

---

## [1.41.0] - 2026-12-26 - Public beta

### Added
- **Hit factor gauge.** Shows the hit factor as it develops: it jumps at every hit and sinks while no new
  points come in. Five styles: speedometer, ring, bar, a graph over the whole run, and number only. It is off
  as standard: tick *Hit factor gauge* in the overlay editor and choose a style there.
  - Which shot hit what isn't known, so the hits and penalties you entered are spread over the shots. It is an
    estimate during the run, and exactly your hit factor at the last shot.
  - The scale adapts to the stage. It is measured against the winner of your division when the result was
    fetched from Shoot'n Score It's public results, otherwise against your own result.
  - Side by side, each shooter has a gauge, on the same scale.

---

## [1.40.5] - 2026-12-26 - Public beta

### Changed
- **Exported videos are named shooter-match-stage**, with the resolution last, for example
  `A.Andersson-Arctic_Open-stage3-1080p.mp4`. Anything not filled in is left out, and a stage without a
  number goes by its name. It is a suggestion, as before: change it in the save dialog if you like.

---

## [1.40.4] - 2026-12-25 - Public beta

### Fixed
- **Ghost mode: shooter 2 can be seen.** The whole shooter is cut out now, dark clothes included, instead of
  the odd arm and piece of shirt, and is laid over at 75 % as standard instead of 30 %. The outline is
  clearer, and a range officer in red close behind is left out. Projects and settings still on the old
  standard move to the new one; a visibility you chose yourself is kept. *Settings ▸ Export ▸ Ghost
  visibility* goes up to 100 %.
- **Shooter 2's name tag is above them** in ghost mode, like shooter 1's. When the two come close, one goes on
  top of the other.
- **The gap box no longer covers the left shooter's clock or the right shooter's name** in side by side.
  Both bars stop short of it, and long names shrink to fit.

---

## [1.40.3] - 2026-12-25 - Public beta

### Security
- **Shoot'n Score It logins are no longer saved as readable text.** On a computer without a keyring,
  mostly some Linux set-ups, the API key and the login token were kept unencrypted in the app's data
  folder. Earlier notes here said that file was encrypted, which was wrong. Now they are never written
  to disk: without a keyring you enter them again each time you start the app. Anything saved the old
  way is removed the first time the app reads it. The password has never been saved.
  If this applied to you, consider making a new API key on shootnscoreit.com.

### Fixed
- Clearing the API key in Settings now removes it from the keyring too.

---

## [1.40.2] - 2026-12-25 - Public beta

### Fixed
- **Ghost overlay**: shooter 2 turned into a blue fog when the two clips were filmed from different
  heights. They are now cut out of their own bay, with an outline round them.

---

## [1.40.1] - 2026-12-25 - Public beta

### Fixed
- **A shooter in dark clothes is found and followed.** They look like their own shadow, so the RO won
  instead. When a shadow is clearly faster than anyone recognised, everybody there a few seconds
  later is now followed back through that sprint, and the one who ran it is the shooter.
- **Identify shooter no longer drifts to somebody else after a sprint.** If the line breaks, the app
  looks for the shooter at later and earlier moments too, and keeps the person who leads back to
  where you clicked. This takes a few minutes, and only happens when the line has a break.

Clips where the shooter was already found by itself are followed exactly as before.

---

## [1.40.0] - 2026-12-25 - Public beta

### Added
- **Identify shooter** (top-down): a box around everybody, and you click the one who is the shooter.
  Move the playhead and the boxes follow. Clicking the same person where the line is broken fills
  the gap.
- **The intro can be previewed**: the Intro tab in the export window plays it on your own clip.
- **Export on an Nvidia graphics card** (Settings, General; off by default). The app checks that the
  card really can before relying on it, and the processor takes over if it can't or gives up part
  way. Matches always use the processor, since their parts are joined without re-encoding.

### Changed
- **Ghost overlay**: only shooter 2 and their trace are laid over the picture. Their shadows, RO and
  bay used to come along, and made it look out of focus. Needs shooter 2 to have a trace.
- **The trace starts at the beep.** Before it, there is only the name tag.
- Vertical exports take a little over half the time, and landscape ones somewhat less than before.
- *Draw box & track*, *Draw shooting area*, *Draw path*, *Find fault lines*, *Clear limits* and *Wrong
  person* are gone. Limits drawn in older stages no longer have any effect.

### Fixed
- Side by side, the intro over the shooter landed far below them, since it was placed in the whole
  half of the screen and not in the picture.
- Tracking could stop with an error when the shooter was found again at the very edge of the picture.

### Known issues
- A shooter in dark clothes can lose to the RO when the app picks by itself. Use *Identify shooter*,
  and click them where they stand still in the bay, after the first sprint.
- Side-on footage has not been tested.

---

## [1.37.2] - 2026-12-25

### Changed
- Finding and following the shooter is faster, with the same result. The search uses several
  processor cores, the run is followed forwards and backwards at the same time, and each video is
  checked for how it decodes once instead of at every read. About a quarter less time on two cores.
- The marks where the shooter stopped are smaller.

### Fixed
- With *Major movements only*, the trace snapped to the middle of a stop in one frame, by up to 114
  pixels. It now glides in and out, and stays on the shooter in between. Existing projects get this when opened.

---

## [1.37.0] - 2026-12-25

### Fixed
- **Bystanders are no longer mistaken for the fastest person.** When people standing together overlap
  and part, the outline being followed jumps, and that jump counted as speed. Only speed kept up in
  one direction for a second counts now, and the pick has to be recognised as a person.
- A drone that drifts, turns or shakes no longer makes everything look as if it moves. If the camera
  moves too much to tell, the app says so instead of guessing.
- On silent clips the start signal is set from when the shooter leaves the start position, not from
  when they shuffle their feet while waiting.

### Added
- **Wrong person – try next**: follows the next fastest person, without searching the clip again.
- The log lists the five fastest, how fast they were and whether they look like a person.

---

## [1.36.2] - 2026-12-25

### Changed
- Where the shooter was lost for less than a second, the trace carries on as a thin dashed line. The
  name tag follows it, and shots fired in the gap get their dot. Longer gaps still break the line.

---

## [1.36.1] - 2026-12-25

### Added
- **Shot indicators on the movement trace.** Every shot leaves a dot in the shooter's colour, with a
  white edge, where they stood when they fired, and a ring spreads out as it is fired. Numbered
  squares, as before, are a choice in the overlay editor under *Shot marks*.

---

## [1.35.0] - 2026-12-25

### Added
- **The shooter is found automatically in top-down footage.** The app looks through the whole clip
  and follows the fastest-moving person. It runs by itself on a new top-down clip, and from *Find
  shooter automatically*. Right in all five runs of the reference stage; other stages and side-on
  footage are untested.
- **Major movements only**: the path is shown as the stops and the way between them, with a ring at
  each stop. Untick it to see every small movement. Nothing is tracked again.
- A larger person model (YOLOX-s, Apache 2.0, 36 MB) tells the shooter from their shadow and from
  the RO, and recentres the trace on them. A shooter in dark clothes was lost without it.

### Fixed
- The check for having lost the shooter switched itself off when they were small in the picture.

---

## [1.34.0] - 2026-12-24

### Changed
- **New tracker for top-down footage.** The old one worked only when the box was drawn at a lucky
  moment. On the reference drone clip, marked by eye once a second and started from ten different
  moments, the new one is on the shooter at 158 of 160 marks. It is OpenCV's CSRT, already in the
  app, plus a check for having lost the shooter. All tuning so far is from that one clip.
- **When the shooter is lost, the line breaks** instead of jumping to whatever is found next. The
  app says where the gaps are, and a box drawn in a gap fills it and keeps the rest.

### Fixed
- Drawn fault lines and paths now limit every tracker, not only the top-down one.
- Switching on verbose logging from the Help menu no longer raises an error.
- **A split you can read the moment it lands.** With split animation on, the newest row slid
  half a row down, dimmed to a third of its brightness and sat behind a solid red band while
  it arrived. Scrubbing the preview drops most frames and the pulse lasts a couple of hundred
  milliseconds, so it was nearly invisible there; an export renders every frame, so each split
  laid a red slab across the top row for six or seven frames running with its own number half
  hidden behind and below it. The split you most want to read was the one you could not read.
  The new row now simply brightens as it lands, and nothing moves.

---

## [1.33.1] - 2026-12-24

### Fixed
- **The trace now ends where the shooter is, not where the last sample was.** The marker over
  the shooter is placed by interpolating between samples; the path was drawn from the samples
  alone and stopped at the newest one at or before the current moment. At twelve samples a
  second that left the line up to a whole sample behind the marker - tens of pixels on a
  moving shooter - so the marker sat on them while the line stopped short.

---

## [1.33.0] - 2026-12-24

### Added
- **Draw the inside of the fault lines, and the path walked within them.** A competitor is
  always inside the fault lines, so nothing outside them can be the shooter, whatever it
  looks like - the cheapest and hardest constraint the tracker has. The area is the ground
  they may use; the path is where they will actually go, and where both are drawn the
  tighter wins. Either can be drawn more than once, for a stage that forks or has two
  shooting boxes. Drawn once per stage, stored with it, and shown again when it is reopened.
- **"Find fault lines"** proposes that area instead of making you draw it. The markings are
  red on every stage, so red is masked, speckle dropped, and a band grown round what is
  left. Deliberately not a convex hull: the corridor bends round the spoil heap and a hull
  swallows it. Always a suggestion - clear it and draw by hand when it is wrong.

### Changed
- **The box tracker now asks "what moved?" first, and lets colour choose between the
  answers.** Candidates used to come from colour alone, with movement worth a fifth of the
  score and never allowed to decide. That is backwards on a shooter in a white shirt over
  sunlit grey gravel, where every lit stone is "the pale thing" and a rock is an extremely
  stable thing to keep matching. A rock cannot be a candidate now, because a rock does not
  move. Nothing moving in the perimeter means the shooter is standing still to shoot, and
  the answer is to hold.
- **The app icon is the IPSC target from the result screen**, generated from the same
  polygons and zone colours, so the two cannot drift apart. Three hits sit in the A zone.
- **"Find shooter (AI)" and "Click shooter (AI)" are gone.** On straight-down video both
  already did nothing but open the draw-a-box tool, and a drawn box routes to the right
  tracker for either camera. Drawing the box is unchanged and is still what identifies the
  shooter. Person detection itself stays, and still traces side-on footage.

### Fixed
- **Losing the shooter no longer hands the trace to the scenery.** Every frame they were not
  found widened the search by half again with nothing capping it, so after about a second
  the "perimeter" was the whole frame; and distance was a discount that never took a
  candidate below 0.35 of its score, so a pale blob at the far edge still beat the
  threshold. Growth is capped, and distance is now a gate: anything further off than the
  person could have travelled is not a candidate at all.
- **The splits panel no longer sits permanently mid-animation when "animate splits" is off.**
  Turning it off pinned the landing animation to fully-arrived instead of not-started, which
  left a red bar across the top row, that row slid half a row down onto the one below it and
  dimmed to a third - on every frame of every export.
- **The Setup .exe carries the app's own icon.** It had been shipping with Inno's generic
  installer icon, so the file in a downloads folder looked unrelated to the app.

---

## [1.32.1] - 2026-12-24

### Added
- **The app asks how a cover picture should meet the frame, instead of silently cropping it.**
  A photograph is rarely the shape of the film it opens. Pick a cover whose shape differs from
  the export format and a dialog opens showing that picture as it will actually come out, in
  both shapes a match can be exported as - landscape 16:9 and vertical 9:16 - side by side,
  each with its frame edge marked and thirds drawn to judge the crop against. The choice is
  crop to fill, fit inside, stretch, or position by hand, with zoom and a left-right and
  up-down position for the part worth keeping. A wide team photo survives a 16:9 crop and
  loses half its people at 9:16, which is the sort of thing only visible by looking, so the
  question is asked at the point the picture is chosen rather than discovered after an export.
  A picture already the right shape has nothing to decide and is not interrupted; a "Fit…"
  button next to the picture opens the same dialog whenever you want it.
- The cover can now be panned, not only zoomed. Choosing which part of an oversized picture
  survives was previously impossible - it was always the middle - so a subject off to one
  side could not be kept. The placement arithmetic is shared between the preview and the
  export, so what the dialog shows is what is rendered.

### Fixed
- **The splits panel retracted and reappeared on every shot, in exports but not in the
  preview.** It was taking part in two animations that move a whole element: the intro, which
  slides the furniture along the top of the picture into place and which the panel sat inside
  the band of, and a second pass that replayed that same slide over the entire panel each
  time a split landed. The panel is now excluded from both - it holds one place from the
  first frame to the last, and the splits animate into it, which is what an accumulating list
  has to do to be readable.
- Why it only showed in the export: the per-split slide lasts `pulse_ms`, 250 ms by default.
  The preview renders at a reduced frame rate and skips frames while scrubbing, so it rarely
  lands inside that window; an export renders every frame, so about seven consecutive frames
  fall inside it and the whole slide plays out on each shot.
- "Animate splits" now governs the row that has just landed, which is what it was meant to
  do, rather than the movement of the whole box.

---

## [1.32.0] - 2026-12-24

### Added
- **The stage list in the match editor shows each stage's number.** Stages are added in the
  order they were shot, which is rarely the order they are listed in, and a name on its own
  does not say which stage it was. Matches saved before this read the numbers out of their
  stage files when opened, so an existing match gets them without anything being re-added.

### Changed
- **Tracking now follows what the box is made of, not the pixels that were in it.** Matching
  a fixed patch is what made the trace let go and then sit on the gravel or jump to somebody
  else: seen from above, or from off to the side, a shooter turns constantly, and a patch of
  someone facing north matches the same person facing east hardly at all. What does not
  change when they turn is their composition - the proportions of the colours in the box and
  roughly how much of the frame each takes up - and that is what is followed now.
  - Colours common in the box and rare *both* just outside it and across the whole bay are
    what identify the shooter, so whatever the ground is made of, gravel or grass, the model
    is uninterested in it.
  - The box keeps its shape. Its width, height and aspect set the search area and are
    compared against each candidate, instead of the box being reduced to a point and a
    radius - which reached too far sideways on angled footage and not far enough along the
    body.
  - The parts a person is made of are counted and watched: a cap stays about so many pixels
    and a torso about so many more, and when those proportions change abruptly the trace has
    been handed to something else, so it stays put instead of following.
  - Movement is a second opinion, never a requirement, because a shooter standing on the
    mark to shoot is not moving at all.
- Measured against the old tracker by seeding on the Range Officer, whose red shirt can be
  found automatically and so scored without anybody's judgement: on the person for 82%, 93%,
  79% and 73% of frames across four runs, against 30%, 13%, 79% and 71%. Better on two,
  level on two, worse on none.
- Patch matching is kept as a fallback for when the new tracker returns nothing at all.

---

## [1.31.2] - 2026-12-23

### Added
- **The self-test now decodes video and traces something through it.** "ffmpeg answers
  --version" and "frames decode and the tracker follows a moving object" are different
  claims, and only the second one tells somebody whose box refuses to work whether the fault
  is in their build. Run the app from a terminal with `--selftest` to see both.
- Box tracking records what it was given - the camera, the box, the moment, the range of the
  clip it searched - and says in the log and in the message when it finds nothing. One
  message used to cover every cause, which made it impossible to report usefully.

### Fixed
- **A box the tracker could find nothing distinctive in stopped it tracking at all.** The
  appearance model is built from the pixels inside the box that differ from the empty bay;
  when none did - a shooter in the same grey as the gravel, a box drawn mostly around ground,
  a bay somebody stands in from start to finish - there was no model and nothing was traced.
  It now falls back to matching the whole patch, which is weaker than matching a body and a
  great deal better than refusing.

---

## [1.31.1] - 2026-12-23

### Fixed
- **Drawing a box around the shooter only answered that it couldn't find one.** The box and
  the tracker were both fine; the box never reached the tracker. Which tracker gets it was
  decided by the stage's mode, but a single-video stage is in HUD mode whether it was filmed
  from a chest cam or from a drone over the bay - the camera is a setting on the clip itself.
  Every drone clip in a HUD stage was therefore handed to the person detector, which cannot
  see anybody from straight above. The clip's own camera setting decides now, which also
  stops a chest-cam clip in a top-down stage being sent to the top-down tracker.

---

## [1.31.0] - 2026-12-23

### Fixed
- **Top-down tracking followed the Range Officer instead of the shooter.** On a clip where
  the shooter wore a black shirt the trace left them within two seconds and spent the rest
  of the stage elsewhere. Three separate faults had to go.
  - *The app searched the stage for a person.* From straight above there is no reliable way
    to tell the shooter from the RO standing a metre behind them, and a wrong guess costs
    the whole trace. The box the user drags is now the only thing that decides who the
    shooter is: the stage-wide person search is gone from this path, and on straight-down
    video both "Find shooter" and "Click shooter" open the box tool instead of guessing.
  - *Matching compared whole patches.* Seen from above a shooter is a small part of a patch
    that is mostly the gravel they stand on, so the patch matched bare ground about as well
    as it matched them - which is how a trace came to sit on an empty spot, scoring well,
    while the shooter ran off. Only the body pixels inside the box are compared now, and a
    match must also be clearly better than its surroundings to count at all: on gravel every
    position scores alike, and the best of a flat field is noise.
  - *Nothing preferred staying put.* One frame whose best match landed in the corner of the
    search window threw the trace a body-length sideways, and it then held there contentedly
    for the remainder of the stage. The search now prefers the middle, and the appearance
    model is frozen at what the user pointed at rather than drifting towards whatever it
    last matched.
- The loop now follows the rule a shooter actually obeys: hold the point until something
  moves inside it, and only then look wider, and only for something that still looks like
  the shooter. Standing still on the mark is not a reason to go hunting.


### Fixed
- **A stage win in Optics came out as second, behind Production Optics.** When a stage has
  no combined results page the app reads every division's page and pools the rows, and those
  pages name the division in a heading rather than in a column - so every row arrived with no
  division on it and the shooter was ranked against the whole field. The link that led to
  each page is the division and now goes onto its rows; a row that still has no division gets
  no division placing at all, rather than borrowing the overall one. The combined standing is
  read off the match's own combined page rather than worked out again from the divisions.
- **A club name cut short by Shoot'n Score It overwrote one typed by hand.** The results
  cell cuts the club off mid-word - "S:t Eskil…", "IPSC Väst…" - and there is nowhere to
  recover the rest from. The club is no longer taken from Shoot'n Score It at all: it is read
  for picking a shooter out of a list and never written to the stage, so the field in the
  stage setup is the only thing that sets it.
- **The match name came through as "Ssi results for smedjans xmas - 3".** With no usable
  heading the name fell back to the page's own title, which is written for a browser tab.
  The boilerplate and the trailing stage number come off.
- **The stage number was printed twice**, once in its tab and again inside a name like
  "Stage 3 - Jingle all the steel".
- **The overlay was heavier on a small picture than on a large one.** Element sizes stopped
  shrinking below 0.3 of the reference size, so a preview composed small showed more overlay
  than the export it was previewing. Preview and export now match to about 1/255.

### Changed
- The bottom of the frame is laid out as one piece: the match and the stage stack at the
  left, the bar sits narrowed in the middle, and the stage placing sits at the right, each
  scaled to the bar's own height. They are placed against the bar's edges rather than at
  fixed coordinates, so they stay with it as the picture changes size.
- Straight-down video no longer searches the stage for a person. The box drawn around the
  shooter is the only thing that decides who is tracked.

### Added
- **Linux builds**, as a Debian package for people who want it installed and an AppImage for
  people who would rather download one file and run it. Both wrap the same build, and both
  are opened and run on the build machine before they can reach a release. The app itself
  needed no changes - it already kept its data under `XDG_DATA_HOME` and looked for ffmpeg
  by its Unix name. Sound needs `libportaudio2`; without it the app runs silently rather
  than refusing to start, and on Linux the Shoot'n Score It token goes to the app's own
  encrypted file rather than a system keyring.
- **Snapping in the overlay editor.** A dragged element lines its edges and centre up with
  every other element and with the frame's edges, centre and margin, with a guide showing
  what it caught. Hold Alt to place it freely.
- **Colours and text size per element**, for every element rather than a few kinds. Text
  size is a multiplier on the lettering, and the box around it grows to match.

### Notes
- Synthetic scenes: 2 px median error, 3 px worst, 0 of 130 frames on the RO - including a
  scene where the RO wears nearly the same colour. On the reported black-shirt clip the
  trace stays on the shooter for the whole run with the RO in frame.
- What a shooter is wearing no longer steers the result. The remaining hard case is two
  people who genuinely look alike from above passing close together; there the perimeter and
  the hold rule are what separate them, and that case is not yet covered by a test clip.

---

## [1.30.0] - 2026-12-23

### Fixed
- **A stage saved before today never showed the new overlay boxes.** Saved files keep their
  own element list, which is what lets people lay the overlay out as they like - but it also
  means the match name, the stage and the placing box could only ever appear on a brand new
  stage. A layout is now brought up to date once when it is opened, and stamped, so anything
  deleted on purpose afterwards stays deleted and anything moved stays where it was put.

### Added
- **The version is on screen**: in the window title, in the Help menu, and in Help ▸ About.
  The first question about any odd behaviour is which build it is.
- The splits panel's stillness is now checked on a composed frame rather than on the
  element's own measurements - which is what actually gets exported.

## [1.29.0] - 2026-12-23

### Added
- **A row of sponsor logos on the title card.** Several pictures beside the one behind the
  card, laid out across it in the order listed rather than placed one by one. The row is
  sized by height and each logo keeps its own shape; too many to fit are shrunk together
  until they do instead of running off the sides. Height, position, spacing, a dark strip
  behind them and the animation are all settings, and a logo whose file has gone missing is
  listed as missing and left out rather than breaking the export. The preview and the export
  draw it through the same renderer, so what you place is what you get.

## [1.28.0] - 2026-12-23

### Fixed
- **The preview's sound was out of step with its picture, by however far into the clip the
  beep was.** `tau_range` works in tau - seconds from the beep - and the source time for a
  tau is `beep_time + tau`. The mix read `lo` as if it were already a source time and then
  clamped it to zero, so a stage whose beep was twelve seconds in played its audio from the
  top of the clip while the picture started twelve seconds later. A test now measures the
  lag against where the picture puts the same moment, for beeps at 2, 7 and 11 seconds.
- A part whose lead-in reaches back past the start of its own clip is now silent for that
  much and then plays, which is what the picture does. It used to start the sound early.
- The picture waits out the sound device's own latency before advancing, instead of leading
  the sound by that gap for the whole film.

### Added
- **The film's sound is got ready in the background.** Adding a clip, a stage or a track
  starts decoding the mix on a worker thread, so pressing play is instant instead of
  building the whole thing behind a dialog. Debounced, because dragging along the timeline
  is dozens of changes a second; a mix that arrives for a film that has since changed is
  dropped rather than used. The Qt-dependent part - working out each stage's source window -
  is done first, on the UI thread, so nothing on the worker touches Qt.
- A chosen music file has its shape read in the background too, so the waveform lane draws
  as soon as it appears.

### Changed
- The S:t Eskils lettering is 15% smaller than the line it replaces, and centred on it.

## [1.27.0] - 2026-12-23

### Added
- **The match and the stage are on the overlay.** Two objects of their own, so each can be
  placed where you like: the match name, and the stage's number in a tab beside its name. The
  stats bar gives up the height they take, so the bottom of the frame is no taller than before.
  Both are entered when a stage is set up, and filled in for you when a match is fetched.
- **A placing box**, when the results have been fetched: where they came on that stage in
  their own division, large, with their combined placing smaller beneath. It is only drawn
  when those placings are known, which means they came from Shoot'n Score It - there is
  nowhere else they could come from, and an empty box on every other stage would be worse
  than none. The placings are worked out by ranking the stage's rows on hit factor rather
  than read off the page's place column, because that column means "in this division" on a
  division page and "overall" on the combined one.
- **The tracker remembers a shooter between stages.** A shooter wears the same thing all day,
  so having pointed at them once on stage one there is no reason to point again on stage two:
  the colours that identified them then are blended into the model that identifies them now.
  Kept per shooter as a running mean over the stages they have been tracked on, so one stage
  shot into the sun does not become who they are.
- **The S:t Eskils plate** now dresses the name box in the club's deep sea blue with the gold
  kept as its edge and the name in white, with the gripen beside the name and the club in its
  own lettering.

### Changed
- The stage's number is its own field, separate from its name, so "3" and "Ladder" can be
  laid out separately. A fetched stage fills both.
- The stats bar measures its insides against its own height instead of a fixed 126, so it can
  be made shorter without its contents spilling out of the bottom.

### Fixed
- Both club vectors were rendered by drawing the whole 612x792 page and cropping afterwards,
  which left the lettering about nine pixels tall before being scaled back up. The ink box is
  found first and only that is drawn, at full size.

## [1.25.0] - 2026-12-22

### Added
- **A music lane on the timeline.** The track is drawn as a waveform under the picture lane, and the part
  that plays is a block you can drag to move, or pull by either edge to cut the head or the tail. Pulling the
  left edge moves the block by the same amount so the sound under the cursor stays put rather than sliding.
  Repeats show as dashed outlines when *Repeat to fill the film* is on, and the fades show as ramps.
- **Sound in the preview.** With *Sound* ticked, playback plays the film's audio as well as its pictures -
  the stages' own sound at their levels, plus the music where the lane puts it. The mix is placed against the
  same offsets the timeline draws, so the sound sits on the gunshot rather than near it. It is prepared on
  the first play and reused until something that changes the sound changes.
- **Reset the music** in the Audio tab, and a line saying in words where the track sits and how much of it
  is used.
- `waveform.py`, which decodes a file once into a coarse envelope and serves any pixel width from it, so
  resizing the window costs nothing.

### Fixed
- **A clip or music level of zero meant full volume.** `getattr(audio, "clips", 1.0) or 1.0` falls through to
  the default for `0.0`, because zero is falsy - so dragging the clip-sound slider all the way down left the
  clips at full level. Levels now come through a helper where zero means zero.
- **Trimming and reordering on the timeline were not undoable.** The state was recorded after the drag had
  already changed the entry, leaving nothing to compare against, so no undo step was ever pushed. The strip
  now announces a drag before it changes anything.
- **Dragging the playhead during playback** fought the playback tick for the position; it now stops playback.
- A leaked file descriptor from `mkstemp` when cutting a trimmed music region, which would block the write on
  Windows.
- `add_bed` handed the film back on a path its caller did not use when the music was placed past the end of
  the film, leaving the export with no output file.

## [1.24.0] - 2026-12-22

### Added
- **The title card is properly designable.** Size and exact X/Y placement for the title and the subtitle
  separately, a choice of font, and animations with the names an editor uses: fade, slide (four ways), zoom
  in, zoom out, pop, typewriter, blur in and wipe, with an adjustable duration. The background picture gets
  its own fit (fill / fit inside / stretch), size, darkening, and motion - a slow zoom either way or a pan in
  any of four directions.
- **Play the film before exporting.** A play button under the preview runs the whole match through at real
  time, dropping frames rather than queueing them, so you can check it end to end. No sound in the preview.
- **An Audio tab with sliders**: every clip's sound together, the music, and the finished film's output
  level, each shown as a percentage, with every clip's individual level listed beneath.

### Fixed
- **One renderer for the title card.** The preview drew it with OpenCV's built-in font while the export used
  the theme font, so the preview misrepresented where the words would land - fine until you want to place
  them exactly. Both now use the same code, which also means scrubbing across the card shows the animation
  rather than a still of it.
- **The export window was white for its first seconds.** The match export ran on the UI thread, so Qt never
  got the chance to paint it. It runs on a worker thread now, and the dialog is painted before the work
  starts.
- **The typewriter animation had no exit** - it typed on and then cut. It fades out now.

### Changed
- The Music tab is now **Audio**, since it covers the clips and the output level as well as the music.

## [1.23.0] - 2026-12-22

### Added
- **A frame-rate choice on export, limited to what the footage can actually produce.** The slowest clip in
  the match sets the ceiling: all-60 fps footage offers 24, 25, 30, 50 and 60; one 30 fps clip among 60 fps
  ones caps everything at 30; 24 fps footage offers only 24. Slower is always allowed, since it only drops
  frames. NTSC rates snap up to what they stand for - 59.94 is 60p, 29.97 is 30p, 23.976 is 24p.
- The dialog says why the ceiling is where it is, and warns when a preset asks for more than the footage has.

### Changed
- **A match no longer forces 30 fps.** Yesterday's fix pinned every part to the match's rate, which was
  right, but the rate itself was fixed at 30 - so 24 fps footage was exported with duplicated frames. It now
  takes the fastest rate the footage supports, so a match of 24 fps clips exports at 24 with nothing invented.

## [1.22.0] - 2026-12-22

### Fixed
- **Match exports were unplayable when a stage's frame rate differed from the match's.** `max_fps` only ever
  capped, never raised, so a 24 fps stage was rendered at 24 while the title card and extra clips were
  rendered at 30. Joining those by copying streams cannot reconcile the two, and the result was a file with
  nonsense timestamps - 80 minutes long, reported as 0.47 fps - that played until the first join and then
  stopped, and could not be scrubbed at all. Every part is now pinned to exactly the match's frame rate.
- **The parts are checked before they are joined.** A mismatch in size or frame rate is now an error that
  names the offending part, instead of silently producing a broken file.
- Verified on real 24 fps footage: a match that should run 78.8 s now comes out 78.8 s at 30 fps, decodes
  clean and seeks correctly at every position.

### Notes
- Every earlier test used 30 fps footage, which happened to match the export spec, so none of them could see
  this. There is now a test that deliberately mixes 24, 25 and 30 fps sources in one match.

## [1.21.0] - 2026-12-22

### Fixed
- **A cancelled export left an unplayable file behind, and said nothing.** Escape cancels the progress
  dialog, which is easy to do by accident; the export then stopped partway, leaving an mp4 with no moov atom
  that no player will open, while the app showed no message at all. A cancelled or failed export now deletes
  what it had written and says "Cancelled. Nothing was written."
- **Every export is checked before it is handed over.** If the file cannot be opened after writing, that is
  reported instead of leaving you to discover it in a player.

### Changed
- Content choices moved out of the export dialog and into the match window, where the content is: the title
  card (picture, title, subtitle, **text position and alignment**, how long it holds) and the music (track,
  level, fades, ducking) are now tabs beside the clip list. Click the card on the timeline to see it.
- **Export now only asks about export**: where the film is going, and quality.
- **Quality is named rather than a bare number** - Maximum, Very high, High, Good, Smaller, Smallest - with a
  line saying what each costs, the exact output size and frame rate, and a rough file size for the film.

## [1.20.0] - 2026-12-22

### Added
- **A timeline in the match window.** Every entry is a block as wide as it is long, with a ruler, a playhead
  and a preview above it rendered through the real overlay. Drag a block to reorder, drag a clip's edge to
  trim, click the ruler to scrub. Trimming by typing seconds into a box told you nothing about where the cut
  landed; this shows you the frame.
- `ipsc/match_preview.py` works out where each entry sits in the finished film and renders a frame from any
  point in it, cached and rendered small so scrubbing stays responsive.

### Fixed
- **A trimmed clip could be shortened but never lengthened again.** Its right edge sits at the end of the
  timeline, so there was nowhere further right to drag. Trim drags are no longer clamped to the timeline's
  length - only to the clip's real one.

## [1.19.0] - 2026-12-22

### Added
- **Competitor categories.** A Category field beside Division and Classification: Lady, Junior, Senior,
  Super Senior - the Cat column on a result sheet, where SS means Super Senior. Printed short (L / J / S / SS)
  on the result screen through the new `category` metric, and available to every sport, with Military and Law
  Enforcement for USPSA and Distinguished Senior for IDPA.
- A category the app does not know is printed as written rather than dropped, since the field is editable.

### Notes
- IDPA already uses **SS** for *Sharpshooter*, a classification. Categories and classifications are separate
  fields, and a test pins that down so the two can never be merged by accident.
- The invented A/B/C classes for DMR are gone. The rulebook defines none and the Cls column was empty in the
  stage this was checked against, so the field is left open rather than offering made-up options.

## [1.18.0] - 2026-12-22

### Fixed
- **DMR par-time points were not rounded.** Match results award them in tenths: a 20.00 s par finished in
  15.15 s scores **0.2**, not the 0.2425 the unrounded product gives, which would have published 8.24 where
  the match published 8.20. Checked against a real stage - all seven rows now come out at the published score,
  and that stage is a permanent test.
- **DMR divisions were wrong.** A single "Open" collapsed two divisions that are separate throughout the
  rulebook. They are now the short forms results are actually written in: SA Open, Bolt Open, 5.56 SA,
  5.56 SA LPVO, 7.62 SA, 22LR SA, 22LR Bolt, Magnum SA, Magnum Bolt, and five SR Service Rifle divisions.
- The default factor is 0.05, which matches real matches, rather than a placeholder 1.00.

### Added
- **A Deductions field for DMR**, the column real results carry, taken off the points before par-time points.
- "Time limit" and "time factor" are called **par time** and **par-time points** throughout, which is what
  shooters and result sheets call them.

## [1.17.0] - 2026-12-22

### Added
- **The match window** (**Ctrl+M**): the stages of a match in order, with extra clips among them. Add stages
  you already analysed, or save the match and let **New stage…** make one beside it and open it. Tick what
  goes into the next export, reorder, rename a clip, relink a file that moved. Double-clicking a stage opens
  it in the analysis window.
- **Extra clips can be trimmed** from the start and the end, and **every entry has its own sound level** -
  stages included, so a loud stage can be brought down next to a quiet one. A stage's level is applied by
  re-encoding its audio alone; the picture is copied untouched.
- **Export match…** - title card, music bed with ducking, and the output preset for the whole film.
- Undo and redo in the match window, from the same engine the editor uses: reordering, ticking, trimming,
  levels, adding and removing all step back.
- Autosave and a save prompt on closing the match window. It covers the match **and** whatever stage is open
  in the analysis window, in one dialog rather than two in a row, and Save saves both. Backing out of either
  file dialog leaves the window open.

## [1.16.0] - 2026-12-22

### Added
- **Matches.** `ipsc/match.py`: a match holds stages in order, plus extra clips that are not stages at all.
  Stages are **referenced, not absorbed** - a stage made before matches existed drops straight in, editing one
  updates every match that uses it, and the match file stays small. Paths are stored relative to the match
  file so moving the folder keeps the links; a file that goes missing is reported and kept in the list to be
  relinked, never silently dropped.
- **Extra clips** - an outro, bloopers, a drone pass - never analysed, carrying a label you write yourself.
- **Match export.** `ipsc/match_export.py`: an optional title card, then every ticked entry in order, joined
  by **copying streams rather than re-encoding**, so nothing is compressed twice. Each stage goes through the
  ordinary stage export, so a match inherits trim, result screens, bullet holes, intro animations, the
  stage-win treatment and the Instagram reframe with nothing duplicated.
- **A music bed** under the whole film, looped to fit, with fades and optional ducking so a stage's gunfire is
  never buried under it.
- Extra clips are fitted and padded to the match's shape rather than cropped, and a silent audio track is
  added where one is missing, which is what makes stream-copy joining possible.

### Changed
- `export_video` takes `force_audio`, used by match export so a silent stage still carries an audio track and
  can sit next to one that has sound.

## [1.15.0] - 2026-12-22

### Added
- **Undo and redo across the whole stage**, not just shot edits: score edits, overlay changes, stage fields,
  re-analysis and shooters added or removed all step back now. **Ctrl+Z**, **Ctrl+Shift+Z** or **Ctrl+Y**, and
  the Edit menu names the step it will undo.
- **The history is kept in the stage file**, so undo survives closing the app.

### Changed
- **Undo no longer deep-copies the project.** Each step records only the fields that changed, in both
  directions: a shot correction is 0.24 kB where a whole-project snapshot was 37 kB, and twenty-one edits
  compress to 0.43 kB against 779 kB. That is what makes it affordable to store at all.
- **Only the steps since the last deliberate save are persisted.** Autosave writes constantly, so counting it
  would leave the stored history permanently empty.

## [1.14.0] - 2026-12-22

### Added
- **Autosave.** A stage with a file is written on a timer and after analysis, a manual shot correction, an
  export, loading another stage and on close. A stage without one gets a recovery copy in the app data dir,
  mentioned in the status bar on the next launch and opened from **File ▸ Recover unsaved work…**.
- **Atomic writes** everywhere a project is saved, autosave and manual alike: written alongside, then renamed
  over the target, so a crash mid-write cannot leave a half-written project where the work used to be.
- **File ▸ Revert to opened version.** The first autosave of a session keeps the file as you opened it, so
  autosave never takes away the ability to back out.
- **A confirmation on closing** when the stage has never been saved, or when autosave is off and there are
  unwritten changes: Save, Discard or Cancel. Backing out of the save dialog leaves the window open.
- Settings ▸ General: autosave on/off and the interval.

### Notes
- The startup recovery hint is a status-bar message, not a dialog. A modal at startup blocks any unattended
  run and greets you with a question before you have done anything.

## [1.13.0] - 2026-12-22

### Added
- **Instagram export preset** - 1080x1920 (9:16) at 30 fps, H.264 in MP4, matching Instagram's published
  requirements (1.91:1 to 9:16, minimum 720 px, minimum 30 fps).
- **Vertical reframing that crops nothing.** Rather than cutting the sides off a wide stage video, the
  composed picture is fitted across the full width of the vertical frame over a blurred, darkened blow-up of
  itself. Verified end to end: a real export comes out 1080x1920 at 30 fps with the overlay intact.

## [1.12.0] - 2026-12-21

### Added
- **DMR (SDSSF) as a sport.** Scored on points rather than a hit factor, per the Swedish rulebook (2024
  edition 1.1): +1 a hit, −1 per no-shoot impact, −1 per round over the stage limit, plus a time factor of
  seconds remaining × 0.01–2.00 awarded only on a clean stage inside the time limit. Excess rounds forfeit the
  factor as well. Highest score wins; time breaks a tie.
- **DMR divisions** — Open, 5.56, 7.62, Rimfire semi-auto and bolt, Magnum semi-auto and bolt, and the five
  Service Rifle classes the rulebook limits to active MIL/LEO.
- Stage **time limit** and **time factor** in stage setup, shown only for DMR; a DMR field group in the
  scoring panel with hits, no-shoots, excess rounds and an "all targets hit" tick. When the time factor is not
  awarded the result line says which condition cost it.
- **An app icon of its own** in place of the Python one: the target silhouette with a play triangle knocked
  out, sight brackets and timing ticks. Built to .ico, .icns and .png by `tools/make_icons.py`, wired into the
  PyInstaller spec and set as the window icon, with a Windows AppUserModelID so the taskbar stops showing it
  grouped under python.exe.

## [1.11.0] - 2026-12-21

### Added
- **Paste scores from the stage page.** The per-stage page on Shoot'n Score It carries the full A/C/D/M/PROC/NS
  breakdown that the public results pages lack, but robots.txt disallows it to every automated client, so the
  app will not fetch it. Instead: a **Paste scores from the stage page…** button in stage setup opens the page
  in your own browser, and you paste the Scores table back in. The app reads your copy - it fetches nothing.
- It lists every shooter found, preselects yours by name, fills in hits, time and points, and offers to set
  the stage minimum from the page's `Rounds:` line.
- Both the labelled copy (`Name 1. … HF … A 17 C 4 …`) and a plain tab-separated table parse, as do decimal
  commas. Text with no score rows in it is reported as such rather than guessed at.

## [1.10.1] - 2026-12-21

### Fixed
- **Target zone letters vanished into the bullet holes.** The D / C / C / D markings on the IPSC target were
  drawn in near-black, so once the holes were punched over them they disappeared. They are now pale with a
  dark rim, like the zone counts, and read on the card, on the zone colours and over a hole alike. Same for
  the MINI marking.

### Changed
- **Clearer about where the A/C/D breakdown comes from.** The public-results import now says the public pages
  carry no breakdown and that re-importing with "Use my SSI account" pulls A/C/D/M, no-shoots and procedurals
  automatically; the mode picker says so too. Verified against the site: neither
  /ipsc/results/stage/{id}/combined/ nor the per-division page has hit columns. The per-stage page at
  /event/stage/ does, but robots.txt disallows it for every client, so the API stays the route for hits.

## [1.10.0] - 2026-12-21

### Added
- **Stage win.** A Stage win tick in stage setup and in the scoring panel marks that the shooter took the
  stage. The result card is then framed like a sight picture: graduated range rings with a radar sweep wiping
  round behind it, corner brackets that close in and lock on, graduation ticks along the edges, one scan pass
  down the card, and an angular STAGE WIN slab with the corners cut and chevrons either side.
- In a side-by-side the quicker run was already called automatically; it now gets the same treatment. The tick
  is for a single shooter rendered on their own, or to override the call.

### Notes
- The effects follow the existing **result screen animation** setting: with it off the framing stays and
  simply holds still. Every element is a pure function of progress, so a run renders identically every time.

## [1.9.0] - 2026-12-21

### Added
- **Minimum shots for the stage.** A stage has a required round count, and the shot counter alone could not
  say whether a run met it cleanly or needed make-ups. Enter it in stage setup (*Minimum shots (stage)*) or in
  the scoring panel (*Min shots*); it belongs to the stage, so both shooters in a side-by-side share one value.
- **A SHOTS box on the result screen**, in place of HITS: shots fired big on the left, the stage requirement
  on the right, and the verdict beside the label - `+4 MAKE-UP`, `ON COUNT` in green, or `2 SHORT` in red.
  HITS showed `hits/scored rounds`, which the A/C/D/M chips under the target already say, and which read like
  a shot count without being one.
- **The SHOTS FIRED breakdown row** carries the same comparison, reading `15 / 12` with the chip beside its
  label. With no minimum entered both read exactly as before.
- **Three new metrics** - `min_shots`, `shots_of_min` and `makeups` - usable anywhere metrics are, including
  HUD elements and the result-screen stat boxes.

### Notes
- The minimum is **display only**. It feeds no part of detection, scoring or timing, and it changes no figure
  on the screen - it is used solely to work out whether make-ups were needed. A test asserts every other
  metric is identical with the minimum set and unset, and that the fired count ignores it entirely.
- The **fired count** is the *Rounds* figure when one has been entered, and the shots marked on the timeline
  otherwise - unchanged from how it always worked.

## [1.8.0] - 2026-12-21

### Changed
- **The name tag keeps well clear of the shooter.** It used to sit about ten pixels beyond the box drawn
  around them, which on a tight box put it over the shooter or the gun. The distance is now measured as a
  share of their size on screen, defaults to 150 %, has a floor under it so a small box cannot pull the tag
  in, and is adjustable from 0-400 % in the overlay editor under *Movement trace > Name distance*.
- **A leader line** is drawn from the tag back towards the shooter whenever the tag is far enough away for
  that to help, so holding it well clear never leaves it looking detached.
- **Tracking no longer depends on the moving-object mask alone.** The colour match was masked to what was
  moving, which is what keeps the tracker off a patch of bay the shooter happens to match - but it was also a
  single point of failure: when the mask came up empty the whole weight map went to zero and the track was
  lost. The masked map is still tried first and is still the only one trusted enough to learn an appearance
  from; when it finds too little, the frame is retried on colour alone against a stricter bar. On a clip where
  the shooter stands at the start box for half its length, the trace now reaches 0.5 s instead of 1.0 s.

### Added
- **When the name tag is shown** - *Movement trace > Name shown*: all the time, only before the start signal,
  only during the course of fire, from the start of the clip until the last shot, or at both ends but off
  while they shoot. The tag eases in and out across the beep rather than popping.

## [1.6.0] – 2026-12-21

### Added
* **A Windows installer.** One `Setup.exe` to hand out: it installs per user, needs no administrator, adds a
  Start-menu entry and leaves settings, saved shooters and what the AI has learned alone when uninstalled.
* **A portable one-file build** for anyone who would rather install nothing, with the cost stated plainly in
  the README: it unpacks about 800 MB to a temporary folder on every launch.
* **A macOS disk image** instead of a bare folder.
* **`--selftest`**, which opens the window and confirms ffmpeg, OpenCV, the fonts, the person detector and
  the sound output are all present. Every packaged build is run through it before it is published, so a
  broken bundle cannot reach a release.
* `ipsc_analyzer.spec`: one build recipe for all three platforms and for both shapes of build, replacing the
  long command lines that had to be kept in step by hand in three places.
* `ffmpeg` is now looked for beside the program and in `vendor/` before falling back to the copy inside the
  imageio-ffmpeg package, so a slimmer binary can be dropped in to shrink the download. `IPSC_FFMPEG` points
  at a specific one.

### Changed
* The build leaves out the parts of Qt the app never opens (web engine, QML and Quick, 3-D, charts,
  positioning, SQL and more) along with tkinter and other developer tooling.
* Releases now carry the installer, the portable exe and the disk image; the workflow attaches them
  automatically and prints the sizes in its summary.

---

## [1.5.0] – 2026-12-21

### Added
* **Each shooter says what their camera was** – a head-cam, or a drone / fixed camera. Side by side can mix
  the two, which is what you want when one shooter was filmed from above and the other wore a head-cam. The
  choice decides what the detector and the AI look for on that side (gun recoil and muzzle flash versus
  movement across the bay), which AI model is taught and consulted, and whether that shooter gets a movement
  trace and a shooter intro at all. Stages saved before this behave exactly as they did.
* **The finished path can be kept after the last shot at a strength you choose**, 0–100 %, in the overlay
  editor. 100 % leaves it as it was, 0 % removes it; the default is 35 %.

### Changed
* **Tracking stops at the last shot.** Nothing after the last shot is part of the run, so the path stops
  growing there rather than running on through the lead-out.
* **The tracker compares colours in Lab rather than hue and saturation.** On a range almost everything is a
  muted grey, brown or olive, where hue carries almost no information and two quite different colours can
  share one; Lab separates them, with lightness as a third axis. With the RO in a shirt eight units from the
  shooter's in every channel, the tracker now holds the shooter for the whole stage.
* Whatever else is moving in the bay is learned as a counter-example as the run goes on, so a second person
  in similar clothing is actively ruled out rather than merely unmatched.
* The weight map is damped away from where the shooter is expected, so a look-alike on the far side of the
  bay cannot take the track while the shooter is briefly hidden.

### Fixed
* Three-dimensional back-projection returns nothing at all on this OpenCV build, which would have made the
  colour model useless; the lookup is now done directly and is quicker as well.

### Verified
* Side-by-side from two separate video files, already covered by a test in 1.4.0, now also carries the
  per-shooter camera type through analysis, learning and drawing.

---

## [1.4.0] – 2026-12-21

### Added
* **Start-of-clip intros.** Six animations drawn over the tracked shooter in top-down and side-by-side
  clips: target lock (brackets snap in), crosshair (spins down onto the shooter), scan line (sweeps down and
  reveals the box), radar sweep, reticle boot (segments assemble into a hexagon) and dossier (bars close in,
  the name unrolls along a leader line).
* **Six matching intros for the overlay along the top** of a HUD clip – slide, typewriter with a cursor,
  glitch, light wipe, build and drop in – applied to the name, club, division, run timer and anything else in
  the top third of the picture. The elements arrive one after another from left to right. The bar along the
  bottom is deliberately left alone.
* **Each new split can animate as its shot lands**, with the same effect in miniature.
* An **Intro** tab in the export dialog, which also says how much lead-in the stage has and whether the intro
  will be finished by the beep. Defaults in Settings ▸ Export.

### Changed
* **The result screen animation is now one tick.** *Animate the result screen* turns the entrance, the exit
  and the bullet holes on or off together, instead of having to set each to none; with it off the screen
  simply appears, sits there and the clip ends.
* The video now dims into the result screen instantly when the animation is off, rather than easing.

### Verified
* **Side-by-side already works from two separate video files**, which is the normal case since two people
  never shoot a stage at the same time, and there is now a test that proves it: two files of different frame
  rates (60 and 30 fps) are each played from their own start beep, so both beeps land on the same frame and
  the run-ups stay in step at every point; the lead-in is cut to whichever video has the shorter run-up.

---

## [1.3.0] – 2026-12-21

### Added
* **Trimming before export.** The export dialog now has a trim bar showing the run with its sound, the start
  beep and the shots, and two handles for choosing exactly what is kept. The right handle is also where the
  result screen starts, and the result screen is drawn after it to scale so the split between video and result
  screen is visible. Times can be typed as well as dragged, the bar is zoomed to the run, and *Back to
  automatic* returns to the lead-in and lead-out from Settings.
* **Result screen effects.** Eleven ways for it to arrive and the same eleven for it to leave: none, fade,
  zoom, punch (overshoot and settle), bounce, explode (flies in from huge), slide up, slide down, slide in
  from the right, wipe across and spin. Entrance and exit each have their own duration, with the time it
  stays fully visible set separately.
* **Animated bullet holes.** The hits can be punched into the result target one at a time, each with the ring
  of a fresh hole, while the A / C / D counts climb as they land. Positions are worked out once per shooter
  and target and never move between frames, land inside the zone they were scored in, and are spaced apart
  where there is room. IPSC / USPSA / SRA, IDPA and steel targets are all supported.
* The export dialog is now three tabs - size and quality, trim, result screen - and holds every export
  setting. The result-screen tab previews how the screen will look once everything has landed.
* Defaults for the effects, the hold time and the bullet holes in **Settings ▸ Export**.

### Changed
* The result screen's length is now the sum of its entrance, its hold and its exit, rather than one number.
* The video dims into the result screen over the entrance you chose, instead of a fixed 0.6 s.

---

## [1.2.0] – 2026-12-21

### Added
* **Score box on the panel.** Hits, penalties, time and rounds for the shooter being worked on are now edited
  directly on the panel instead of only in a dialog, which is where they are usually corrected: while the
  shots are being checked. A, C, D, M, NS and procedurals with power factor and a DQ tick for IPSC / USPSA /
  SRA; down-0 / down-1 / down-3 / miss with PE, HNT and FTDR for IDPA.
* Points are worked out from the hits as they are typed, with a *from hits* tick that can be turned off to
  enter the official number from the scoreboard. A line under the fields shows points, percentage of the
  maximum and hit factor, or for IDPA the raw time, the penalties and the final time.
* With two shooters the box has its own name dropdown. It follows whichever shooter's video is being edited,
  and can be switched on its own to score the other shooter without changing the video view.

### Changed
* **Gun area (HUD)** only appears while the recoil check is switched on in Settings. It feeds nothing else,
  and the check is off by default, so in HUD mode it was taking up the bottom of the panel for nothing. That
  space is now the Score box.
* The movement-trace box stays hidden in HUD mode, as before, so the Score box is the bottom block in every
  mode.

### Fixed
* A frame fetched for scrubbing could be delivered after the window had closed, printing an error on exit.

---

## [1.1.0] – 2026-12-21

### Added
* **Configurable output size and resolution.** *Export video…* now asks where the video is going before
  asking for a filename, with presets for the usual destinations: original size, YouTube/Vimeo 4K and 1080p,
  a web page, chat apps (about 24 MB) and a small file for email (about 9 MB).
* **Resolution** can be set to the source size, 2160p, 1440p, 1080p, 720p or 480p; videos are never enlarged.
* **Frame rate** can be kept as the source or capped at 60 or 30 fps.
* **Two ways to decide the file size**: a quality setting, where the file is as big as that quality needs, or
  a target in megabytes, where the encoder works backwards to a bitrate that fits (and uses a slower, more
  efficient encoder setting, since every bit counts at a fixed bitrate).
* The dialog shows the output dimensions, the length and the expected file size, updating as settings change.
  The quality estimate is shown as a range and is anchored to how much detail the source really holds, so a
  soft clip isn't predicted to need a huge file; every measured encode of real head-cam footage landed inside
  the range shown.
* The exported filename gets the height appended, so exporting one stage for several destinations doesn't
  overwrite the earlier file.
* Defaults for all of this in **Settings ▸ Export**.

### Changed
* The bitrate ceiling for constant-quality encoding is now several times the usual upload recommendation and
  scales with the frame rate. Previously it was tight enough to bind at ordinary quality settings, which made
  the quality setting have almost no effect on demanding footage.
* Target-size encoding uses a buffer the length of the clip, so the still result screen can't starve the rest
  of the video of bitrate.
* Audio is encoded at 128 kbit/s when aiming at a file size, 192 kbit/s otherwise.

---

## [1.0.0] – 2026-12-21

First version kept under version control. Everything listed under 0.1 – 0.13 is included.

### Added
* **Settings window** (`File ▸ Settings…`, Ctrl+,) holding everything that isn't about the video being
  analysed, so the analysis page only shows what's needed while correcting shots. Pages: General, Detection,
  AI shot model, Sound, Export, Overlay, Saved shooters, Shoot'n Score It. Stored in `settings.json` in the
  app data folder.
* **Seek bar** under the video: the whole clip with its waveform, the beep and the shots, click or drag to
  move anywhere, with the zoomed timeline's window shaded on it.
* **Bang stepping** (`.` / `,`): jump to the next or previous bang in the sound, including bangs the detector
  skipped. Bangs are drawn as markers above the timeline. On the test head-cam clip, stepping from the beep
  reaches all 13 real shots in 29 steps.
* **Replay around a shot** (`P`): plays 0.5 s either side of the selected shot or the playhead, then returns.
* **Playback speed slider**, 5 % – 200 %, finest at the slow end, with `−` / `+` stepping through preset
  values and `0` for normal speed. Slow motion keeps the sound, slowed and deepened. Speed can be changed
  while playing.
* **Correct the time** (`T`): enter the time you know is right; if the last shot isn't marked, the app asks
  you to click it on the timeline, then measures beep → nearest bang and compares it with your time. On a
  mismatch it offers to move the beep, to use a bang found exactly at your time (the timer stopping on a
  neighbour's shot), or to keep both and use your time as the result.
* **Background AI learning from manual corrections**: a few seconds after any hand correction the stage is
  relearned in a worker thread. Each stage has one entry in the AI's memory that is replaced each time, so
  what is kept is the final corrected version. Pending work is flushed before opening another stage or
  quitting.
* **Per-shooter AI models**: stages are stored with the shooter's name, and each shooter gets a personal
  model in which their own corrected stages weigh four times as much. New shooters start on the general
  model.
* **Gun-movement features for the AI**: sideways movement, movement before vs after the bang, muzzle-flash
  brightness and reaction time, on top of the existing recoil measurements. Measured in the video and learned
  from stages the user corrected. Gun movement alone ranks real shots above other bangs 81 % of the time on
  the test clip.
* **AI-guided timer matching**: with the official time and rounds fired known, the AI picks the rounds that
  look most like that shooter's shots instead of simply the loudest bangs.
* **Sound output selection** using the names the operating system reports, with each output's drivers tried
  in turn (WASAPI → DirectSound → MME) and Qt's audio as a final fallback.
* **Playback quality choice**: Standard (24 kHz analysis copy) or High quality (full copy at the sound card's
  rate), with an automatic fallback to Standard if the high-quality copy comes out empty or silent.
* `audio.log` now records, for every play, which output and driver were used, which copy was played, the
  loudest sample sent to the card, buffer underruns and re-syncs.

### Fixed
* **Static during playback.** The mixer re-derived its read position from the clock on every ~10 ms block, so
  jitter in the timing the sound card reports left a tiny discontinuity at each block boundary — hundreds of
  clicks a second. Samples are now played back to back; drift is corrected by changing speed by at most 0.2 %,
  and a hard jump only happens past 40 ms of drift. Buffers were enlarged so a busy moment doesn't starve the
  card.
* Stored AI stages from before the gun-movement features still train correctly (missing columns are filled
  with the feature's mean).
* Stronger regularisation in the classifier (L2 0.3 → 5.0), which also improved sound-only detection.
* `Esc` still cancels drawing a box as well as cancelling last-shot marking.

### Changed
* Detection defaults (sensitivity, shortest split, recoil check, visual confirmation) moved to Settings; the
  analysis panel keeps only the per-video sensitivity and shortest split.
* The overlay and export buttons share one row; a status line under *Find beep + shots* says which app-wide
  options are active and links to Settings.

---

## [0.13.0] – high-quality audio path

### Fixed
* Playback used the 24 kHz analysis copy upsampled linearly (≈29.5 dB SNR with false highs). A separate
  full-quality stereo copy is now decoded at the sound card's own rate with ffmpeg's soxr resampler (≈80 dB)
  and played sample for sample.

---

## [0.12.0] – ghost overlay registration

### Added
* The two videos in a ghost overlay are registered to each other so the bay structure stays still and only the
  people move: each clip is stabilised (Lucas–Kanade + RANSAC), a median background is built, the two
  backgrounds are matched with SIFT and a homography, and every frame is warped accordingly. Cached per video
  pair and computed in the background on load. 1–3 px error at 1080p on the test material.

---

## [0.11.0] – top-down and silent video

### Added
* Draw detection: the start of the course of fire is found from the shooter's first movement, so a silent
  drone clip can be timed without a beep.
* Shooter tracking rebuilt: drift estimated from feature points with RANSAC, a median empty-bay background,
  colour histogram back-projection learned from the box core only, mean-shift with constant-velocity
  coasting, run forwards and backwards from the seed frame.

### Changed
* The crosshair over the tracked shooter was removed; the name tag follows the shooter and is offset so it
  doesn't cover the gun, with a configurable side.

### Known limitation
* Silent shot detection from gun cycling is not reliable at 1080p / 24 fps (the gun is 10–15 px and
  compression flickers); it needs 4K60 or a lower-altitude camera.

---

## [0.10.0] – splits and echoes

### Fixed
* Splits as short as 0.07 s were being reported. The shortest split is now 100 ms by default, groups are
  measured from the first bang in the group, the loudest bang of a group is kept, and a relative tonality
  check recognises steel pings. On the real head-cam clip: 13 of 13 shots among the bangs in normal mode,
  shortest split 0.115 s.

### Added
* Timer-guided picking: with the official time known, only bangs inside the run are considered, a 2500 Hz
  high-pass finds shots hidden under steel ringing, and the N loudest are chosen with the next few offered
  for review.

---

## [0.9.0] – Shoot'n Score It

### Added
* Import results from Shoot'n Score It with an API key (GraphQL; times, points and the A/C/D/M breakdown) or
  from a public match link with no account at all (times, points and hit factor).
* The password is used once to log in and never stored; the API key and refresh token go to the OS keyring,
  with an encrypted file as fallback.

---

## [0.8.0] – saved shooters, sound, stability

### Added
* Saved shooters: name, club, division, class, power factor and logos remembered between stages.
* Sound during playback (PortAudio via `sounddevice`, with Qt audio as fallback), a test tone and `audio.log`.

### Fixed
* Playing and pausing 4K video froze the app for 310–900 ms. Decoders are now parked on pause and frames are
  fetched in the background for scrubbing: instant resume, 290 ms on first play, scrubbing 230 ms → 19 ms.
* Gun movement and hand movement were being counted as shots. A loudness gate now ignores bangs much quieter
  than the stage's own shots: on the test clip, 4–6 of 6 gear noises were counted before, 0 after.
* Mono audio duplicated across channels could cancel out when averaged; channels are now compared and the
  stronger one used, which recovered 5 of 5 shots on a clip where 0 were found before.

---

## [0.7.0] – Windows packaging

### Fixed
* "Failed to load python315.dll": the build now always copies `python315.dll` and the Visual C++ runtime next
  to the executable, rejects the Microsoft Store and free-threaded builds of Python, and adds `diagnose.bat`
  and a Desktop shortcut.
* 4K video played back far too fast: the decoder pulled a frame on every timer tick, and variable-frame-rate
  files were mistimed. Frames are now held until due and timestamps come from the file itself.

---

## [0.6.0] – overlay customisation

### Added
* Overlay editor: custom logos, sponsor spots, choice of which metrics are shown per sport (IPSC, USPSA,
  IDPA, SRA), the end-screen target, and saving a look as a reusable theme that carries its logos with it.

---

## [0.5.0] – AI

### Added
* Learning shot classifier: every bang after the beep gets a feature vector from the sound and the image, the
  user's corrected stages label them, and a logistic-regression model trained locally decides which bangs are
  shots on new videos.
* Automatic shooter tracking with person detection (YOLOX-nano, Apache 2.0, bundled), plus *Find shooter* and
  *Click shooter*.

---

## [0.4.0] – review workflow

### Added
* *Clear all* button and undo for shot editing.
* The app asks before analysing instead of starting automatically, and asks for the shot timer result, which
  is what tells it where the stage ends.
* Recoil gating in HUD mode, tied to the gun's actual movement, to cut false positives.

### Fixed
* Laggy replay in the editor.

---

## [0.3.0] – rules and performance

### Fixed
* "Production Optics Light" is not a division and was removed; **Optics** was missing and was added.

### Changed
* Moved to Python 3.15.
* Analysis speed improved (parallel per-shooter analysis, cheaper envelopes, fewer decode passes).

---

## [0.2.0] – visual design

### Changed
* The overlay was restyled several times from the first draft: more competition/tactical than futuristic,
  the font sizes and text placement reworked, and the palette settled on muted sand-gold and slate-blue with
  original shapes rather than a copy of any existing product.

---

## [0.1.0] – first working version

### Added
* Desktop application (PySide6), not a web tool.
* Start-beep and shot detection from the audio, with visual confirmation from the image, automatic or manual
  stop, and manual correction of every timing.
* HUD overlay: run timer, shot timeline, shot counter and last-shot time that pulse, split timer, the
  shooter's name as *J. Surname*, and an end screen with the hits.
* Shooter details: name, club, discipline, score and A/C/D/M/NS/DQ, for one or two shooters.
* Top-down mode with a movement trace, and side-by-side mode with the second shooter at 70 % translucency.
* MP4 export and PyInstaller packaging for Windows and macOS.

[1.6.0]: https://github.com/AleksTudz/IPSC-Shot-Analyzer/releases/tag/v1.6.0
[1.5.0]: https://github.com/AleksTudz/IPSC-Shot-Analyzer/releases/tag/v1.5.0
[1.4.0]: https://github.com/AleksTudz/IPSC-Shot-Analyzer/releases/tag/v1.4.0
[1.3.0]: https://github.com/AleksTudz/IPSC-Shot-Analyzer/releases/tag/v1.3.0
[1.2.0]: https://github.com/AleksTudz/IPSC-Shot-Analyzer/releases/tag/v1.2.0
[1.1.0]: https://github.com/AleksTudz/IPSC-Shot-Analyzer/releases/tag/v1.1.0
[1.0.0]: https://github.com/AleksTudz/IPSC-Shot-Analyzer/releases/tag/v1.0.0
