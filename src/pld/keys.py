"""Default keys, plus small helpers to display and check them.

It does not depend on Textual: both settings.py (validation) and the TUI use it.
Key names are Textual's: letters (a, A), symbols (/ plus minus),
left right up down, ctrl+d, f1, question_mark...
"""

# action: (default key, description that ends up in config.toml)
KEYS = {
    "play_pause": ("p", "pause / resume"),
    "next": ("n", "next song"),
    "prev": ("b", "previous song"),
    "seek_back": ("left", "seek backward"),
    "seek_forward": ("right", "seek forward"),
    "volume_up": ("plus", "volume up"),
    "volume_down": ("minus", "volume down"),
    "shuffle": ("s", "shuffle the songs after the current one"),
    "repeat": ("r", "repeat: off / queue / song"),
    "cycle_view": ("v", "switch view"),
    "search": ("/", "go to the search box"),
    "online": ("o", "search online for the typed text"),
    "add": ("a", "add to queue"),
    "add_next": ("A", "play after the current song"),
    "add_to_playlist": ("P", "add to a playlist"),
    "remove": ("d", "remove from queue / playlist"),
    "clear_queue": ("D", "clear the queue and stop"),
    "playlist_move_up": ("K", "move the song up in its playlist"),
    "playlist_move_down": ("J", "move the song down in its playlist"),
    "focus_library": ("h", "go to the library"),
    "focus_queue": ("l", "go to the queue"),
    "down": ("j", "cursor down"),
    "up": ("k", "cursor up"),
    "top": ("g", "jump to the top of the list"),
    "bottom": ("G", "jump to the bottom of the list"),
    "help": ("question_mark,f1", "show / hide the commands"),
    "quit": ("q", "quit"),
}

_NAMES = {
    "left": "←",
    "right": "→",
    "up": "↑",
    "down": "↓",
    "plus": "+",
    "minus": "−",
    "question_mark": "?",
    "slash": "/",
    "space": "Space",
    "enter": "Enter",
    "escape": "Esc",
    "tab": "Tab",
    "comma": ",",
    "full_stop": ".",
    "equals_sign": "=",
    "colon": ":",
    "semicolon": ";",
}

# keys the search box uses to type or to move its cursor
_TEXT_EDITING = {
    "space", "left", "right", "up", "down", "home", "end",
    "enter", "tab", "backspace", "delete",
}
# Textual names of symbols (the same key that types a character)
_SYMBOLS = {
    "plus", "minus", "question_mark", "slash", "backslash", "comma", "full_stop",
    "equals_sign", "colon", "semicolon", "underscore", "asterisk", "apostrophe",
    "quotation_mark", "exclamation_mark", "at", "number_sign", "dollar_sign",
    "percent_sign", "ampersand", "left_parenthesis", "right_parenthesis",
    "left_square_bracket", "right_square_bracket", "left_curly_bracket",
    "right_curly_bracket", "less_than_sign", "greater_than_sign", "vertical_line",
    "tilde", "grave_accent", "circumflex_accent", "pound_sign",
}


def types_text(spec: str) -> bool:
    """True if at least one of the keys also types or moves the cursor in a text field."""
    for token in spec.split(","):
        token = token.strip()
        if len(token) == 1 or token in _TEXT_EDITING or token in _SYMBOLS:
            return True
    return False


def _pretty(key: str) -> str:
    if key in _NAMES:
        return _NAMES[key]
    if key.startswith("ctrl+"):
        return "^" + key[5:].upper()
    if len(key) > 1 and key[0] == "f" and key[1:].isdigit():
        return key.upper()
    return key


def display_key(spec: str, first_only: bool = False) -> str:
    """'question_mark,f1' -> '? F1'. With first_only, just the first key."""
    parts = [p.strip() for p in spec.split(",") if p.strip()]
    if first_only:
        parts = parts[:1]
    return " ".join(_pretty(p) for p in parts)


def find_conflicts(keys: dict[str, str]) -> list[str]:
    """Warnings for keys assigned to more than one action."""
    owners: dict[str, list[str]] = {}
    for action, spec in keys.items():
        for token in spec.split(","):
            owners.setdefault(token.strip(), []).append(action)
    return [
        f"keys: key '{token}' is assigned to more than one action ({', '.join(actions)})"
        for token, actions in owners.items()
        if len(actions) > 1
    ]
