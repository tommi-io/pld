"""Point every pld folder at a throwaway directory before pld is imported.

The settings are read at import time and the session is written on exit: without this the
tests would read and overwrite the user's own ~/.config/pld and ~/.cache/pld.
"""

import os
import tempfile

_HOME = tempfile.mkdtemp(prefix="pld-tests-")
for _name in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "APPDATA", "LOCALAPPDATA"):
    os.environ[_name] = os.path.join(_HOME, _name.lower())

# no desktop notifications from the app tests
_CONFIG = os.path.join(os.environ["XDG_CONFIG_HOME"] if os.name != "nt" else os.environ["APPDATA"], "pld")
os.makedirs(_CONFIG, exist_ok=True)
with open(os.path.join(_CONFIG, "config.toml"), "w", encoding="utf-8") as _f:
    # no desktop notifications, and no MPRIS on the desktop's bus (test_mpris uses its own)
    _f.write("[notifications]\nenabled = false\n[playback]\nmedia_keys = false\n")
