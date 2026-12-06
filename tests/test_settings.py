from pld.settings import _parse


def test_resume_default():
    warnings = []
    assert _parse({}, warnings).playback.resume is True
    assert warnings == []


def test_resume_false():
    assert _parse({"playback": {"resume": False}}, []).playback.resume is False


def test_resume_bad():
    warnings = []
    assert _parse({"playback": {"resume": "no"}}, warnings).playback.resume is True
    assert any("playback.resume" in w for w in warnings)


def test_new_keys():
    keys = _parse({}, []).keys
    assert keys["shuffle"] == "s"
    assert keys["repeat"] == "r"


def test_default_keys_have_no_conflicts():
    warnings = []
    _parse({}, warnings)
    assert not any("more than one action" in w for w in warnings)


def test_media_keys_default_and_off():
    assert _parse({}, []).playback.media_keys is True
    assert _parse({"playback": {"media_keys": False}}, []).playback.media_keys is False


def test_download_genres_default():
    warnings = []
    assert _parse({}, warnings).download.genres is False
    assert warnings == []


def test_download_genres_true():
    assert _parse({"download": {"genres": True}}, []).download.genres is True


def test_download_genres_bad():
    warnings = []
    assert _parse({"download": {"genres": "yes"}}, warnings).download.genres is False
    assert len(warnings) == 1 and "download.genres" in warnings[0]


def test_genres_defaults():
    warnings = []
    genres = _parse({}, warnings).genres
    assert (genres.style, genres.groups, warnings) == ("specific", {}, [])


def test_genres_simple_and_groups():
    genres = _parse({"genres": {"style": "simple", "groups": {"New Wave": "Rock"}}}, []).genres
    assert (genres.style, genres.groups) == ("simple", {"New Wave": "Rock"})


def test_genres_bad_style():
    warnings = []
    assert _parse({"genres": {"style": "broad"}}, warnings).genres.style == "specific"
    assert len(warnings) == 1 and "genres.style" in warnings[0]


def test_genres_bad_groups():
    warnings = []
    assert _parse({"genres": {"groups": "x"}}, warnings).genres.groups == {}
    assert len(warnings) == 1
    warnings = []
    assert _parse({"genres": {"groups": {"A": 3, "B": "Rock"}}}, warnings).genres.groups == {"B": "Rock"}
    assert len(warnings) == 1
