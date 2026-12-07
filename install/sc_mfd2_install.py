#!/usr/bin/env python3
"""SC MFD2 installer (add-on hook, contract v1 section 4). Standard library only.

  python3 install/sc_mfd2_install.py plan      read-only: what is done and what apply would do
  python3 install/sc_mfd2_install.py apply     settings (never overwritten), ship files, tap file, menu entries
  python3 install/sc_mfd2_install.py remove    remove the menu entries and the tap file (settings and logs kept)

The SC Motion control window runs these from this folder (addon.json); they also run on their own.
Last output line: "RESULT <command>: <n> TODO, <m> CHANGED". Never runs sudo, never installs packages,
writes only to the MFD2 settings folder, the bridge's taps.d folder (one file, mfd2.json) and your menu.
SC MFD 0.4 (add-on "mfd", port 61704) is left alone: both can be installed side by side.
"""
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIN = os.name == "nt"
NAME = "mfd2"
PORT = 61706          # 61704 = MFD 0.4, 61705 = the bridge's YawVR output
OLD_DEFAULT_PORTS = (61705,)   # MFD2 0.1 / 0.2 previews
TAP_PORTS = ((61704, 61708), (61720, 61739))
UDEV_DECK_FILE = "/etc/udev/rules.d/70-sc-mfd-streamdeck.rules"
UDEV_KEYS_FILE = "/etc/udev/rules.d/70-sc-mfd-uinput.rules"
UDEV_KBD_FILE = "/etc/udev/rules.d/71-sc-mfd2-keyboard.rules"
UDEV_KEYS_RULE = 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"'
UDEV_DECK_RULES = ('SUBSYSTEMS=="usb", ATTRS{idVendor}=="0fd9", TAG+="uaccess"',
                   'KERNEL=="hidraw*", ATTRS{idVendor}=="0fd9", TAG+="uaccess"')
UDEV_KBD_RULE = 'SUBSYSTEM=="input", KERNEL=="event*", ENV{ID_INPUT_KEYBOARD}=="1", TAG+="uaccess"'
# (menu file stem, title, arguments, in a terminal, program)
MENU = (("sc-mfd2", "Star Citizen - MFD2", ["run"], False, "sc-mfd2"),
        ("sc-mfd2-config", "Star Citizen - MFD2 Configurator", [], False, "sc-mfd2-config"),
        ("sc-mfd2-check", "Star Citizen - MFD2 Check", ["check"], True, "sc-mfd2"),
        ("sc-mfd2-logs", "Star Citizen - MFD2 Error Logs", ["logs"], True, "sc-mfd2"))


def home():
    return os.path.expanduser("~")


def config_dir():
    if WIN:
        return os.path.join(os.environ.get("APPDATA") or home(), "sc-mfd2")
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(home(), ".config"), "sc-mfd2")


def log_dir():
    if WIN:
        return os.path.join(os.environ.get("LOCALAPPDATA") or home(), "sc-mfd2", "logs")
    return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(home(), ".local", "state"), "sc-mfd2", "logs")


def bridge_config_dir():
    if WIN:
        return os.path.join(os.environ.get("APPDATA") or home(), "sc-motion")
    return os.path.join(home(), ".config", "sc-motion")


def tap_file():
    return os.path.join(bridge_config_dir(), "taps.d", NAME + ".json")


def binary(prog="sc-mfd2"):
    arch = platform.machine().lower()
    arch = {"amd64": "x86_64", "x64": "x86_64", "aarch64": "aarch64", "arm64": "aarch64"}.get(arch, arch)
    exe = prog + ".exe" if WIN else prog
    for p in (os.path.join(ROOT, "bin", ("windows-" if WIN else "linux-") + arch, exe),
              os.path.join(ROOT, "target", "release", exe)):
        if os.path.isfile(p):
            return p
    return None


def menu_dir():
    if WIN:
        return os.path.join(os.environ.get("APPDATA") or home(), "Microsoft", "Windows", "Start Menu", "Programs")
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(home(), ".local", "share"), "applications")


def _read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return None


def desktop_arg(arg):
    """One Exec argument (freedesktop Desktop Entry spec: quoting, then string escaping)."""
    if arg and all(c.isalnum() or c in "-_./=:,+@" for c in arg):
        return arg
    q = '"' + "".join("\\" + c if c in '"`$\\' else c for c in arg) + '"'
    return q.replace("\\", "\\\\").replace("%", "%%")


