"""Saving files safely on Linux and Windows (bug fix L2 in 0.4.7).

The text goes to a uniquely named temporary file in the same folder, which then replaces the target in
one step. On Windows that replace fails with PermissionError while another program has the target open
for a moment (the running MFD reading it, an antivirus scan, the search indexer), so it is tried again a
few times before giving up. Two programs saving at once no longer share one fixed .tmp name.
"""
import os
import tempfile
import time

TRIES = 6
WAIT_S = 0.1


def replace(src, dst, tries=TRIES, wait=WAIT_S, sleep=time.sleep):
    """os.replace, tried again while the target is briefly locked (Windows)."""
    for attempt in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == tries - 1:
                raise
            sleep(wait)


def write_text(path, text, encoding="utf-8"):
    """Write text to path in one step (never a half-written file). Raises OSError."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="\n") as fh:
            fh.write(text)
        replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
