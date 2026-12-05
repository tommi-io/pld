import io
import json

import pytest

from pld import musicbrainz as mb


def _search(artist="Pink Floyd", score=100, rg_id="rg1", artist_id="ar1"):
    return {
        "release-groups": [
            {"id": rg_id, "score": score, "artist-credit": [{"name": artist, "artist": {"id": artist_id, "name": artist}}]}
        ]
    }


def _fake(monkeypatch, responses):
    calls = []

    def get(path, params):
        calls.append(path)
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
        "release-group/": _search(),
        "release-group/rg1": {"genres": [{"name": "rock", "count": 26}, {"name": "progressive rock", "count": 44}]},
    })
    assert mb.album_genre("Pink Floyd", "The Dark Side of the Moon") == ("Progressive Rock", "album")


def test_falls_back_to_artist(monkeypatch):
    _fake(monkeypatch, {
        "release-group/": _search(artist="Portishead"),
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
        "release-group/": _search(artist="Beyoncé"),
        "release-group/rg1": {"genres": [{"name": "r&b", "count": 5}]},
    })
    assert mb.album_genre("beyonce", "Lemonade") == ("R&B", "album")


def test_low_score_not_found(monkeypatch):
    _fake(monkeypatch, {"release-group/": _search(score=70)})
    assert mb.album_genre("Pink Floyd", "Dark") == ("", "not found")


def test_network_error_not_found(monkeypatch):
    _fake(monkeypatch, {"release-group/": LookupError("down")})
    assert mb.album_genre("Pink Floyd", "Dark") == ("", "not found")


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
    assert len(attempts) == 4
    assert [s for s in clock.sleeps if s >= 2] == [2, 4, 8]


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
