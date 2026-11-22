#!/usr/bin/env python3
"""SC MFD installer (add-on hook, contract v1 section 4).

  python3 install/sc_mfd_install.py plan      read-only: what is done and what apply would do
  python3 install/sc_mfd_install.py apply     create your configuration (never overwrites), the menu
                                              entries and, if the bridge supports it, the tap file
  python3 install/sc_mfd_install.py remove    remove the menu entries and the tap file (configuration kept)

The bridge installer runs these commands from this folder (addon.json); they also run on their own.
Last output line: "RESULT <command>: <n> TODO, <m> CHANGED". Never runs sudo, never installs packages,
writes only to the MFD's config folder, the bridge's taps.d folder (one file, mfd.json) and your menu.
"""
import importlib
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from scmfd import DEFAULT_PORT, bridge, fielddb, paths  # noqa: E402

ENTRY = os.path.join(ROOT, "sc_mfd.py")
START = os.path.join(ROOT, "sc_mfd_start.py")
WIN = paths.WIN
# Only the person logged in at the screen gets the virtual keyboard and the Stream Deck (systemd-logind
# "uaccess"); no group change, no re-login. The input group would let every program read every keyboard.
UDEV_FILE = "/etc/udev/rules.d/70-sc-mfd.rules"        # 0.4.7 and older: both rules in one file
UDEV_DECK_FILE = "/etc/udev/rules.d/70-sc-mfd-streamdeck.rules"
UDEV_KEYS_FILE = "/etc/udev/rules.d/70-sc-mfd-uinput.rules"
UDEV_KEYS_RULE = 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"'
UDEV_DECK_RULES = ('SUBSYSTEMS=="usb", ATTRS{idVendor}=="0fd9", TAG+="uaccess"',
                   'KERNEL=="hidraw*", ATTRS{idVendor}=="0fd9", TAG+="uaccess"')
UDEV_RULES = (UDEV_KEYS_RULE,) + UDEV_DECK_RULES
MODULES = (("PIL", "Pillow", "python-pillow", "required"),
           ("PySide6", "PySide6", "pyside6", "touch screen / monitor windows and the configurator"),
           ("StreamDeck", "streamdeck", None, "Stream Deck surface (optional; pip only)"),
           ("evdev", "evdev", "python-evdev", "key presses on Linux (virtual keyboard)"))


def python_for(gui=False):
    """The interpreter that runs this installer (not whatever 'python3' is first in PATH)."""
    exe = sys.executable
    if WIN and gui:
        w = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.path.isfile(w):
            return w
    return exe


def menu_dir():
    if WIN:
        return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Microsoft", "Windows", "Start Menu", "Programs")
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share"), "applications")


def desktop_arg(arg):
    """One Exec argument (freedesktop Desktop Entry spec: quoting, then string escaping)."""
    if re.fullmatch(r"[A-Za-z0-9_@+=:,./-]+", arg):
        return arg
    quoted = '"%s"' % arg.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return quoted.replace("%", "%%").replace("\\", "\\\\")


def desktop_exec(args):
    return " ".join(desktop_arg(a) for a in args)


def cmd_arg(arg):
    return '"%s"' % arg.replace('"', '""').replace("%", "%%")


WIN_TITLES = ("Start StarCitizen - Motion + MFD", "Star Citizen - MFD", "Star Citizen - MFD Configurator",
              "Star Citizen - MFD Error Logs")


def launch_dir():
    """Windows: the .cmd launchers live here; the Start menu holds shortcuts (.lnk) to them (bug fix L4)."""
    return os.path.join(paths.config_dir(), "launchers")


def legacy_menu_cmds():
    """Start-menu .cmd entries written by 0.4.7 and older (Windows 11 may not list them under All apps)."""
    return [os.path.join(menu_dir(), t + ".cmd") for t in WIN_TITLES]


