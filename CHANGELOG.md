# Changelog

## 0.2.2 — page tabs open the page under your finger (testing)
- **Page tabs open the page drawn under your finger** (user, Aurora Mk I, 2026-12-08): when a tab strip's
  cells did not divide evenly by the pages, touches used a different split than the drawing. RSI (6-cell
  column, 5 pages): SYS opened FLIGHT, COM opened SYSTEMS, NAV opened COMBAT, the top of VITALS opened
  NAV. DRAKE (8 cells) had the same fault on 4 of its cells. Drawing and touch now use one function
  (`grid::tab_span` / `grid::tab_at`); a test presses every cell of every default tab strip.

## 0.2.1 — Windows single screen, configurator start message, held keys (testing)
- **MFD2 never covers your only screen** (VM 2026-12-07): with one screen and no screen setting, MFD2
  took the whole desktop (top-most, no frame) and could not be closed. Windows: it now opens as a normal
  window (move, resize, close it with X). Linux: it waits for a second screen and says so in the log.
  Naming the screen in the configurator still fills it as before.
- **The configurator says why it cannot open** (Windows message box): it needs OpenGL 2 (a graphics
  driver); a VM without 3D graphics cannot open it.
- **A held key is let go even when the page changes under your finger** (sweep 2026-12-07): the release
  looked up the key at the touched cell on the *current* page, so a page switch while boost was held
  could leave Left Shift down.

## 0.2.0 — MD-2 real-play fixes (testing release mfd2-v0.2.0)
- **On foot the MFD no longer keeps the last ship's layout**: leaving the seat now clears the
  ship name the game sent (ev1), so the On Foot page comes back instead of the last ship's page.
- **Vehicle keys grey out on foot**: Flight, Systems, Combat, Quantum, Danger and Comms keys show
  **NOT SEATED** and refuse presses (logged "refused (not seated in a vehicle)") while you are not
  in a seat; mobiGlas and the starmap still work anywhere.
- **Decoupled default key is now LALT+C** (it was V, which is the game's scan-mode key).
- **Your `actionmaps.xml` is now found automatically** when `keys.actionmaps` is not set: the MFD
  looks in the game folder the bridge setup recorded (Linux `game_prefix`, Windows `live_dir`) and
  the default RSI folder, all channels, newest file wins. Before this only the ten built-in default
  keys were used, which is why most presses did nothing. The log says which file was read.
- **The MFD always covers its whole screen on Linux**: it now uses the overlay layer instead of
  the top layer. When the touch screen was off at start (or the desktop panel was made after the
  MFD), the desktop's own panel could sit on top of it, so the MFD looked windowed until a restart.
- **Full resolution on a scaled screen (Linux)**: with the desktop at 150 % the MFD drew 1280×853 and
  the desktop enlarged it (soft text). It now draws in the screen's real pixels (1920×1280 there)
  using the fractional-scale and viewporter protocols, with whole-number scaling as the fallback.
  Touches land on the same keys. The log says `picture W×H real pixels (… at N%)`.
- **Keys from the MD-2 live test**: cruise is **LALT+C** and decoupled is **C** in the current game
  (they were the other way round, so each toggled the other). Flight ready no longer sends R (it did
  nothing); it shows NO KEY until a key is set.
- **NO KEY shows on keys with a live state** (ESP, G-SAFE, BOOST, GIMBALS, QUANTUM …): they used to
  show only their state, so a press that sent nothing looked like a game problem. Now e.g. `ON · NO KEY`.
- **actionmaps.xml: the live profile only, cleared keys, HOTAS-only binds**: when the file holds
  several profiles, only `profileName="default"` (the one the game uses) is read. A keyboard key you
  removed in the game also removes the MFD's built-in key. Actions bound only on a HOTAS / gamepad /
  mouse are listed in the log (the MFD can only send keyboard keys; give them a keyboard key too).
- **Game default keys for Star Citizen 4.10.2** (starcitizenhelp.com list, checked against the MD-2
  live test; the starcitizen.tools page is older): flight ready **RALT+R**, eject RALT+Y, night vision
  RALT+L, G reset RALT+C, docking RALT+N, transform LALT+K, master mode B (held), gimbal G, decoy H,
  noise J, target all 7 / hostile 5 / sub-target R, pin LALT+1, hail 9, ping Tab, mining / salvage M,
  scan V, flashlight T, visor LALT+X.
- **Configurator → Game keys → "Add MFD keys to the game…"**: buttons whose action has no keyboard key
  in the game get one in the game's `actionmaps.xml`, only for the rows you tick. Suggested keys are
  Right Ctrl + letter / digit (the game binds nothing on Right Ctrl), and you can change each one.
  A key is refused while it clashes with the game's defaults, your profile, the MFD settings or another
  ticked row. Nothing else in the file changes (HOTAS binds stay, a HOTAS-bound action gets the
  keyboard key beside its button; saved profiles are left alone). The file is backed up first
  (`actionmaps.xml.mfd2-backup-…`, **Restore the last backup** puts it back), the game must be closed,
  and the result is read back before it is written.
- **Default pages reorganised** (all eight manufacturer layouts):
  - **FLIGHT** (non-combat flight): speed, boost, limiter, cruise, G; gear, VTOL, lights, LAMP (light
    amplification), coupled, flight ready; ESP, G-safe, proximity, gravity compensation, ATC,
    docking; altitude, AGL, V/S, fuel, landed, G reset; scan and targeting; warning-light row.
  - **COMBAT**: wireframe with shield / hit side, NAV/SCM, weapon group, weapons, gimbals, missile
    mode, LAMP, precision lines, lag / fading / single pips, staggered fire, eject, shields, hull, hit
    side, decoys, noise, shots, scan and targeting, warning-light row.
  - **SYSTEMS**: power and systems monitoring, transform, advanced HUD and the HUD options, operator
    modes (flight, guns, mining, salvage, scan, refuel, quantum), remote turret.
  - **NAV**: heading, quantum fuel, quantum, starmap, mobiGlas, hail, air density, local gravity.
  - **VITALS** (on foot): health, O₂, credits, food, water, heart rate, body / outside temperature,
    air, radiation, EVA, flashlight, visor.
  - No function on two pages, except the warning lights, LAMP, scan and targeting (asked for on both
    FLIGHT and COMBAT); `tools/gen_layouts.py` checks this.
  - **The page control never moves**: every page of a layout uses the manufacturer's frame (APPS,
    page control, danger tray) in the same cells; the frame differs per manufacturer.
  - Existing settings keep their layouts on update: `sc-mfd2 init --layouts` takes the new ones
    (built-in layouts only; your own layouts, keys and screens stay; backup mfd2.json.bak).
