"""Where the MFD keeps its files. The MFD has its own config folder (sc-mfd); it only reads the
bridge's folders (sc-motion) and writes there nothing but its tap file (contract section 3)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                       # the MFD repository / install folder
DEFAULT_DIR = os.path.join(ROOT, "config")
CONTRACT_DIR = os.path.join(ROOT, "contract")
WIN = sys.platform.startswith("win")


def _base(win_var, xdg_var, xdg_default):
    if WIN:
        return os.environ.get(win_var) or os.path.expanduser("~")
    return os.environ.get(xdg_var) or os.path.join(os.path.expanduser("~"), *xdg_default)


def config_dir():
    """The MFD's own settings: ~/.config/sc-mfd, %APPDATA%\\sc-mfd (env SC_MFD_CONFIG_DIR)."""
    return os.environ.get("SC_MFD_CONFIG_DIR") or os.path.join(_base("APPDATA", "XDG_CONFIG_HOME", (".config",)), "sc-mfd")


def bridge_config_dir():
    """The bridge's settings folder (read only, except taps.d/mfd.json)."""
    return os.environ.get("SC_BRIDGE_CONFIG_DIR") or os.path.join(_base("APPDATA", "XDG_CONFIG_HOME", (".config",)), "sc-motion")


def legacy_dir():
    """Where mfd-2 (0.2.0) kept mfd.json / mfd_fields.json (copied once, never changed)."""
    return bridge_config_dir()


def layout_file():
    return os.path.join(config_dir(), "mfd.json")


def items_file():
    return os.path.join(config_dir(), "mfd_items.json")


def default_layout_file():
    return os.path.join(DEFAULT_DIR, "mfd.default.json")


def default_items_file():
    return os.path.join(DEFAULT_DIR, "items.default.json")


def fallback_db_file():
    return os.path.join(CONTRACT_DIR, "sc_fields.fallback.json")


def log_dir():
    return os.environ.get("SC_MFD_LOG_DIR") or os.path.join(os.path.expanduser("~"), "lm_capture", "launch")


def crash_dir():
    """Crash and error logs (5 kept): ~/.local/state/sc-mfd/logs, %LOCALAPPDATA%\\sc-mfd\\logs (env SC_MFD_CRASH_DIR)."""
    if os.environ.get("SC_MFD_CRASH_DIR"):
        return os.environ["SC_MFD_CRASH_DIR"]
    if WIN:
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "sc-mfd", "logs")
    return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state"), "sc-mfd", "logs")
