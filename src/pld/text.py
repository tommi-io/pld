import unicodedata

def fmt_time(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"

def normalize(text: str) -> str:
    """Minuscolo e senza accenti: 'André' -> 'andre'."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))
