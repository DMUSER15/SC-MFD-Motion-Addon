# SC MFD (multi-function display) 0.4.10: user guide

A configurable MFD fed by the SC Motion Haptic Bridge telemetry: buttons around a central display,
on any touch screen (interactive), any monitor (display only) and/or any Stream Deck (interactive,
the central graphic spread across keys or on the deck's own screen). Linux and Windows, Python 3.9+.

An **add-on** of the bridge, in its own repository. The two meet only through contract v1
(`contract/CONTRACT.md`): the bridge's field database and local UDP posts. The MFD never imports
bridge code except in compat mode (below).

Status: alpha. Tested on stand-ins (the repository's test suite) plus runs of the compat tee against
the real bridge on moved ports. Early live tests on Linux; **not yet run on Windows or a real touch
screen.**

## Rules it keeps
1. **Telemetry from the bridge's database:** every field and event in the bridge's field database
   appears at every start as a raw item (value + unit, e.g. `ev3.id9` velocity `1 / 2.50 / 0 m/s`).
   New bridge fields need no MFD change. Styled items (3-state gear key, counters) are yours, in
   `mfd_items.json`, and point at a database field (`"field": "ev3.id92"`).
2. **Local only:** listens on `127.0.0.1`, receive only. No network module is imported (a test
   scans the sources).
3. **No Star Citizen files:** reads only the bridge's posts. Buttons act only through key presses
   (a virtual keyboard: uinput on Linux, SendInput on Windows).
4. **Never in the motion path:** the MFD only receives a copy of the posts (the bridge's tee sends
   it after the bridge and SimHub copies, from its own socket, without waiting). It needs neither
   SimHub nor the rig, and starting, restarting or crashing it changes nothing the bridge sends.
   The one device it adds to the system is its virtual keyboard (`sc-mfd-keyboard`, for button key
   presses); since 0.4.6 that keyboard is made once per MFD run and kept across restarts, because an
   input device appearing or disappearing can make Wine programs and the game re-scan their devices.
5. **GUI + installer:** `sc_mfd.py edit` is the configurator; `install/sc_mfd_install.py` is the
   add-on hook the bridge installer will call (and runs on its own today).

## Install (today, by hand; later from the bridge installer)
```
git clone <MFD repository> ~/SC-MFD-Motion-Addon        (or unpack a release)
python3 ~/SC-MFD-Motion-Addon/install/sc_mfd_install.py plan      read-only: what is missing
python3 ~/SC-MFD-Motion-Addon/install/sc_mfd_install.py apply     config, menu entries, tap file (taps mode)
python3 ~/SC-MFD-Motion-Addon/install/sc_mfd_install.py remove    menu entries + tap file (config kept)
```
`plan` prints one pacman / pip line for missing modules (Pillow required; PySide6 for windows and
the configurator; streamdeck for a deck, pip only; python-evdev for keys on Linux) and two udev rules
(since 0.4.8 in two files): `70-sc-mfd-streamdeck.rules` for the Stream Deck and, **only if MFD buttons
should press keys**, `70-sc-mfd-uinput.rules` for the virtual keyboard. Both use `TAG+="uaccess"`: only
the person at the screen gets the device, no group change, no re-login. Note: with `/dev/uinput` open to
you, every program you run can type into any window, not only the MFD; without that rule the MFD shows
KEYS OFF and still displays telemetry. (0.4.7 and older printed one file, `70-sc-mfd.rules`, with both;
its first line is the uinput one. mfd-2 suggested the `input` group, which lets every program read every
keyboard; not any more.)

Menu entries: **Start StarCitizen - Motion + MFD**, **Star Citizen - MFD** (log
`~/lm_capture/launch/mfd.log`, at most 5 MB a run), **Star Citizen - MFD Configurator**,
**Star Citizen - MFD Error Logs** (the crash and error log viewer, below).
On Windows (0.4.8) these are Start-menu shortcuts (`.lnk`): the MFD, the configurator and the log viewer
start `pythonw.exe` directly (no console window); the motion launcher opens its `.cmd` in
`%APPDATA%\sc-mfd\launchers\` (it needs a console). If the shortcuts cannot be made (PowerShell
blocked), `apply` writes the `.cmd` entries of 0.4.7 into the Start menu instead and says so.
The bridge's normal "Start StarCitizen - Motion Enabled" entry is unchanged.

The bridge is found by: env `SC_BRIDGE_DIR`; `repo` in the bridge's `config.json`; on Linux the
repository `~/sc_start.py` links to; on Windows `%USERPROFILE%\sc-motion`.

## Live data: two modes
**Taps mode** (bridge with contract v1 section 3; not released yet): the bridge sends the MFD its
own copy on the MFD's port, because `apply` wrote `~/.config/sc-motion/taps.d/mfd.json`. Nothing in
the motion path belongs to the MFD.

**Compat mode** (today's bridge):
```
capture server -> UDP 61700 -> compat/sc_mfd_tee.py = lm_simhub4t.py (unchanged, same process)
                                 |-> 61702 -> bridge -> 30777 SimHub      (as before)
                                 |-> 61701 -> SC Haptics plugin           (as before)
                                 '-> 61704 -> SC MFD                      (extra copy, fire-and-forget)
```
- `sc_mfd_start.py` runs the bridge launcher unchanged in-process and starts the bridge as
  `python -u -msc_mfd_tee <lm_simhub4t.py> print`, so the launcher, its leftover check and
  `sc_start.py stop` see `lm_simhub4t.py` as usual.
- The tee runs only with a tee file it knows (sha256, line endings ignored). After a bridge update
  that changes `lm_simhub4t.py`, the normal tee is started: motion as usual, MFD shows NO DATA.
  Then test the tee with the new file and add its sha256 to `KNOWN` in `compat/sc_mfd_tee.py`.
- The tee uses the port from the MFD's own configuration (one setting).
- **First run (rig safety):** nobody in the rig, cabinet OFF, SimHub motion OFF; start with the
  "Motion + MFD" entry and compare SimHub's Game input page with a normal start. Then cabinet ON,
  nobody in the rig. Only then with you in it.

## Commands
```
python3 sc_mfd.py check                 bridge, field database, mode, configuration, modules, key output
python3 sc_mfd.py fields                every field and event the database offers (key, type, unit, confidence)
python3 sc_mfd.py edit                  configurator
python3 sc_mfd.py run --demo --dry-keys built-in demo data, no key presses
python3 sc_mfd.py run --replay FILE     replay a probe/watch recording (.ndjson) into the MFD only
python3 sc_mfd.py run                   live: listens on 127.0.0.1:<port> (default 61704)
python3 sc_mfd.py logs [show N | folder | window]   crash and error logs (below)
python3 sc_mfd.py init                  make your files; later: add new default layouts / views to them
python3 sc_mfd.py surfaces [--json] [--set NAME=on|off]   list surfaces / switch one (a running MFD follows)
python3 sc_mfd.py restart               a running MFD restarts its surfaces in place (SIGHUP; Linux)
python3 sc_mfd.py decks | keys | version
python3 sc_mfd_start.py [stop]          the bridge launcher + the MFD (compat or taps mode)
```
Demo and replay feed the MFD's own memory. They do not reach the bridge, SimHub or the rig.

## Ship view (0.4.0)
A display view with `"type": "ship"` (default views: **SHIP**) draws the ship you are in (telemetry
`ship`, ev1 id30) as one of 28 generic wireframe outlines, top-down (2D) or angled (2.5D), with its
weapons, turrets, utility mounts, VTOL thrusters and landing gear as icons at their rough places.
- **Live states:** gear icons show while the gear is down (amber while moving; none for wheeled vehicles
  and power suits, whose game data has no landing gear); VTOL icons light up
  when VTOL is on; weapons turn red while shots are posted (`shots`, `ev13.id42`). The game sends no
  "armed" state: weapons that are not firing use the `weapon_idle` colour (armed = amber, or off = grey).
- **Ship database:** comes with the MFD (`config/sc_mfd_shipdb.json`, since 0.4.9). The MFD reads your
  own copy, `sc_mfd_shipdb.json` in your config folder (or the path in Surfaces and settings → Ship
  database), and the bundled one when you have none. `python3 sc_mfd.py shipdb` shows which copy is used
  and whether the bundled one is newer; `python3 sc_mfd.py shipdb install` merges the bundled one into
  yours (backup first; your styles, effects, locked edits and hand-made ships stay), `--replace` takes it
  as it is. It is read again when the file changes. A ship that is not in it gets an outline guessed
  from its name, without mounts. Variants the game names after a base ship (`_Teach`, `_Tier_1`,
  `_Display` ...) use the base ship's record; ships that share a name are shown as `Carrack (BIS2950)`.
  **Nothing in the MFD goes online:** the database is made by the
  maintainer only (below), so the wiki is not asked once per user.
- **Making the ship database (maintainer only):** in the repository's `tools/` folder,
  `python3 sc_shipdb_update.py --maintainer --refresh --db ../config/sc_mfd_shipdb.json` after a game
  patch (a second full `--refresh` within 20 h needs `--force`; without `--refresh` only new ships are
  fetched). Then `python3 tools/build_release.py write`, commit, tag, and
  `python3 tools/build_release.py archive` for the add-on tar. Without `--maintainer` the updater works
  from its local download cache only and stops before any download.
- **Styles per model:** line colour and thickness, fill, background, opacity, icon colours and the
  2D / 2.5D view are saved in the ship database: per ship (`ships[].style`), per wireframe
  (`mfd.wireframe_styles`) or for all (`mfd.default_style`); the ship's own wins. Edit them in the web
  configurator `tools/sc_mfd_configurator.html` (opens in any browser, works offline; MFD configurator
  → Display views → "Open the web wireframe configurator"), then Download / Copy the database into
  the config folder. The view's `mode` can force `top` or `25d` for every ship.
- **Shield arcs:** four arcs around the ship (front, right, rear, left). A shield hit (`shield_hit`,
  ev7 id40) lights the side from the hit direction (`ev7.id42`, radians), brightness from the shield
  rumble (`ev4.id53`), fading over `decay_ms`. The side is the nearest of the `bearings` measured in
  the pvp tests (front 0.6, right 2.3, rear 3.14, left -2.75). The exact convention is not confirmed
  yet (bearing test M9), so these are settings, not code.
- **Alarms** (flashing border + label, first active one shown): SHIELD HIT (`shield_hit`), HULL HIT
  (`hull_damage` goes up; hull hits carry no direction), COLLISION (`g_load` at or above 30 G
  since 0.4.7: recorded impacts were 90-378 G and refuel couplings 12-17 G; adjust after a bump test.
  A ship database saved by the web configurator before 0.4.7 keeps its own 12 G until you change it), FIRE (off: no fire telemetry found yet). Each
  has label, colour, flashes per second, item, trigger (post / value goes up / value at or above) and
  hold time, in the ship database `mfd.effects` (web configurator → Effects).
- The deck with a 3 x 3 display draws the ship across 9 keys; on small keys the ship name is hidden.

## Trays: more buttons on a small deck (0.4.0)
A page can have a **left** and a **right tray**: extra buttons that cover the display while the tray
is open (the display dims behind them). A button with the action `tray left` / `tray right` opens and
closes it and shows CLOSE while open; `tray close` closes any tray. Changing page closes it; it also
closes by itself after `tray_timeout_s` seconds without a touch (Surfaces and settings; 0 = never).
Edit trays in the configurator: Buttons tab → **Edit: left tray / right tray**, then click any cell.

The default **Deck 3x5 ship** layout (picked automatically for a 3 x 5 Stream Deck; existing users:
`sc_mfd.py init` adds it, then choose it in Surfaces and settings):
```
 FLIGHT | ship  ship  ship | GEAR          left MORE: FOOT, DATA along the bottom
 COMBAT | ship  ship  ship | VTOL          right MORE: up to 6 functions over the ship,
 MORE   | ship  ship  ship | MORE            bottom row right to left, then the row above
```
Only telemetry-backed items are on it (gear, VTOL, engines, boost, decoupled, speed, G, atmosphere;
COMBAT: shield hit, hull, shots, missiles, countermeasures, hits, under fire, reset). Only GEAR has a
key bound (`N`); bind the others to your Star Citizen keys. The 7 x 7 touch layout shows the ship on
FLIGHT and COMBAT; its DATA key switches to the readouts.

## Crash and error logs (0.4.0)
Every MFD program (`run`, `edit`, `init`, `sc_mfd_start.py`) keeps a journal while it runs. If the run
had an **error or a crash**, it is saved as a log file; a clean run leaves nothing.
- **Where:** `~/.local/state/sc-mfd/logs/` (Windows `%LOCALAPPDATA%\sc-mfd\logs\`; env
  `SC_MFD_CRASH_DIR`). Names: `2026-11-16_19-04-12_mfd-run_error.log` / `..._crash.log`.
- **Shareable:** your home folder is written as `~` (0.4.1), so the user name is not in the log.
- **5 kept:** the oldest is replaced by the newest. When the same problem happens again in the next
  run, the newest log is replaced (with a repeat count), so one recurring problem cannot push the
  other logs out.
- **Plain English first:** each log starts with "What happened": a title, what it means and what to
  try, for every problem in the run (with how often it happened), then the technical details
  (tracebacks) and the run's last 400 output lines.
- **When it happens:** the same explanation is printed in a box in the terminal / `--log` file; with
  no terminal (menu entries) a desktop notification appears (at most 3 a run; `SC_MFD_NO_POPUPS=1`
  turns them off); the configurator shows a message box.
- **Hard crashes** (a crash inside Qt, the Stream Deck driver or Pillow, or the program killed) leave
  their journal behind; the next start of any MFD program turns it into a crash log.
- **Errors** are things that stop part of the MFD: a missing module, the port in use, a Stream Deck
  that cannot be opened or was lost, keys that cannot be sent, a damaged settings file, a damaged
  ship database, no surface, an unexpected exception, a non-zero exit code. Configuration problems
  that leave the MFD working are warnings: they are written into a log only when the run also had an
  error.
- **A frame that always fails** (e.g. a broken picture) is logged once with a count; after 50 frames
  in a row (about 3 s) the MFD stops instead of hanging.
- **See them:** `sc_mfd.py logs` (list), `sc_mfd.py logs show 1` (newest), `sc_mfd.py logs window`
  or the **Star Citizen - MFD Error Logs** menu entry or the configurator's **Error logs…** button
  (list, text, Open folder, Copy).

## Pictures
Every state of every button (and the button as a whole) can show:
- the built-in symbol, or
- **a picture** (PNG, JPEG, GIF, WebP, BMP), **an animated GIF / WebP / APNG**, **a folder of
  pictures** (played in name order), or **a list of pictures** (configurator: Files… with several
  files);
- `image_mode`: `loop` (play over and over, `frame_ms` per picture), `once` (play when the state
  begins, then hold the last picture), `value` (the value picks the picture: the first for the
  item's `min`, the last for its `max`, or `vmin` / `vmax`: a gauge made of pictures);
- `image_fit`: `symbol` (in the middle, caption and value around it) or `full` (fills the key;
  `show_text` puts caption and value over it).
Display views can hold `picture` widgets with the same settings (mode `value` or `loop`).
Limits: 240 pictures per sequence, 32 MB per file, 16 Mpx per picture (bigger ones are skipped).

## Any Stream Deck
The deck is asked what it has; there is no model list in the code.

| Deck part | Use |
|---|---|
| keys, any rows x columns | buttons; if the layout has display cells, one graphic spread across them |
| touch strip (Stream Deck +) | the central display; a tap = next page |
| info screen (Stream Deck Neo) | the central display |
| dials (Stream Deck +) | turn = previous / next page |
| touch keys (Neo) | previous / next page |
| no pictures (Pedal) | keys only run their actions |

With `layout: auto` the deck takes the layout that matches its key grid; if there is none, a filled
default layout is made for that run (to keep one: Layout → New… with the same grid). Only one
program can own a deck: close other deck software while the MFD uses it.

**Deck switched off or unplugged (0.4.3):** the running MFD looks for a missing deck every 3 s and
uses it as soon as it appears, both when it was off at the start and when it is unplugged during a
run (reported once, no restart needed). With only a deck surface enabled, the MFD waits for it
instead of ending. The configurator asks at start when an enabled deck surface has no deck
(Retry / Cancel; settings can still be edited without it), and **Surfaces and settings → Find
Stream Deck…** looks again and sets the surface's serial. A deck the running MFD already uses is
listed as in use: that is normal.

**Saved settings reach the running MFD (0.4.3):** when `mfd.json` or `mfd_items.json` changes, the
running MFD reads them again within a few seconds and restarts its surfaces with them (`MFD:
settings changed` in its log). A file that cannot be read is reported once; the MFD keeps the
settings it had. The configurator reads every save back and prints what changed
(`configurator: saved … (checked): surfaces[Stream Deck].serial: "" -> "AL31…"`); its status line
says "Saved and checked". It opens on the tab and surface you used last. Settings that do not
apply to a surface type are greyed out: a Stream Deck has no monitor or full screen (those are for
window surfaces such as Touch MFD), a window has no serial.

## Any touch screen or monitor
Closing a window while a Stream Deck surface is in use leaves the MFD (and the deck) running; the
window is back at the next MFD start or settings change. Without a deck, closing the last window ends
the MFD. To stop showing a window, switch its surface off in the configurator.

Per window surface: `screen` (number or part of its name, e.g. `HDMI-A-2`), `fullscreen`, `on_top`,
`hide_cursor`, `fit` (`square` | `stretch`), `rotation` (0/90/180/270, picture and touch together),
`mode` (`touch` | `display`). The grid is free: Buttons tab → New… (device presets or any
rows x columns) or Grid….

## Files
- Yours: `~/.config/sc-mfd/mfd.json` (surfaces, layouts, pages, buttons, trays, views, settings) and
  `mfd_items.json` (your items) and `sc_mfd_shipdb.json` (ships, ship styles, effects); Windows
  `%APPDATA%\sc-mfd\`. Created by `init` / `apply` from
  mfd-2's files if you had them (`~/.config/sc-motion/mfd.json`, `mfd_fields.json`, copied, never
  changed) or from `config/*.default.json`. Never overwritten by an update; `.bak` = previous save.
- Field database: the bridge's `telemetry/sc_fields.json`, else `contract/sc_fields.fallback.json`.
- Tap file (taps mode only): `~/.config/sc-motion/taps.d/mfd.json`.
- Crash and error logs: `~/.local/state/sc-mfd/logs/` (5 kept).
- Wireframe shapes: `config/sc_wireframes.json` (used when the ship database has none).

## Key actions
Steps separated by `;` : `N` | `RALT+K` | `hold 800 F` | `mirror F` (down while the button is held,
up when let go; on its own) | `wait 250` | `page COMBAT` | `page next` | `page prev` | `view RAW` |
`reset` (counters) | `tray left` | `tray right` | `tray close` | `quit`. Key names: `sc_mfd.py keys` (F13–F24 included: bind them in the game
for clash-free buttons). The defaults bind only GEAR = `N` as an example. Keys a step pressed are
always released, also after an error and when the MFD closes. At most 8 actions wait in line;
more presses are dropped.

## Known limits (0.4.0)
- Ship view: mount positions come from part names in the game data (rough); the collision alarm
  threshold and the shield-side bearings are not measured; fire has no telemetry. Hand placement of
  mounts (saved to the database) is not built yet.
- Crash logs: not yet seen on the real deck / Qt / Windows; the desktop notification needs
  `notify-send` (libnotify) on Linux.
- A touch on a window may take keyboard focus from the game; the window asks not to get focus, but
  the compositor decides (untested on COSMIC). The Stream Deck has no such problem.
- Windows: never run. Keys are refused (and logged) when the game runs as administrator and the MFD
  does not.
- Hot-plugging a deck needs an MFD restart.
- Items whose meaning is Probable/Unknown in the field database ship as defaults and may need
  their state limits adjusted.