def binary_steps():
    b = binary()
    if not b:
        return [("TODO", "program", "no SC MFD2 program for this system in %s/bin (download the release for %s)" % (ROOT, platform.system()))], None
    if not WIN and not os.access(b, os.X_OK):
        try:
            os.chmod(b, 0o755)
        except OSError as exc:
            return [("TODO", "program", "%s is not executable: %s" % (b, exc))], None
    try:
        r = subprocess.run([b, "version"], capture_output=True, text=True, timeout=20)
        ver = (r.stdout or "").strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return [("TODO", "program", "%s does not start: %s" % (b, exc))], None
    steps = [("DONE", "program", "%s (%s)" % (b, ver or "unknown version"))]
    cfg = binary("sc-mfd2-config")
    if cfg and not WIN and not os.access(cfg, os.X_OK):
        try:
            os.chmod(cfg, 0o755)
        except OSError:
            pass
    steps.append(("DONE", "configurator", cfg) if cfg else ("INFO", "configurator", "not in this package: edit mfd2.json by hand"))
    return steps, b


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def config_steps(b, apply=False):
    steps = []
    dst = os.path.join(config_dir(), "mfd2.json")
    if os.path.exists(dst):
        steps.append(port_step(dst, apply))
    elif not apply:
        steps.append(("TODO", "settings", dst + " (created from the defaults)"))
    elif b:
        r = subprocess.run([b, "init"], capture_output=True, text=True, timeout=30)
        steps.append(("CHANGED" if r.returncode == 0 and os.path.exists(dst) else "TODO", "settings", (r.stdout or r.stderr or "").strip()))
    # ship DB and wireframes: updated when the release has newer copies (they are program data)
    for name in ("sc_mfd_shipdb.json", "sc_wireframes.json"):
        src = os.path.join(ROOT, "config", name)
        out = os.path.join(config_dir(), name)
        if not os.path.isfile(src):
            steps.append(("INFO", name, "not in this release"))
        elif os.path.isfile(out) and sha(out) == sha(src):
            steps.append(("DONE", name, out))
        elif not apply:
            steps.append(("TODO", name, out))
        else:
            os.makedirs(config_dir(), exist_ok=True)
            tmp = out + ".tmp"
            shutil.copyfile(src, tmp)
            os.replace(tmp, out)
            steps.append(("CHANGED", name, out))
    return steps


def bridge_taps_supported():
    """-> True / False / None (bridge not found). Reads the bridge's field database (contract section 2)."""
    cands = []
    if WIN:
        cfg = _read(os.path.join(bridge_config_dir(), "config.json"))
        try:
            repo = json.loads(cfg).get("repo") if cfg else None
        except ValueError:
            repo = None
        if repo:
            cands.append(os.path.join(repo, "telemetry", "sc_fields.json"))
        cands.append(os.path.join(home(), "sc-motion", "telemetry", "sc_fields.json"))
    else:
        start = os.path.join(home(), "sc_start.py")
        if os.path.exists(start):
            repo = os.path.dirname(os.path.dirname(os.path.realpath(start)))
            cands.append(os.path.join(repo, "telemetry", "sc_fields.json"))
    if os.environ.get("SC_FIELDS_DB"):
        cands.insert(0, os.environ["SC_FIELDS_DB"])
    for c in cands:
        t = _read(c)
        if t:
            try:
                return bool(json.loads(t).get("taps", {}).get("supported"))
            except (ValueError, AttributeError):
                return None
    return None


def port_step(dst, apply):
    """Settings are kept, except a tap port that is still an old default (61705 clashes with the bridge's
    YawVR output): that one value moves to PORT, with a backup."""
    try:
        cfg = json.loads(_read(dst) or "null")
    except ValueError:
        return ("INFO", "settings", dst + " (kept; not readable as JSON: check ports.tap by hand)")
    ports = cfg.get("ports") if isinstance(cfg, dict) else None
    old = ports.get("tap") if isinstance(ports, dict) else None
    if old not in OLD_DEFAULT_PORTS:
        return ("DONE", "settings", dst + " (kept)")
    if not apply:
        return ("TODO", "settings", "%s: tap port %d -> %d (old default; 61705 is the bridge's YawVR output)" % (dst, old, PORT))
    shutil.copyfile(dst, dst + ".bak-port")
    ports["tap"] = PORT
    tmp = dst + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(cfg, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, dst)
    return ("CHANGED", "settings", "%s: tap port %d -> %d (backup %s.bak-port)" % (dst, old, PORT, os.path.basename(dst)))