def win_shortcuts():
    """-> [{"lnk", "target", "args", "workdir", "description"}] for the Start menu (Windows).
    The motion launcher needs a console (it asks to press Enter): its shortcut opens its .cmd launcher.
    The MFD, the configurator and the log window start pythonw.exe directly (no console flash)."""
    logs = paths.log_dir()
    out = [{"lnk": os.path.join(menu_dir(), WIN_TITLES[0] + ".lnk"),
            "target": os.path.join(launch_dir(), WIN_TITLES[0] + ".cmd"), "args": "",
            "workdir": os.path.expanduser("~"),
            "description": "The motion launcher with the MFD: capture server, bridge, SimHub, MFD, then the RSI Launcher"}]
    for title, arg in ((WIN_TITLES[1], ["run", "--log", os.path.join(logs, "mfd.log")]), (WIN_TITLES[2], ["edit"]),
                       (WIN_TITLES[3], ["logs", "window"])):
        out.append({"lnk": os.path.join(menu_dir(), title + ".lnk"), "target": python_for(gui=True),
                    "args": subprocess.list2cmdline([ENTRY] + arg), "workdir": ROOT,
                    "description": "Multi-function display fed by the SC motion bridge"})
    return out


def _ps_quote(text):
    return "'" + str(text).replace("'", "''") + "'"


def shortcut_script(shortcuts):
    """PowerShell that creates the .lnk files (WScript.Shell, part of every Windows)."""
    lines = ["$ErrorActionPreference = 'Stop'", "$ws = New-Object -ComObject WScript.Shell"]
    for sc in shortcuts:
        lines += ["$s = $ws.CreateShortcut(%s)" % _ps_quote(sc["lnk"]),
                  "$s.TargetPath = %s" % _ps_quote(sc["target"]),
                  "$s.Arguments = %s" % _ps_quote(sc["args"]),
                  "$s.WorkingDirectory = %s" % _ps_quote(sc["workdir"]),
                  "$s.Description = %s" % _ps_quote(sc["description"]),
                  "$s.Save()"]
    return "\r\n".join(lines) + "\r\n"


def make_shortcuts(shortcuts, run=subprocess.run):
    """-> '' or the problem. The script is written with a BOM so that Windows PowerShell 5.1 reads
    non-ASCII paths (a user name with an umlaut) correctly."""
    os.makedirs(launch_dir(), exist_ok=True)
    script = os.path.join(launch_dir(), "make_shortcuts.ps1")
    with open(script, "w", encoding="utf-8-sig", newline="") as fh:
        fh.write(shortcut_script(shortcuts))
    try:
        r = run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script],
                capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return "PowerShell could not be started (%s)" % exc
    if r.returncode != 0:
        return "PowerShell: %s" % ((r.stderr or r.stdout or "").strip().splitlines() or ["exit %d" % r.returncode])[-1]
    missing = [sc["lnk"] for sc in shortcuts if not os.path.exists(sc["lnk"])]
    return ("not created: " + ", ".join(missing)) if missing else ""


def menu_entries():
    """-> {file path: content}  (Windows: the .cmd launchers in launch_dir(); the Start menu gets shortcuts)"""
    out = {}
    home = os.path.expanduser("~")
    logs = paths.log_dir()
    if WIN:
        head = "@echo off\r\nchcp 65001 >nul\r\n"
        out[os.path.join(launch_dir(), WIN_TITLES[0] + ".cmd")] = (
            head + "set SC_START_HOLD=1\r\n%s %s %%*\r\n" % (cmd_arg(python_for()), cmd_arg(START)))
        for title, arg in (("Star Citizen - MFD", ["run", "--log", os.path.join(logs, "mfd.log")]), ("Star Citizen - MFD Configurator", ["edit"]),
                           ("Star Citizen - MFD Error Logs", ["logs", "window"])):
            out[os.path.join(launch_dir(), title + ".cmd")] = head + 'start "" %s %s %s\r\n' % (
                cmd_arg(python_for(gui=True)), cmd_arg(ENTRY), " ".join(cmd_arg(a) for a in arg))
        return out
    out[os.path.join(menu_dir(), "sc-start-motion-mfd.desktop")] = (
        "[Desktop Entry]\nType=Application\nVersion=1.0\nName=Start StarCitizen - Motion + MFD\n"
        "Comment=The motion launcher with the MFD: capture server, bridge, SimHub, MFD, then the RSI Launcher\n"
        "Exec=%s\nPath=%s\nTerminal=true\nIcon=rsi-launcher\nCategories=Game;\n"
        % (desktop_exec(["env", "SC_START_HOLD=1", python_for(), START]), home))
    for stem, title, arg in (("sc-mfd", "Star Citizen - MFD", ["run", "--log", os.path.join(logs, "mfd.log")]),
                             ("sc-mfd-config", "Star Citizen - MFD Configurator", ["edit"]),
                             ("sc-mfd-logs", "Star Citizen - MFD Error Logs", ["logs", "window"])):
        out[os.path.join(menu_dir(), stem + ".desktop")] = (
            "[Desktop Entry]\nType=Application\nVersion=1.0\nName=%s\nComment=Multi-function display fed by the SC motion bridge\n"
            "Exec=%s\nTerminal=false\nCategories=Game;Utility;\n" % (title, desktop_exec([python_for()] + [ENTRY] + arg)))
    return out


