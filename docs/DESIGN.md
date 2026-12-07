# SC MFD2 design notes

## Crates
| Crate | Job |
|---|---|
| `mfd-core` | values, expression logic, telemetry store, function library, config, profiles, grid, deck packing, engine (pages, overlays, cursor, holds) — no I/O, fully unit-tested |
| `mfd-render` | tiny-skia + fontdue drawing: skins, frames, buttons, readouts, ship wireframe, lamps, nav; screen + deck renderers with change detection |
| `mfd-io` | bridge tap (UDP, loopback only), CIG local telemetry (gRPC via the bridge's descriptor set), key output (uinput / SendInput), hotkey + HOTAS input (evdev / Raw Input), app launcher |
| `mfd-surface` | Wayland layer-shell, Win32 no-activate window, Stream Deck |
| `mfd-app` | the `sc-mfd2` binary: run loop, check/init/snapshot/bench/learn/logs, crash logging, demo telemetry |

## Telemetry tiers
Every library function is tagged with where its value comes from:
STATE (on/off from telemetry), DISPLAY (number/text readout), ACTION (press-only key, no state in
telemetry), APPROX (≈, inferred — e.g. 4.x master mode from shield generators), FIVE (needs SC 5.0 LT).
Nothing the game does not report is shown as if it were known: no power pips, coolant, ammo, missile
count left, door state, target range. Unknown values stay unknown through the logic (`false and ? = false`,
`true and ? = ?`) and buttons show `—`.

## Two telemetry sources, and output
- Every key a function reads is classed LT (`lt.…`), bridge (`evN.idM`) or derived from either
  (`ship.class`, `role`, `count.shots` …). State rules list LT first; LT keys read as unknown once LT is
  silent for 3 s, so bridge rules take over. Values use `first(lt…, ev…)`.
- The view carries the source; `BR` marks the bridge standing in for LT.
- Greying: input dead + output possible → usable, NO DATA; input dead + no output → greyed OFFLINE;
  press-only with no output → greyed NO KEY / NO KEY OUT, and presses are refused (never sent blind).
- Output order: game API (`TriggerGameAction`, 5.0) when the game lists the action and LT is live →
  keypress (uinput / SendInput) → nothing. A refused API call presses the key instead. The API client
  is only enabled when the descriptor set declares `ListTriggerableActions` and `TriggerGameAction`;
  4.10 answers "unimplemented" and is rechecked every 30 s.

## Layout choice
ship class → group (variant family `MAKER_Model` or a user list) → vehicle type (Gravlev / Ground /
On Foot) → maker → size class (Small 1–2, Medium 3–4, Large 5+, the game's own size number; an
unidentified vehicle = Medium) → `nominal`. Same classes as the SimHub motion profiles.

## Grid
Cell pitch from the configured diagonal: ≈ 5/8″ (0.625″) per cell, 13 × 8 on a 10.1″ 1280 × 800 panel
(pitch 93 px, cell 86, gutter 7). On screens a spanning item uses the gutters; on a deck every key gets a
legible piece: split words, repeat the label, or rotate it.

## CPU budget
`sc-mfd2 bench` (1280 × 800 screen + Stream Deck XL, 97 bridge posts/s, 17 LT frames/s, 30 fps):
≈ 1.2–1.5 % of one core. What keeps it low: per-item signatures (only changed items redraw), readouts
throttled to 10 Hz (deck 5 Hz), partial frame patches to the compositor, no allocation per frame in the
hot path, input/telemetry on blocking threads (no polling).

## Security
- Bridge tap binds 127.0.0.1 and drops non-loopback datagrams; field ids and total keys are capped.
- Apps start without a shell; `..` refused in image paths; images ≤ 2 MB, dimensions checked from the
  header before decoding (decompression bombs), GIFs ≤ 120 frames and 2048 px canvas.
- Input devices are opened read-only and never grabbed; the own uinput device is ignored; pressed keys
  are never logged. Linux access is via logind `uaccess`, never the `input` group.
- Logs redact the home folder. Settings writes are atomic with a `.bak`.
