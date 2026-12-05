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
