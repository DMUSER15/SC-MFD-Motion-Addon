# Installing SC MFD2

## With the SC Motion control window (recommended)
Add-ons → **mfd2** → Install. The installer (`install/sc_mfd2_install.py`, stdlib only) prints a plan first,
then: copies the binary for your platform, writes default settings (`sc-mfd2 init`, existing settings are
kept), copies the ship database and wireframes, registers the tap file `taps.d/mfd2.json` (port 61706) and
adds menu entries (Linux `.desktop`, Windows Start-menu shortcuts). **Remove** takes all of that away but
keeps your settings and logs.

By hand: `python3 install/sc_mfd2_install.py plan | apply | remove`
(output ends with `RESULT <cmd>: n TODO, m CHANGED`).

## Configurator
`sc-mfd2-config` is installed next to `sc-mfd2` with its own menu entry. It is an ordinary window (it
takes focus; use it outside the game). On Linux it needs a Wayland or X11 desktop with OpenGL.

## Where things live
| | Linux | Windows |
|---|---|---|
| Settings | `~/.config/sc-mfd2/mfd2.json` (+ `.bak`) | `%APPDATA%\sc-mfd2\mfd2.json` |
| Logs | `~/.local/state/sc-mfd2/logs` | `%LOCALAPPDATA%\sc-mfd2\logs` |
| Tap file | `~/.config/sc-motion/taps.d/mfd2.json` | `%APPDATA%\sc-motion\taps.d\mfd2.json` |

`SC_MFD2_LOG_DIR` overrides the log folder.

## Linux device access (one time, run yourself)
MFD2 uses systemd-logind **uaccess** — only the person sitting at the computer gets access. It never asks
you to join the `input` group (that lets every program read every keyboard).

Stream Deck:
```
printf '%s\n' 'SUBSYSTEMS=="usb", ATTRS{idVendor}=="0fd9", TAG+="uaccess"' \
  'KERNEL=="hidraw*", ATTRS{idVendor}=="0fd9", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/70-sc-mfd-streamdeck.rules
sudo udevadm control --reload-rules && sudo udevadm trigger
```
This is the same file name SC MFD 0.4 uses, so one rule serves both. Only one program can drive a deck
at a time: close MFD 0.4 (or other Stream Deck software) before MFD2 takes the deck.

Key output (MFD2 presses Star Citizen keys) — opt in:
```
echo 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"' | sudo tee /etc/udev/rules.d/70-sc-mfd-uinput.rules
sudo udevadm control --reload-rules && sudo udevadm trigger
```

Keyboard hotkeys (only if you bind keyboard keys; HOTAS buttons/hats need nothing) — opt in:
```
echo 'SUBSYSTEM=="input", KERNEL=="event*", ENV{ID_INPUT_KEYBOARD}=="1", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/71-sc-mfd2-keyboard.rules
sudo udevadm control --reload-rules && sudo udevadm trigger
```
MFD2 reads input devices read-only, never grabs them, ignores its own virtual keyboard ("SC MFD2 keys"),
and never writes the keys you press to any log.

`sc-mfd2 check` tells you what is missing.

## Focus and the apps drawer
- Linux: the MFD is a wlr-layer-shell surface (COSMIC, KDE, Sway, Hyprland). It never receives keyboard
  focus; touches go to it without raising it over the game. GNOME has no layer-shell and is not supported.
- Windows: no-activate, topmost tool window; touches do not steal focus from the game.
- **APPS** (top-left cell on every page of the built-in layouts) opens the drawer down the left side;
  its ◂ MFD key sits in the same cell, so the same spot opens and closes it. The drawer hotkey
  (default Right Ctrl + Tab) does the same.
- **On-screen keyboard**: the first entry of the drawer (or put the "On-screen keyboard" key on a
  page). The MFD draws it over the bottom six rows of its own screen (F1–F12 row, digits, letters, space), so it only ever appears on the
  touch screen, never on another monitor. It types through SC MFD2's virtual keyboard ("SC MFD2 keys"),
  so the game keeps focus: open the game's chat, then type. ⇧ SHIFT lights up for the next key only;
  a double tap turns it into ⇪ CAPS LOCK (stays lit until tapped again). ◂ MFD (bottom-left), the APPS hotkey or a touch on the page above closes it.
  Labels are a US layout; the keys are key positions, so another keyboard layout types its own
  characters. Needs key output (see above) and a layout grid of at least 13 × 6 cells.
- **CTRL / ALT** on the keyboard work like ⇧ SHIFT: lit for the next key only (CTRL + ALT + F4
  sends LCTRL + LALT + F4); tap again to cancel.
- **Calculator**: the second entry of the drawer (or the "Calculator" key on a page), drawn over the
  same bottom rows. Normal precedence, brackets, x^2, x^y, √, %, ±, π and ANS (the last result); the
  small line shows the result while you type. **TYPE** types the result into the focused window
  (the game's chat or a quantity box) through the virtual keyboard. C keeps ANS.
- Other drawer apps are ordinary windows and *will* take focus when you type in them. Wayland does not
  let one program place another program's window, so a drawer app opens where your desktop puts it
  (COSMIC: the monitor with the mouse pointer), and on the touch screen it sits behind the MFD.
  A program that closes within 10 s has its error output written to the MFD log.
- 0.2.0's drawer entries for `wvkbd` / `osk.exe` and `qalculate-gtk` / `calc.exe` are removed when they are
  still the old defaults (the keyboard and calculator are built in now):
  wvkbd does not start on COSMIC (it asks for `wl_compositor` version 6 → "Invalid binding" and quits)
  and it cannot be told which screen to use.

### COSMIC: make the touch screen answer
COSMIC sends a touch screen's input to the monitor named for it in
`~/.config/cosmic/com.system76.CosmicComp/v1/input_devices`; with no entry it uses a laptop's built-in
panel, and on a desktop the touches are dropped. Find the device name with
`grep '^N: Name=' /proc/bus/input/devices` and the connector in the MFD's start log (`screens: …`), then
(if that file does not exist yet — otherwise add the entry to it):
```
{
    "Silicon Integrated System Co. SiS HID Touch Controller": (
        state: Enabled,
        map_to_output: Some("HDMI-A-1"),
    ),
}
```
COSMIC applies it without a logout.

### Updating the layouts in your settings
Your settings file keeps the layouts it was written with. `sc-mfd2 init --layouts` replaces only the
built-in layouts (nominal, aegis, anvil, drake, origin, misc, rsi, crusader) with this version's,
removes the old keyboard drawer entries, and keeps everything else (screens, decks, hotkeys, key binds,
your own layouts and profiles). The previous file is kept as `mfd2.json.bak`.

## Which screen
Each screen surface in `mfd2.json` (or the configurator's Screens & decks page) has an `output`:
- empty: the smallest screen;
- a connector name, e.g. `HDMI-A-1`;
- or part of the monitor's make / model, e.g. `touch` or the model number. This keeps the MFD on that
  monitor when connector names change (other cable or port, screens switched on and off).
`sc-mfd2 run` logs every screen with its make / model on start: `screens: DP-1 (Dell Inc. AW3821DW), …`.
When the setting matches no screen (unplugged, turned off, or a wrong name), MFD2 logs why and **waits**
for that screen: it appears as soon as the screen is plugged in or turned on (never on a wrong screen).
A screen that is turned off or unplugged while MFD2 runs comes back the same way. Linux; on Windows
the monitor is still chosen once at start.
Windows: connector / monitor names only for now.

## Running next to MFD 0.4
Different ports (61704 / 61706), different settings and log folders. Do not give both the same Stream Deck
or the same touch-screen output.
