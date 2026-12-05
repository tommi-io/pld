import pytest

from pld.library import Track
from pld.session import Session, load, prune, save, session_path

a = Track("/m/a.mp3", "A", "Al", 1, "Song A")
b = Track("/m/b.mp3", "B", "Al", 2, "Song B")
c = Track("/m/c.mp3", "C", "Al", 3, "Song C")


def test_round_trip():
    s = Session([a, b, c], 1, 42.5, "all", 70.0)
    save(s)
    assert load() == s


def test_round_trip_without_current():
    s = Session([a], None, 0.0, "off", 100.0)
    save(s)
    assert load() == s


def test_missing_file():
    session_path().unlink(missing_ok=True)
    assert load() is None


@pytest.mark.parametrize(
    "text",
    [
        "{",
        "[]",
        '{"tracks": 3}',
        '{"tracks": [], "index": 5, "position": 0, "repeat": "off", "volume": 100}',
        '{"tracks": [], "index": null, "position": 0, "repeat": "loop", "volume": 100}',
        '{"tracks": [["/a", "A", "Al", 1]], "index": null, "position": 0, "repeat": "off", "volume": 100}',
        '{"tracks": [["/a", "A", "Al", "x", "T"]], "index": null, "position": 0, "repeat": "off", "volume": 100}',
        '{"tracks": [], "index": null, "position": "0", "repeat": "off", "volume": 100}',
        '{"tracks": [], "index": true, "position": 0, "repeat": "off", "volume": 100}',
        '{"tracks": [], "index": null, "position": 0, "repeat": "off", "volume": NaN}',
        '{"tracks": [], "index": null, "position": Infinity, "repeat": "off", "volume": 100}',
        '{"tracks": [], "index": null, "position": -3, "repeat": "off", "volume": 100}',
        '{"tracks": [], "index": null, "position": 0, "repeat": "off", "volume": -5}',
        '{"tracks": [], "index": null, "position": 0, "repeat": "off", "volume": 131}',
    ],
)
def test_bad_file(text):
    session_path().parent.mkdir(parents=True, exist_ok=True)
    session_path().write_text(text, encoding="utf-8")
    assert load() is None


def test_prune_keeps_current():
    p = prune(Session([a, b, c], 2, 30.0, "off", 100.0), lambda path: path != a.path)
    assert p.tracks == [b, c] and p.index == 1 and p.position == 30.0


def test_prune_current_missing():
    p = prune(Session([a, b, c], 1, 30.0, "off", 100.0), lambda path: path != b.path)
    assert p.tracks == [a, c] and p.index == 1 and p.position == 0.0


def test_prune_current_missing_at_end():
    p = prune(Session([a, b, c], 2, 30.0, "off", 100.0), lambda path: path != c.path)
    assert p.tracks == [a, b] and p.index is None
