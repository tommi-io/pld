"""Point every pld folder at a throwaway directory before pld is imported.

The settings are read at import time and the session is written on exit: without this the
tests would read and overwrite the user's own ~/.config/pld and ~/.cache/pld.
"""

import os
import tempfile

_HOME = tempfile.mkdtemp(prefix="pld-tests-")
for _name in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "APPDATA", "LOCALAPPDATA"):
    os.environ[_name] = os.path.join(_HOME, _name.lower())
