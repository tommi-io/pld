# Genre View Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Genres view (genre → album → songs) where `a` on a genre queues all its songs, and a `[download] genres` option (default false) gating the MusicBrainz lookup on downloads.

**Architecture:** Three library queries over `tracks.genre` plus a `Genre` type; a `GenreView(LibraryTree)` registered in `views.AVAILABLE`; one bool setting read by the downloader.

**Tech Stack:** Python ≥3.11, Textual (Tree), sqlite3, pytest.

**Spec:** `docs/superpowers/specs/2026-12-06-genre-view-design.md`

## Global Constraints

- Search is unchanged: `hay` does not include the genre.
- View: `NAME = "genre"`, `LABEL = "Genres"`, border title `Genres (<n>)`. Genre nodes sorted case-insensitively; the empty genre is shown last as `(no genre)`, only if such songs match.
- Album label under a genre: `f"{album}  —  {album_artist}"` (same as the Album view).
- Genre → tracks order: album artist (NOCASE), album (NOCASE), track, title.
- Setting: `[download] genres = false` default; template line `genres = false  # look up the album's genre on MusicBrainz when downloading`.
- `DEFAULT_VIEWS = ["album", "artist", "genre", "playlists", "all", "online"]`.
- UI and code comments in English. Tests never touch the user's files (conftest redirects).

## Review Focus

1. **Songs with no genre** (new downloads with the option off) → a `(no genre)` node, last, whose `a` queues exactly those songs. (Task 2 test `test_no_genre_node_last_and_selectable`.)
2. **Search matching nothing** → empty view, `total == 0`, no crash. (Task 2 test `test_genre_view_empty_search`.)
3. **Non-boolean `download.genres`** (e.g. `"yes"`) → warning, value false. (Task 1 test `test_download_genres_bad`.)
4. **Option off** → MusicBrainz never called during downloads. (Task 1 test `test_download_skips_genre_when_off`.)
5. **Album with songs in two genres** → listed under both genres. (Task 2 test `test_album_under_each_of_its_genres`.)

---

### Task 1: `[download] genres` option

**Files:**
- Modify: `src/pld/settings.py` (parse + template), `src/pld/downloader.py` (`_genre`), `README.md` (one line under Genres)
- Test: `tests/test_settings.py`, `tests/test_downloader.py`

**Interfaces:**
- Produces: `load_settings()[0].download.genres: bool` (allowed key `"genres"` in the `download` section).
- `downloader._genre(t, genres)` returns `""` without calling `album_genre` when `D.genres` is false.

- [ ] **Step 1: Write failing tests:** `test_download_genres_default` (`_parse({}, w).download.genres is False`, no warnings), `test_download_genres_true`, `test_download_genres_bad` (`"yes"` → False and one warning mentioning `download.genres`); in `test_downloader.py`, `test_download_skips_genre_when_off` (monkeypatch `D.genres = False`, `album_genre` raising AssertionError if called → file downloaded, no genre). Existing downloader genre tests set `D.genres = True` via monkeypatch.
- [ ] **Step 2: Run** `uv run pytest tests/test_settings.py tests/test_downloader.py -q` — Expected: new tests FAIL.
- [ ] **Step 3: Implement** with `_bool_option(download, "genres", False, warnings, "download")`; add the template line after `mp3_bitrate`.
- [ ] **Step 4: Run** `uv run pytest -q` — Expected: all pass.
- [ ] **Step 5: Commit** `git commit -m "Option [download] genres: look up genres on downloads (off by default)"`

### Task 2: Genre queries and the Genres view

**Files:**
- Modify: `src/pld/library.py`, `src/pld/views.py`, `src/pld/settings.py` (`DEFAULT_VIEWS`), `README.md` (views list, if it lists them)
- Test: `tests/test_genre_view.py` (new)

**Interfaces:**
- Produces in `library.py`: `class Genre(NamedTuple): name: str` (`""` = no genre); `search_genres(query: str) -> list[Genre]` (genres of the songs matching `_where(query)`, NOCASE order, `""` last); `genre_albums(genre: Genre) -> list[Album]`; `genre_tracks(genre: Genre) -> list[Track]`.
- Produces in `views.py`: `GenreView(LibraryTree)`; `LibraryTree.selected_tracks` returns `genre_tracks` for a `Genre` node; `on_tree_node_expanded` fills a `Genre` node with `Album` nodes. Album nodes keep the existing expansion (all the album's songs).

- [ ] **Step 1: Write failing tests** (fixture: temp music dir of `tests/audio.make_mp3` files with EasyID3 artist/album/title and `write_genre`, then `scan`):
  - `test_search_genres_sorted_no_genre_last`: genres `"rock"`, `"Big Beat"`, `""` → `[Genre("Big Beat"), Genre("rock"), Genre("")]`.
  - `test_search_genres_filters_by_query`: query matching only a Big Beat song's title → `[Genre("Big Beat")]`.
  - `test_genre_tracks_order`: two albums, out-of-order track numbers → sorted by album artist, album, track.
  - `test_album_under_each_of_its_genres`: one album, songs in "Funk" and "Soul" → `genre_albums` of both contains it.
  - `test_genre_view_tree` (Textual `App.run_test` with a tiny app composing `GenreView`): after `load("")`, root children labels are the genre names, `border_title == "Genres (2)"`; expanding the first adds `Album` children labelled `"Album  —  Artist"`; with the cursor on the genre node `selected_tracks() == genre_tracks(...)`.
  - `test_no_genre_node_last_and_selectable`: last label `"(no genre)"`; its `selected_tracks()` are exactly the songs without a genre.
  - `test_genre_view_empty_search`: `load("zzzz")` → no children, `total == 0`.
- [ ] **Step 2: Run** `uv run pytest tests/test_genre_view.py -q` — Expected: FAIL (ImportError `Genre`).
- [ ] **Step 3: Implement**; add `GenreView` to `AVAILABLE` and `"genre"` to `DEFAULT_VIEWS` after `"artist"`.
- [ ] **Step 4: Run** `uv run pytest -q` — Expected: all pass.
- [ ] **Step 5: Manual check** (no audio): `uv run python -c "from pld.library import search_genres; print(search_genres('')[:5])"` on the real index → real genre names.
- [ ] **Step 6: Commit** `git commit -m "Genres view: genre → album → songs"`

### Task 3: Enable it for the user

- [ ] **Step 1:** In `~/.config/pld/config.toml`, change `enabled = ["album", "artist", "playlists", "online"]` to `enabled = ["album", "artist", "genre", "playlists", "online"]` and add `"genre"` to the "Disponibili" comment line above it (approved by the user in the design conversation). No other change to that file.
- [ ] **Step 2:** `uv run python -c "from pld.settings import load_settings; s, w = load_settings(); print(s.views, s.download.genres, w)"` — Expected: views include `genre`, `False`, no warnings.
