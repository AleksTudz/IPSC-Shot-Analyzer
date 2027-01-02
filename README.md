# IPSC Shot Analyzer

<img src="docs/images/banner.png" width="100%" alt="IPSC Shot Analyzer: see where your time goes. For Windows, macOS and Linux">

A desktop app (Windows / macOS / Linux) that turns a stage video into a timed overlay video:
start-beep detection, shot-by-shot timing from the audio, visual confirmation from the image,
manual correction, a live HUD, movement traces for top-down footage, a two-shooter comparison and an end screen
with the score.

Everything runs on your own computer: no account, no upload, no internet connection needed. The app goes online for two
things: when it starts, it asks GitHub if there is a newer version, and if you ask it to, it fetches your results from
Shoot'n Score It. Nothing about you or your videos is sent.

In English, Swedish, German, Italian, French and Spanish.

[Download a build](https://github.com/AleksTudz/IPSC-Shot-Analyzer/releases/latest) ·
[Pictures of everything](#see-it) ·
[What changed](CHANGELOG.md) ·
[Known issues and what's planned](https://github.com/AleksTudz/IPSC-Shot-Analyzer/issues) ·
[Buy me a coffee](https://buymeacoffee.com/alekstudz)

![modes](https://img.shields.io/badge/modes-HUD%20%7C%20top--down%20%7C%20side--by--side-informational)
![python](https://img.shields.io/badge/python-3.15-blue)
![platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)

The app is free. If it has helped you and you want to support the work on it:

<a href="https://buymeacoffee.com/alekstudz"><img src="https://img.buymeacoffee.com/button-api/?text=Buy%20me%20a%20coffee&amp;emoji=&amp;slug=alekstudz&amp;button_colour=FFDD00&amp;font_colour=000000&amp;font_family=Poppins&amp;outline_colour=000000&amp;coffee_colour=ffffff" height="50" alt="Buy me a coffee"></a>

## What's new in 1.59.0

* **Match presets**: save the title card, sponsors, transitions, stage cards, intro and outro, and use them for the next match. See
  [Match presets](#match-presets).
* **Transitions between the clips in a match film**, and a card that introduces each stage. See [Transitions and stage
  cards](#transitions-and-stage-cards).
* **A result screen of your own**: move each piece of it, use your own picture, or leave it out. See [A result screen of your
  own](#a-result-screen-of-your-own).
* **Your own overlay design, one for each format**, a folder for each shooter, and export and import as JSON. See [Your own design, and
  one for each format](#your-own-design-and-one-for-each-format).
* **Choose the discipline**, in every sport, and only its divisions are listed: PCC, rifle, shotgun, multigun and so on. See
  [Sports, scoring and metrics](#sports-scoring-and-metrics).
* **A log that says what went wrong**: major things always, everything in verbose. See [When something fails](#when-something-fails).
* **Steel targets**: press *Steel* for a hit on steel, or say that it was a popper, steel plate or paper, let the app see steel fall in head camera videos, and enter how
  many of the alphas were on steel. See [Steel](#steel).
* The app remembers where you hold the gun, so the next run has a better start.
* The overlay editor only offers what fits the sport and the target, and says where each logo is shown.
* **What each shot was aimed at**, for head camera videos: which target, how large it is in the picture, and how long the aim
  was on it before the shot. It learns from your corrections. See [What was aimed at](#what-was-aimed-at).
* **Help ▸ Check the connection…** shows whether the app can get match details from Shoot'n Score It.
* **A loading screen**, with a sound wave that shows how far the loading has come.
* **Transitions in three parts**, for head camera videos: leaving the target, moving the gun, and on the next target before
  the shot. Click on the gun once and the app follows it. See [Transitions](#transitions).
* **Results from Shoot'n Score It without an account.** Time, points and placing come from the match link, and the hits by
  pasting the Scores table. The API key and login are gone, and what older versions kept of them is cleared away.
* **The app tells you when there is a new version**, when it starts. Open the download page, read what is new, or ignore
  that version. See [Updates](#updates).
* **More than one weapon on a stage**, for SRA and multigun: say which weapon was used from which shot, and it is shown
  with a silhouette under the shot timeline. The time to change weapon, and shots, splits and hits for each one, are
  worked out by themselves. See [Analysis](#analysis).
* **Movements are blue on the video**, on the shot timeline and in the list of splits.
* **Say what the time before a shot was**: a split, a transition, a movement, a reload or a malfunction. Right-click a
  shot in the list in the main window, or use Review in the analysis window. Until you do, the app goes
  by how long it was. See [Analysis](#analysis).

* **Six languages.** The whole app is now in English, Swedish, German, Italian, French and Spanish, and the text on
  the video has a language setting of its own. See [Languages](#languages).

Lately also:

* **Training log**: your stages and matches over time, what would have given the most, and habits.
* **Reloads**: suggested by the app, confirmed by you, and counted for themselves everywhere.
* **Comparison** of two runs, position by position, in the analysis window and on the video.
* **What if**: change a shot, the splits or the transitions and see what the stage would have given.
* **Hit factor gauge** in five styles.

Everything is in the [changelog](CHANGELOG.md).

## See it

Taken from the app. The names, matches and results are made up, and so are the shots on the drone videos, which
have no sound.

### Head-cam video with a live overlay

The run timer, every shot with its split, the shot timeline, the shooter, the match and stage, and where you placed. Everything on it can be moved, restyled or switched off.

<img src="docs/images/hud.jpg" width="900" alt="Head-cam video with a live overlay">

### Result screen

Ends the clip with the official time, points, hit factor and hits, and a breakdown of the run. The hits can be shot into the target one at a time.

<img src="docs/images/result.jpg" width="900" alt="Result screen">

### Top-down with a movement trace

Drone or fixed-camera video. The app follows the shooter and draws the path, with a dot where each shot was fired and a name tag that goes along.

<img src="docs/images/topdown.jpg" width="900" alt="Top-down with a movement trace">

### Two shooters side by side

Each shooter has their own video file. Both start on the beep, so you see who is where at the same moment.

<img src="docs/images/side-by-side.jpg" width="900" alt="Two shooters side by side">

### Ghost

The same two runs in one picture. The second shooter is cut out and laid over the first, with the range lined up between the two films.

<img src="docs/images/ghost.jpg" width="900" alt="Ghost">

### Comparison on the video

Who leads at the same place on the stage, where the time was won or lost, shots and splits per position, and a curve of the lead. Optional, and you choose the fields.

<img src="docs/images/comparison.jpg" width="900" alt="Comparison on the video">

### Hit factor gauge

An estimate of the hit factor during the run, either the average so far or the pace right now. Speedometer, ring, bar, graph or just the number. Optional.

<img src="docs/images/gauge.jpg" width="900" alt="Hit factor gauge">

### The main window

Video, sound wave and shot list together. Drag a marker, add or remove a shot, or step to the next bang. The score is filled in at the bottom right.

<img src="docs/images/app.jpg" width="900" alt="The main window">

### Review bangs

Unsure whether a bang was your shot or came from the next bay? See the frames around it and answer with one key. The app learns from your answers.

<img src="docs/images/bangs.jpg" width="900" alt="Review bangs">

### Overlay editor

Drag things where you want them on the video, change size, colours and style, add your logos and sponsors, and save it all as a theme.

<img src="docs/images/editor.jpg" width="900" alt="Overlay editor">

### Review a run

Mark what each shot was and see splits, transitions and where the time went. Long pauses can be marked as a reload or a malfunction.

<img src="docs/images/review.png" width="640" alt="Review a run">

### What if

What would the hit factor have been with an alpha there, faster transitions or one shot less? It also lists which change gives the most.

<img src="docs/images/whatif.png" width="640" alt="What if">

### Compare two runs

The stage divided into the parts both shooters have in common, with the time gained or lost in each one and what it was made of.

<img src="docs/images/compare.png" width="640" alt="Compare two runs">

### Training log

Follows you over stages and matches: what is worth training, habits that cost points, and whether you are getting better. The log stays on your computer.

<img src="docs/images/overtime.png" width="640" alt="Training log">

### A whole match in one film

Put your stages in order, add other clips and music, trim, and export it all as one video.

<img src="docs/images/match.jpg" width="760" alt="A whole match in one film">

### Title card

Opens the match film with a picture of your own, the name of the match and any sponsors.

<img src="docs/images/title.jpg" width="900" alt="Title card">

### Export

Choose size and quality, trim the clip, and pick how the overlay and the result screen come in. The expected file size is shown before you start.

<img src="docs/images/export-intro.jpg" width="760" alt="Export">

### Upright video for Instagram

9:16 with the whole picture kept, over a blurred copy of itself.

<img src="docs/images/vertical.jpg" width="300" alt="Upright video for Instagram">

### Results from Shoot'n Score It

Paste the match link, pick shooter and stage, and time, points, hit factor and placing are filled in. No account is needed. The
hits are read from the Scores table when you paste it in.

<img src="docs/images/ssi.png" width="560" alt="Results from Shoot'n Score It">

## Features

### Three ways to show a stage
* **HUD** – head-cam or chest-cam footage with a live overlay: run timer, shot timeline, shot counter, time of
  the last shot and the split, the shooter's name as *J. Surname*, and a result screen at the end.
* **Top-down** – drone or fixed-camera footage, with a movement trace showing where the shooter went and the
  name tag following them.
* **Side-by-side** – two shooters on the same stage, either as two panels or as a **ghost overlay** where the
  second shooter is cut out and laid over the first. The two bays are registered to each other so the
  range stays perfectly still and only the people move.
  **Each shooter has their own video file**, which is the normal case since two people never shoot a stage at
  the same time. The files can be different lengths, different frame rates and different cameras: each is
  played from its own start beep, so the two beeps land on the same frame of the finished clip and the run-ups
  stay in step. The lead-in is cut to whichever video has the shorter run-up before its beep, so neither side
  ever runs out of picture.
  **Each shooter also says what their camera was**: a head-cam or a drone / fixed camera. Side by side can
  mix the two, and the choice decides what the detector and the AI look for on that side - gun recoil and
  muzzle flash on a head-cam, movement across the bay from above - and whether that shooter gets a movement
  trace and a shooter intro at all. Stages saved before this behave exactly as they did.

### Finding the shots
* **Start beep** found automatically (the loudest sustained tone, so a neighbouring bay's timer doesn't win).
* **Shots from the audio**, with an adjustable sensitivity and a shortest-split setting (100 ms by default).
* **Loudness gate** – bangs much quieter than your own shots (other bays, brass, gear noise) are set aside
  rather than counted, and shown so you can put any of them back.
* **Echo handling** – two bangs closer than the shortest split are one shot plus its echo; the loudest is kept.
* **Steel ringing** is recognised by its tone and doesn't become a shot.
* **Shot timer result** – enter the official time and rounds fired, and the app looks only inside the run and
  picks exactly that many shots.
* **Recoil check (HUD, optional)** – a bang only counts if the gun flips up and comes back down.
* **Visual confirmation (top-down / side-by-side, optional)** – a bang only counts if something moves or flashes.

### An AI that learns your shooting
* Learns from every stage **you** correct, in the background, a few seconds after you change something.
* **Per shooter**: each shooter gets a personal model in which their own corrected stages count four times as
  much, so it adapts to their splits, gun and camera.
* Learns from the **sound** (sharpness, decay, spectrum, timing) and from the **gun's movement in the video**
  (muzzle flip and return, sideways swing, movement before vs after the bang, muzzle flash, reaction time).
* **Automatic shooter tracking** for top-down video: the app follows the fastest-moving person in the clip, and
  checks with person detection (YOLOX, Apache 2.0) that it is still them.
* Everything is trained and stored locally, in milliseconds, with no extra software.

### Correcting by hand, quickly
* **Seek bar** under the video showing the whole clip with its sound, beep and shots.
* **Zoomable timeline**: click to seek, drag markers to adjust, double-click to add a shot, wheel to zoom.
* **Bang stepping** (`.` / `,`) jumps to the next or previous bang in the sound, including ones the detector
  skipped.
* **Replay** (`P`) plays half a second either side of a shot and jumps back.
* **Speed slider**, 5 % – 200 %, with the sound slowed down and deepened so fast pairs are easy to tell apart.
* **Nudge** ±1 ms / ±10 ms, **snap to onset**, add, delete, clear all, and unlimited undo.
* **Review bangs** – a filmstrip of every bang so you can accept or reject them one by one.
* **Correct the time** (`T`) – enter the time you know is right, mark your last shot, and the app checks
  beep → last shot against it and offers to move the beep or re-pick the last shot.

### Scoring and overlay
* **IPSC, USPSA, SRA** (hit factor) and **IDPA** (time plus penalties), with A/C/D/M/NS, procedurals, power
  factor and the correct division lists.
* **Overlay editor** – your own logos, sponsor spots, which metrics are shown, and the end-screen target
  (IPSC, USPSA, IDPA, SRA), saved as reusable themes.
* **Export** to MP4 with presets for where the video is going (YouTube, a web page, a chat app, email), full
  control over resolution, frame rate and either quality or a target file size, a trim bar for choosing exactly
  what is kept, and a result screen that can fly in, hold and leave with your choice of effect while the hits
  are punched into the target as bullet holes.

### Fitting into how you already work
* **Shoot'n Score It** – paste a match link to pull in times, points and placing, and paste the Scores table for the hits. No account needed.
* **Saved shooters** – name, club, division, class, power factor and logos remembered between stages.
* **Settings** – one place for detection defaults, the AI, sound output and quality, export defaults, the
  default overlay and saved shooters.
* Projects are saved as a single file you can reopen and keep correcting.

## Install

Nobody running the app needs Python, Qt, OpenCV or ffmpeg: all of it is inside the build. Python is only
needed on the machine that does the building.

**For anyone you give it to – one file, nothing else**

Every push builds the apps, and every release attaches them. Take one of:

| File | What it is | Starts in |
|---|---|---|
| `IPSC-Shot-Analyzer-<version>-Setup.exe` | **Recommended.** A normal Windows installer: run it, get a Start-menu entry. Installs per user, so it needs no administrator. | instantly |
| `IPSC-Shot-Analyzer-portable.exe` | One file, installs nothing. It unpacks itself to a temporary folder every time it is run. | a few seconds to half a minute, every launch |
| `IPSC-Shot-Analyzer.dmg` | macOS disk image: open it and drag the app to Applications. | instantly |

Releases: *Releases* on the repository page. Builds of any commit: *Actions ▸ the run ▸ Artifacts*.

The portable one-file build is genuinely one file, but it pays for that at every launch: it unpacks roughly
800 MB into a temporary folder each time it starts (about 3 seconds on a fast machine, longer on a laptop
where antivirus inspects each extracted file). The installer unpacks once and then starts immediately, which
is why it is the one to hand out.

**Building it yourself**
1. Install Python 3.15 from python.org (on Windows tick “Add python.exe to PATH”). If python.org gives you the
   *Python install manager* instead of a classic installer, install it and then run `py install 3.15` in a Command Prompt.
2. Windows: `build_windows.bat` for the app folder, `build_windows.bat onefile` for the single portable .exe, or
   `build_windows.bat installer` for the Setup.exe (that last one also needs
   [Inno Setup 6](https://jrsoftware.org/isdl.php)). macOS: `./build_mac.sh`.
3. The result lands in `dist/`. All three shapes come from the same recipe, `ipsc_analyzer.spec`.

Every packaged build is checked before it is published by running it with `--selftest`, which opens the
window and confirms that ffmpeg, OpenCV, the fonts, the person detector and the sound output are all really
there. You can run the same check on your own copy:
`"IPSC Shot Analyzer.exe" --selftest`.

**Running from source instead:** `run_from_source.bat` (Windows) or
`pip install -r requirements.txt && python app.py`.

**How big is it?** About 210 MB to download and roughly 500 MB installed. Most of that is three things that
have to be there: the Qt interface toolkit, OpenCV, and ffmpeg. The build already leaves out the parts of Qt
the app never opens. If you want it smaller, put a slimmer `ffmpeg.exe` in a `vendor/` folder before
building and it will be used instead of the large one that comes with the imageio-ffmpeg package – check the
licence of whichever ffmpeg build you choose, as they differ.

### "Failed to load Python DLL … python315.dll"

* Start the app from the Desktop shortcut that `build_windows.bat` creates, or from inside
  `dist\IPSC Shot Analyzer\`. The .exe needs the `_internal` folder next to it, so never copy only the .exe.
* If antivirus removed files (Windows Security ▸ Protection history), restore/allow them or add the folder as an
  exclusion, then run `build_windows.bat` again. The script now checks for this and says so.
* Python must be the normal 3.15 from python.org: not the Microsoft Store version, and not the free-threaded 3.15t.
  The script checks this too.
* `run_from_source.bat` starts the program without building an .exe at all.

## Correcting the time

If you know the right time (e.g. from your shot timer) and the app's differs, press **Correct time… [T]**
(Shots panel) and enter it.
1. The app needs to know where your last shot is. If you've set it (*Last shot here [L]*), that's used; if not,
   the timeline jumps to where the last shot should be and asks you to **click on the timeline where your last
   shot is** (or put the playhead there and press **L**; **Esc** cancels).
2. It takes the bang nearest to that point (your shot marker if there is one) and measures beep → that bang.
3. If it matches your time (within 15 ms), the course of fire is set: the last shot is marked as a shot and
   nothing after it counts.
4. If not, it shows both times and asks which is right:
   * **Move the beep**, if the beep was found in the wrong place: the beep moves so that beep → last shot equals
     your time.
   * **Last shot is the bang at …**, offered if there is a bang right where your time ends: the timer may have
     stopped on it (e.g. a neighbouring bay's shot).
   * **Keep both – use my time as the result**: your last shot stays, and your time is used for the results.
   * **Mark the last shot again**.

Correcting the time counts as a manual correction, so the AI learns from the stage afterwards.

## Checking shots quickly

* **Seek bar** under the video: the whole clip with its sound, the beep (green) and shots (red). Click or drag
  anywhere to move through the video; the shaded part is what the zoomed timeline shows.
* **Bang ▶ / ◀ bang** (keys **.** and **,**): jump straight to the next / previous bang in the sound. Every
  sharp noise counts, not only the shots the app found, and they show as small triangles above the timeline.
  If the playhead lands on a found shot, that shot is selected; if not, press **S** to add it. On the test
  head-cam clip, stepping from the beep reaches all 13 real shots in 29 steps.
* **⟲ Replay** (key **P**): plays 0.5 s either side of the selected shot (or the playhead), then comes back.
  Press it as often as you like.
* **Speed** slider, 5 % – 200 % (finest at the slow end): slow motion with sound, played slower and deeper
  like a slowed-down tape, so two fast shots are easy to hear apart. Keys **−** / **+** step through
  5, 7.5, 10, 15, 20, 25, 33, 50, 75, 100, 125, 150, 200 %; **0** (or double-clicking the value) goes back to
  100 %. **[ ]** and **\\** work too. Replay uses the chosen speed, and the speed can be changed while playing.

## Settings

**File ▸ Settings…** (Ctrl+,) holds everything that isn't about the video you're analysing, so the analysis page
only shows what you need while correcting shots:

| Page | What's there |
|---|---|
| General | Preview quality (smooth / balanced / sharp), graphics-card video decoding, start new stages like the last one, open the app data folder |
| Detection | Default sensitivity and shortest split, ask for the shot timer result, visual confirmation (top-down / side-by-side), recoil check (HUD, experimental) and its strictness |
| AI shot model | On/off, learn from exported stages, status, learn now, reset |
| Sound | Output (the list your system reports, e.g. speakers, headphones, HDMI), playback quality (Standard or High quality), volume, test sound |
| Export | Default output preset, resolution, frame rate, quality or target file size, lead-in and lead-out, result screen length and effects, bullet holes, ghost visibility |
| Overlay | Overlay theme for new stages, save the open stage's overlay as a theme |
| Saved shooters | Edit or delete saved shooters |

Settings are kept in `settings.json` in the app data folder (`%APPDATA%\IPSC Shot Analyzer`). The sensitivity and
shortest split on the analysis page start at the defaults from Settings and can still be changed per video. The grey
line under *Find beep + shots* shows which options are on; click *Settings…* there to change them.

## Updates

When the app starts, it asks GitHub for the list of published versions. If there is a newer one with a file for your
computer, you can **open the download page**, **see what's new** since the version you have, or **ignore this version**,
and then you aren't told again until there is an even newer one. Close the window to be reminded next time. You can also
look yourself under **Help ▸ Look for a new version…**. Without internet the app starts as usual.

Now and then an update may be **mandatory**, for instance if an older version has a serious fault. Older versions then
don't start until they have been updated. Your stages, settings and training log are kept. Versions before 1.50.0 don't
look for updates at all.

**When publishing a release:** to make it mandatory, write this on a line of its own in the release notes on GitHub:

```
MANDATORY UPDATE
```

Every version from 1.50.0 on that is older than that release then refuses to start. It can be added to a release that is
already out, and taken away again. It has effect on a computer once the release has a file for it, so nobody is locked out
while the files are still being built.

## Languages

English, svenska, Deutsch, italiano, français and español. Choose under **File ▸ Settings ▸ General**:

* **Language** is for the app itself: windows, menus, messages and help. It follows the computer until you choose one,
  and a new choice is used the next time the app starts.
* **Language on the video** is for the words on the overlay and the result screen, such as RUN TIME and SPLITS. It is
  English until you change it, so your videos look the same as before. A new choice is used at once.

Names of divisions and your own texts are never translated, and a saved stage opens the same in every language.
Figures are written with a point in all of them, as on a shot timer. The installer and this page are in English.

The translations are a first version. If you have one of the languages as your mother tongue and something sounds
wrong, please [tell me](https://github.com/AleksTudz/IPSC-Shot-Analyzer/issues): the text as it is and how it
should be is all that's needed. The texts are in `ipsc/lang/`, one file for each language.

## Workflow

1. **File ▸ New stage**: choose the video type:
   * **HUD**: head- or body-cam. Timer + shot timeline + counters overlaid on the video.
   * **Top-down**: one shooter filmed from above. Same HUD plus a movement trace with a dot where each shot was fired.
   * **Side-by-side**: two shooters filmed from above, synced on their start beeps. Layout:
     *two panels* (each panel also shows the other shooter's path at 70 % translucency), or *ghost overlay*
     (shooter 2's video and path laid over shooter 1's, at 75 % by default; needs the same camera position).
   Then enter, for each shooter, the video, first/last name (the on-screen name becomes `J. Andersson` and
   can be edited), club, discipline, points, and A / C / D / M / NS / DQ.
2. The app asks whether to analyse now (or press **Find beep + shots** later). It finds the **start beep** (a sustained tone) and the **shots** (sharp, loud sound onsets after the beep),
   then checks each shot against the video (sudden gun movement / recoil / muzzle flash).
   * Timeline colours: green = beep, red = shot, orange = shot that the image didn't confirm, grey = ignored.
   * The summary warns if fewer shots were found than A+C+D+M.
3. **Correct anything**: click a shot, step frames with ← →, drag markers, Z/X = ±1 ms, Shift+Z/X = ±10 ms,
   N = snap to the nearest bang, S = add shot at playhead, Delete = remove, **Clear all** = remove every shot (beep is kept), B = beep at playhead,
   Ctrl+Z = undo.
   Sensitivity and *Shortest split* + *Re-detect shots* rerun detection with the beep kept.
4. **Last shot**: by default the run ends on the last detected shot. If noise after your last shot was picked up
   (other bays, steel ringing), put the playhead after your real last shot and press **L**.
5. **Movement (top-down / side-by-side)**: a new top-down clip is searched for the fastest-moving person, who is
   followed through the whole run. In a side-by-side stage, choose each shooter in the list next to *Play* and press
   *Find shooter automatically*. If the app picked someone else, press *Identify shooter* and click the right person.
6. Pick **Final preview** in the view menu under the video, then **Export video** (MP4, H.264, original audio;
   in side-by-side both audio tracks are mixed and synced on the beep). The end screen is appended.

Projects (all timings, corrections and traces) can be saved with Ctrl+S and reopened later.

## Following the shooter

For top-down and fixed-camera video the app follows the shooter and draws their path.

* **Colours are compared in Lab, not hue.** On a range almost everything is a muted grey, brown or olive, and
  hue is meaningless once the colour is that washed out - two quite different muted colours can share a hue.
  Lab separates them, and lightness is kept as a third axis so a dark shirt stands apart from pale gravel.
  With the RO wearing a shirt eight units away from the shooter's in every channel, the tracker stays on the
  shooter for the whole stage.
* **Everything else moving is learned against.** Whatever else is moving in the bay is folded into a
  counter-example as the run goes on, so a second person in similar clothing is actively ruled out rather
  than merely not matched.
* **Position is taken into account**, so a look-alike on the far side of the bay cannot take the track when
  the shooter is briefly hidden.
* **If the moving-object mask fails, colour alone carries the frame.** Normally the colour match is masked
  to what is actually moving, which is what keeps the tracker off a patch of bay the shooter happens to
  match. A hard mask is a single point of failure, though: when it comes up empty - a shooter who has stood
  still long enough to become part of the "empty bay", low contrast, deep shadow - the whole map goes to zero
  and the track is lost. So when the masked map finds too little, the frame is retried on colour alone
  against a stricter bar, and only a masked hit is trusted enough to learn from.
* **Tracking stops at the last shot.** Nothing after the last shot is part of the run, so the path stops
  growing there. What was drawn stays on screen at a strength you choose - *Kept after the last shot* in the
  overlay editor, 0-100 %. At 100 % it stays as it was; at 0 % it disappears once the shooter stops shooting.
  The default is 35 %, which keeps the path readable without fighting the result screen.

## Matches

**Ctrl+M** opens the match window: the stages of a match in order, plus anything else that belongs in the film.

A match **references** stage files rather than swallowing them. A stage you analysed before matches existed
drops straight in; editing a stage updates every match that uses it, with nothing to re-add; and the match
file stays small. Paths are stored relative to the match file, so moving the whole folder keeps the links. A
file that does go missing is marked **missing** and stays in the list with a **Relink…** button - never
quietly dropped.

Work either way round:

* **Bottom-up** - analyse stages as you do today, then **Add stage…** them into a match.
* **Top-down** - save the match first, then **New stage…** makes an empty stage beside it, adds it to the
  list and opens it in the analysis window. Repeat as you work through the match.

Each row carries:

| | |
|---|---|
| Tick | whether it goes into the next export |
| Name | the stage's own name; for a clip, your own label - double-click to rename |
| From / To | trim, for extra clips (a stage trims itself, in its own export settings) |
| Level | that entry's sound: 1.00 as recorded, 0 silent, above 1 louder - stages included |

**Extra clips** are videos that are not stages - an outro, bloopers, a drone pass. They are never analysed and
never get an overlay, and they sit anywhere in the order, not just at the end.

Undo covers everything here, with the same engine the stage editor uses: reordering, ticking, trimming,
levels, adding and removing. **Ctrl+Z** and **Ctrl+Shift+Z**.

### Frame rate

The export offers only frame rates the footage can honestly produce. Going above the slowest clip in the
match would mean duplicating frames that were never filmed, which judders on a pan and makes the file bigger
for nothing, so the slowest clip sets the ceiling:

| The clips are | You can export at |
|---|---|
| all 60 fps | 24, 25, 30, 50 or 60 |
| three at 60, one at 30 | 24, 25 or 30 |
| 24 fps | 24 |

Going slower is always allowed - it only drops frames, which is a real choice. NTSC rates snap up to the
number they stand for: 59.94 is 60p, 29.97 is 30p, 23.976 is 24p.

The dialog says why the ceiling is where it is, and warns when a preset wants more than the footage has -
Instagram asks for at least 30 fps, so 24 fps footage will upload but cannot meet that without inventing
frames.

### The timeline

The match window shows the film as a strip, with every entry as a block as wide as it is long - a stage that
runs twice as long is twice as wide, so the shape of the film is visible at a glance. Above it, a preview of
whatever is under the playhead, rendered through the real overlay rather than showing the raw footage.

Three things happen on the strip, decided by where you press:

* **Within a few pixels of a clip's edge** - drag to trim that end. The block shrinks under the cursor and
  the preview follows, so you see the frame you are cutting to. Dragging the right edge back out past the end
  of the clip returns it to running to the end.
* **Anywhere else on a block** - pick it up and drop it elsewhere in the order. A gold line shows where it
  will land.
* **On the ruler, or on empty track** - move the playhead.

Stages are not trimmed here - a stage carries its own trim in its export settings, where it belongs with the
rest of that stage's decisions. The title card always sits first and cannot be dragged.

Under the picture lane is a **music lane**, showing the track as a waveform so you can see its shape rather
than guess at it. The waveform keeps the loudest point in each column rather than averaging, because a beat
or a shot is a few milliseconds and averaging flattens exactly what you are looking for. The green block is
the part of the track that plays:

* **Drag the block** to move where in the film the music starts.
* **Drag its left edge** to cut the head. The block moves by the same amount, so the sound under the cursor
  stays where it is instead of sliding away as you trim.
* **Drag its right edge** to cut the tail. Dragging back out past the end of the track returns it to running
  to the end.

Dashed outlines to the right show the repeats when *Repeat to fill the film* is on, and the amber ramps at
either end are the fades. **Reset the music** in the Audio tab puts the track back at the start with both
edges undone.

Every trim, reorder and move of the music is one undo step.

### Playing it back

The play button runs the film at real time, advancing by the clock and dropping frames rather than queueing
them, so what you see stays in step with where the playhead says it is. With **Sound** ticked the film's
audio plays too: the stages' own sound, each at its level, plus the music where the lane puts it. The mix is
prepared the first time you press play and reused until something that affects the sound changes, so only a
level or a trim rebuilds it - renaming the match does not.

Dragging the playhead stops playback rather than fighting it for the position. If the machine has no sound
output at all, the pictures still play and the Sound box unticks itself with the reason.

### Sponsors on the title card

Beside the picture behind the card, the card can carry a **row of logos** - sponsors, the
club, whoever paid for the berm. Add them in the Title card tab; they are laid out across
the card in the order listed, so nobody has to position eleven logos by hand.

The row is sized by height and each logo keeps its own shape, so a wide wordmark stays wide
and a round badge stays round. Too many to fit are shrunk together until they do, rather
than running off the sides. There is a dark strip behind the row by default, so pale logos
still read against a bright photo, and the row fades in with the rest of the card.

A logo whose file has gone missing is listed as missing and left out of the card, rather
than quietly dropped or breaking the export.

### The match, the stage and where you came

The match name and the stage are two objects on the overlay, each placed where you want it:
the match on one line, the stage's number in a tab beside its name on another. The stats bar
along the bottom gives up exactly the height they take, so the bottom of the frame is no
taller than it was. Both are entered when you set a stage up, and filled in for you when you
fetch a match from Shoot'n Score It.

When a stage's results have been fetched there is also a **placing box**: where you came on
that stage in your own division in large figures, and your combined placing across all
divisions smaller beneath. It appears only when those placings are known - a stage typed in by
hand simply does not have one.

The placings are worked out by ranking the stage's rows on hit factor rather than by reading
the page's own place column, because that column means "in this division" on a division page
and "overall" on the combined one, and which of those you get depends on what the match
published.

### Transitions and stage cards

Choose a clip or a stage and open the tab **Transition & card**. All of it is off until you choose it.

<img src="docs/images/transitions-match.jpg" width="900" alt="Crossfade, slide, wipe and circle">

* **Transition into it**: crossfade, through a colour, flash, slide, cover, wipe, circle, zoom, blur, spin or blinds. Set how long it
  takes, its size, its opacity, which way it goes, how it starts and stops, and whether the sound fades with it. Only what means
  something for the chosen one is shown. *Play it* shows it from just before the cut, and *Use for all of them* gives it to the rest.
* The clips keep their lengths. Half of the transition is before the cut and half after, and meanwhile the other clip stands still on its
  first or last picture. So the music and everything else stays where it was. It shows as a yellow mark on the timeline.
* **A card that introduces it** comes before the stage, with a length, text, animation and background of its own: the stage's first
  picture, one of yours, or dark. These are filled in for each stage: `{stage}` `{number}` `{name}` `{match}` `{club}` `{date}`
  `{rounds}` `{shooter}` `{division}`. So you can set up one card and press *Use for every stage*.
* **Result screen** leaves a stage's result screen out of this film. The stage itself isn't changed.
* **How the film ends** gives the very end a transition too, for example through black.

### Match presets

When a match film looks as you want it, choose **Presets ▸ Save this match as a preset…**. For the next match, choose **Presets ▸ New
match from**, fill in its name and add its stages. They get the same transitions and cards, in the same order, and with more stages than
last time the rest get what most of them have. An outro stays last.

* **Kept**: the title card with its picture and sponsors, the transitions, the stage cards, which result screens are left out, how
  the film ends, the export choices, and the clips you tick, such as an intro and an outro.
* **The music** and its levels come along only if you tick it. Otherwise each match has its own.
* **Not kept**: the stages, and what is set in each of them, such as its overlay. For overlays, each shooter has [a folder of their
  own](#your-own-design-and-one-for-each-format).
* The match's name, club and date in the titles become `{match}`, `{club}` and `{date}`, so that the next match gets its own.
* Pictures, logos and music are copied to the preset and work even if you move the originals. Clips are not copied, since they can be very
  large. If one has been moved, use *Relink…*.
* **Use on this match** gives a match you have already made the preset. Its stages and your own clips stay, and it can be undone.

### Exporting a match

**Export match…** gives you a title card (picture, title, subtitle, how long it holds), a music bed with its
own level and optional ducking so gunfire is never buried under it, and the output preset - including
Instagram, which sets the vertical shape for the whole film.

Each stage is rendered through the ordinary stage export, so a match inherits trim, result screens, bullet
holes, intro animations and the stage-win treatment with nothing reimplemented. The parts are then joined by
**copying streams rather than re-encoding**, so nothing is compressed twice. That is also why a match applies
one output shape to everything: extra clips are fitted and padded to it rather than cropped, and a silent
audio track is added where one is missing, because stream copying needs every part to match.

## Undo and redo

**Ctrl+Z** and **Ctrl+Shift+Z** (or **Ctrl+Y**) step through everything that changes the stage - shot
corrections, score edits, overlay changes, stage fields, re-analysis, shooters being added or removed. The
Edit menu names what the next step will undo, so you can see where you are.

The history is written into the stage file, so it survives closing the app: reopen a stage and you can still
undo what you did. Two things keep that affordable:

* **Each step records only the fields that changed**, both ways, rather than a copy of the project.
  Correcting one shot costs about 0.24 kB instead of 37 kB, because the other shooter and both movement
  traces stay out of it. Twenty-one edits compress to under half a kilobyte.
* **Only what happened since the last deliberate save is kept.** Autosave writes constantly, so if it counted
  the stored history would always be empty; a manual save is where you say "this is the version I want", and
  undo past it is what saving gives up.

## Autosave and recovery

Analysing a stage is slow and losing one hurts, so you do not have to remember to save.

* **Once a stage has a file**, it is written to that file on a timer and at the moments that matter:
  analysis finishing, a shot corrected by hand, before an export, when you load another stage, and on close.
* **Before it has one** - the dangerous gap, where nothing is on disk at all - a recovery copy is kept in the
  app data dir. The status bar mentions it on the next launch, and **File ▸ Recover unsaved work…** opens it.
* **Every write is atomic.** The file is written alongside and then renamed over the target, so a crash in
  the middle leaves either the old version or the new one, never half of either. Manual saves go the same way.
* **There is always a way back.** The first autosave of a session keeps the file exactly as you opened it;
  **File ▸ Revert to opened version** puts it back.
* **Closing asks** if the stage has never been saved, or if autosave is off and there are unwritten changes.
  Save, Discard or Cancel - and if you back out of the save dialog, the window stays open.

Settings ▸ General turns it off or changes how often it writes. It never writes more than once per interval,
and only when something has actually changed.

## Instagram export

Pick **Instagram – Reels / Stories** in the export dialog and the output is **1080x1920, 9:16, at 30 fps**,
which is what Instagram recommends and comfortably inside what it accepts (1.91:1 to 9:16, at least 720 px,
at least 30 fps).

The clip is **not cropped**. A stage is shot wide and the sides of the bay are where half the run happens, so
the composed picture is fitted across the full width of the vertical frame and the space above and below is
filled with a blurred, darkened blow-up of the same frame. Every pixel of the action survives, and the
overlay keeps the layout it was designed with.

Reels run to 20 minutes, but Instagram does not push one over 3 minutes to people who do not already follow
you - worth keeping in mind when choosing the trim.

## DMR (SDSSF)

Pick **DMR** as the sport and the app scores the Swedish Designated Marksman Rifle rules
(SDSSF/NROI Sweden, 2024 edition 1.1) rather than a hit factor.

**Scoring** — points, highest wins:

| | |
|---|---|
| Each hit on a scoring target | +1 |
| Each impact on a no-shoot | −1 |
| Each round over the stage limit | −1 |
| Each deduction given | −1 each |
| Par-time points | seconds left × the factor, **rounded to a tenth** |

Par-time points count **only on a clean stage**: every target hit, inside the par time, and no excess rounds.
The scoring panel says which of those cost them when they are not awarded. Set the stage's **par time** and
**factor** in stage setup; they appear only when the sport is DMR. The rulebook suggests keeping par-time
points under about a fifth of a stage's score.

Checked against a published stage - "200m Speed", 20.00 s par, times of 15.15 / 18.25 / 18.65 / 19.95 scored
0.2 / 0.1 / 0.1 / 0.0 - all seven rows come out at the published score. That stage is a permanent test.

Divisions use the short forms results are written in: **SA Open**, **Bolt Open**, **5.56 SA**, **5.56 SA
LPVO**, **7.62 SA**, **7.62 SA LPVO**, **22LR SA**, **22LR SA LPVO**, **22LR Bolt**, **Magnum SA**, **Magnum Bolt**, and the five **SR** Service
Rifle divisions, which the rulebook limits to active MIL/LEO. Semi-auto and bolt are separate divisions
throughout.

Tie-break is on time, as the rules have it.

## Pasting scores from the stage page

Shoot'n Score It's per-stage page shows every competitor's full breakdown - A, C, D, M, PROC, NS - and the
public results pages do not. The app will not fetch that page: the site's robots.txt disallows it to every
automated client, not just to AI crawlers. Reading it yourself is another matter, so there is a paste route.

In stage setup, under the shooter, press **Paste scores from the stage page…**:

1. Put the stage URL in and press **Open in browser** - it opens in your own browser, not in the app.
2. Select the Scores table, copy it.
3. **Paste from clipboard**, or paste into the box.

The app reads what you pasted - nothing is fetched. It then:

* lists every shooter it found, and **preselects yours by name**;
* fills in A / C / D / M, no-shoots, procedurals, the stage time and the points;
* offers to set the **stage minimum** from the page's `Rounds:` line, if the header came along with the copy.

Both shapes of copy work: the labelled form (`Name 1. … HF 6.2702 TIME 15.47 … A 17 C 4 …`) and a plain
tab-separated table. Decimal commas are fine. If nothing in the text looks like a score row it says so rather
than guessing.

## Stage wins

Tick **Stage win** - in stage setup, or in the scoring panel next to DQ - and the result card is framed like a
sight picture:

* **range rings** behind the card, one of them graduated, with a **radar sweep** wiping round;
* **corner brackets** that close in and lock on as the screen settles;
* **graduation ticks** along the top and bottom edges, like a sight rail;
* a single **scan pass** down the card;
* an angular **STAGE WIN** slab at the foot, corners cut, chevrons either side.

In a side-by-side the better run is still marked automatically, and now gets the same treatment - the tick is
for when you are rendering one shooter on their own, or want to override the call.

The effects follow the **result screen animation** setting: with animation off the framing is all still there,
it simply holds still - rings and brackets locked, no sweep or scan. Everything is a pure function of the
animation progress, so the same run renders identically every time.

## Analysis

*Analysis…* beside *Overlay…* (Ctrl+J) opens a window for going through a run afterwards. It sits beside the main
window: click a shot, and the film goes there.

**Review**
* Every shot is a box with the time before it. Click one and say what it was, or type A, C, D, M, N or X; it moves
  on to the next shot by itself. Dashed boxes haven't been marked and show a guess from the hits you entered.
* *Extra* is a shot that brought no points: a make-up, or the miss it made up for. *Miss* is one that was never made
  up for.
* Positions come from the trace when it was filmed from above, otherwise from the long pauses. Put them right with
  *Movement* (F) on the first shot from a new position, or *Join with the position before*. Enter how many shots each one takes, and the
  extra ones show.
* When all shots are marked they are checked against the result, and can be made the result.

**What if**
* Change what a shot was, take it away, or make splits, transitions, movement or the first shot faster. The hit
  factor is worked out at once, with stage per cent and place if the public results from Shoot'n Score It were
  fetched with this version or later.
* A shot that is taken away saves the time from the shot before it. The rest of the run is taken to go the same, so
  it is an estimate.

**Splits and transitions** (under Review)
* The app tells a split from a transition by how long it was. That is wrong now and then: a slow second shot, or two
  targets close together. Say what it was with *Split* (S), *Transition* (T), *Movement* (F), *Reload* (R) or *Malfunction* (J). What
  you mark goes first everywhere: in the averages, where the time went, What if, the comparison and the training log.
* The line under each shot has the colour of what the time before it counts as. It is faint where the app has guessed
  and clear where you have said.
* It can be done in the main window too: right-click a shot in the list. The split times there have the same colours,
  and holding the pointer over one says what it is.
* *Movement* is lit where a new position starts, also when the app found it. Press it again if they never moved. A reload
  on the move is marked as both.
* A split or a transition is always within a position. Marked where the app thought a new position started, it joins the
  two.
* On the video, movements are blue and marked reloads violet, on the shot timeline and in the lists of splits. A reload
  on the move is blue on the timeline with violet in the middle. Movements the app has found are blue as well. A shot marked as a
  transition gets the transition colour, and one marked as a split never does. The colours are under Customize overlay.

**Several weapons** (under Review)
* For stages shot with more than one weapon, in any sport. Choose *Weapon from this shot* on the first shot and where
  they change weapon, there or by right-clicking a shot in the main window's list. It holds until the next change.
* Pistol, rifle, shotgun, PCC, sniper rifle and mini rifle are there from the start. Add your own under *Own weapons…*,
  with a name and one of the silhouettes.
* The time to change weapon is counted for itself, like a reload: where the time went, What if and the training log. On
  the way to a new position it is part of the movement.
* *Weapon by weapon* shows shots, average split and transitions for each, and there you can enter A, C, D and M for each
  weapon. The stage's own hits follow along. If they were already entered as something else they are left alone, and
  you are told that they don't match.
* On the video, the weapons are shown in a strip under the shot timeline as soon as they have been marked. It can be
  turned off for the timeline under Customize overlay. *Weapons* is a box of its own that you can add there: shots and
  average split so far, and the hits after the last shot.
* The power factor is the same for all weapons on the stage. If yours differ, type in the points from the scoreboard.

**Reloads** (under Review)
* A question mark on a shot means that the pause before it could have been a reload. *Show the next one* takes the
  film there. Answer with *Reload* (R), *Malfunction* (J) or *No reload*.
* The time is from shot to shot. A reload on the way to the next position is part of the way, since that time would
  have been spent moving in any case. One standing still has its own place in where the time went.
* The app can't recognise reloads in the picture yet. It goes by the pauses, and by how many rounds the gun holds if
  that is entered.

**Over time**
* The training log: one shooter over many stages and matches. Stages are added when they are saved or exported, or
  read in from a folder. A stage is there once, and is brought up to date when it is corrected.
* *What to train* is the average gain of each change under What if, over the chosen stages.
* *Habits* need at least 3 stages and 60 shots where every shot has been marked. A difference is only called a habit
  when it is unlikely to be chance.
* The log is `training_log.json` in the app's data folder. It holds figures, not films, and is sent nowhere.

**Compare** (two shooters side by side)
* Filmed from above, the run is divided at the places where both of them stood. A stop that only one of them made
  counts in the part where it happened, so the parts always add up to the real difference, whatever the stage plans
  were. Without traces it is divided by the shots.
* The difference in hit factor is divided exactly into time and points.
* Drone clips often have no sound, and then there are no shots to find. Without shots, the runs are compared up to
  the last place both of them came to. The beep has to be set in any case.

**On the video**, under *Add* in the overlay editor: *Shots by position*, and under *Comparison between shooters* who
leads, where the time goes, figures you choose, and the lead through the stage. *All of it, laid out* adds them all
and unticks what stands where they go.

### Transitions

*Analysis ▸ Transitions* shows what the time between two targets went to:

* **Leaving the target**: from the last shot until the gun has left the target.
* **Moving the gun**: until it has come to rest on the next one. A gun that is in line but still on its way up or down isn't
  there yet.
* **Gun still before the shot**: until you fire.

It works for head camera videos. Press *Measure aim and transitions…*, click on the back of the gun or on the red dot sight in
the picture, and wait: it takes a few seconds for each transition. Then choose one in the table to see the pictures from the
two moments. If one of them is wrong, drag its handle on the bar. What you put right stays when you measure again.

<img src="docs/images/transitions.png" width="820" alt="A transition in three parts">

Transitions, movements and reloads are told apart as in *Review*, so mark them there first if the app has guessed wrong.

**How exact is it?** About one or two frames: 0.02 to 0.03 s at 60 frames a second, and 0.03 to 0.07 s at 30. Film at 60 or
more if you can. Use a film without anything drawn on it, not one that has already been exported from the app.

**When it can't be measured** it says so instead of guessing: when the gun was out of sight, when the picture was too dark
or blurred, when the gun hardly moved, or when it drifted slowly with no clear start or end.

With at least four measured, you also see your usual times and which part had the most to win. A longer way is allowed to take
longer. *Over time* follows the three parts from stage to stage, and shows whether a short time on target gives you poorer
hits, once there are enough marked shots to say so.

### What was aimed at

The same click on the gun also finds which target each shot was aimed at, and how long the aim was on it before the shot. Under
*Review* you see it shot by shot: the target outlined, and a cross about where the gun points.

<img src="docs/images/aimed.png" width="820" alt="The target a shot was aimed at, ringed, under Review">

**How it knows.** The sights can't be seen from a camera on the head. But the gun sits the same way under the line of sight
every time, so where the targets are, seen from the gun, when shots go off says where it points. That is enough to tell one
target from the next and when the aim came onto it. It is not enough to tell an alpha from a charlie.

**The shots in the main window decide.** Without a shot there, no target is looked for. Take a shot away or move it, and the
analysis follows. Nothing before the beep or after the last shot is looked at.

**Correct it, and it learns.** If the wrong target is outlined, click the right one in the picture, or press *No target here*. The
app then works out again where the gun points and goes through the other shots in the run. What was a target and what wasn't is
also remembered for later videos. So is where the gun sits below the target: it is much the same every time, as long as the
camera sits the same way. It is kept for each shooter, and used when the app knows the gun again. Otherwise the run starts from
scratch, as before. A few corrections only tip the scales; it takes a dozen or more to count for much. *Forget*
clears what it has learned.

**What it's used for:**

* *What if*: what it would give to fire sooner once the aim is on a new target.
* *Compare*: the time for two shooters side by side, when both have head camera videos.
* *Over time*: the time from stage to stage, with large and small targets apart (small is under 5 % of the picture's width), and
  whether a short time or a small target gives you poorer hits, once there are enough marked shots to say so.

**How far to trust it.** Three runs were measured six times each, with the click on the gun in a slightly different spot and with
a copy of the video compressed much harder. The same target was chosen every time. Nine times in ten how long the aim was on a
new target came out within one frame (0.03 s), but now and then it differed by up to 0.1 s, and some shots had a time in one
measurement and none in another. So look at the usual value over a run or several, rather than at a single shot. Shots
where the gun or the target isn't in the picture are left out.

It finds octagonal targets by their shape, also when they overlap. For steel, see below. Other shapes you can click yourself, but
then the time may not be measured. The size is how large the target looks, so only compare videos from the same camera and lens setting.

### Steel

Under *Review*, press **Steel (E)** beside Alpha, Charlie and Delta for a hit on steel. It counts as an alpha. If you want to be
more exact, you can also say what each shot was at: **Paper target**, **Popper** or **Steel plate**. That works for every video, also
without measuring anything. Steel is hit or it isn't, so charlie and delta can't be chosen for it, and a hit counts as an alpha,
just as in the official results.

**In the score**, *Steel* is how many of the alphas were on steel. The points don't change. Results from Shoot'n Score It count
steel among the alphas without saying so, so that number you enter yourself, or let *Use the marked hits as the result* do it.

**The app finds steel too**, when you measure a head camera video with *Look for steel too* ticked. A popper or a plate that
stands still before the shot and is gone or turned a moment later was hit, and the shot that was aimed at it gets it. Brass,
smoke and your own hands don't count. Tick it off for a stage without steel, since it takes about as long again.

On a stage with 23 shots at a popper, loose plates, a row of small poppers, a plate rack and paper, it got 19 right, said nothing
for 4, and got none wrong. That is a single stage, and the one it was made with, so expect it to do less well on others. Dark
plates against a dark wall are the hardest. For a shot where it says nothing, press *Popper* or *Steel plate*, and click the
target in the picture if you want the aim timed.

## Hit factor gauge

An optional overlay element that shows the hit factor as it develops: points so far divided by time so far. It
jumps at every hit and sinks while no new points come in.

* **Turn it on** - tick *Hit factor gauge* in the overlay editor. Move, scale and colour it like any other
  element, and pick a *Style*: speedometer, ring, bar, graph over the run, or number only.
* **Average so far or pace now** - under *Shows*. The average is all points so far over all time so far, and
  moves less and less as the run goes on. The pace goes up at every hit, sinks while you move, and settles on
  your hit factor after the last shot. The white mark is your hit factor, and in the graph the dashed line is
  the average. With *Number only* the number itself is the pace.
* **What it needs** - shots, and hits or points. It is drawn only in sports scored by hit factor.
* **It is an estimate on the way.** Only the totals are known, so the hits, misses, no-shoots and procedurals are
  spread evenly over the shots, the same way every time. At the last shot it is exactly your hit factor, with
  the official time if you entered it.
* **The scale adapts to the stage.** Green starts at 85 % and red ends at 50 % of the hit factor that won your
  division, when the result came from Shoot'n Score It's public results. Otherwise your own result is the
  measure. Side by side, both shooters share one scale.

## Minimum shots and make-ups

A stage has a minimum round count, and a shot counter on its own cannot say whether a run met it cleanly or
needed make-up shots. Enter the stage minimum and the result screen says so.

* **Where to enter it** - *Minimum shots (stage)* in stage setup, or *Min shots* in the scoring panel at the
  bottom of the window. It belongs to the stage, so both shooters in a side-by-side share one value. Leave it
  at `-` and nothing changes: the counter reads as it always did.
* **What the result screen shows** - the fourth stat box is now **SHOTS**: the shots fired big on the left,
  the stage requirement on the right, and the verdict beside the label. It replaces the old HITS box, which
  repeated what the A/C/D/M chips under the target already show. The SHOTS FIRED breakdown row carries the
  same thing, reading `15 / 12` with a chip beside its label:

| Shots fired against a minimum of 12 | Chip | Colour |
|---|---|---|
| 15 | `+3 MAKE-UP` | accent |
| 12 | `ON COUNT` | green |
| 10 | `2 SHORT` | red |

* **The minimum is a caption and nothing more.** It feeds no part of detection, scoring or timing, and it
  changes no figure on the screen. Set it, clear it or change it at any time and every other number is byte
  for byte what it was.
* **Which count it is compared against** - the *Rounds* figure when you have entered one, and the shots on the
  timeline otherwise. Rounds is your own statement of what you fired; detection still misses shots, so
  entering 32 and reading 28 back would be wrong whatever the detector found. This is the fired count, and it
  has nothing to do with the minimum.
* **As metrics** - `min_shots`, `shots_of_min` and `makeups` are available anywhere metrics are, so they can
  be put in a stat box or on the HUD through the overlay editor.

## The name tag

The tag follows the shooter in top-down and side-by-side clips. Everything about it is in the overlay editor,
under *Movement trace*.

* **Name position** - above, below, left, right, or automatic (above; if two tags meet, the second shooter's goes on top).
* **Name distance** - how far out it sits, as a share of the shooter's size on screen. The default is 150 %,
  which clears the shooter and the gun; raise it for more room. A thin leader line is drawn back towards the
  shooter whenever the tag is far enough away for that to help, so holding it well clear never leaves it
  looking detached. The distance is measured from the box drawn around the shooter, with a floor under it,
  because that box misses outstretched arms and the gun.
* **Name shown** - when it is on screen at all:

| Setting | On screen |
|---|---|
| All the time | always |
| Only before the start signal | during the lead-in, fading out as the beep arrives |
| Only during the course of fire | from the beep to the last shot, fading in as the run starts |
| From the start of the clip until the last shot | the lead-in and the run |
| Before the start signal and after the last shot, not during | at both ends, out of the way while they shoot |

## Trimming and the result screen

**Export video…** opens on three tabs, and everything about the exported file is decided there.

### Trim
A bar shows the run with its sound, the start beep in green and the shots as red ticks. Drag the two handles
to choose exactly what is kept, or type the times (seconds from the beep; negative is before it).

* The **left handle** is where the video starts.
* The **right handle** is where the action stops **and the result screen takes over** - the gold block drawn
  after it is the result screen, to scale, so you can see how the finished clip is divided.
* The bar is zoomed to the run; typing a time outside it widens the view. Handles can't go past the ends of
  the video.
* **Back to automatic** returns to the lead-in and lead-out from Settings.

### Intro
How the overlay arrives at the start of the clip. It plays over the lead-in, so it is finished by the beep if
there is room; the tab tells you how much lead-in this stage has.

**Over the shooter** (top-down and side-by-side, drawn on whoever is being tracked):

| Effect | What it looks like |
|---|---|
| Target lock | Corner brackets fly in from outside and snap tight, cross ticks spring out, the name flashes up |
| Crosshair | A ring three times too big spins down onto the shooter and settles, then the name slides out beside it |
| Scan line | A bright line sweeps down the picture and the box is revealed behind it as it passes |
| Radar sweep | A ranged ring with a sweep arc going once round, a blip on the shooter, then the name |
| Reticle boot | Six segments fly out from the middle, rotate into place and close into a hexagon, with data glyphs settling from nonsense into TRK / ID / OK |
| Dossier | Two bars close in from the sides, a leader line draws out and the name unrolls along it |

**Along the top** (name, club, division, run timer, shot timeline – whatever your overlay has in the top third
of the picture). The elements arrive one after another, left to right:

| Effect | What it looks like |
|---|---|
| Slide | Each panel slides in from the nearer edge |
| Typewriter | Each is revealed left to right behind a bright cursor block |
| Glitch | Red and cyan fringes scatter and converge |
| Light wipe | A clean reveal across each panel |
| Build | The frame stretches out from its middle, then the text fades up |
| Drop in | Each falls from above and settles with a small overshoot |

The bottom of the picture (the shots / shot time / last split bar) is deliberately left alone.

**Each new split** can arrive with the same effect in miniature as its shot lands, or be left static.

### Result screen
| Setting | What it does |
|---|---|
| Comes in with | None, fade, zoom, punch (overshoot and settle), bounce, explode (flies in from huge), slide up / down / in from the right, wipe across, spin |
| …over | How long the entrance takes |
| Stays visible | How long it sits there fully formed |
| Leaves with | The same list of effects, played backwards |
| …over | How long the exit takes |
| Animate the result screen | Off: it simply appears, sits there and the clip ends – no effects, no holes. On: everything below applies |
| Bullet holes | Each hit is punched through the matching zone of the target in turn, with the small ring of a fresh hole, and the A / C / D counts climb as they land |
| …all landed after | How long all the hits take to land, measured from when the screen has arrived |

The panel underneath previews the result screen as it will look once everything has landed, so you can judge
the holes and the target before exporting. The summary at the bottom of the dialog always shows the output
size, the total length split between video and result screen, and the expected file size.

Hole positions are worked out once per shooter and target and never move between frames, so they look like
real holes rather than noise. They land in the zone they were scored in - an A hit lands inside the A zone -
spaced apart where there is room. IPSC / USPSA / SRA, IDPA and steel targets all take holes.

## Scoring while you work

The **Score** box at the bottom of the panel edits the hits and the time of the shooter you are working on,
without opening a dialog:

* **IPSC, USPSA, SRA** - A, C, D, M, NS and procedurals, power factor, and a DQ tick. Points are worked out
  from the hits as you type; untick *from hits* to enter the official number from the scoreboard instead.
* **IDPA** - the down-0 / down-1 / down-3 / miss counts and the PE, HNT and FTDR penalties.
* **Time** is the one from the RO's shot timer; leave it at 0 to use the time measured from the video.
  **Rounds** is how many were actually fired, which helps the detector pick the right number of shots.
* The line underneath updates as you type: points, percentage of the maximum and hit factor, or for IDPA the
  raw time, the penalties and the final time.
* With two shooters there is a name dropdown at the top of the box. It follows whichever shooter's video you
  are editing, and you can switch it on its own to score the other one without changing the video view.

*Edit - Shooter info & score* (Ctrl+I, or *All details…* in the box) still holds everything else: name, club,
division, class, logos and sponsors.

## Output size and resolution

**Export video…** asks where the video is going before it asks for a filename. Pick a preset, or set the
pieces yourself:

| Preset | Resolution | Size |
|---|---|---|
| Original size, best quality | same as the source | as big as it needs to be |
| YouTube / Vimeo - 4K | 2160p | high quality |
| YouTube / Vimeo - 1080p | 1080p | high quality |
| Web page / embedding | 1080p | noticeably smaller |
| Messaging / chat apps | 720p | aims at about 24 MB |
| Small file - email, slow upload | 720p at 30 fps | aims at about 9 MB |

* **Resolution** - same as the source, 2160p, 1440p, 1080p, 720p or 480p. Videos are never enlarged: a 1080p
  stage video stays 1080p even if you pick 4K.
* **Frame rate** - keep the source rate, or cap it at 60 or 30 fps. Halving the frame rate roughly halves the
  file.
* **Decide size by** - either *Quality*, where the file ends up as big as that quality needs, or *File size*,
  where you give a number of megabytes and the encoder works backwards to a bitrate that fits. Use the second
  when something at the other end has a limit.
* The dialog shows the output dimensions, the length, and what the file is likely to weigh, and updates as you
  change the settings. Changing anything by hand switches the preset to *Custom*.
* The file is called shooter-match-stage, with the height last: `A.Andersson-Arctic_Open-stage3-1080p.mp4`.
  Exporting the same stage for YouTube and for a chat app doesn't overwrite the first file. Anything not filled
  in is left out, and a stage without a number goes by its name.

**How close the estimates are.** A target size is met or slightly undershot - measured at 83-100 % of the
target, never over, because a still result screen uses fewer bits than the encoder budgeted for it. The
quality estimate is a range, worked out from the resolution, the frame rate, the quality setting and how much
detail the source actually holds; on real head-cam footage every measured encode landed inside the range it
showed. Busy footage (dust, foliage, gun smoke) lands at the high end.

Defaults for new stages live in **Settings - Export**; the export dialog starts from them and remembers what
you chose for that stage.

## Overlay look

Tactical plates with clipped corners, viewfinder corner brackets and hazard-stripe accents, with heavy condensed italic type (Barlow Condensed, bundled under the SIL Open Font
License) in muted field colours: shooter 1 is sand gold, shooter 2 is slate blue; shots and slow transitions are brick red, faster splits sage green.

* **Header**: the slanted name tag (`J. ANDERSSON`, always visible), discipline and club, and the run time in s.mmm
  on the right (READY, then LIVE in red, then FINAL in green). Side-by-side shows both shooters with a live **GAP**
  in the middle.
* **Shot map** (directly under the header): every shot drops a tick, and the newest flashes red. Each split gets a
  colour: green = faster than your usual split, white = normal, orange = slow, red = transition / reload,
  grey = draw.
* **Splits** (left): the latest splits, newest on top.
* **Bottom bar**: SHOTS (fired / total; the box flashes red on each shot) · SHOT TIME (grows 30 % and flashes red on
  every shot) · LAST SPLIT with ▼ quicker / ▲ slower.
* **Trace** (top-down): a glowing path with 0.5 s dots, numbered red shot markers, a crosshair reticle and a name tag on
  the shooter. In ghost mode shooter 2 is picked out of their video, outlined in slate blue and laid over shooter 1's, at 75 % by default (*Settings ▸ Export ▸ Ghost visibility*).
* **End screen**: a result card per shooter with official time, points, hit factor and hits, the IPSC target
  (traced from the official outline) with the A / C / D counts in their zones, M / NS, and a "run breakdown". Side-by-side adds ★ STAGE WIN and the HF difference, and a DQ banner appears when DQ is ticked.

Settings like pre-roll, end-screen length and pulse length are in `ExportSettings` in `ipsc/models.py`.

## HUD: only real shots count

This check is experimental and off by default; turn it on in **Settings ▸ Detection**. With it on, in HUD mode a loud bang only counts as a shot if **the gun recoils**: right after the bang the gun (and hands) must
jump sharply upward and then come back down. The motion is measured relative to the camera, so head movement and
camera shake don't count. Bangs from neighbouring bays, steel ringing or a dropped magazine, with the gun still or
swinging sideways between targets, are ignored.

* Ignored bangs show as dashed white lines marked "✕ no recoil" on the timeline. Double-click one to count it as a
  shot after all.
* *Recoil strictness* (Settings ▸ Detection) sets how clear the flip must be. Raise it if bangs still get through, lower it if real shots
  are missed (e.g. a very soft-shooting gun).
* Recoil is measured in the lower middle of the picture. If the gun sits elsewhere (chest cam, offset), use
  *Draw gun area* and drag a box around the gun and hands.
* Untick *HUD: only count bangs where the gun recoils* in Settings to go back to counting every bang.
* The **Gun area (HUD)** box on the panel only appears while this check is switched on, since nothing else
  uses it.

`python tests/test_recoil.py` checks this on synthetic head-cam clips (60 and 30 fps, strong and mild recoil,
camera shake, fake bangs while the gun is still or swinging).

## Sports, scoring and metrics

Choose the sport in **Stage setup**. It sets the score fields, divisions, classes, the end-screen numbers and the
default target.
* Then choose the **discipline**, and only its divisions are listed, as they are in the sport's own rulebook. You can still type one
  of your own. A saved shooter remembers one division for each discipline.

  | Sport | Disciplines |
  |---|---|
  | IPSC | Handgun, PCC, rifle, shotgun, mini rifle, .22LR handgun, and Action Air handgun, rifle and PCC |
  | USPSA | Handgun, PCC, and rifle, shotgun and multigun |
  | IDPA | Handgun, PCC |
  | SRA | SRA, and TTS (in the Swedish Armed Forces) |
  | DMR | One discipline. Its divisions are grouped as Open, 5.56, 7.62, 22LR, Magnum and Service Rifle |
* **IPSC, USPSA, SRA** (hit factor): A, C, D, Mike, No-shoot, Procedural and Major/Minor. Points can be calculated
  automatically: A 5, C 4/3, D 2/1, and −10 per Mike, No-shoot or Procedural. Hit factor = points / time.
* **IDPA** (time plus): −0, −1, −3, misses, PE, HNT, FTDR. Final = raw time + 1 s per point down + 3 s per PE +
  5 s per HNT + 20 s per FTDR. The lower score wins the side-by-side.
* Metrics available to the overlay include: run time, shots, shot time, last split, draw, fastest/average split so far,
  shots per second, official time, shots fired, first shot, fastest/average/longest split, hit factor, points,
  points possible, points %, A/C/D/M/NS/procedurals, alpha %, hits, power factor, IDPA final score, raw time,
  points down, penalties, −0/−1/−3/miss/PE/HNT/FTDR counts, plus name, club, division, class, sport and stage.

## Customising the overlay

**Customize overlay…** (Ctrl+K) opens the editor with a live preview of your own video.
* **Elements**: name plate, run timer, shot timeline, splits list, stats bar (pick 2–4 metrics), single metric tiles,
  text (with placeholders such as `{name} · {club}` or `{hit_factor}`), logos/images, sponsor spots, shapes/bars and
  the side-by-side gap. Add as many as you like, tick to show or hide, and drag in the list to change what's on top.
* **Placing**: click an element in the preview and drag it. Use the mouse wheel to resize, or type exact positions in
  the settings panel. Positions are relative, so the layout works at any resolution and in side-by-side.
* **Style**: panel shape (clipped, slanted, rounded, square, pill), corner size, corner brackets, warning stripes,
  borders, any installed font or the built-in one, italic, overall size, every colour (with transparency), and the
  movement-trace look.
* **Logos and sponsors**: upload PNG/JPG/SVG/WebP images. Give each shooter their own logo, a club logo and any
  number of sponsors. Logos can sit before the name, next to the club, or anywhere as their own element. Sponsor spots
  show all logos at once or rotate through them, and the end screen can show them too. Images are stored inside the
  project file, so it stays portable.
* **End screen**: target (IPSC, IPSC Mini, USPSA, IDPA, SRA, steel, your own image, or none), title, background, the
  four big numbers and the breakdown rows.
* **Export overlay…** saves everything as one JSON file, with the pictures it uses and all its formats, to share or to keep.
  **Import overlay…** opens one, and themes saved by older versions too.

SRA uses the IPSC target outline. I couldn't find an official drawing of an SRA target with exact measurements, so
for the exact SRA target, upload a picture of it and choose *Custom image*. The IDPA target is drawn to its
proportions in simplified form.

### Your own design, and one for each format

* **Elements ▸ Add ▸ Your own design** puts a picture over the whole video, for example one you made in Photoshop or Canva. Use a PNG
  with a see-through background, 1920 × 1080 for wide video and 1080 × 1920 for upright.
* Drag the timer, the splits, the name and so on into its empty boxes. The app finds the boxes, and what you drop on one is centred in
  it in the size that fits. Hold Alt to place it freely, or untick *Fit into the boxes of my design*.
* *Show it* decides when an element is seen: all the time, before the beep, during the run, or after the last shot.
* **Overlay for ▸ Add one for a format** gives an export preset an overlay of its own. It is used by itself when you export with that
  preset. One for Instagram is laid out on the upright picture, above and below the film. The preview in the main window always
  shows the wide one.

**A folder for each shooter.** When a shooter is saved, they get a folder for overlays. *Open folder* in the editor, or *Overlay
folder* under Settings ▸ Shooters, opens it. *Keep for the shooter* puts the overlay you are looking at there, for the format it
is for. You can also put files there yourself:

| File | Used for |
|---|---|
| `instagram.png`, `youtube.json` … | The preset in its name |
| Any other picture or overlay | Every preset of the same shape, wide or upright |

A new stage starts with the overlay from its shooter's folder. When you export, the app takes the one made for the preset in the stage,
then the one in the folder, then the stage's own. One of the wrong shape is never used. A stage that was made before keeps its own look,
and is only given one from the folder for a shape it has nothing for. The export window says which one it will be.

The names of the presets are `source`, `youtube4k`, `youtube`, `web`, `messaging`, `small` and `instagram`.

### A result screen of your own

**End screen ▸ End with** in the overlay editor:

* **The result card**, as before.
* **Arranged by me** takes the card apart. The target, the big numbers, the name, the breakdown and the rest are pieces you drag and
  resize one by one, take away or add more of, together with text, logos and shapes.
* **Only my own picture** shows a picture and nothing else.
* **No result screen** ends the clip with the run.

<img src="docs/images/end-own.jpg" width="900" alt="A result screen arranged by hand">

The background can be the blurred video, a colour, the video as it is, or a picture of yours. *Animate the target* shoots the hits into
it one by one, or not. To leave the result screen out of a single export, untick *End with a result screen* in the export window.

## AI features

Both run entirely on your computer: offline, free, and with no extra software to install.

**Shot detection that learns from you.** Every stage you correct teaches the app what *your* shots sound and look
like compared with everything else on the range (neighbouring bays, steel ringing, wind, a dropped mag).
* **It learns while you work.** A few seconds after you correct anything by hand (move, add or delete a shot, set
  the beep or the last shot, review bangs), the app relearns that stage in the background. Each stage has one entry
  in the AI's memory that is replaced every time, so what it keeps is your final, corrected version. Pending
  corrections are also learned before you open another stage or quit. (Turn this off in **Settings ▸ AI shot
  model**; **Learn from this stage now** and learning on export are still there.)
* **Per shooter.** Every stage is stored with the shooter's name. Besides the general model, each shooter gets a
  personal model in which their own corrected stages count four times as much, so it adapts to their style
  (splits, gun, how the recoil looks on their camera). A new shooter starts with the general model and gets their
  own as soon as they have a corrected stage.
* **Gun movement from your corrections.** For HUD video, the AI learns from the gun's movement at every bang,
  measured in the video: the up-flip and return, sideways movement (swinging between targets), movement just
  before vs after the bang (a hand already moving), muzzle-flash brightness and how quickly the gun reacts. Because
  it learns these from stages you corrected, it learns what a shot looks like on *your* footage instead of relying
  on fixed rules. On the test head-cam clip, gun movement alone ranks real shots above other bangs 81 % of the time
  (50 % = guessing); with the sound it does as well as sound alone there, and should help most where the sound is
  ambiguous (a neighbouring bay firing at the same moment).
* **With the shot timer.** When the time and rounds fired are known and the AI is active, it picks the rounds that
  look most like the shooter's shots (sound + gun movement) instead of simply the loudest bangs.
* The AI switches on once it has seen 2 stages with at least 20 shots and 5 non-shot bangs. Until then the rules
  above are used. Its status is shown under *Detection*. HUD and top-down / side-by-side learn separately.
* With the AI active, every bang gets a probability. Bangs it judges not to be yours show dashed on the timeline as
  "✕ AI: not a shot"; double-click one to count it anyway, and teach the stage again so it learns from that.
* What it looks at: how sharp and bright the bang is, how fast it dies away, whether it rings like steel, the timing
  around it, and the gun's recoil (HUD) or the movement in the picture (other modes).
* Stages learned by older versions still count; the newer gun-movement measurements are simply missing for them.
* What it has learned is stored in `IPSC Shot Analyzer/shot_learning.json` in your user data folder
  (`%APPDATA%` on Windows). **Reset AI…** (same page) forgets it.
* `python tests/test_learning.py`: trained on 3 synthetic range stages, it found 34 of 35 real shots on two new
  stages with no false shots, where the plain rules found 28 and counted 19 false ones.

**Automatic shooter tracking (top-down / side-by-side).** A person-detection model (YOLOX-nano, Apache 2.0,
`ipsc/ai_models/`) finds everyone in the picture. The tracker then follows the shooter by position, direction and
clothing colour, and bridges short moments where they're hidden behind a wall, barrel or the RO.
* **Find shooter automatically** (top-down): looks through the whole clip and follows the fastest-moving person.
  Runs by itself on a new top-down clip.
* **Identify shooter**: puts a box around everybody; click the one who is the shooter. Move the playhead and the
  boxes follow. Clicking the shooter again where the line is broken fills in the gap.
* **Major movements only**: stops, and the way between them. Untick to see every small movement.

## Speed

Playback decodes the video in the background, already scaled to the preview size (all cores / GPU), so 4K and
high-frame-rate clips play smoothly. Stepping frame by frame and scrubbing use direct access instead.

Video analysis is decoded by ffmpeg straight to small frames, on all CPU cores and on the GPU where available,
read ahead while the analysis runs. Tracking uses 30 positions per second at 640 px wide. Side-by-side analyses both
videos at once. On a 1080p 60 fps test clip this made the gun-movement check about 2.5× faster and tracking about
3× faster than the first version, with the same results.

## Limits

* Audio detection works best when the camera is on the shooter. Detection can be confused by very close
  neighbouring bays, heavy wind noise, or cameras whose limiter flattens rapid strings. Use the orange markers and
  the shot-count warning to find the shots to check.
* Visual confirmation is a hint, not a verdict. Leave *Require visual confirmation* off unless the footage is steady.
* Shot times are as precise as the audio (≈1 ms). The video can only show the nearest frame
  (≈17 ms at 60 fps, 33 ms at 30 fps).

## Best results at a busy range: shot timer + review

Real head-cam footage taught us that **neighbouring bays can be exactly as loud as your own gun**,
and at 24-30 fps the recoil is smeared over one frame. So:

1. **Enter the shot timer result** in *Stage setup* → *Shot timer*: the time and the rounds fired.
   The app then only looks between your beep and that time, merges echoes, and picks exactly that
   many shots (the loudest). The summary tells you if the timer's time doesn't match your last
   shot (timers sometimes stop on a neighbour's shot).
2. **Review bangs… [R]** steps through your shots plus the next-loudest bangs, with a zoomed strip of
   the gun: **S** = shot, **N** = not a shot. Look for the slide cycling (one blurred frame, often
   brass) – a gun that only moves stays sharp.
3. Your scores use the official time when it's entered.

The start beep is the loudest timer tone in the video (beeps from other bays are much quieter).


1. **Sound first.** Only sharp, loud bangs are considered. A bang must be about as loud as the other
   shots of the stage (within ~10 dB on HUD, ~15 dB top-down/side-by-side; the Sensitivity slider moves
   this ±5 dB). Holster and magazine clicks, hand slaps and gear noise are much quieter, so no amount of
   gun or hand movement can turn them into shots. Near-misses show as dashed "✕ too quiet" markers.
2. **Then the picture, as a filter only (experimental, off by default).** On HUD the gun-recoil check can
   remove loud bangs where the gun didn't flip ("✕ no recoil"). It works on clean 60 fps footage but is
   unreliable on typical 24-30 fps head-cam video, so it's off unless you tick it.
3. The AI (when taught) judges the remaining loud bangs ("✕ AI: not a shot").

Double-click any dashed marker to count it as a shot after all.

## Results from Shoot'n Score It

In *Stage setup*, **Fetch results from Shoot'n Score It…**: paste the match link
(e.g. `https://shootnscoreit.com/event/22/27524/`), press *Fetch match*, pick the shooter and the stage.

No account is needed. For matches whose results are public, the app reads SSI's public results pages and fills in the stage
**time, points, hit factor, division, Major/Minor and placing**, plus the match and stage name. The hits (A/C/D/M, no-shoots,
procedurals) aren't on those pages: open the stage page in your own browser, copy the Scores table and use **Paste scores
from the stage page…**, or type them in.

The app reads only what you ask for, one page at a time, and remembers what it fetched. Rounds fired isn't in SSI's results
(hits ≠ rounds), so enter that yourself. IPSC-style matches only.

**Does it work from here?** *Help ▸ Check the connection…* reads a match for real, the same way as when you fetch results, and
shows how far it gets: the internet, Shoot'n Score It and the match details. It uses the last match you fetched, a link you
paste, or an older match if there is none. If your match can't be read but another one can, it says so, since the match's
results are then usually not public. Nothing in your stage is changed.

**Is the app blocked?** Windows lets programs out to the internet unless something says otherwise, so the app needs no
permission to start with. But a rule in Windows Firewall, an antivirus program or a work computer can stop it. If the match can't
be reached, the check looks for a rule in Windows Firewall against the app, and tries whether another program on the computer
(*curl*, which comes with Windows and macOS) gets through. If it does and the app doesn't, the app is being blocked, and you
see which file to allow. The portable file and the installed app are different files to a firewall, and so may a new version
be if it is saved under another name. The check only reads; it never changes the firewall.

Up to version 1.50 you could also use an API key and an SSI login. That has been taken out, and a key and login kept by an
older version are cleared from your computer the first time a newer one starts.


## When something fails

The app keeps a log, `ipsc-analyzer.log`. *Help ▸ Open log folder* shows it, and *Help ▸ Copy diagnostics* copies the facts about
your computer and the latest warnings and errors, ready to paste into a bug report.

| | Always | With *Verbose logging* |
|---|---|---|
| Crashes, and a window that stops answering | ✓ | ✓ |
| Errors and warnings you were shown | ✓ | ✓ |
| Results that couldn't be fetched: the address and what stopped it | ✓ | ✓ |
| Analysis, tracking, measuring or an export that failed, and how those that worked went | ✓ | ✓ |
| Settings, saved shooters, the training log or an autosave that couldn't be read or written | ✓ | ✓ |
| Small errors the app works around, and where in the code | | ✓ |
| Every message, fetch, background job and ffmpeg command, with the time it took | | ✓ |

Verbose logging is meant to be on only while you are looking for a fault: turn it on under *Help*, do the thing that fails, and
turn it off again. A crash is written down the next time the app starts.

The log stays on your computer until you send it to somebody. It has names of video files and links to matches, and an error
message can hold a shooter's name. The name of your home folder is left out.

## Top-down / drone video

Person detectors are trained on people seen from the side and don't see them from straight above,
so top-down video uses its own tracker: it cancels the drone's drift, learns the empty bay, ignores
shadows and follows the shooter's clothing colours (while avoiding everyone else's, like the RO's).

1. The fastest-moving person is found and followed by itself, forwards and backwards through the clip.
2. Wrong person? **Identify shooter**, and click the right one, best at a moment they stand in plain view.
3. Silent video (no start beep): the start signal is set from the shooter's **first movement** (the
   draw), ~0.2 s before it. Check it and press **B** to correct.
4. Enter the **shot timer** time (Stage setup, or from Shoot'n Score It): the run lasts until then.

With an angled camera where people are seen from the side, the person detector is used as before.
Individual shots can't be seen in typical drone footage (1080p/24 fps, shooter ~80 px tall: the gun
is ~10-15 px and its movement is smaller than the video's compression flicker).

## Ghost overlay: bays lined up

Two runs are filmed separately, so the camera is never in quite the same place. For the ghost overlay
the app lines the bays up automatically (in the background when the project opens, and before export):
each video is steadied on its fixed ground points (moving people are ignored), an empty-bay picture is
made for each, and the two bays are matched on fixed features (barricades, stones, edges). Video 2 and
shooter 2's trace are then mapped onto video 1's bay every frame, including rotation, height and
perspective differences and drift during the run. The status bar reports how well it matched; if the
bays can't be matched (different bay, or a very different viewpoint) you're told and it stays unaligned.

## Splits and echoes

Bangs closer together than the **shortest split** (Detection panel, default 0.10 s) are treated as one
shot plus its echo or a second noise: the loudest is kept, unless it's a ringing steel plate. Dropped
bangs show as "✕ echo" on the timeline (double-click to restore). If a split faster than that remains,
e.g. a shot you added by hand, the summary warns you. Lower the setting only for very fast Open/PCC shooters.

## Sound quality

Listening uses a separate full-quality copy of the sound (stereo, decoded at your sound card's own rate,
played sample for sample). Shot detection uses its own lighter copy. If a camera's two microphone channels
are out of step, the app uses the stronger channel instead of averaging them, which would cancel shots.
Many action cameras filter their sound heavily (little above 5 kHz), so the recording itself can sound dull.

## No sound?

**Settings ▸ Sound ▸ Test sound** (also under Help ▸ Test sound) plays a short tone and shows which sound engine and output device were used, or
why none could be opened. Details are written to `audio.log` in the app's data folder
(`%APPDATA%\IPSC Shot Analyzer`). Sound is played with PortAudio (the `sounddevice` package), with
Qt's audio output as a fallback. The same page lets you pick another output (headphones, HDMI) by the name your system gives it, and set the
volume. *Playback quality* is Standard (the 24 kHz analysis copy) by default; High quality plays a full copy
decoded at the sound card's own rate. It only affects listening in the app, not analysis or export.

## Saved shooters

Each shooter's name, club, division, classification, power factor, logos and sponsors are remembered
when you press OK in *Stage setup* (untick **Remember this shooter** to skip). On the next stage:

* **New stage** starts with the same shooter(s), video type and sport - just pick the video and enter the hits.
* **Saved shooter** at the top of each shooter's section fills everything in for anyone on the list.
* Division and class are remembered per sport (e.g. Production Optics in IPSC, Carry Optics in USPSA).
* Change a detail and press OK to update the saved shooter; **Delete** removes them from the list.
* Hits, points, penalties and DQ are never carried over.

The list (with its logo images) is `shooters.json` in the app's data folder
(`%APPDATA%\IPSC Shot Analyzer` on Windows), so you can back it up or copy it to another PC.

## Tests

`python tests/test_detect.py` generates a synthetic stage video with a known beep and known shots and checks the
detection (expected error < 5 ms). `python tests/test_export.py` renders all four layouts.
