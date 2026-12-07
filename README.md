# SC MFD2 — Star Citizen multi-function displays (Rust)

Lore-style MFD pages for Star Citizen on a **USB touch screen, a second monitor, any Elgato Stream Deck**
(Mini … XL, Plus, Neo, keyboard decks) — on **Linux and Windows** with the same features.
It is an add-on for the SC Motion bridge: telemetry comes from the bridge tap (D-BOX stream) and from
CIG local telemetry (gRPC 127.0.0.1:2942) through the bridge's own descriptor set.

MFD2 runs **side by side** with SC MFD 0.4 until it reaches parity (MFD 0.4 tap 61704, MFD2 tap 61706; 61705 is the bridge's YawVR output).

## What it does

- 13 × 8 grid of ≈ 5/8″ cells, sized from the screen size you set (`surfaces[].diag_in`), buttons and
  readouts that span cells use the gutters on screens; on a Stream Deck a word that spans keys is
  split, repeated or rotated so every key stays legible.
- ~100 built-in functions, **only things that exist in telemetry** (STATE / DISPLAY / ACTION / ≈ APPROX
  / 5.0-only tiers). Logic is a small expression language (`and or not`, compare, `abs min max known`,
  unknown values stay unknown — never a fake value).
- Hold-to-confirm actions (self-destruct 3 s, eject 1 s, power off 1.5 s, doors unlock 0.8 s), danger tray.
- Pages per layout with configurable navigation: SC-style looping **arrows**, **tabs**, or a **drawer**;
  user page order, skip empty pages.
- Layout picked automatically by ship: **ship → group (variant family or your own list) → maker →
  size (S/M/L) → fallback**. Eight maker layouts ship by default (Aegis, Anvil, Drake, Origin, MISC,
  RSI, Crusader, nominal) built from the repository wireframes.
- Keyboard hotkeys / HOTAS buttons / hats: page next/prev, move a cursor, press, hold, open trays —
  read **alongside** the game (no grab, no focus change).
- **Never takes focus from Star Citizen**: Wayland layer-shell surface with no keyboard interactivity;
  Windows `WS_EX_NOACTIVATE` tool window. Display-only surfaces are click-through.
- Apps drawer (APPS, top-left on every page): a built-in on-screen keyboard drawn on the touch screen
  itself, plus your programs (calculator …) launched without a shell.
- Logging follows the MFD standard: running journal, crash/error log with plain-English
  "What happened", 5 kept, repeat count, home folder redacted.

## Configurator

**New here? Start with [docs/CONFIGURATOR_TUTORIAL.md](docs/CONFIGURATOR_TUTORIAL.md)** (placing,
swapping and resizing keys, the pieces board, testing presses and states, saving).

`sc-mfd2-config` (menu: **Star Citizen - MFD2 Configurator**) edits everything with a live preview that
uses the real renderer: drag functions onto the grid, resize, restyle (border, colour, fonts, pictures),
build your own functions and logic, choose layouts per ship / group / manufacturer / vehicle class, set up
screens, decks, hotkeys and HOTAS, game keys, drawer apps and the boot screen. Saving applies to a running
SC MFD2 within a second.

## Telemetry: two sources

Local telemetry (LT, gRPC) is used first; when it is silent for 3 s the motion bridge stands in wherever it
has the same information (a small **BR** tag shows it). A key with no live input that can still send works
normally (sub label NO DATA); a key that can neither read nor send is greyed out (OFFLINE); an action with no
key shows NO KEY. Presses use the game's action API when the game offers it (Star Citizen 5.0) and LT is
live, keypresses otherwise.

## Commands

```
sc-mfd2 run [--demo] [--dry-keys] [--no-lt] [--no-deck] [--no-screen] [--config FILE]
sc-mfd2 check        settings, outputs, permissions, telemetry files
sc-mfd2 init [--reset]
sc-mfd2 snapshot DIR PNG of every layout page and a Stream Deck XL page
sc-mfd2 bench        CPU use with demo telemetry (headless)
sc-mfd2 learn        names of keys / buttons / hats you press (for bindings)
sc-mfd2 logs [show N | folder]
```

## Install

Through the SC Motion control window (add-on **mfd2**), or by hand — see [docs/INSTALL.md](docs/INSTALL.md).

## Status (0.2.0, dev branch)

| Part | State |
|---|---|
| Core engine, library, profiles, layouts | done, 39 tests |
| Renderer (screen + deck), skins | done |
| Bridge tap, LT reader, key output, hotkey/HOTAS input | done (Linux verified; Windows compiles in CI) |
| Wayland layer-shell surface | verified under Sway (wlroots); COSMIC uses the same protocol |
| Windows surface / Raw Input / SendInput | written, **not yet run on Windows** |
| Stream Deck | written against elgato-streamdeck 0.14, needs hardware test |
| Configurator | done; drag / move / resize / save covered by a headless UI test |
| Boot screens, fonts, skins | done |
| LT → bridge fallback, greying, game API output | done; API path needs Star Citizen 5.0 to test live |

## License

GPL-3.0-only (the ship database and wireframes come from SC MFD, GPL-3.0).
Fonts: DejaVu (`assets/fonts/DEJAVU-LICENSE.txt`) and 14 SIL OFL fonts from Google Fonts
(`assets/fonts/OFL-FONTS.txt`).
