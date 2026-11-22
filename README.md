# SC-MFD-Motion-Addon

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-support-FFDD00?logo=buymeacoffee&logoColor=black)](https://www.buymeacoffee.com/dmuser15)

A multi-function display (MFD) for Star Citizen, an add-on for
[SC-Motion-Haptic-Bridge](https://github.com/DMUSER15/SC-Motion-Haptic-Bridge). Buttons around a
central display on a **Stream Deck**, a **touch screen** or a **second monitor**, fed by the bridge's
telemetry: gear, VTOL, shields, hits, speed, G-load and every other field the bridge knows, plus a
wireframe view of the ship you are in. Buttons send keyboard shortcuts to the game. Nothing leaves your
PC: the MFD never goes online.

> **Alpha.** Early live tests on Linux (CachyOS / Arch). **Windows is not yet tested on a real PC:**
> use at your own risk and please report issues. The MFD only receives a copy of the telemetry; it
> never changes what the bridge sends to SimHub or your motion platform.

## What it does

- **Every telemetry field appears automatically:** read from the bridge's field database at each
  start. Show any of them as a number with its unit, or styled with your own pictures, picture
  sequences, animated GIFs or value-driven gauges.
- **Ship view:** the ship you fly as a 2D / 2.5D wireframe with gear, VTOL and weapon icons, shield-hit
  arcs by side and flashing alarms. A ship database of 300+ ships comes with every release.
- **Trays:** extra buttons that slide over the display on small decks (3 x 5 layout by default).
- **Configurator:** a window to edit pages, buttons, items and surfaces, and a web page (works offline)
  for wireframe styles, colours and effects.
- **Crash and error logs** in plain English, the 5 newest problem runs kept.

## Requirements

| What | Needed for | Linux (CachyOS / Arch) | Windows |
|---|---|---|---|
| [SC-Motion-Haptic-Bridge](https://github.com/DMUSER15/SC-Motion-Haptic-Bridge) **0.2.0-alpha or newer** (installed and working) | the telemetry (add-on contract v1) | [install guide](https://github.com/DMUSER15/SC-Motion-Haptic-Bridge/blob/main/docs/INSTALL-LINUX.md) | [install guide](https://github.com/DMUSER15/SC-Motion-Haptic-Bridge/blob/main/docs/INSTALL-WINDOWS.md) |
| [Python](https://www.python.org/downloads/) 3.9 or newer | everything | comes with the system | the one the bridge installer uses (`py -3`) |
| [Pillow](https://pypi.org/project/pillow/) | **required**: drawing every button and display | `sudo pacman -S --needed python-pillow` | `py -3 -m pip install --user Pillow` |
| [PySide6](https://pypi.org/project/PySide6/) | touch-screen / monitor windows and the configurator | `sudo pacman -S --needed pyside6` | `py -3 -m pip install --user PySide6` |
| [python-elgato-streamdeck](https://github.com/abcminiuser/python-elgato-streamdeck) ([PyPI: streamdeck](https://pypi.org/project/streamdeck/)) | a Stream Deck | `pip install --user --break-system-packages streamdeck` | `py -3 -m pip install --user streamdeck` |
| [hidapi](https://github.com/libusb/hidapi) | a Stream Deck (USB access for the library above) | `sudo pacman -S --needed hidapi` | `hidapi.dll` from the [hidapi releases](https://github.com/libusb/hidapi/releases), same 32/64-bit as your Python, in a folder on `PATH` (next to `python.exe` works) ([library notes](https://python-elgato-streamdeck.readthedocs.io/en/stable/pages/backend_libusb_hidapi.html)) |
| [python-evdev](https://pypi.org/project/evdev/) | buttons that press keys (Linux virtual keyboard, uinput) | `sudo pacman -S --needed python-evdev` | not needed (Windows uses SendInput) |

Only Pillow is required: without a Stream Deck you can skip the Stream Deck lines, and without PySide6
the MFD runs on a Stream Deck only (no windows, no configurator window). The installer's `plan` step
checks all of them and prints the exact command for what is missing.

## Install with the control window (recommended)

The bridge's control window has an **MFD add-on** card with an **Install MFD** button next to the
configurator button (bridge releases after 0.2.1-alpha). It downloads the newest release of this
repository, checks every file against the release's `release.json` (sha256), shows what it found, and
runs the MFD's own installer. When a newer release is out, the button reads **Update MFD**. The version
before stays on disk for rollback.

- **Linux:** `python3 ~/SC-Motion-Haptic-Bridge/gui/sc_control.py`, then **Install MFD**.
- **Windows:** Start menu **Star Citizen Motion - Control window**, then **Install MFD**.

Then install the Python modules the installer lists (table above), and on Linux the udev rules (below).

## Install from a terminal

The bridge's add-on installer does the same as the button. It accepts the name `mfd` (newest release
from GitHub), a release archive, or a folder:

**Linux**
```
python3 ~/SC-Motion-Haptic-Bridge/setup/linux/sc_motion_install.py addon install mfd
python3 ~/SC-Motion-Haptic-Bridge/setup/linux/sc_motion_install.py addon list
```

**Windows** (in the folder of your bridge copy)
```
py -3 setup\windows\sc_install_win.py addon install mfd
py -3 setup\windows\sc_install_win.py addon list
```

To install a downloaded release archive instead, give its path in place of `mfd`
(`... addon install ~/Downloads/SC-MFD-Motion-Addon-0.4.10.tar.gz`). Check its sha256 against the one on
the release page first (`sha256sum FILE` on Linux, `certutil -hashfile FILE SHA256` on Windows).
`addon update mfd`, `addon rollback mfd` and `addon remove mfd` work the same way.

The installer adds the menu entries (Linux) or Start-menu shortcuts (Windows): **Start StarCitizen -
Motion + MFD**, **Star Citizen - MFD**, **Star Citizen - MFD Configurator** and **Star Citizen - MFD
Error Logs**. The bridge starts and stops the MFD together with motion.

## Linux: Stream Deck and key access (udev)

`plan` prints two udev rules, each in its own file. Both use `TAG+="uaccess"`: only the person at the
screen gets the device, with no group change and no re-login.

- `70-sc-mfd-streamdeck.rules`: lets the MFD open the Stream Deck. Unplug and replug the deck after
  adding it.
- `70-sc-mfd-uinput.rules`: **only if MFD buttons should press keys.** With `/dev/uinput` open to you,
  every program you run can type into any window, not only the MFD. Without this rule the MFD shows
  KEYS OFF and still displays the telemetry.

The installer never writes these files itself; it shows the commands (`sudo tee ...`, then
`sudo udevadm control --reload-rules && sudo udevadm trigger`).

## Try it without the game

From the installed MFD folder (`addon list` shows it; Linux
`~/.local/share/sc-motion/addons/mfd/<version>/`, Windows `%LOCALAPPDATA%\sc-motion\addons\mfd\<version>\`):
```
python3 sc_mfd.py run --demo --dry-keys      a demo flight, no keys pressed (Windows: py -3 ...)
python3 sc_mfd.py edit                       the configurator
python3 sc_mfd.py check                      checks your layout and items files
python3 sc_mfd.py logs                       crash and error logs
python3 sc_mfd.py shipdb                     which ship database is used
```
Demo and replay feed only the MFD. They never reach the bridge, SimHub or the rig.

## Ship database

`config/sc_mfd_shipdb.json` comes with every release; the MFD uses it until you have your own copy.
`python3 sc_mfd.py shipdb install` merges a newer bundled copy into yours and keeps your styles, effects,
locked edits and hand-made ships (a backup is made first). The database is generated by the maintainer
from public game data and published with a release; **the MFD and its users never query any website**,
so the data source is not overloaded by hundreds of copies.

## More

- User guide (layouts, items, pictures, Stream Deck models, touch screens, key actions):
  [docs/MFD.md](docs/MFD.md)
- How the MFD and the bridge talk (fields, ports, taps): [contract/CONTRACT.md](contract/CONTRACT.md)
- Changes: [CHANGELOG.md](CHANGELOG.md)
- Issues and questions: [GitHub issues](https://github.com/DMUSER15/SC-MFD-Motion-Addon/issues)

This is a free, unofficial hobby project, not affiliated with Cloud Imperium Games, Elgato or D-BOX.
Star Citizen is a trademark of Cloud Imperium Rights LLC.

License: GPL-3.0 (same as the bridge). The full source of this release is in this repository; the
private development repository adds only tests and the maintainer's tools.