def _read(path):
    try:
        with open(path, "r", encoding="utf-8", newline="") as fh:
            return fh.read()
    except OSError:
        return None


def module_steps():
    steps, missing = [], []
    for mod, pip, pacman, why in MODULES:
        if mod == "evdev" and WIN:
            continue
        try:
            importlib.import_module(mod)
            steps.append(("DONE", "python module " + pip, why))
        except ImportError:
            missing.append((pip, pacman))
            steps.append(("TODO" if mod == "PIL" else "INFO", "python module " + pip, "missing: " + why))
    if missing:
        if WIN:
            how = "py -3 -m pip install --user " + " ".join(p for p, _ in missing)
        else:
            pac = [m for _p, m in missing if m]
            pip = [p for p, m in missing if not m]
            how = "; ".join(x for x in ((("sudo pacman -S --needed " + " ".join(pac)) if pac else ""),
                                       (("pip install --user --break-system-packages " + " ".join(pip)) if pip else "")) if x)
        steps.append(("INFO", "install them with", how))
    return steps


def bridge_steps():
    where = bridge.locate()
    try:
        _db, info, problems = fielddb.load(where)
    except fielddb.DbError as exc:
        return [("TODO", "field database", str(exc))], None, where
    steps = []
    if where["repo"] or where["install"]:
        steps.append(("DONE", "SC motion bridge", "%s (%s)" % (where["repo"] or where["install"], where["how"])))
    else:
        steps.append(("INFO", "SC motion bridge", "not found: demo and replay work, live data needs the bridge "
                      "(install it, or set SC_BRIDGE_DIR)"))
    steps.append(("DONE", "field database", "%s %s (%s)" % (info["origin"], info["db_version"], info["path"])))
    for p in problems:
        steps.append(("INFO", "field database", p))
    steps.append(("INFO", "telemetry mode", "taps: the bridge sends the MFD a copy" if info["mode"] == "taps" else
                  "compat: start with \"Start StarCitizen - Motion + MFD\" (MFD tee) until the bridge supports taps"))
    return steps, info, where


def config_port():
    try:
        with open(paths.layout_file(), encoding="utf-8-sig") as fh:
            return int(json.load(fh).get("port", DEFAULT_PORT))
    except (OSError, ValueError, TypeError, AttributeError):
        return DEFAULT_PORT


def wanted_tap():
    return bridge.tap_record(config_port(), ["{python}", "-u", ENTRY, "run"])


def tap_steps(info, apply=False):
    path = bridge.tap_file()
    if not info or info["mode"] != "taps":
        return [("INFO", "tap file", "not used: this bridge has no taps yet (compat mode)")]
    want = json.dumps(wanted_tap(), indent=1) + "\n"
    err = bridge.port_problem(config_port(), {"taps": info.get("taps")})
    if err:
        return [("TODO", "tap file", "MFD port: %s (change it in the configurator)" % err)]
    if _read(path) == want:
        return [("DONE", "tap file", path)]
    if not apply:
        return [("TODO", "tap file", path + " (the bridge sends the MFD its copy on port %d)" % config_port())]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(want)
    return [("CHANGED", "tap file", path)]


def udev_present():
    for d in ("/etc/udev/rules.d", "/usr/lib/udev/rules.d", "/lib/udev/rules.d"):
        try:
            for name in os.listdir(d):
                text = _read(os.path.join(d, name)) or ""
                if "0fd9" in text.lower() and "uaccess" in text:
                    return True
        except OSError:
            continue
    return False


UINPUT_NOTE = ("with /dev/uinput open to you, every program you run can type into any window (also a terminal), "
               "not only the MFD. Only add this rule if you use MFD buttons that send keys; without it the MFD "
               "shows KEYS OFF and still displays telemetry (to undo: sudo rm %s, or remove the uinput line from "
               "%s if you made that file with 0.4.7 or older)." % (UDEV_KEYS_FILE, UDEV_FILE))


