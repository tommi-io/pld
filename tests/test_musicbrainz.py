import io
import json

import pytest

from pld import musicbrainz as mb


def _search(artist="Pink Floyd", score=100, rg_id="rg1", artist_id="ar1", title="Dark"):
    return {
        "release-groups": [
            {"id": rg_id, "score": score, "title": title, "artist-credit": [{"name": artist, "artist": {"id": artist_id, "name": artist}}]}
        ]
    }


def _fake(monkeypatch, responses):
    calls = []

    def get(path, params):
        calls.append(path)
        if path not in responses:
            raise AssertionError(f"unexpected request: {path}")
        answer = responses[path]
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(mb, "_get", get)
    return calls


def test_pick_genre():
    assert mb.pick_genre([{"name": "rock", "count": 26}, {"name": "progressive rock", "count": 44}]) == "Progressive Rock"
    assert mb.pick_genre([]) == ""


def test_album_genre_from_album(monkeypatch):
    _fake(monkeypatch, {
        "release-group/": _search(title="The Dark Side of the Moon"),
        "release-group/rg1": {"genres": [{"name": "rock", "count": 26}, {"name": "progressive rock", "count": 44}]},
    })
    assert mb.album_genre("Pink Floyd", "The Dark Side of the Moon") == ("Progressive Rock", "album")


def test_falls_back_to_artist(monkeypatch):
    _fake(monkeypatch, {
        "release-group/": _search(artist="Portishead", title="Dummy"),
        "release-group/rg1": {"genres": []},
        "artist/ar1": {"genres": [{"name": "trip hop", "count": 30}]},
    })
    assert mb.album_genre("Portishead", "Dummy") == ("Trip Hop", "artist")


def test_rejects_other_artist(monkeypatch):
    calls = _fake(monkeypatch, {"release-group/": _search(artist="The Flaming Lips")})
    assert mb.album_genre("Pink Floyd", "The Dark Side of the Moon") == ("", "not found")
    assert calls == ["release-group/"]


def test_artist_match_ignores_case_and_accents(monkeypatch):
    _fake(monkeypatch, {
        "release-group/": _search(artist="Beyoncé", title="Lemonade"),
        "release-group/rg1": {"genres": [{"name": "r&b", "count": 5}]},
    })
    assert mb.album_genre("beyonce", "Lemonade") == ("R&B", "album")


def test_low_score_not_found(monkeypatch):
    _fake(monkeypatch, {"release-group/": _search(score=70)})
    assert mb.album_genre("Pink Floyd", "Dark") == ("", "not found")


def test_network_error_is_error_not_not_found(monkeypatch):
    _fake(monkeypatch, {"release-group/": LookupError("down")})
    assert mb.album_genre("Pink Floyd", "Dark") == ("", "error")


def test_query_escapes_quotes(monkeypatch):
    seen = {}

    def get(path, params):
        seen.update(params)
        return {"release-groups": []}

    monkeypatch.setattr(mb, "_get", get)
    mb.album_genre('A "B"', "C")
    assert 'artist:"A \\"B\\""' in seen["query"]


class _Clock:
    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def test_throttle(monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(mb.time, "monotonic", clock.monotonic)
    monkeypatch.setattr(mb.time, "sleep", clock.sleep)
    monkeypatch.setattr(mb, "_last", 0.0)
    stamps = []

    def urlopen(request, timeout):
        stamps.append(clock.now)
        assert request.get_header("User-agent") == "pld-music-player/0.1"
        return io.BytesIO(json.dumps({"ok": 1}).encode())

    monkeypatch.setattr(mb.urllib.request, "urlopen", urlopen)
    assert mb._get("artist/x", {"inc": "genres"}) == {"ok": 1}
    mb._get("artist/y", {"inc": "genres"})
    assert stamps[1] - stamps[0] >= 1.0


def test_get_retries_with_backoff_then_fails(monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(mb.time, "monotonic", clock.monotonic)
    monkeypatch.setattr(mb.time, "sleep", clock.sleep)
    attempts = []

    def urlopen(request, timeout):
        attempts.append(1)
        raise OSError("503")

    monkeypatch.setattr(mb.urllib.request, "urlopen", urlopen)
    with pytest.raises(LookupError):
        mb._get("artist/x", {})
    assert len(attempts) == 6
    assert [s for s in clock.sleeps if s >= 2] == [2, 4, 8, 16, 30]


def test_get_recovers_after_rate_limit(monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(mb.time, "monotonic", clock.monotonic)
    monkeypatch.setattr(mb.time, "sleep", clock.sleep)
    attempts = []

    def urlopen(request, timeout):
        attempts.append(1)
        if len(attempts) < 3:
            raise OSError("503")
        return io.BytesIO(b'{"genres": []}')

    monkeypatch.setattr(mb.urllib.request, "urlopen", urlopen)
    assert mb._get("artist/x", {}) == {"genres": []}


def _titled(title, artist="Art"):
    found = _search(artist=artist)
    found["release-groups"][0]["title"] = title
    return found


def test_rejects_other_album_of_same_artist(monkeypatch):
    _fake(monkeypatch, {
        "release-group/": _titled("Greatest Hits II"),
        "release-group/rg1": {"genres": [{"name": "rock", "count": 3}]},
    })
    assert mb.album_genre("Art", "Greatest Hits") == ("", "not found")


def test_title_match_ignores_punctuation_and_editions(monkeypatch):
    for local, remote in [("You've Come a Long Way, Baby", "You’ve Come a Long Way, Baby"),
                          ("Dummy", "Dummy (Deluxe Edition)"), ("Dummy [Remastered]", "Dummy")]:
        _fake(monkeypatch, {
            "release-group/": _titled(remote),
            "release-group/rg1": {"genres": [{"name": "big beat", "count": 3}]},
        })
        assert mb.album_genre("Art", local) == ("Big Beat", "album"), local


def test_malformed_response_is_not_found(monkeypatch):
    found = _titled("Dummy")
    found["release-groups"][0]["artist-credit"][0]["artist"] = None
    _fake(monkeypatch, {"release-group/": found, "release-group/rg1": {"genres": []}})
    assert mb.album_genre("Art", "Dummy") == ("", "not found")


def test_search_leaves_out_bracketed_editions(monkeypatch):
    seen = {}

    def get(path, params):
        seen.update(params)
        return {"release-groups": []}

    monkeypatch.setattr(mb, "_get", get)
    mb.album_genre("Dire Straits", "Brothers In Arms (Remastered 1996)")
    assert 'releasegroup:"Brothers In Arms"' in seen["query"]
