#!/usr/bin/env python3
"""SC MFD - multi-function display for the SC motion bridge telemetry (add-on, contract v1).

  sc_mfd.py run [--demo | --replay FILE [--speed X]] [--only NAME ...] [--dry-keys] [--port N]
  sc_mfd.py edit            open the configurator
  sc_mfd.py check           bridge, field database, configuration, Python modules, key output
  sc_mfd.py fields          list every telemetry field and event the field database offers
  sc_mfd.py decks           list Stream Decks
  sc_mfd.py keys            list the key names usable in actions
  sc_mfd.py init            create your configuration (from mfd-2's files or the defaults; never overwrites)
                            and add new default layouts / views that your files do not have yet
  sc_mfd.py logs [show [N] | folder | window]   crash and error logs (the 5 newest are kept)
  sc_mfd.py shipdb [install [--replace]]   the ship database that comes with the MFD: status, merge it into yours
  sc_mfd.py version

Local only (127.0.0.1). Demo and replay feed the MFD itself: they cannot reach SimHub or the rig.
"""
import argparse
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from scmfd import VERSION, actions, bridge, config as cfg, crashlog, fielddb, paths  # noqa: E402


def init_user_files(quiet=False):
    """Create mfd.json / mfd_items.json in the MFD's config folder if missing: from mfd-2's
    files when they exist (copied, never moved), else from the defaults. -> list of created files."""
    made = []
    os.makedirs(paths.config_dir(), exist_ok=True)
    legacy = paths.legacy_dir()
    for dst, old, default in ((paths.layout_file(), os.path.join(legacy, "mfd.json"), paths.default_layout_file()),
                              (paths.items_file(), os.path.join(legacy, "mfd_fields.json"), paths.default_items_file())):
        if os.path.exists(dst):
            continue
        src = old if os.path.exists(old) else default
        shutil.copyfile(src, dst)
        made.append(dst)
        if not quiet:
            print("created %s (from %s)" % (dst, src))
    return made


class BoundedLog:
    """stdout/stderr into a log file: rotated at start (> 5 MB -> .1), at most 5 MB per run, so an
    error repeated every frame cannot fill the disk."""
    LIMIT = 5_000_000

    def __init__(self, path):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        if os.path.exists(path) and os.path.getsize(path) > self.LIMIT:
            os.replace(path, path + ".1")
        self.fh = open(path, "a", encoding="utf-8", errors="replace", buffering=1)
        self.written = 0
        self.full = False

    def write(self, text):
        if self.full:
            return len(text)
        self.written += len(text)
        if self.written > self.LIMIT:
            self.full = True
            text = "\n[log limit reached: further output dropped until the next start]\n"
        self.fh.write(text)
        return len(text)

    def flush(self):
        self.fh.flush()


