"""SC MFD: a configurable multi-function display fed by the SC motion bridge telemetry.

Local only: listens on 127.0.0.1, never opens a connection to another machine.
Never touches Star Citizen files; buttons act only through keyboard shortcuts.
"""
VERSION = "0.4.10"
DEFAULT_PORT = 61704  # MFD tap port (contract v1 add-on range; 61703 / 61709 / 61710 are the bridge developer tools)
