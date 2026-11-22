# Changelog

## 0.4.10 (2026-11-22, mfd-4.10): ship database findings from maintainer run 1; public export
From the cross-check of the first bundled database (307 ships, 4.10.3-LIVE) with the port census of that
run (`tools/sc_port_names.txt`, `tools/sc_unclassified_by_ship.txt`). Tests: `tests/test_fixes_0410.py`
(7 tests).
- **DB-1 Landing gear:** the wiki lists gear legs for only 3 of 307 ships; that is the source, not the
  updater (Observed in the census: 284 ships list a landing system, 281 of them without legs; 14 wheeled
  vehicles only a wheel controller; the 9 ATLS power suits neither). The updater now records which it saw in
  `landing_gear.evidence` (`legs`, `landing_system`, `wheels`, `none`). Ships with a landing system keep
  the wireframe's gear template; wheeled vehicles and power suits get layout `none`: no gear icons.
  The MFD and the web configurator draw no gear for `none`. Takes effect with the next database run.
- **DB-2 Ships not in the database:** of the 332 vehicle ids in the game files, 25 are not database keys
  (`_Teach`, `_Boarded`, `_TEMP_`, `_Tier_1-3`, `_Display`, `Gladius_Dunlevy`). 24 already found their base
  ship through the class-name rule; tested now. `PowerSuit` gets the power-suit outline (guessed).
- **DB-3 Same display name:** 20 names are shared by 2-3 records (Carrack / Carrack BIS2950, Idris-P /
  FW 25 / TSG ...). They are shown as `Carrack (BIS2950)` in the ship view and the web configurator's
  ship list (the part of the class name that differs; a `variant` you set in the database wins). Bug
  fixed with it: the ship view cached pictures by name and wireframe, so two such ships showed the first
  one's mounts.
- **Public repository:** `tools/mfd_export.py` (private) builds the public tree of
  `DMUSER15/SC-MFD-Motion-Addon` from an allowlist: the files an end user needs, no tests and no
  maintainer tools, a scan for home paths, your user and host name, e-mail addresses and keys, and its
  own `release.json` for the bridge installer. Public README with Windows and Linux install steps.

