"""State that pld writes itself (music folder, last playlist used): config.json.

It lives next to config.toml, in paths.config_dir().
"""

import json
from pathlib import Path

from .paths import config_dir


def config_path() -> Path:
    return config_dir() / "config.json"


def load() -> dict:
    try:
        return json.loads(config_path().read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save(cfg: dict) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