def _udev_how(rules, path, what):
    return ("%s - run once (yourself):\n      printf '%%s\\n' %s | sudo tee %s\n"
            "      sudo udevadm control --reload-rules && sudo udevadm trigger"
            % (what, " ".join("'%s'" % r for r in rules), path))


def access_steps():
    """The Stream Deck rule and the key-output (uinput) rule are separate (S2 in 0.4.8): key output is
    opt-in. Both use systemd-logind "uaccess" (the person at the screen only)."""
    if WIN:
        return []
    keys_how = _udev_how((UDEV_KEYS_RULE,), UDEV_KEYS_FILE, "ONLY if MFD buttons should press keys (opt-in)")
    deck_how = _udev_how(UDEV_DECK_RULES, UDEV_DECK_FILE, "Stream Deck") + "\n    then unplug / replug the Stream Deck."
    steps = []
    if os.access("/dev/uinput", os.W_OK):
        steps.append(("DONE", "key output", "/dev/uinput is writable"))
        steps.append(("INFO", "key output security", UINPUT_NOTE))
    else:
        steps.append(("INFO", "key output", "no write access to /dev/uinput: buttons do not send keys (KEYS OFF). "
                      + keys_how + "\n    Note: " + UINPUT_NOTE))
    if udev_present():
        steps.append(("DONE", "Stream Deck access", "a udev rule for vendor 0fd9 is present"))
    else:
        steps.append(("INFO", "Stream Deck access", "no udev rule for Stream Decks (vendor 0fd9) found; " + deck_how))
    return steps


def config_steps(apply=False):
    steps = []
    legacy = paths.legacy_dir()
    for dst, old, default in ((paths.layout_file(), os.path.join(legacy, "mfd.json"), paths.default_layout_file()),
                              (paths.items_file(), os.path.join(legacy, "mfd_fields.json"), paths.default_items_file())):
        name = "config " + os.path.basename(dst)
        if os.path.exists(dst):
            steps.append(("DONE", name, "kept: " + dst))
            if dst == paths.layout_file():
                steps += new_default_steps(dst, apply)
            continue
        src = old if os.path.exists(old) else default
        if not apply:
            steps.append(("TODO", name, "%s (will be created from %s)" % (dst, "your mfd-2 file" if src == old else "the defaults")))
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
        steps.append(("CHANGED", name, "created: %s (from %s)" % (dst, src)))
    return steps


def new_default_steps(path, apply=False):
    """Layouts / views / settings added to the defaults since your mfd.json was made (never changes yours)."""
    from scmfd import config as cfg
    try:
        user = cfg.load(path)
        added = cfg.add_new_defaults(user, cfg.load(paths.default_layout_file()))
    except (OSError, ValueError) as exc:
        return [("INFO", "config new defaults", "cannot read %s (%s): fix it first (sc_mfd.py check)" % (path, exc))]
    if not added:
        return [("DONE", "config new defaults", "your mfd.json has every default layout and view")]
    if not apply:
        return [("TODO", "config new defaults", "add " + ", ".join(added))]
    cfg.save(path, user)
    return [("CHANGED", "config new defaults", "added %s (previous file: mfd.json.bak)" % ", ".join(added))]


def ship_steps():
    from scmfd import config as cfg, ships
    try:
        conf = cfg.load(paths.layout_file()) if os.path.exists(paths.layout_file()) else {}
    except (OSError, ValueError):
        conf = {}
    path = ships.default_db_path(conf)
    if not os.path.exists(path):
        return [("INFO", "ship database", "none at %s and none came with this MFD release: ship views show guessed "
                 "outlines until the maintainer adds config/sc_mfd_shipdb.json" % path)]
    if path == ships.BUNDLED_DB_FILE:
        return [("DONE", "ship database", "the one that comes with the MFD (%s); `sc_mfd.py shipdb install` makes "
                 "your own copy for styles" % path)]
    try:
        db = ships.load_db(path)
    except ships.ShipDbError as exc:
        return [("INFO", "ship database", str(exc))]
    return [("DONE", "ship database", "%s (%d ships)" % (path, len(db["ships"])))]


