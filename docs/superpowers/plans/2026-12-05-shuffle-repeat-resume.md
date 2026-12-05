# Shuffle, Repeat and Session Resume Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a shuffle action, a repeat mode and automatic session resume to pld.

**Architecture:** Pure logic (shuffle order, session file) lives in two new small modules with unit tests. `Player` gains thin mpv wrappers (move, repeat, restore). `PldApp` wires keys, the bottom-bar indicator and save/restore. mpv and `self.queue` must stay aligned: every reorder is applied to both, one move at a time.

**Tech Stack:** Python ≥3.11, Textual, mpv JSON IPC, pytest (new dev dependency), `tests/fake_mpv.py`.

**Spec:** `docs/superpowers/specs/2026-12-05-shuffle-repeat-resume-design.md`

## Global Constraints

- Shuffle only reorders the songs **after** the one playing; earlier songs and the current one keep their positions; playback is not interrupted. With nothing playing (`player.index is None`), the whole queue is shuffled.
- Repeat cycles `"off"` → `"all"` → `"one"` → `"off"`. mpv: `loop-playlist` `"inf"`/`"no"`, `loop-file` `"inf"`/`"no"`.
- Bottom bar shows `repeat all` / `repeat one` next to the volume; nothing when off.
- Session file: `config_dir() / "session.json"`. Holds tracks (all `Track` fields), index, position, repeat, volume.
- Restored queue starts **paused**; restoring raises no desktop notification.
- `[playback] resume = true` (default true) in config.toml; when false, the session is neither read nor written.
- Default keys: `shuffle = "s"`, `repeat = "r"`. UI text is English.
- Tests never touch the user's real `~/.config/pld` or `~/.cache/pld`, and never play real audio (fake mpv; any manual check with real mpv uses `--ao=null`).
- Python 3.11 compatible (CI runs 3.11 and 3.15 on Linux and Windows).

## Review Focus

1. **Startup failure must not wipe the session**: if mpv fails to start, `on_unmount` runs with an empty queue — the saved session must survive. (Task 5 test `test_failed_start_keeps_session`.)
2. **Corrupt or hand-edited session.json** (bad JSON, wrong types, index out of range) → treated as no session, app starts normally. (Task 2 tests.)
3. **Pressing `s` twice quickly / a song ending mid-shuffle**: the queue must still match mpv's playlist. Shuffle runs as an exclusive worker and applies each move to mpv and `self.queue` together. (Task 5 test `test_shuffle_keeps_mirror_aligned`.)
4. **Saved current song deleted from disk**: resume at the next surviving song, position 0; if none follows, load the queue without a current song. (Task 2 tests.)
5. **Repeat-all looping back to the restored song** must start it from 0, not from the saved position (so no per-file `start=` option). (Task 3 test `test_restore_seeks_once`.)

---

### Task 1: Test setup and shuffle ordering

**Files:**
- Modify: `pyproject.toml` (dev group: `pytest`), `.github/workflows/ci.yml` (add step `uv run pytest -q` after the IPC smoke test)
- Create: `tests/conftest.py`, `src/pld/shuffle.py`, `tests/test_shuffle.py`

