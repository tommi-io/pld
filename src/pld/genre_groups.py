"""Broad genres for the "simple" style of the Genres view: "Progressive Rock" -> "Rock".

Files always keep their specific genre; this only decides how the view groups them.
Order: the user's [genres.groups] override, then the table below for names that do not
say what they are, then keywords in the name, most specific family first (so
"Alternative Metal" is Metal, not Rock); a genre nothing matches stays as it is.
"""

import re

from .library import Genre

_TABLE = {
    name.casefold(): broad
    for broad, names in {
        "Electronic": ["Big Beat", "Trip Hop", "IDM", "House", "Downtempo", "Ambient", "Breakbeat",
                       "Drum And Bass", "Dubstep", "Synthwave", "Vaporwave"],
        "Rock": ["Grunge", "Emo", "Shoegaze", "Britpop", "New Wave"],
        "Pop": ["Disco"],
        "Hip Hop": ["Lo-Fi"],
        "Latin": ["Bossa Nova", "Samba"],
        "Soundtrack": ["Soundtrack", "Video Game Music"],
    }.items()
    for name in names
}

_KEYWORDS = [
    (["metal"], "Metal"),
    (["hip hop", "hip-hop", "rap", "trap"], "Hip Hop"),
    (["jazz"], "Jazz"),
    (["punk", "hardcore"], "Punk"),
    (["electro", "electronic", "electronica", "techno", "trance", "edm", "house"], "Electronic"),
    (["rock"], "Rock"),
    (["pop"], "Pop"),
    (["r&b", "soul", "funk"], "R&B"),
    (["folk"], "Folk"),
    (["blues"], "Blues"),
    (["country"], "Country"),
    (["classical", "baroque", "opera"], "Classical"),
    (["reggae", "ska", "dub"], "Reggae"),
]
# whole words only: "rap" must not match inside another word
_RULES = [
    (re.compile(r"(?<![\w&])(?:" + "|".join(re.escape(w) for w in words) + r")(?![\w&])"), broad)
    for words, broad in _KEYWORDS
]


_BROAD = {broad.casefold(): broad for broad in [*_TABLE.values(), *(b for _, b in _KEYWORDS)]}


def broad_genre(name: str, overrides: dict[str, str] | None = None) -> str:
    """The broad genre a specific one belongs to; "" stays ""."""
    if not name:
        return ""
    key = name.casefold()
    for specific, broad in (overrides or {}).items():
        if specific.casefold() == key:
            return _BROAD.get(broad.casefold(), broad)  # "rock" joins the built-in "Rock"
    if key in _TABLE:
        return _TABLE[key]
    for rule, broad in _RULES:
        if rule.search(key):
            return broad
    return name


def group_genres(genres: list[Genre], overrides: dict[str, str] | None = None) -> list[Genre]:
    """One Genre per broad name, holding the specific genres it stands for; no genre last."""
    groups: dict[str, set[str]] = {}  # by casefolded name: "Zeuhl" and "zeuhl" are one group
    spelling: dict[str, str] = {}
    for genre in genres:
        if genre.name:
            for specific in genre.specific:
                broad = broad_genre(specific, overrides)
                key = broad.casefold()
                groups.setdefault(key, set()).add(specific)
                if specific.casefold() == key:  # a tag's own spelling beats an override's
                    spelling[key] = specific
                spelling.setdefault(key, broad)
    spelling.update({key: _BROAD[key] for key in groups if key in _BROAD})  # built-in names win
    result = [
        Genre(spelling[key], tuple(sorted(members, key=str.casefold)))
        for key, members in sorted(groups.items())
    ]
    if any(not genre.name for genre in genres):
        result.append(Genre(""))
    return result