## 0.4.9 (2026-11-22, mfd-4.9): the ship database comes with the MFD; only the maintainer queries the wiki
Many users each running the updater against api.star-citizen.wiki could overload the wiki or get the API
changed or closed, which would end the database for everyone. So the database is now made once, by the
maintainer, committed to the repository and shipped with every release. Tests: `tests/test_fixes_049.py`
(9 tests).
- **Bundled ship database:** `config/sc_mfd_shipdb.json` (added by the maintainer's first generation run).
  The MFD reads your own copy, else the bundled one. A ship-database path set in the settings is always
  used (and reported if missing).
- **`sc_mfd.py shipdb`:** shows which copy is used and whether the bundled one is newer. `shipdb install`
  merges it into yours, keeping your `mfd` section (styles, effects, alarms), ship styles, locked keys /
  wireframes / mounts / gear / access, your match patterns and notes, and ships only you have.
  `--replace` takes it as it is. Your file is backed up first (3 kept).
- **Updater is a maintainer tool:** downloads only with `--maintainer` (or `SC_SHIPDB_MAINTAINER=1`).
  Without it, only the local cache is used and the run stops before the first download, with a pointer
  to `sc_mfd.py shipdb install`. `--refresh` needs `--maintainer`; a second full refresh within 20 h needs
  `--force`. The database records `generated` (time, source API, game version, counts).
- **`build_release.py archive`:** builds `dist/sc-mfd-<version>.tar.gz` from the committed HEAD (clean,
  checked tree only), so a release with a new database can be made from the repository.
- Messages (ship-database advice, installer plan) point to `sc_mfd.py shipdb` instead of the updater.
- **TF-1 (test fix):** `tests/test_fixes_048.py` S2 test passed only where `/dev/uinput` was not writable.

## 0.4.8 (2026-11-22, mfd-4.8): fixes from the independent review of 0.4.7 (session 43d)
Every open, partial or new finding of `claude/sc_session43d_mfd047_review.md` is fixed here; each fix
has a test in `tests/test_fixes_048.py` (27 tests; 25 fail on 0.4.7, the other 2 guard the new key
handling of N7). Not tested yet: Windows (L4, L10 live), a real Stream Deck, the game.
- **R1 (regression in 0.4.7) Number formats:** a `fmt` that is not allowed (`{value:.0f}`, widths over 64)
  is a PROBLEM line in `sc_mfd.py check` and is drawn with `{:.1f}`; it no longer makes the whole items
  file unreadable (0.4.7: `run`, `check` and the configurator all stopped with exit 2). The configurator
  still refuses such a format when you type it, and saving keeps the file as it is.
- **L6 (completed) Pictures on buttons:** a picture file that changes is shown on buttons too within 2 s
  (0.4.7 updated widgets only; buttons kept their drawn image).
- **N1 Drawing errors:** a button or display that cannot be drawn shows an ERROR tile and is reported
  once in the crash and error log. Before, a Stream Deck took it for an unplug ("Stream Deck lost",
  reopened every 3 s, real error hidden) and a window repainted with an exception 15 times a second.
- **N2 Stream Deck:** closed again when setting it up fails after it was opened (second case besides B5);
  its half-made surface is removed.
- **N3 More settings checks:** `ships_db` and `font` must be file names; layout `rows` / `cols` /
  `display` are stored as whole numbers (7.0 or "7" broke every frame); numbers as labels or state texts
  are drawn as text; `flash_ms` / `frame_ms` given as text use their defaults; ship-database
  `mfd.effects` values of the wrong type (e.g. `decay_ms: "fast"`, alarm `min: "high"`) use the defaults.
- **N5 Replay:** a post whose `name` is not text no longer ends the replay (and is not an error).
- **N6 Security, pictures:** only PNG / JPEG / GIF / BMP / WebP files are opened. Pillow recognises files
  by content, so an EPS file named `.png` made it run Ghostscript.
- **N7 Hold ("mirror") keys:** their press and release no longer wait behind queued macros (a release
  came 1.4 s late with two queued waits; up to ~80 s was possible). Releases are sent at once, also
  during a macro's wait or hold; presses between macro steps, never inside a macro's key combination.
- **N8 Telemetry port:** a port that belongs to the bridge (e.g. 61701), is not a number or is out of
  range falls back to 61704 with an error message (the MFD bound it; the launcher already used 61704).
- **N10 / L10 Ship DB updater:** a record without a name no longer stops it (it gets the game's name;
  entries that are not records are left out). If `api.star-citizen.wiki/api/vehicles` stops answering
  (404 / 410 or no answer), the updater uses `/api/v2/vehicles` (same fields, checked 2026-11-22);
  `--api v1|v2|auto`.
- **L4 Windows Start menu:** `.lnk` shortcuts (PowerShell WScript.Shell); MFD, configurator and log viewer
  start `pythonw.exe` directly. The `.cmd` launchers move to `%APPDATA%\sc-mfd\launchers`; the old
  Start-menu `.cmd` entries are removed. If PowerShell cannot make the shortcuts, the `.cmd` entries are
  written as before.
- **S2 Key output is opt-in:** `plan` prints the Stream Deck rule (`70-sc-mfd-streamdeck.rules`) and the
  uinput rule (`70-sc-mfd-uinput.rules`, only if buttons should press keys) as two separate commands.
- **R2 / R3 Ship view:** the shared cached wireframe data is copied before use; a repaired wireframe file is
  used without waiting for a ship-database change.
- Crash logs are written 0600 (since 0.4.7, `fsutil`), noted here for N9.
- Tests: `tests/test_mfd.py` 167 OK (the mirror test calls `service_urgent()` instead of reading the macro
  queue: N7), `tests/test_fixes_047.py` 26 OK, `tests/test_fixes_048.py` 27 OK.

## 0.4.7 (2026-11-22, mfd-4.7): bug fixes from the 0.4.6 bug hunt (Linux + Windows) and security review
Every finding of `claude/sc_session43b_mfd046_bug_hunt.md` (B1-B10, L1-L11, S1-S7) is fixed here except
L4 (Windows Start-menu shortcuts: needs a check on Windows first), the L10 API endpoint fallback (needs
network access to test) and S1 (accepted). Each fix has a test in `tests/test_fixes_047.py` (26 tests;
all 26 fail on 0.4.6).
- **B1 Ship DB updater on Windows:** every file is read and written as UTF-8 (Windows used cp1252 and
  could not write "San'tok.yāi": the updater never finished). Files are closed (`with`).
- **B2 Release check on Windows:** `.gitattributes` keeps LF line endings; `build_release.py` hashes text
  files with CRLF read as LF (same rule as the compat tee), so a Windows checkout matches release.json.
  File list read with `git ls-files -z` (names with spaces).
- **B3 Picture memory:** each frame of an animated picture is shrunk to the key size as it is decoded
  (a 60-frame 2000 px GIF on a 72 px key: +418 MB before, about 0 now); decoding work per file capped
  (256 MP); JPEGs decoded at reduced size.
- **B4 Telemetry listener:** a socket error (Windows WSAECONNRESET) no longer ends the listener silently
  (NO DATA until restart); it is counted, printed (first 3) and listening goes on.
- **B5 Stream Deck:** closed again when reading its serial fails at start (it stayed "in use").
- **B6 Wireframes:** `config/sc_wireframes.json` is cached (checked for changes every 3 s, not parsed every
  frame); a missing or broken file draws a built-in outline and is reported once (before: every ship
  frame failed and the MFD stopped after 50 frames).
- **B7 Settings checks:** view `cols`, widget `span`, surface `width` / `height` / `brightness` /
  `rotation` / `fit`, `fps`, `tray_timeout_s`, `keys.tap_ms` are checked by `sc_mfd.py check` and read
  safely while drawing. Number formats (`fmt`) may only use `{}` / `{0}` fields with widths up to 64:
  `{:999999999999}` ran out of memory every frame and `{0.__class__}` read program internals.
- **B8 Windows keys:** Esc / Q close that MFD window only (they ended the whole MFD, the Stream Deck too);
  Ctrl+Q ends the MFD.
- **B9 / B10 Ship DB updater:** gravlev bikes are kept (Dragonfly, Nox, X1, Pulse, HoverQuad: 0 of 12 were
  in the DB); records are matched by game class name, so variants that share a display name get their
  own record and `telemetry_key` follows the class name (unless `telemetry_key_locked`). Hand edits stay.
- **L1** the settings watcher follows the files in use (an MFD started on the defaults now notices the
  `mfd.json` that `init` or the configurator creates). **L2** saves write a unique temporary file and
  retry the replace while Windows has the target open. **L3** page / tray / view steps of a macro are
  applied on the drawing thread. **L5** a problem reported without a console (pythonw) shows a
  notification instead of raising. **L6** a picture file that changes is shown within 2 s. **L7**
  `sc_mfd.py restart` only signals your own MFDs and goes on past one that fails. **L8** a crash journal
  whose pid was reused by another program is still turned into a crash log. **L9** releases are built
  with `git archive` (the 0.4.6 zip contained `__pycache__`). **L10** the updater keeps 3 timestamped
  backups (`.bak` was overwritten every run). **L11** collision alarm default 30 G (recorded impacts
  90-378 G, refuel couplings 12-17 G); a ship database saved by the web configurator keeps its own value.
- **S2** `install/sc_mfd_install.py plan` explains that `/dev/uinput` access lets every program you run
  type into any window. **S3** shared logs also hide the user name in mount paths
  (`/run/media/<user>/...`). S4 is covered by B7.
- Tests: `tests/test_mfd.py` 167 OK, 5 skipped (the collision test now expects 30 G; the version test reads VERSION);
  `tests/test_fixes_047.py` 26 OK.

## 0.4.6 (2026-11-18, mfd-4.6): restart in place, surfaces on/off, one virtual keyboard per run
User report: closing the touch window also blanked the deck (0.4.4 behaviour; fixed in 0.4.5), a
newly added surface did not open, the MFD needs a restart that does not touch motion, and a slight
motion bump was felt when the MFD errored or restarted.
- **Virtual keyboard kept across restarts:** `sc_mfd.py run` makes the key output once; every
  restart (settings change, Restart MFD) reuses it. Before, each restart removed `sc-mfd-keyboard`
  and added a new one, and an MFD that stopped removed it too. Input devices appearing or
  disappearing are the one way the MFD touches the rest of the system (Wine programs such as SimHub
  and the game re-scan their input devices): the Probable cause of the bump; confirm with the test
  in the session notes. The telemetry path itself is receive-only and was never touched.
- **Restart in place:** SIGHUP (new `sc_mfd.py restart`, the bridge control window's "Restart MFD")
  re-reads the settings and restarts all surfaces in the same process: same telemetry port, same
  keyboard, no new process for the launcher to notice. An unreadable settings file restarts with
  the previous settings. SIGTERM / SIGINT still end the MFD.
- **`sc_mfd.py surfaces`:** list (`--json`) and `--set NAME=on|off` (writes mfd.json; a running MFD
  follows within a few seconds). Used by the control window's surface boxes.
- **Configurator:** a new surface starts switched on (before: off, so it never opened); the
  Surfaces tab explains what a surface is, that Save reaches a running MFD and what closing a window
  does; tooltips for type, mode, layout, start, full screen, keep on top, brightness (kept when the
  greying by surface type changes them).
- Qt 6 closes windows on quit: no longer logged as "closed by you" during a restart.
- `scmfd/procs.py` (find the running MFD: the interpreter's own command line, not wrappers).
- Tests: +7 (SIGHUP restart and its fallback, handed-in key output not closed, one key output
  across restarts, restart command signals a running MFD, surfaces command, new surface on and
  tooltips); the signal test now expects SIGHUP to restart. 167 OK, 4 skipped.

## 0.4.5 (2026-11-18, mfd-4.5): closing the touch window no longer ends the Stream Deck
From the user's log on 0.4.4: the restart after a settings save now works (12:43:11 "settings
changed" → 12:43:12 started again, deck found, no port error). 3 s later the MFD ended with a plain
"MFD: closed" (also at 10:13:57): the run ended because its last Qt window (the Touch MFD window)
was closed, which also stopped the Stream Deck (Probable: the window was closed by hand).
- With a Stream Deck surface enabled, closing the window no longer ends the MFD (deck keeps running;
  the window comes back at the next MFD start or settings change). Without a deck, closing the last
  window still ends the MFD, now logged as "closed (window closed)".
- Log lines: "surface 'Touch MFD': window" at start, and "window 'Touch MFD' was closed" when you
  close it.
- Tests: +1 (161 OK).

## 0.4.4 (2026-11-18, mfd-4.4): restart after a settings change kept the port busy
From the user's `addon_mfd.log` on 0.4.3: the deck switched on after the start was found ("Stream
Deck connected"), the save was noticed ("closed (settings changed)"), but the restart failed with
"cannot listen on 127.0.0.1:61704 ([Errno 98] Address already in use)" and the MFD ended.
- Cause: the old telemetry listener's thread still waited in a receive (up to 0.25 s) and so held
  the port when the new one was bound (reproduced: 20 of 20 quick rebinds failed on 0.4.3).
  `Listener.stop()` now wakes and joins the thread before returning; binding is retried for up to
  2 s when the port is busy. 0 of 20 failed after the fix.
- "No Stream Deck found" had the advice for a deck that is found but cannot be opened ("another
  program owns it"). It now has its own: switch it on or plug it in, the MFD keeps looking; switch
  the surface off if no deck is used. The "deck lost" advice no longer says to restart the MFD.
- Tests: +3 (rebind right after stop, run() restarting on the same port, the new advice); 160 OK.

## 0.4.3 (2026-11-18, mfd-4.3): Stream Deck found later, saved settings used while running
User report: a setting changed in the configurator (Stream Deck surface, Full screen) was not there
after reopening, and the deck was off when the program started.
- **Deck hot-plug:** a deck surface without a deck (switched off at the start, or unplugged during
  a run) is looked for every 3 s and used when it appears ("Stream Deck connected"); decks already
  in use are never opened twice. With only deck surfaces enabled the MFD waits instead of ending
  with "no surface could be started". Unplugging is now a warning, not an error.
- **Settings reload:** a running MFD (started by the bridge launcher) reads `mfd.json` /
  `mfd_items.json` again when they change and restarts its surfaces with them; before, saved
  changes were only used after the MFD was started again. Unreadable file = one warning, old settings
  kept. `--port` still applies after a reload.
- **Configurator:** each save is read back and compared (status "Saved and checked"; a mismatch is
  shown, not hidden), and the changed settings are printed to the terminal / log. Window-only
  settings (monitor, full screen, keep on top, rotation, grid shape, pointer) are greyed for Stream
  Deck surfaces and deck-only settings for windows (Full screen never applied to a deck). New
  **Find Stream Deck…** button (lists decks with size and serial, sets the serial; "No Stream Deck
  found" with Retry and reasons). At start, an enabled deck surface without a deck gives the same
  dialog. The configurator reopens on the last tab and surface (Qt settings `sc-mfd/configurator`),
  so the first surface's settings are not mistaken for the deck's. Status says when a running MFD
  will pick the save up.
- `surface_deck.find_decks()`, `library_ok()`, `deck_key()`.
- Tests: HotplugReloadTests (6), EditorDeckTests (6); 157 OK, 4 skipped.

## 0.4.2 (2026-11-17, mfd-4.2): taps mode with the bridge's add-on taps
- Works with the bridge's add-on taps (bridge field database 2026-11-17.1, `taps.supported` true): the
  installer writes `taps.d/mfd.json` with the MFD's port and `run` command, the bridge's tee sends the
  MFD its own copy, and the normal "Start StarCitizen - Motion Enabled" entry starts and stops the MFD.
  "Start StarCitizen - Motion + MFD" still works (it no longer starts a second MFD). No MFD code change
  was needed for this; the tests now check it end to end against the bridge's own tap reader.
- The compat tee keeps refusing a tee file it does not know, including the bridge's new tee with taps
  (replacing that tee's loop would drop other add-ons' copies). Compat mode is only for older bridges.
- Crash and error logs: the home folder is no longer replaced inside a longer path (with home `/root`,
  `/home/root/...` was garbled). Same fix as the bridge's error log.
- Tests: TapsModeTests, RedactBoundaryTests; the compat tee test accepts either bridge kind.

## 0.4.1 (2026-11-16, mfd-4.1): review fixes
- Web configurator: ship, wireframe and alarm names, notes and style values from a ship database are
  now escaped before they go into the page (a crafted `sc_mfd_shipdb.json` could run script in it).
- Ship view: a damaged or hand-edited ship database no longer breaks the picture. Style values of the
  wrong type fall back to the defaults, undrawable wireframe overrides are ignored (built-in used),
  mount lists that are not lists are skipped; if a picture still fails, the view shows SHIP PICTURE
  ERROR and logs one warning instead of failing every frame.
- Crash and error logs: the home folder is written as `~`, so a log can be shared without the user name.
- Tests: HardeningTests (5, one needs playwright + Chrome).

## 0.4.0 (2026-11-16, mfd-4): ship view, trays, crash and error logs
- Ship view (`"type": "ship"` display views, `scmfd/ships.py`): the current ship (ev1 id30) as one of
  28 generic 2D / 2.5D wireframes with weapon, turret, utility, VTOL and gear icons; live gear / VTOL /
  firing states; shield arcs lit by the side of the hit (ev7 id42, bearings as settings until M9);
  alarms SHIELD HIT, HULL HIT, COLLISION (12 G, uncalibrated), FIRE (no source, off). Ship database
  `sc_mfd_shipdb.json` (setting `ships_db`), reloaded on change; styles default <- wireframe <- ship;
  unknown ships get a guessed outline. Pictures cached; effects drawn on top.
- Trays: per-page left / right buttons over the dimmed display; actions `tray left|right|close`;
  close on page change and after `tray_timeout_s`. Decks, windows and the configurator (Edit: tray).
- New default layout "Deck 3x5 ship" (picked by `auto` for 3 x 5 decks), views SHIP and DATA; the
  7 x 7 layout shows the ship on FLIGHT / COMBAT. `sc_mfd.py init` and the installer add new default
  layouts / views / settings to existing files without changing yours.
- Crash and error logs (`scmfd/crashlog.py`): runs with an error or crash are saved (5 kept, oldest
  replaced; a repeat of the newest problem replaces it), plain-English summary first; hard crashes
  found at the next start (faulthandler journal); notifications without a terminal; message boxes
  in the configurator; `sc_mfd.py logs`, log viewer window and menu entry; a frame that always fails
  stops the MFD after 50 frames.
- Configurator: view type + ship view settings, tray editing, ship database path, tray timeout,
  Error logs button, link to the web configurator.
- Web configurator (`tools/sc_mfd_configurator.html`, sources in `tools/web/`): saves only styles and
  effects into the ship database (deck layout belongs to mfd.json), effects in the MFD's item names.
- `tools/sc_shipdb_update.py` (ship database builder) in the repository. Demo hits come from all sides.

## 0.3.0 (2026-11-15, mfd-3): own repository
- Split from the bridge: own repository, own config folder (`~/.config/sc-mfd`), add-on contract v1
  (`contract/CONTRACT.md`), `addon.json`, installer hooks (`install/sc_mfd_install.py`),
  `tools/build_release.py`. mfd-2 files are copied once from `~/.config/sc-motion`.
- Field database: items come from the bridge's `telemetry/sc_fields.json` (fallback copy until
  the bridge ships it); every field is a raw item (value + unit), every event a pulse item; your
  items reference fields by key. `sc_mfd.py fields` lists them. Configurator: database items
  read-only, "Copy to my items" (states made from named values).
- Pictures: folders, animated GIFs, lists; modes loop / once / value; full-key pictures; picture
  widgets in display views.
- `mirror` action: key held while the button is held.
- Taps mode prepared: with a bridge that supports taps, no MFD process in the motion path.
- Fixes from the mfd-2 reviews: listener cannot be stopped by a bad post (B1); text cut to 40
  characters (N1); the tee is started in module form so the bridge launcher recognises it (B2);
  clean exit on SIGTERM / SIGHUP / Ctrl-Break, decks blanked, keys released (B3, N2); stop never
  closes the configurator (B4); one port setting, bridge and tool ports refused (B5); unknown layout
  or missing PySide6 skipped with a message (B6); deck keys compared by content (B7); keys always
  released, queue limited (B8); replay of an empty file does not spin (B9); menu entries use the
  checked interpreter and are escaped (B10, N8); bounded logs (B11); udev `uaccess` rule instead of
  the `input` group (B12, S1); self-test posts ignored (N3); config errors give messages (N4);
  unsaved changes asked on close, items saved with backup (N5); lost deck reported (N6); Windows:
  UTF-8 `.cmd`, SendInput result checked, NUMLOCK scan code (N7); launcher exit code kept (N9);
  oversized pictures refused (N11).

## 0.2.0 (mfd-2), 0.1.0 (mfd-1)
Inside the bridge repository (private). See the bridge project notes, sessions 22–26.
