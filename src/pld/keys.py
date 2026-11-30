"""Tasti predefiniti e piccole utilità per mostrarli e controllarli.

Non dipende da Textual: serve sia a settings.py (validazione) sia alla TUI.
I nomi dei tasti sono quelli di Textual: lettere (a, A), simboli (/ plus minus),
left right up down, ctrl+d, f1, question_mark...
"""

# azione: (tasto predefinito, descrizione che finisce in config.toml)
KEYS = {
    "play_pause": ("p", "pausa / riprendi"),
    "next": ("n", "brano successivo"),
    "prev": ("b", "brano precedente"),
    "seek_back": ("left", "indietro nel brano"),
    "seek_forward": ("right", "avanti nel brano"),
    "volume_up": ("plus", "volume su"),
    "volume_down": ("minus", "volume giù"),
    "cycle_view": ("v", "cambia vista"),
    "search": ("/", "vai alla ricerca"),
    "online": ("o", "cerca online il testo scritto"),
    "add": ("a", "aggiungi alla coda"),
    "add_next": ("A", "suona dopo il brano attuale"),
    "remove": ("d", "rimuovi dalla coda"),
    "clear_queue": ("D", "svuota la coda e ferma"),
    "focus_library": ("h", "vai alla libreria"),
    "focus_queue": ("l", "vai alla coda"),
    "down": ("j", "cursore giù"),
    "up": ("k", "cursore su"),
    "top": ("g", "in cima alla lista"),
    "bottom": ("G", "in fondo alla lista"),
    "help": ("question_mark,f1", "mostra / nascondi i comandi"),
    "quit": ("q", "esci"),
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
    "space": "Spazio",
    "enter": "Invio",
    "escape": "Esc",
    "tab": "Tab",
    "comma": ",",
    "full_stop": ".",
    "equals_sign": "=",
    "colon": ":",
    "semicolon": ";",
}


# tasti con cui il campo di ricerca scrive o muove il cursore
_TEXT_EDITING = {
    "space", "left", "right", "up", "down", "home", "end",
    "enter", "tab", "backspace", "delete",
}
# nomi di Textual dei simboli (lo stesso tasto che scrive un carattere)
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
    """Almeno uno dei tasti serve anche a scrivere o muovere il cursore in un campo di testo."""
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
    """'question_mark,f1' -> '? F1'. Con first_only solo il primo tasto."""
    parts = [p.strip() for p in spec.split(",") if p.strip()]
    if first_only:
        parts = parts[:1]
    return " ".join(_pretty(p) for p in parts)


def find_conflicts(keys: dict[str, str]) -> list[str]:
    """Avvisi per i tasti assegnati a più di un'azione."""
    owners: dict[str, list[str]] = {}
    for action, spec in keys.items():
        for token in spec.split(","):
            owners.setdefault(token.strip(), []).append(action)
    return [
        f"keys: il tasto '{token}' è assegnato a più azioni ({', '.join(actions)})"
        for token, actions in owners.items()
        if len(actions) > 1
    ]
