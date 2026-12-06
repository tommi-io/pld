"""The genre of an album, from MusicBrainz (free, no key).

MusicBrainz allows one request per second: every request goes through _get, which waits
as needed, so this is slow (about 2 requests per album) but safe from any thread.
"""

import json
import re
import threading
import time
import urllib.parse
import urllib.request

from .text import normalize

BASE = "https://musicbrainz.org/ws/2/"
USER_AGENT = "pld-music-player/0.1"  # generic on purpose: no personal contact data
MIN_SCORE = 90  # search relevance, 0-100: below it the match is a guess

_lock = threading.Lock()
_last = 0.0  # time.monotonic() of the last request


def _request(url: str) -> dict:
    global _last
    with _lock:
        wait = _last + 1.0 - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last = time.monotonic()
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                return json.loads(response.read())
        finally:
            _last = time.monotonic()


RETRY_WAITS = (2, 4, 8, 16, 30)  # seconds; MusicBrainz answers 503 when it is busy or we are too fast


def _get(path: str, params: dict[str, str]) -> dict:
    """One GET of the web service, retried with growing waits; then LookupError."""
    url = BASE + path + "?" + urllib.parse.urlencode({**params, "fmt": "json"})
    for wait in (*RETRY_WAITS, None):
        try:
            return _request(url)
        except Exception as error:  # HTTP error, timeout, bad JSON
            if wait is None:
                raise LookupError(str(error)) from error
            time.sleep(wait)
    raise AssertionError("unreachable")


def pick_genre(genres: list[dict]) -> str:
    """The most voted genre, in Title Case ("progressive rock" -> "Progressive Rock")."""
    if not genres:
        return ""
    best = max(genres, key=lambda g: g.get("count", 0))  # max keeps the first of a tie
    return best["name"].title()


def _quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _credit_matches(credits: list[dict], album_artist: str) -> bool:
    wanted = normalize(album_artist).strip()
    joined = "".join(c.get("name", "") + c.get("joinphrase", "") for c in credits)
    first = credits[0].get("name", "") if credits else ""
    return wanted in (normalize(first).strip(), normalize(joined).strip())


_BRACKETS = re.compile(r"[\(\[][^\)\]]*[\)\]]")  # "(Remastered 1996)", "[Deluxe]"


def _title_key(title: str) -> str:
    """'Dummy (Deluxe Edition)' and 'You’ve' vs "You've": compare only letters and digits,
    without the parts in brackets."""
    return "".join(c for c in _BRACKETS.sub(" ", normalize(title)) if c.isalnum())


def _bare_title(album: str) -> str:
    """The title to search for: without edition notes, which lower the search score."""
    return " ".join(_BRACKETS.sub(" ", album).split()) or album


def album_genre(album_artist: str, album: str) -> tuple[str, str]:
    """(genre, source): source is "album", "artist", "not found" or "error" (no answer from
    MusicBrainz: worth asking again later); genre is "" for the last two."""
    try:
        found = _get(
            "release-group/",
            {"query": f"releasegroup:{_quote(_bare_title(album))} AND artist:{_quote(album_artist)}", "limit": "5"},
        )
        match = next(
            (
                rg
                for rg in found.get("release-groups", [])
                if rg.get("score", 0) >= MIN_SCORE
                and _credit_matches(rg.get("artist-credit", []), album_artist)
                and _title_key(rg.get("title", "")) == _title_key(album)
            ),
            None,
        )
        if match is None:
            return "", "not found"
        genre = pick_genre(_get(f"release-group/{match['id']}", {"inc": "genres"}).get("genres", []))
        if genre:
            return genre, "album"
        artist_id = match["artist-credit"][0]["artist"]["id"]
        genre = pick_genre(_get(f"artist/{artist_id}", {"inc": "genres"}).get("genres", []))
        if genre:
            return genre, "artist"
    except LookupError:
        return "", "error"  # no answer (busy, offline): not the same as "no genre"
    except (TypeError, AttributeError, ValueError):
        pass  # an answer shaped differently than expected: no genre
    return "", "not found"