def tap_steps(b, apply=False):
    if not any(lo <= PORT <= hi for lo, hi in TAP_PORTS):
        return [("TODO", "tap file", "port %d is outside the bridge's tap ranges" % PORT)]
    sup = bridge_taps_supported()
    path = tap_file()
    want = json.dumps({"name": NAME, "port": PORT, "enabled": True, "run": [b, "run"] if b else []}, indent=1) + "\n"
    steps = []
    if sup is None:
        steps.append(("INFO", "SC motion bridge", "not found: demo works (sc-mfd2 run --demo); live data needs the bridge"))
    elif not sup:
        steps.append(("TODO", "SC motion bridge", "this bridge has no taps yet: update the bridge (MFD2 has no compat tee)"))
    if _read(path) == want:
        return steps + [("DONE", "tap file", path)]
    if not apply:
        return steps + [("TODO", "tap file", path + " (the bridge sends MFD2 its copy on port %d and starts it)" % PORT)]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(want)
    os.replace(tmp, path)
    return steps + [("CHANGED", "tap file", path)]


def menu_entries(b):
    out = {}
    if WIN or not b:
        return out
    for stem, title, args, term, prog in MENU:
        exe = b if prog == "sc-mfd2" else binary(prog)
        if not exe:
            continue
        out[os.path.join(menu_dir(), stem + ".desktop")] = (
            "[Desktop Entry]\nType=Application\nVersion=1.0\nName=%s\nComment=Multi-function displays fed by the SC motion bridge\n"
            "Exec=%s\nTerminal=%s\nCategories=Game;Utility;\n" % (title, " ".join(desktop_arg(a) for a in [exe] + args), "true" if term else "false"))
    return out


def _ps_quote(text):
    return "'" + str(text).replace("'", "''") + "'"


def win_shortcuts(b):
    if not WIN or not b:
        return []
    out = []
    for _stem, title, args, _term, prog in MENU:
        exe = b if prog == "sc-mfd2" else binary(prog)
        if exe:
            out.append({"lnk": os.path.join(menu_dir(), title + ".lnk"), "target": exe, "args": subprocess.list2cmdline(args), "workdir": ROOT})
    return out


def make_shortcuts(shortcuts):
    lines = ["$ErrorActionPreference = 'Stop'", "$ws = New-Object -ComObject WScript.Shell"]
    for sc in shortcuts:
        lines += ["$s = $ws.CreateShortcut(%s)" % _ps_quote(sc["lnk"]), "$s.TargetPath = %s" % _ps_quote(sc["target"]),
                  "$s.Arguments = %s" % _ps_quote(sc["args"]), "$s.WorkingDirectory = %s" % _ps_quote(sc["workdir"]), "$s.Save()"]
    os.makedirs(config_dir(), exist_ok=True)
    script = os.path.join(config_dir(), "make_shortcuts.ps1")
    with open(script, "w", encoding="utf-8-sig", newline="") as fh:
        fh.write("\r\n".join(lines) + "\r\n")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return "PowerShell could not be started (%s)" % exc
    if r.returncode != 0:
        return "PowerShell: " + ((r.stderr or r.stdout or "").strip().splitlines() or ["exit %d" % r.returncode])[-1]
    return ""


def menu_steps(b, apply=False):
    steps = []
    if WIN:
        sc = win_shortcuts(b)
        if not sc:
            return [("TODO", "Start menu", "needs the program")]
        if all(os.path.exists(s["lnk"]) for s in sc):
            return [("DONE", "Start menu shortcuts", "%d in %s" % (len(sc), menu_dir()))]
        if not apply:
            return [("TODO", "Start menu shortcuts", "%d in %s" % (len(sc), menu_dir()))]
        err = make_shortcuts(sc)
        return [("TODO" if err else "CHANGED", "Start menu shortcuts", err or "%d in %s" % (len(sc), menu_dir()))]
    for path, text in menu_entries(b).items():
        name = "menu " + os.path.basename(path)
        if _read(path) == text:
            steps.append(("DONE", name, path))
        elif not apply:
            steps.append(("TODO", name, path))
        else:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            steps.append(("CHANGED", name, path))
    return steps


