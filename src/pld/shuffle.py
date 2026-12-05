"""Shuffling the queue: which order, and how to reach it with mpv's playlist-move."""

import random


def shuffle_order(n: int, current: int | None, rng: random.Random | None = None) -> list[int]:
    """A new order for a queue of n songs, as a list of the old positions.

    The songs up to and including the current one stay where they are (already played,
    and playing); only those after it are shuffled. With nothing playing, all are.
    """
    keep = 0 if current is None else current + 1
    rest = list(range(keep, n))
    (rng or random).shuffle(rest)
    return list(range(min(keep, n))) + rest


def moves_for(order: list[int]) -> list[tuple[int, int]]:
    """The (src, dst) moves that turn range(len(order)) into order, one at a time.

    Every move has src > dst: mpv's "playlist-move src dst" then puts the entry exactly
    at dst (moving forward would land it one place earlier).
    """
    cur = list(range(len(order)))
    moves = []
    for i, wanted in enumerate(order):
        j = cur.index(wanted, i)
        if j != i:
            moves.append((j, i))
            cur.insert(i, cur.pop(j))
    return moves
