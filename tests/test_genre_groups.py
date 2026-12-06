from pld.genre_groups import broad_genre, group_genres
from pld.library import Genre


def test_builtin_and_keywords():
    expected = {
        "Progressive Rock": "Rock", "Classic Rock": "Rock", "Alternative Metal": "Metal",
        "Pop Punk": "Punk", "Big Beat": "Electronic", "Acid Jazz": "Jazz",
        "Alternative Hip Hop": "Hip Hop", "Synth-Pop": "Pop", "Idm": "Electronic",
        "Alternative R&B": "R&B", "Rock": "Rock",
    }
    assert {name: broad_genre(name) for name in expected} == expected


def test_unknown_genre_stays():
    assert broad_genre("Zeuhl") == "Zeuhl"
    assert broad_genre("") == ""


def test_override_is_case_insensitive():
    assert broad_genre("New Wave", {"new wave": "Pop"}) == "Pop"


def test_override_creates_new_group():
    assert broad_genre("Emo", {"Emo": "Sad Stuff"}) == "Sad Stuff"


def test_group_genres():
    genres = [Genre("Big Beat"), Genre("Classic Rock"), Genre("Progressive Rock"), Genre("")]
    assert group_genres(genres) == [
        Genre("Electronic", ("Big Beat",)),
        Genre("Rock", ("Classic Rock", "Progressive Rock")),
        Genre(""),
    ]


def test_genre_specific():
    assert Genre("Funk").specific == ("Funk",)
    assert Genre("Rock", ("A", "B")).specific == ("A", "B")


def test_override_to_existing_group_in_other_case():
    assert broad_genre("Emo", {"Emo": "rock"}) == "Rock"
    assert group_genres([Genre("Rock"), Genre("Emo")], {"Emo": "rock"}) == [Genre("Rock", ("Emo", "Rock"))]


def test_groups_differing_only_in_case_merge():
    assert group_genres([Genre("Zeuhl"), Genre("Magma")], {"Magma": "zeuhl"}) == [Genre("Zeuhl", ("Magma", "Zeuhl"))]


def test_template_example_changes_something():
    import re

    from pld.settings import COLORS, _template

    text = _template({n: v for n, (v, _) in COLORS.items()})
    specific, broad = re.search(r'# "([^"]+)" = "([^"]+)"  # where a genre goes', text).groups()
    assert broad_genre(specific) != broad


def test_builtin_group_spelling_wins_over_tag_case():
    assert group_genres([Genre("rock"), Genre("Classic Rock")]) == [Genre("Rock", ("Classic Rock", "rock"))]