def udev_has(fragment):
    for d in ("/etc/udev/rules.d", "/usr/lib/udev/rules.d", "/lib/udev/rules.d"):
        try:
            for n in os.listdir(d):
                t = (_read(os.path.join(d, n)) or "").lower()
                if fragment in t and "uaccess" in t:
                    return True
        except OSError:
            continue
    return False


def _how(rules, path, what):
    return ("%s - run once (yourself):\n      printf '%%s\\n' %s | sudo tee %s\n      sudo udevadm control --reload-rules && sudo udevadm trigger"
            % (what, " ".join("'%s'" % r for r in rules), path))


def access_steps():
    """Linux access with systemd-logind "uaccess" (the person at the screen only), never the input group."""
    if WIN:
        return [("INFO", "keys and hotkeys", "Windows: keys use SendInput, hotkeys / HOTAS use Raw Input; nothing to set up")]
    steps = []
    if udev_has("0fd9"):
        steps.append(("DONE", "Stream Deck access", "udev rule for vendor 0fd9 present (shared with SC MFD 0.4)"))
    else:
        steps.append(("INFO", "Stream Deck access", _how(UDEV_DECK_RULES, UDEV_DECK_FILE, "Stream Deck") + "\n    then replug the deck."))
    note = ("opt-in: with it, every program you run could also type keys. Without it MFD2 shows the game state "
            "and only logs the key presses.")
    if os.access("/dev/uinput", os.W_OK):
        steps.append(("DONE", "key output", "/dev/uinput writable (" + note + ")"))
    else:
        steps.append(("INFO", "key output", _how((UDEV_KEYS_RULE,), UDEV_KEYS_FILE, "ONLY if MFD2 buttons should press keys") + "\n    " + note))
    steps.append(("INFO", "HOTAS buttons / hats", "joysticks are readable without setup on systemd systems (uaccess)"))
    if udev_has("id_input_keyboard"):
        steps.append(("DONE", "keyboard hotkeys", "keyboard rule present"))
    else:
        steps.append(("INFO", "keyboard hotkeys", _how((UDEV_KBD_RULE,), UDEV_KBD_FILE, "ONLY if you want keyboard hotkeys for MFD2")
                      + "\n    opt-in: lets programs you run read the keyboard. HOTAS hotkeys need nothing."))
    steps.append(("INFO", "screen", "Wayland layer shell (COSMIC, KDE, Sway, Hyprland): the MFD never takes keyboard focus"))
    return steps


def plan():
    s, b = binary_steps()
    return s + config_steps(b) + tap_steps(b) + menu_steps(b) + access_steps() + [("INFO", "crash and error logs", log_dir())]


def apply():
    s, b = binary_steps()
    return s + config_steps(b, True) + tap_steps(b, True) + menu_steps(b, True) + access_steps() + [("INFO", "crash and error logs", log_dir())]


def remove():
    steps = []
    _s, b = binary_steps()
    # every entry this installer can make, whether or not its program is still there
    paths = [os.path.join(menu_dir(), stem + ".desktop") for stem, _t, _a, _tm, _p in MENU] if not WIN else []
    if WIN:
        paths += [os.path.join(menu_dir(), title + ".lnk") for _st, title, _a, _t, _p in MENU]
    for p in paths:
        if os.path.exists(p):
            os.remove(p)
            steps.append(("CHANGED", "menu " + os.path.basename(p), "removed: " + p))
        else:
            steps.append(("DONE", "menu " + os.path.basename(p), "not present"))
    tap = tap_file()
    try:
        rec = json.loads(_read(tap) or "null")
    except ValueError:
        rec = None
    if isinstance(rec, dict) and rec.get("name") == NAME:
        os.remove(tap)
        steps.append(("CHANGED", "tap file", "removed: " + tap))
    else:
        steps.append(("DONE", "tap file", "not present"))
    steps.append(("INFO", "settings", "kept: %s (delete the folder yourself to remove them)" % config_dir()))
    steps.append(("INFO", "crash and error logs", "kept: %s" % log_dir()))
    return steps


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or argv[0] not in ("plan", "apply", "remove"):
        print(__doc__)
        return 2
    steps = {"plan": plan, "apply": apply, "remove": remove}[argv[0]]()
    for status, name, detail in steps:
        print("%-8s %-24s %s" % (status, name, detail))
    todo = sum(1 for s in steps if s[0] == "TODO")
    print("RESULT %s: %d TODO, %d CHANGED" % (argv[0], todo, sum(1 for s in steps if s[0] == "CHANGED")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