- **Boost is held while your finger is on the key** (MD-15): it sent a 60 ms tap, so boost only
  pulsed. Now Left Shift goes down on touch and up on release; a lost screen or deck lets go of it.
- **Co-pilot and operator seats count as seated** (MD-16): those seats can report no pilot role, so
  vehicle keys could show NOT SEATED; the game telemetry's "seated" now counts too.
- **Decimal point easy to see in big readouts**: the point sits centred in its own space with room on
  both sides (it was pulled into the digit before it, so "1.0g" looked like "1 0g").
- New functions: operator modes (flight, guns, quantum, refuel; keys suggested in "Add MFD keys to the
  game"), and state lights for game options that have no keybind: precision lines, lag / fading /
  single pips, staggered fire, magnified symbology, advanced HUD SCM / NAV / labels, space brake
  boost, boost disables G-safe.

## Unreleased — built-in touch keyboard, APPS on every page
- Configurator **▶ Test presses**: clicks press the keys like a finger on the MFD (pages, APPS
  drawer, keyboard, calculator, hold rings); a key with states shows its next state as if the game
  had answered (MODE SCM → STEALTH → NAV …), so every look can be checked; the status line says what
  would be sent (nothing is). **Demo telemetry** can be switched off: values hold still.
  **reset states** returns to the telemetry.
- Configurator: dragging a key onto another **swaps** them when the other fits in the old place;
  otherwise the covered keys go to the new **pieces board** under the preview (saved with the page
  as `parked`, ignored by the MFD) and can be dragged back; **⇩ Park** in the inspector.
- Configurator: **resizing grows into the free cells** (right / below first, then left / above) and
  says when there is not room for the whole size (it used to fall back to the old size silently).
- `docs/CONFIGURATOR_TUTORIAL.md` (also in the add-on package).
- **On-screen keyboard built in**: first entry of the apps drawer (and a library key "On-screen
  keyboard"). Drawn by the MFD over the bottom six rows of its own screen, so it only appears on the
  touch screen; types through the MFD's existing virtual keyboard (no new input device, game keeps
  focus); F1–F12 row; capital labels with the shifted character small, as on a real keyboard;
  ⇧ SHIFT lights for the next key, a double tap = ⇪ CAPS LOCK (stays lit); refused with a note on
  grids smaller than 13 × 6; decks
  keep showing the page. The 0.2.0 drawer entries for wvkbd / osk.exe are dropped when unchanged
  (wvkbd fails on COSMIC with "Invalid binding of wl_compositor version 6" and cannot choose a screen).
- Keyboard: **CTRL** and **ALT** one-shot keys (lit for the next key, combine with shift).
- **Calculator built in** (second drawer entry, library key "Calculator"): drawn on the touch screen
  like the keyboard; precedence, brackets, x^2, x^y, √, %, ±, π, ANS, live result preview;
  **TYPE** types the result into the focused window. The 0.2.0 qalculate-gtk / calc.exe drawer
  entries are dropped when unchanged.
- **APPS in the top-left cell of every page of every built-in layout** (was missing on all Aegis,
  Drake, Origin and Crusader pages and on every FLIGHT page). The drawer's ◂ MFD key is in the same
  cell. Nominal and Drake pages now carry their page strip on the top row like the other makers;
  tab strips are at least one cell per page (RSI FLIGHT had a page with no tab). New layouts and new
  pages in the configurator start with APPS + the page control. `tools/gen_layouts.py` checks it.
- `sc-mfd2 init --layouts`: update only the built-in layouts in existing settings (keeps a .bak).
- Drawer apps: a program that closes within 10 s (or fails) has its exit code and the end of its
  error output written to the log (it used to say only "started").
- Drawers / keyboard: page items wholly under the panel are not redrawn while it is open, and the
  panel is drawn again only when it changes (it was redrawn with the whole page every frame).
- Docs: COSMIC touch-screen mapping (`map_to_output`); configurator texts no longer mention an
  edge swipe (not implemented on touch screens).

## 0.2.0 — configurator, boot screens, fonts, telemetry fallback (dev branch)
- **Configurator** (`sc-mfd2-config`): live preview drawn by the real renderer; drag functions from the
  library onto the grid, move, resize, nudge, delete; inspector for label, border, colour, line
  thickness, text size, label / number font, picture or GIF, turned text, deck span text; pages
  (add, rename, copy, reorder, delete) and trays; layout look (skin, fonts, accent, grid, page
  navigation); Stream Deck preview (Mini / Neo / MK.2 / XL); "Use for…" this ship / family /
  manufacturer / vehicle class. Function and logic editor with live values and readable errors;
  profiles with a try-it box and ship groups; screens and decks; hotkey / HOTAS learn; game keys
  with actionmaps.xml; drawer apps; boot screen; problems list. Saves atomically with a `.bak`;
  a running `sc-mfd2` applies saved settings within a second.
- **Telemetry sources**: local telemetry first, the motion bridge when LT is silent (per state rule
  and per value with `first(lt…, ev…)`); a small BR tag shows the stand-in. Keys with no live input
  and no way to send are greyed (OFFLINE); actions with no key show NO KEY and refuse presses.
- **Output**: the game's action API (Star Citizen 5.0 `TriggerGameAction`) is used when the game
  offers the action and LT is live; keys otherwise, and as the fallback when the game refuses.
  Only enabled when the descriptor set declares the calls — never guessed.
- **Vehicle classes** as in the motion profiles: Small 1–2, Medium 3–4, Large 5+ (game size,
  ev3 id43, ship DB until it arrives), Gravlev (ev3 id44 = 1 or LT type 3), Ground (ev18 or LT
  type 2), On Foot (incl. power suits), unknown vehicle = Medium. Profiles can target each class.
- **Boot screen** per manufacturer when you take a seat (original emblems, not the companies'
  logos; your own picture per manufacturer optional), also on decks; a touch skips it.
- **Fonts**: 15 bundled OFL fonts + your own TTF / OTF, per layout and per key (labels and numbers).
- **Skins** reworked: textures, vignette, glow, lit style and readout style per manufacturer;
  arrows and symbols always drawn cleanly; compact decimals in number fonts.
- Maker layouts fill the 13th column / 8th row; hot-reload of settings; `and` / `or` / `not` in logic.
- Screen choice: a surface's `output` can be the connector name **or part of the monitor's make / model**
  (stays right when connectors are renamed); the start log lists every screen with its make / model.
- Linux: a screen surface whose monitor is unplugged or turned off no longer leaves MFD2 running with
  no window (it looked hung at start). It waits for that monitor and shows the MFD when it is plugged
  in or turned on, also when it goes away while MFD2 runs.
- Tap port **61705 → 61706**: 61705 is the bridge's YawVR output (its testing branch), and the bridge gives a
  port to the first tap file only, so MFD2 and YawVR together would have left YawVR without data. The installer
  moves the tap file and a `mfd2.json` that still has the old default 61705 (backup `mfd2.json.bak-port`).

## 0.1.0 — first preview
- Rust rewrite of SC MFD as a separate add-on (`mfd2`, tap 61705), runs next to MFD 0.4.
- Grid, function library (telemetry-backed only), expression logic, hold-to-confirm, danger tray.
- Ship → group → maker → size → fallback profile resolution; 8 maker layouts × 5 pages.
- Wayland layer-shell surface that never takes keyboard focus; Win32 no-activate window.
- Stream Deck pages packed by priority with legible spanning labels.
- Hotkey / HOTAS navigation read alongside the game; key output via uinput or SendInput.
- Standard crash/error logging; `check`, `bench`, `snapshot`, `learn`, `logs` commands.
- Add-on installer (plan / apply / remove) for the SC Motion control window.