def load():
    try:
        return cfg.load_all()
    except Exception as exc:  # noqa: BLE001  a broken file gives a message, never a traceback
        files = "%s, %s (defaults in %s)" % (cfg.user_files() + (paths.DEFAULT_DIR,))
        print("MFD: cannot read the configuration: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        print("     files: " + files, file=sys.stderr)
        crashlog.report("error", exc, where="configuration files: " + files)
        sys.exit(2)


def cmd_check():
    import importlib
    config, catalog, problems = load()
    where = bridge.locate()
    db = catalog.get("db") or {}
    print("SC MFD %s (contract %s)" % (VERSION, ", ".join(str(c) for c in bridge.CONTRACTS)))
    print("bridge        : %s (%s)" % (where["repo"] or where["install"] or "NOT FOUND", where["how"]))
    print("field database: %s %s (%s)" % (db.get("origin"), db.get("db_version"), db.get("path")))
    print("telemetry     : 127.0.0.1:%s, mode %s%s" % (config.get("port"), db.get("mode"),
          "" if db.get("mode") == "taps" else " (MFD tee; start with sc_mfd_start.py)"))
    print("config folder : %s%s" % (paths.config_dir(), "" if os.path.exists(paths.layout_file()) else "  (no files yet: run sc_mfd.py init)"))
    user = sum(1 for it in catalog["items"] if it.get("origin") == "user")
    print("items         : %d yours + %d from the database; views %d; layouts %d" % (
        user, len(catalog["items"]) - user, len(config["views"]), len(config["layouts"])))
    bad = 0
    for p in problems:
        print("PROBLEM  " + p)
        bad += 1
    for mod, need in (("PIL", "required"), ("PySide6", "windows + configurator"), ("StreamDeck", "Stream Deck surface"),
                      ("evdev", "key output on Linux")):
        if mod == "evdev" and paths.WIN:
            continue
        try:
            importlib.import_module(mod)
            print("module %-10s OK" % mod)
        except ImportError:
            print("module %-10s MISSING (%s)" % (mod, need))
            bad += mod == "PIL"
    backend, problem = actions.make_backend((config.get("keys") or {}).get("backend", "auto"))
    print("key output    : %s" % (backend.name if not problem else "NOT AVAILABLE - " + problem))
    backend.close()
    print("RESULT %s" % ("FAIL" if bad else "PASS"))
    return 1 if bad else 0


def cmd_fields():
    db, info, problems = fielddb.load()
    print("field database %s (%s): %s" % (info["db_version"], info["origin"], info["path"]))
    for p in problems:
        print("PROBLEM  " + p)
    names = {e["ev"]: e for e in db["events"]}
    by_ev = {}
    for f in db["fields"]:
        by_ev.setdefault(f["ev"], []).append(f)
    for ev in sorted(names):
        e = names[ev]
        print("ev%-3d %-34s %-10s %s" % (ev, e.get("label", ""), e.get("confidence", ""), e.get("rate", "")))
        for f in sorted(by_ev.get(ev, []), key=lambda x: x["id"]):
            print("   %-10s %-34s %-6s %-7s %-9s %s" % (f.get("key"), f.get("label", ""), f.get("type", ""), f.get("unit", ""),
                                                  f.get("confidence", ""), f.get("notes", "")))
    return 0


def cmd_decks():
    from scmfd import surface_deck
    decks = surface_deck.list_decks()
    if not decks:
        print("No Stream Deck found (library missing, deck unplugged, or no access: install/sc_mfd_install.py plan).")
        return 1
    for deck in decks:
        try:
            deck.open()
            print("%s  serial %s" % (surface_deck.describe(surface_deck.capabilities(deck)), deck.get_serial_number()))
            deck.close()
        except Exception as exc:  # noqa: BLE001
            print("cannot open a deck (%s): close other Stream Deck software / check access" % exc)
    return 0


def cmd_logs(args):
    logs = crashlog.list_logs()
    what = (args.what or ["list"])
    if what[0] == "folder":
        print(crashlog.log_dir())
        return 0
    if what[0] == "window":
        try:
            from scmfd import logviewer
        except ImportError as exc:
            crashlog.report("error", exc)
            return 2
        return logviewer.run_viewer()
    if what[0] == "show":
        n = int(what[1]) if len(what) > 1 and what[1].isdigit() else 1
        if not 1 <= n <= len(logs):
            print("no log %d (there are %d)" % (n, len(logs)))
            return 1
        with open(logs[n - 1][0], "r", encoding="utf-8", errors="replace") as fh:
            sys.stdout.write(fh.read())
        return 0
    if not logs:
        print("No crash or error logs in %s. (Only runs with a crash or an error are kept, at most %d.)" % (crashlog.log_dir(), crashlog.KEEP))
        return 0
    print("Crash and error logs in %s (newest first; %d kept):" % (crashlog.log_dir(), crashlog.KEEP))
    for i, (path, _t) in enumerate(logs, 1):
        print("  %d. %s  -  %s" % (i, os.path.basename(path), crashlog.log_title(path)))
    print("sc_mfd.py logs show N  prints one.")
    return 0


class WatchedFiles(list):
    """The settings files the running MFD watches. A list of the files in use now; calling it works them out
    again (bug fix L1: after `init` or the configurator's first save the MFD uses other files)."""

    def __init__(self, find):
        super().__init__(find())
        self.find = find

    def __call__(self):
        self[:] = list(self.find())
        return list(self)


def cmd_shipdb(args):
    """Status of the ship databases, or install the bundled one (0.4.9; nothing is downloaded)."""
    from scmfd import shipdb
    config = {}
    if os.path.exists(paths.layout_file()):
        try:
            config = cfg.load(paths.layout_file())
        except (OSError, ValueError):
            config = {}
    what = args.what or ["status"]
    if what[0] == "status":
        print("\n".join(shipdb.status_lines(config)))
        return 0
    if what[0] != "install":
        print("MFD: shipdb takes: status | install [--replace]", file=sys.stderr)
        return 2
    try:
        path, rep, saved = shipdb.install(config, replace=args.replace)
    except shipdb.ShipDbInstallError as exc:
        print("MFD: %s" % exc, file=sys.stderr)
        return 1
    if rep.get("replaced"):
        print("MFD: ship database replaced by the one that comes with the MFD (%d ships): %s" % (rep["ships"], path))
    else:
        print("MFD: ship database merged: %s\n     %d ships; %d matched yours (%d styles, %d locked edits kept), %d new, "
              "%d only in your file kept" % (path, rep["ships"] + rep["kept_only_yours"], rep["matched"], rep["styles_kept"],
                                            rep["locked_kept"], rep["added"], rep["kept_only_yours"]))
    if saved:
        print("     your previous file: %s" % saved)
    print("     a running MFD uses it within a few seconds")
    return 0


LOGGED = ("run", "edit", "init")    # commands that keep a crash / error log


def cmd_surfaces(args):
    """List surfaces, or switch some on/off in mfd.json (a running MFD picks the change up)."""
    path = paths.layout_file()
    if not os.path.exists(path):
        init_user_files()
    config = cfg.load(path)
    names = [s.get("name", "") for s in config.get("surfaces", [])]
    if args.set:
        changed = []
        for item in args.set:
            name, _, val = item.rpartition("=")
            if name not in names or val.lower() not in ("on", "off"):
                print("MFD: --set %r: use NAME=on or NAME=off with a surface name from: %s" % (item, ", ".join(names)), file=sys.stderr)
                return 2
            surf = config["surfaces"][names.index(name)]
            want = val.lower() == "on"
            if bool(surf.get("enabled")) != want:
                surf["enabled"] = want
                changed.append("%s %s" % (name, val.lower()))
        if changed:
            cfg.save(path, config)
            print("MFD: %s (saved; a running MFD follows within a few seconds)" % ", ".join(changed))
        else:
            print("MFD: nothing to change")
    rows = [{"name": s.get("name", ""), "type": s.get("type", ""), "enabled": bool(s.get("enabled")),
             "mode": s.get("mode", ""), "layout": s.get("layout", "")} for s in config.get("surfaces", [])]
    if args.json:
        print(json.dumps(rows))
    elif not args.set:
        for r in rows:
            print("%-3s %-20s %-6s %s" % ("on" if r["enabled"] else "off", r["name"], r["type"], r["layout"]))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sc_mfd.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    run = sub.add_parser("run")
    run.add_argument("--demo", action="store_true")
    run.add_argument("--replay")
    run.add_argument("--speed", type=float, default=1.0)
    run.add_argument("--only", nargs="*")
    run.add_argument("--dry-keys", action="store_true", help="do not send key presses")
    run.add_argument("--port", type=int)
    run.add_argument("--log", help="write output to this file (bounded); for menu entries without a terminal")
    run.add_argument("--max-seconds", type=float, help=argparse.SUPPRESS)
    for name in ("edit", "check", "fields", "decks", "keys", "init", "version", "restart"):
        sub.add_parser(name)
    surf = sub.add_parser("surfaces", help="list the surfaces; --set NAME=on|off switches one (a running MFD follows)")
    surf.add_argument("--json", action="store_true")
    surf.add_argument("--set", action="append", default=[], metavar="NAME=on|off")
    logs = sub.add_parser("logs")
    logs.add_argument("what", nargs="*", help="show [N] | folder | window")
    sdb = sub.add_parser("shipdb", help="the ship database that comes with the MFD: status | install [--replace]")
    sdb.add_argument("what", nargs="*", help="status | install")
    sdb.add_argument("--replace", action="store_true", help="take the bundled database as it is (yours is backed up)")
    args = ap.parse_args(argv)
    if args.cmd == "logs":
        return cmd_logs(args)
    if args.cmd == "shipdb":
        return cmd_shipdb(args)
    if args.cmd not in LOGGED:
        return _main(args)
    if args.cmd == "run" and args.log:
        sys.stdout = sys.stderr = BoundedLog(args.log)
    crashlog.start("mfd-" + args.cmd, argv=[sys.argv[0]] + list(argv if argv is not None else sys.argv[1:]))
    code = 1
    try:
        code = _main(args)
        return code
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
        raise
    except KeyboardInterrupt:
        code = 0
        print("MFD: interrupted", file=sys.stderr)
        return 0
    except Exception as exc:  # noqa: BLE001  shown in plain English, details in the log
        crashlog.report("crash", exc)
        return 1
    finally:
        crashlog.finish(code)


def _main(args):
    if args.cmd in (None, "version"):
        print("sc_mfd %s" % VERSION)
        return 0
    if args.cmd == "keys":
        print(" ".join(sorted(actions.KEYS)))
        print("aliases: " + ", ".join("%s=%s" % kv for kv in sorted(actions.ALIASES.items())))
        return 0
    if args.cmd == "init":
        made = init_user_files()
        added = []
        if paths.layout_file() not in made and os.path.exists(paths.layout_file()):
            user = cfg.load(paths.layout_file())
            added = cfg.add_new_defaults(user, cfg.load(paths.default_layout_file()))
            if added:
                cfg.save(paths.layout_file(), user)
                print("added to %s (your previous file is mfd.json.bak): %s" % (paths.layout_file(), ", ".join(added)))
                if any(a.startswith("layout ") for a in added):
                    print("new layouts are not used until you pick them: configurator > Surfaces and settings > Layout")
        if not made and not added:
            print("nothing to do: %s already has mfd.json and mfd_items.json, with every default layout and view" % paths.config_dir())
        return 0
    if args.cmd == "check":
        return cmd_check()
    if args.cmd == "fields":
        return cmd_fields()
    if args.cmd == "decks":
        return cmd_decks()
    if args.cmd == "restart":
        from scmfd import procs
        pids, problem = procs.restart()
        if problem and not pids:
            print("MFD: %s" % problem)
            return 1
        print("MFD: asked pid %s to restart its surfaces (motion and the bridge are not touched)" % ", ".join(map(str, pids)))
        return 0
    if args.cmd == "surfaces":
        return cmd_surfaces(args)
    config, catalog, problems = load()
    for p in problems:
        print("MFD config problem: " + p, file=sys.stderr)
        crashlog.report("warning", text="configuration: " + p, quiet=True)
    if args.cmd == "edit":
        try:
            from scmfd import editor
        except ImportError as exc:
            print("MFD: the configurator needs PySide6 (%s). install/sc_mfd_install.py plan shows how to install it." % exc, file=sys.stderr)
            crashlog.report("error", exc)
            return 2
        return editor.run_editor(config, catalog)
    if args.replay and not os.path.isfile(args.replay):
        crashlog.report("error", text="No such file: recording %s" % args.replay)
        return 2
    if args.port:
        err = bridge.port_problem(args.port, {"taps": catalog["db"].get("taps")})
        if err:
            crashlog.report("error", text="--port %s cannot be used: %s" % (args.port, err))
            return 2
        config["port"] = args.port
    from scmfd import app

    def reload():
        """The settings files changed while the MFD runs: read them again (an error keeps the old ones)."""
        new_config, new_catalog, new_problems = cfg.load_all()
        for p in new_problems:
            print("MFD config problem: " + p, file=sys.stderr)
        if args.port:
            new_config["port"] = args.port
        return new_config, new_catalog

    watch = WatchedFiles(cfg.user_files)
    # one key output for the whole run: restarts keep the same virtual keyboard (an input device that
    # disappears and comes back can make Wine programs and the game re-scan their devices)
    if args.dry_keys:
        backend, key_problem = actions.LogBackend(), ""
    else:
        backend, key_problem = actions.make_backend((config.get("keys") or {}).get("backend", "auto"))
    try:
        while True:
            code = app.run(config, catalog, demo=args.demo, replay=args.replay, speed=args.speed, only=args.only,
                           backend=backend, key_problem=key_problem, max_seconds=args.max_seconds,
                           watch=watch, reload=reload)
            if code != app.RELOAD:
                return code
            config, catalog = app.RELOADED.pop("value")
            print("MFD: starting again with the saved settings", flush=True)
    finally:
        try:
            backend.close()
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    sys.exit(main())
