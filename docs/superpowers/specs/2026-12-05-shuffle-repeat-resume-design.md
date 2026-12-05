# Shuffle, repeat and session resume — design

## Why
Everyday player features that pld lacks: mixing up a queue, looping it or one song,
and finding the queue where you left it when you reopen the app.

## Goals
- **Shuffle** (action, key `s`): reorders the queue once, visibly.
- **Repeat** (mode, key `r`): cycles off → whole queue → current song → off.
- **Session resume**: on start, the queue, the current song, its position, the repeat
  mode and the volume come back as they were.

## Non-goals
- A "random next song" shuffle mode that leaves the queue order alone (approach B, rejected).
- Undoing a shuffle.
- More than one saved session, or naming sessions.

## Anti-goals
- The queue on screen must never disagree with what mpv will play.
- Reopening the app must not start music on its own.

## Approaches (shuffle)
- **A. Shuffle the queue in place** — chosen. The queue shown is the real order.
- **B. Random-next mode** — keeps the order but the queue no longer tells you what plays next. Rejected.

## Design
**Shuffle.** Only the songs after the one playing are shuffled: the songs already played
(before it) and the song playing stay where they are, and playback is not interrupted.
With nothing playing, the whole queue is shuffled. The new order is computed in Python and applied to mpv with `playlist-move`, and
`self.queue` is reordered the same way, so the two copies stay aligned (mpv's own
`playlist-shuffle` would leave us guessing the new order). A short message confirms it.

**Repeat.** Uses mpv's `loop-playlist` (whole queue) and `loop-file` (one song). The bottom
bar shows the mode next to the volume (`repeat all` / `repeat one`; nothing when off).

**Session.** Saved to `session.json` in `config_dir()`, next to `config.json`: the queue's
tracks (all `Track` fields, so no library lookup is needed), the current index, the
position, the repeat mode and the volume. Written on exit (`on_unmount`) and whenever the
queue or the current song changes, so a crash loses at most the position within one song.
On start, files that no longer exist are dropped (the index follows), and the queue is
loaded into mpv **paused** at the saved position. Restoring does not raise a desktop
notification. `[playback] resume = true` in config.toml turns it off.

**Keys.** `shuffle = "s"`, `repeat = "r"` in `keys.py`, configurable like every other key,
and listed in the help pane.

## Left to the builder
- Exact mpv commands to load the queue paused at a position (e.g. `pause=yes` before `loadfile ... start=<s>`).
- Wording of messages and of the bar indicator.
- Unit tests for the shuffle ordering and session save/load (round trip, missing files),
  plus a check with `tests/fake_mpv.py`.
