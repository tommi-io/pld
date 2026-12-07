"""The manual page is written by hand: these tests fail when it misses a command, a setting or a key."""

import argparse
import re
import tomllib
from pathlib import Path

from pld import build_parser
from pld.keys import KEYS
from pld.settings import COLORS, _template

MAN = (Path(__file__).parent.parent / "man" / "pld.1").read_text(encoding="utf-8")

# how a Textual key name is written in the page
_KEY_TEXT = {"left": "Left", "right": "Right", "plus": "+", "minus": "-", "question_mark": "?", "f1": "F1"}


def _plain(text: str) -> str:
    """Roff source without font escapes, with \\- as a plain hyphen."""
    return re.sub(r"\\f[BIRP]", "", text).replace("\\-", "-")


def test_every_command_is_documented():
    parser = build_parser()
    sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    text = _plain(MAN)
    for name, command in sub.choices.items():
        assert f"pld {name}" in text, name
        for action in command._actions:
            for choice in action.choices or ():
                assert f"{name} {choice}" in text, f"{name} {choice}"


def test_every_setting_is_documented():
    template = tomllib.loads(_template({name: default for name, (default, _) in COLORS.items()}))
    text = _plain(MAN)
    for section, options in template.items():
        assert f"[{section}]" in text, section
        if section in ("keys", "colors"):
            continue  # described as a whole, not one line per entry
        for option in options:
            assert option in text, f"{section}.{option}"


def test_every_default_key_is_documented():
    lines = _plain(MAN).split(".SS Default keys", 1)[1].split(".SH", 1)[0].splitlines()
    documented = set()
    for before, line in zip(lines, lines[1:]):
        if before.startswith(".TP") and line.startswith(".B "):
            documented.update(key.strip() for key in line[3:].split(","))
    for action, (spec, _) in KEYS.items():
        for token in spec.split(","):
            assert _KEY_TEXT.get(token, token) in documented, f"{action}: {token}"