def menu_steps(apply=False, run=subprocess.run):
    steps = []
    for path, content in menu_entries().items():
        same = _read(path) == content
        if not same and apply:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(content)
        what = ("launcher " if WIN else "menu entry ") + os.path.basename(path)
        steps.append(("DONE" if same else ("CHANGED" if apply else "TODO"), what, path))
    if WIN:
        steps += win_menu_steps(apply, run)
    return steps


def win_menu_steps(apply=False, run=subprocess.run):
    """Start-menu shortcuts (.lnk). If they cannot be made, the 0.4.7 .cmd entries are written instead."""
    shortcuts = win_shortcuts()
    want = json.dumps(shortcuts, indent=1, sort_keys=True)
    record = os.path.join(launch_dir(), "shortcuts.json")
    have = all(os.path.exists(sc["lnk"]) for sc in shortcuts) and _read(record) == want
    old = [p for p in legacy_menu_cmds() if os.path.exists(p)]
    if have and not old:
        return [("DONE", "Start menu shortcuts", ", ".join(os.path.basename(sc["lnk"]) for sc in shortcuts))]
    if not apply:
        return [("TODO", "Start menu shortcuts", "%d .lnk in %s%s" % (len(shortcuts), menu_dir(),
                 ("; replaces the old .cmd entries" if old else "")))]
    problem = make_shortcuts(shortcuts, run)
    if problem:
        for path, content in menu_entries().items():        # fall back to the .cmd entries of 0.4.7
            dst = os.path.join(menu_dir(), os.path.basename(path))
            with open(dst, "w", encoding="utf-8", newline="") as fh:
                fh.write(content)
        return [("INFO", "Start menu shortcuts", "could not make .lnk shortcuts (%s); .cmd entries written instead" % problem)]
    with open(record, "w", encoding="utf-8") as fh:
        fh.write(want)
    for path in old:
        try:
            os.remove(path)
        except OSError:
            pass
    return [("CHANGED", "Start menu shortcuts", "%d .lnk in %s%s" % (len(shortcuts), menu_dir(),
             ("; old .cmd entries removed" if old else "")))]


def log_steps():
    return [("INFO", "crash and error logs", "%s (the 5 newest runs with a problem; sc_mfd.py logs)" % paths.crash_dir())]


def plan():
    b, info, _where = bridge_steps()
    return module_steps() + b + config_steps() + ship_steps() + tap_steps(info) + menu_steps() + access_steps() + log_steps()


def apply():
    b, info, _where = bridge_steps()
    steps = module_steps() + b + config_steps(apply=True) + ship_steps()
    return steps + tap_steps(info, apply=True) + menu_steps(apply=True) + access_steps() + log_steps()


def remove():
    steps = []
    extra = ([sc["lnk"] for sc in win_shortcuts()] + legacy_menu_cmds()
             + [os.path.join(launch_dir(), n) for n in ("shortcuts.json", "make_shortcuts.ps1")]) if WIN else []
    for path in list(menu_entries()) + extra:
        if os.path.exists(path):
            os.remove(path)
            steps.append(("CHANGED", "menu entry " + os.path.basename(path), "removed: " + path))
        else:
            steps.append(("DONE", "menu entry " + os.path.basename(path), "not present"))
    tap = bridge.tap_file()
    rec = bridge._read_json(tap) if os.path.exists(tap) else None
    if isinstance(rec, dict) and rec.get("name") == bridge.TAP_NAME:
        os.remove(tap)
        steps.append(("CHANGED", "tap file", "removed: " + tap))
    else:
        steps.append(("DONE", "tap file", "not present"))
    steps.append(("INFO", "config", "kept: %s (mfd.json, mfd_items.json, sc_mfd_shipdb.json)" % paths.config_dir()))
    steps.append(("INFO", "crash and error logs", "kept: %s" % paths.crash_dir()))
    return steps


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or argv[0] not in ("plan", "apply", "remove"):
        print(__doc__)
        return 2
    steps = {"plan": plan, "apply": apply, "remove": remove}[argv[0]]()
    for status, name, detail in steps:
        print("%-8s %-34s %s" % (status, name, detail))
    todo = sum(1 for s in steps if s[0] == "TODO")
    print("RESULT %s: %d TODO, %d CHANGED" % (argv[0], todo, sum(1 for s in steps if s[0] == "CHANGED")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