**Interfaces:**
- Produces: `shuffle_order(n: int, current: int | None, rng: random.Random | None = None) -> list[int]` — a permutation of `range(n)`; entries `0..current` unchanged, the rest shuffled (all shuffled when `current is None`).
- Produces: `moves_for(order: list[int]) -> list[tuple[int, int]]` — the `(src, dst)` sequence of single moves that turns `range(n)` into `order`, each with `src > dst` (mpv's `playlist-move src dst` then puts the entry exactly at `dst`).

- [ ] **Step 1: `uv add --dev pytest`; write `tests/conftest.py`**

At import time (before any `pld` import) point `XDG_CONFIG_HOME`, `XDG_CACHE_HOME`, `APPDATA`, `LOCALAPPDATA` at a fresh `tempfile.mkdtemp()` directory, so tests never read or write the user's files.

- [ ] **Step 2: Write failing tests in `tests/test_shuffle.py`**

```python
def test_keeps_played_and_current(): 
    order = shuffle_order(10, 3, random.Random(1))
    assert order[:4] == [0, 1, 2, 3] and sorted(order) == list(range(10))
def test_nothing_playing_shuffles_all():
    assert sorted(shuffle_order(10, None, random.Random(1))) == list(range(10))
    assert shuffle_order(10, None, random.Random(1)) != list(range(10))
def test_current_is_last(): assert shuffle_order(5, 4) == [0, 1, 2, 3, 4]
def test_empty(): assert shuffle_order(0, None) == [] and moves_for([]) == []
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
```

- [ ] **Step 3: Run `uv run pytest tests/test_shuffle.py -q`** — Expected: FAIL (module missing).

- [ ] **Step 4: Implement `src/pld/shuffle.py`**

`moves_for`: walk targets `i = 0..n-1` on a simulated list `cur = list(range(n))`; find `j = cur.index(order[i])`; if `j != i` emit `(j, i)` and apply `cur.insert(i, cur.pop(j))`.

- [ ] **Step 5: Run `uv run pytest -q`** — Expected: PASS.

- [ ] **Step 6: Commit** `git commit -m "Shuffle ordering helpers and pytest setup"`

---

### Task 2: Session file

**Files:**
- Create: `src/pld/session.py`, `tests/test_session.py`

**Interfaces:**
- Consumes: `Track` (`pld.library`), `config_dir()` (`pld.paths`)
- Produces:
  - `@dataclass Session: tracks: list[Track]; index: int | None; position: float; repeat: str; volume: float`
  - `session_path() -> Path` → `config_dir() / "session.json"`
  - `save(s: Session) -> None` — atomic: write `session.json.tmp`, then `os.replace`. Swallows `OSError`.
  - `load() -> Session | None` — `None` if missing, unreadable, invalid JSON, or wrong shape (tracks not a list of 5-field records, index not int/None or out of range, repeat not in `("off", "all", "one")`, numbers not numbers).
  - `prune(s: Session, exists: Callable[[str], bool] = os.path.exists) -> Session` — drops tracks whose file is missing. If the current track survives, index follows it and position is kept; if it is gone, index = the next surviving track (position 0), or `None` if none follows.

- [ ] **Step 1: Write failing tests**

```python
def test_round_trip(): save(S); assert load() == S          # S: 3 tracks, index 1, position 42.5, "all", 70.0
def test_missing_file(): session_path().unlink(missing_ok=True); assert load() is None
@pytest.mark.parametrize("text", ["{", "[]", '{"tracks": 3}', '{"tracks": [], "index": 5, "position": 0, "repeat": "off", "volume": 100}',
                                  '{"tracks": [], "index": null, "position": 0, "repeat": "loop", "volume": 100}'])
def test_bad_file(text): session_path().write_text(text); assert load() is None
def test_prune_keeps_current(): # tracks a,b,c, index 2 (c), a missing
    p = prune(Session([a, b, c], 2, 30.0, "off", 100.0), lambda path: path != a.path)
    assert p.tracks == [b, c] and p.index == 1 and p.position == 30.0
def test_prune_current_missing(): # b missing, index 1
    p = prune(Session([a, b, c], 1, 30.0, "off", 100.0), lambda path: path != b.path)
    assert p.tracks == [a, c] and p.index == 1 and p.position == 0.0
def test_prune_current_missing_at_end(): # c missing, index 2
    p = prune(Session([a, b, c], 2, 30.0, "off", 100.0), lambda path: path != c.path)
    assert p.tracks == [a, b] and p.index is None
```

- [ ] **Step 2: Run `uv run pytest tests/test_session.py -q`** — Expected: FAIL.
- [ ] **Step 3: Implement `src/pld/session.py`.** JSON shape: `{"tracks": [[path, artist, album, track, title], ...], "index": ..., "position": ..., "repeat": ..., "volume": ...}`.
- [ ] **Step 4: Run `uv run pytest -q`** — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Session file: save, load and prune missing songs"`

---

### Task 3: Player operations

**Files:**
- Modify: `src/pld/player.py`, `tests/fake_mpv.py`
- Create: `tests/test_player.py`

**Interfaces:**
- Produces on `Player`:
  - `repeat: str` attribute, initially `"off"`
  - `async move(src: int, dst: int) -> None` → `playlist-move src dst`
  - `async set_repeat(mode: str) -> None` → sets `loop-playlist` (`"inf"` if mode == "all" else `"no"`) and `loop-file` (`"inf"` if mode == "one" else `"no"`), then `self.repeat = mode`
  - `async restore(paths: list[str], index: int | None, position: float, volume: float) -> None` — sets `pause` true and `volume`; `loadfile` every path with `"append"`; if `index` is not None: `playlist-play-index index`, wait (≤5 s, poll 0.05 s) until `self.index == index and self.duration > 0`, then `seek position absolute` if `position > 0`. Never use a per-file `start=` option (Review Focus 5).
  - `async playlist_paths() -> list[str]` → `get_property playlist`, returns each entry's `"filename"` (used by tests to check alignment).
- fake_mpv must support: `set_property` (pause → emit; volume → emit; loop-* → store), `get_property playlist` (list of `{"filename": ...}`), `playlist-move` (mpv semantics; adjust `pos` if the playing entry moves), `playlist-play-index` (→ `start_playing`), `seek ... absolute` (store), `loadfile` with `"append"` that does not start playback. Also make `"replace"` actually replace.

- [ ] **Step 1: Write failing tests** (each a sync test running `asyncio.run(...)` with `Player(mpv_command=[sys.executable, FAKE_MPV])`; reuse an `until()` helper like `ipc_smoke.py`'s)

```python
def test_move_reorders(): # enqueue a,b,c,d; move(3, 1) → playlist_paths() == [a, d, b, c]
def test_set_repeat(): # set_repeat("one") → player.repeat == "one"; fake stored loop-file "inf", loop-playlist "no"
def test_restore_paused_at_index(): # restore([a,b,c], 1, 0, 60) → index == 1, paused, volume 60, playlist_paths() == [a,b,c]
def test_restore_seeks_once(): # restore([a,b], 1, 42.0, 100) → fake received exactly one seek, (42.0, "absolute"); no loadfile carried a start= option
def test_restore_without_current(): # restore([a,b], None, 0, 100) → playlist_paths() == [a,b], player.index is None
```

To assert what the fake received, have fake_mpv answer `get_property` for a test-only property `fake-log` with the list of commands it handled.

- [ ] **Step 2: Run `uv run pytest tests/test_player.py -q`** — Expected: FAIL.
- [ ] **Step 3: Implement the fake_mpv additions and the `Player` methods.**
- [ ] **Step 4: Run `uv run pytest -q && uv run python tests/ipc_smoke.py`** — Expected: PASS and "IPC smoke test: OK".
- [ ] **Step 5: Commit** `git commit -m "Player: move, repeat and restore"`

---

### Task 4: Settings and keys

**Files:**
- Modify: `src/pld/keys.py`, `src/pld/settings.py`, `src/pld/widgets.py` (HELP), `README.md`
- Create: `tests/test_settings.py`

**Interfaces:**
- Produces: `KEYS["shuffle"] = ("s", "shuffle the songs after the current one")`, `KEYS["repeat"] = ("r", "repeat: off / queue / song")`
- Produces: `settings.playback.resume: bool` (default `True`); `"resume"` allowed in `[playback]`; template line `resume = true  # reopen with the last queue, song and position (paused)`
- HELP "Playback" section gains `(_keys("shuffle"), "Shuffle the rest of the queue")` and `(_keys("repeat"), "Repeat: off / queue / song")`.
- README: mention shuffle, repeat and resume in Features; add `resume = true` to the `[playback]` example.

- [ ] **Step 1: Write failing tests** (call `settings._parse(data, warnings)` directly)

```python
def test_resume_default(): assert _parse({}, w := []).playback.resume is True and w == []
def test_resume_false(): assert _parse({"playback": {"resume": False}}, []).playback.resume is False
def test_resume_bad(): w = []; assert _parse({"playback": {"resume": "no"}}, w).playback.resume is True and w
def test_new_keys(): k = _parse({}, []).keys; assert k["shuffle"] == "s" and k["repeat"] == "r"
def test_default_keys_have_no_conflicts(): w = []; _parse({}, w); assert not any("more than one action" in x for x in w)
```

- [ ] **Step 2: Run `uv run pytest tests/test_settings.py -q`** — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run `uv run pytest -q`** — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Settings: shuffle and repeat keys, playback.resume"`

---

### Task 5: Wire it into the app

**Files:**
- Modify: `src/pld/tui.py`, `src/pld/widgets.py` (NowPlaying), `src/pld/__init__.py` (only if it constructs `PldApp` with arguments)
- Create: `tests/test_app.py`

**Interfaces:**
- Consumes: Tasks 1–4.
- Produces:
  - `PldApp.__init__(self, mpv_command: list[str] | None = None)` → passed to `Player`.
  - `ACTIONS["shuffle"] = ("shuffle", "Shuffle")`, `ACTIONS["repeat"] = ("cycle_repeat", "Repeat")`
  - `action_shuffle` — runs `self.shuffle_queue()` as a worker with `group="shuffle", exclusive=True`; `shuffle_queue` computes `shuffle_order(len(self.queue), self.player.index)`, and for each `(src, dst)` of `moves_for` awaits `player.move(src, dst)` **then** applies the same move to `self.queue`; finally `render_queue()` and `notify("Queue shuffled")`. Fewer than 2 songs to shuffle → do nothing.
  - `action_cycle_repeat` — next mode, `player.set_repeat`, `notify(f"Repeat: {mode}")`, save session.
  - `save_session()` — no-op if `not S.playback.resume` or `not self._session_ready`; else `session.save(Session(self.queue, index, self.player.position, self.player.repeat, self.player.volume))`, with `index = self.player.index` if a song is current else `None`. Called at the end of `render_queue()` (covers every queue and current-song change), after repeat changes, and in `on_unmount` **before** `player.close()`.
  - `self._session_ready: bool` — `False` until `on_mount` has started mpv and finished restoring (Review Focus 1).
  - In `on_mount`, after `player.start()` succeeds and `S.playback.resume` is true: `s = session.load()`; if `s`: `s = session.prune(s)`; set `self.queue = s.tracks`; set `self._notified = (s.index, s.tracks[s.index].path)` when index is not None (no notification); `await player.restore(...)`, `await player.set_repeat(s.repeat)`; on `RuntimeError` notify a warning. Then `_session_ready = True` and `render_queue()`.
  - `NowPlaying.show`: append `  repeat all` / `  repeat one` after the volume when `player.repeat != "off"`; include `player.repeat` in its redraw key.

- [ ] **Step 1: Write failing tests** with `PldApp(mpv_command=[sys.executable, FAKE_MPV])` and `app.run_test()` inside `asyncio.run`; session written by `session.save` beforehand where needed.

```python
def test_resume_restores_queue_paused(): # save Session([a,b,c] (real temp files), 1, 0, "all", 80) → after mount: app.queue == [a,b,c], player.index == 1, paused, player.repeat == "all"
def test_resume_off_ignores_session(): # monkeypatch S.playback.resume = False → app.queue == []
def test_failed_start_keeps_session(): # mpv_command=[sys.executable, "-c", "raise SystemExit(1)"] → session.json unchanged after exit
def test_shuffle_keeps_mirror_aligned(): # 8 songs, play index 2, press "s" twice → [t.path for t in app.queue] == await app.player.playlist_paths(); first 3 unchanged
def test_repeat_cycles(): # press "r" three times → player.repeat goes "all", "one", "off"
def test_quit_saves_session(): # enqueue 2 songs, quit → session.load().tracks == those 2
```

Track files must exist on disk (create empty files in a temp dir) because `prune` checks `os.path.exists`.

- [ ] **Step 2: Run `uv run pytest tests/test_app.py -q`** — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run `uv run pytest -q && uv run python tests/ipc_smoke.py`** — Expected: all PASS.
- [ ] **Step 5: Manual check** with real mpv muted: temporarily run `PldApp(mpv_command=["mpv", "--ao=null"])` via `uv run python -c "from pld.tui import PldApp; PldApp(['mpv','--ao=null']).run()"`: queue an album, play the 3rd song, press `s` (first 3 unchanged, music not interrupted), `r` (bar shows `repeat all`), quit, reopen (same queue, paused, same position).
- [ ] **Step 6: Commit** `git commit -m "Shuffle, repeat and session resume in the app"`
