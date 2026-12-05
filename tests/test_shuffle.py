import random

from pld.shuffle import moves_for, shuffle_order


def test_keeps_played_and_current():
    order = shuffle_order(10, 3, random.Random(1))
    assert order[:4] == [0, 1, 2, 3]
    assert sorted(order) == list(range(10))


def test_nothing_playing_shuffles_all():
    assert sorted(shuffle_order(10, None, random.Random(1))) == list(range(10))
    assert shuffle_order(10, None, random.Random(1)) != list(range(10))


def test_current_is_last():
    assert shuffle_order(5, 4) == [0, 1, 2, 3, 4]


def test_empty():
    assert shuffle_order(0, None) == []
    assert moves_for([]) == []


def test_moves_reproduce_order():
    for seed in range(50):
        order = shuffle_order(12, 2, random.Random(seed))
        cur = list(range(12))
        for src, dst in moves_for(order):
            assert src > dst
            cur.insert(dst, cur.pop(src))
        assert cur == order


def test_moves_touch_nothing_before_current():
    order = shuffle_order(12, 5, random.Random(7))
    assert all(dst > 5 for _, dst in moves_for(order))
