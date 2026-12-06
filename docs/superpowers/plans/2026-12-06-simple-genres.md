# Simple Genres Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `[genres] style = "simple"` makes the Genres view group specific genres under broad ones (built-in mapping + per-genre overrides in `[genres.groups]`), without touching any file.

**Architecture:** A pure module `genre_groups.py` maps a specific genre to a broad one and groups `Genre` values. `Genre` gains the set of specific genres it stands for; the genre queries take that set. Settings parse the new section; `GenreView` groups when the style is simple.

**Tech Stack:** Python ≥3.11, Textual, sqlite3, pytest.

**Spec:** `docs/superpowers/specs/2026-12-06-simple-genres-design.md`

## Global Constraints

- Files and tags are never changed by this feature; search unchanged.
- `style` values: `"specific"` (default) | `"simple"`. Changes apply on next start.
- Mapping order: user override → built-in table → keyword rules (most specific family first) → the genre itself. All name comparisons case-insensitive. The empty genre is never mapped: it stays `Genre("")`, shown last as `(no genre)`.
- Broad names are written in Title Case as given in the table (`"Rock"`, `"Hip Hop"`, `"Electronic"`, `"R&B"`); an override's value is used exactly as written.
- Config template: under `[genres]`: `style = "specific"  # "specific" (Progressive Rock, Big Beat…) or "simple" (Rock, Electronic…) in the Genres view` and a commented example `# [genres.groups]` / `# "New Wave" = "Rock"  # where a genre goes in the simple style`.

## Review Focus

1. **Override written in different case** (`"new wave" = "Rock"` vs tag "New Wave") → applies. (Task 1 `test_override_is_case_insensitive`.)
2. **Override to a new name** (`"Emo" = "Sad Stuff"`) → a new broad group "Sad Stuff". (Task 1 `test_override_creates_new_group`.)
3. **Genre no rule knows** ("Zeuhl") → its own group "Zeuhl". (Task 1 `test_unknown_genre_stays`.)
4. **Bad config**: `style = "broad"` → warning, specific; `groups = "x"` or a non-string value → warning, ignored. (Task 2 tests.)
5. **Simple style with a search**: a broad group appears if any of its specific genres has a matching song; `a` on it queues all songs of all its specific genres. (Task 3 `test_simple_view_search_and_selection`.)

---

### Task 1: The mapping

**Files:** Create `src/pld/genre_groups.py`, `tests/test_genre_groups.py`. Modify `src/pld/library.py` (`Genre`).

**Interfaces:**
- `Genre(NamedTuple)`: `name: str`, `members: tuple[str, ...] = ()` — the specific genres it stands for; empty means `(name,)`. Property `specific -> tuple[str, ...]` returns `members or (name,)`. Existing `Genre("Funk")` calls keep working.
- `broad_genre(name: str, overrides: dict[str, str] | None = None) -> str` — `""` → `""`.
- `group_genres(genres: list[Genre], overrides: dict[str, str] | None = None) -> list[Genre]` — one `Genre(broad, members=tuple(sorted specifics))` per broad name, sorted case-insensitively, `Genre("")` (if present) last and unchanged.

Built-in table (exact, keys compared case-insensitively): Big Beat, Trip Hop, IDM, House, Downtempo, Ambient, Breakbeat, Drum And Bass, Dubstep, Synthwave, Vaporwave → `Electronic`; Grunge, Emo, Shoegaze, Britpop, New Wave → `Rock`; Disco → `Pop`; Lo-Fi → `Hip Hop`; Bossa Nova, Samba → `Latin`; Soundtrack, Video Game Music → `Soundtrack`.

Keyword rules, in this order, matched as substrings of the lowercased name: `metal`→Metal; `hip hop`, `hip-hop`, `rap`, `trap`→Hip Hop; `jazz`→Jazz; `punk`, `hardcore`→Punk; `electro`, `techno`, `trance`, `edm`, `house`→Electronic; `rock`→Rock; `pop`→Pop; `r&b`, `soul`, `funk`→R&B; `folk`→Folk; `blues`→Blues; `country`→Country; `classical`, `baroque`, `opera`→Classical; `reggae`, `ska`, `dub`→Reggae.

- [ ] **Step 1: Write failing tests:**
  - `test_builtin_and_keywords`: `{"Progressive Rock":"Rock","Classic Rock":"Rock","Alternative Metal":"Metal","Pop Punk":"Punk","Big Beat":"Electronic","Acid Jazz":"Jazz","Alternative Hip Hop":"Hip Hop","Synth-Pop":"Pop","Idm":"Electronic","Alternative R&B":"R&B","Rock":"Rock"}` each through `broad_genre`.
  - `test_unknown_genre_stays`: `"Zeuhl"` → `"Zeuhl"`; `""` → `""`.
  - `test_override_is_case_insensitive`: `broad_genre("New Wave", {"new wave": "Pop"}) == "Pop"`.
  - `test_override_creates_new_group`: `broad_genre("Emo", {"Emo": "Sad Stuff"}) == "Sad Stuff"`.
  - `test_group_genres`: input `[Genre("Big Beat"), Genre("Classic Rock"), Genre("Progressive Rock"), Genre("")]` → `[Genre("Electronic", ("Big Beat",)), Genre("Rock", ("Classic Rock", "Progressive Rock")), Genre("")]`.
  - `test_genre_specific`: `Genre("Funk").specific == ("Funk",)`; `Genre("Rock", ("A","B")).specific == ("A","B")`.
- [ ] **Step 2: Run** `uv run pytest tests/test_genre_groups.py -q` — Expected: FAIL (module missing).
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q` — Expected: all pass.
- [ ] **Step 5: Commit** `git commit -m "Map specific genres to broad ones"`

### Task 2: Settings

**Files:** Modify `src/pld/settings.py` (parse + template), `README.md` (Genres section). Test: `tests/test_settings.py`.

**Interfaces:** `load_settings()[0].genres.style: str` (`"specific"`/`"simple"`), `.genres.groups: dict[str, str]`.

- [ ] **Step 1: Write failing tests:** `test_genres_defaults` (style specific, groups `{}`, no warnings); `test_genres_simple_and_groups` (`{"genres": {"style": "simple", "groups": {"New Wave": "Rock"}}}`); `test_genres_bad_style` (`"broad"` → specific, one warning naming `genres.style`); `test_genres_bad_groups` (`"groups": "x"` → `{}` + warning; `"groups": {"A": 3, "B": "Rock"}` → `{"B": "Rock"}` + one warning).
- [ ] **Step 2: Run** `uv run pytest tests/test_settings.py -q` — Expected: new tests FAIL.
- [ ] **Step 3: Implement** with `_section(data, "genres", {"style", "groups"}, warnings)`; add the template lines from Global Constraints; README: a short paragraph under "Genres" showing both keys.
- [ ] **Step 4: Run** `uv run pytest -q` — Expected: all pass.
- [ ] **Step 5: Commit** `git commit -m "Settings: [genres] style and groups"`

### Task 3: The view in simple style

**Files:** Modify `src/pld/library.py` (`genre_albums`, `genre_tracks` use `genre.specific` with `genre IN (…)`), `src/pld/views.py` (`GenreView.load`). Test: `tests/test_genre_view.py`.

**Interfaces:** Consumes `group_genres` (Task 1), `settings.genres` (Task 2). `views.py` reads the settings at import like `P`: `G = load_settings()[0].genres`; tests monkeypatch `views.G`.

- [ ] **Step 1: Write failing tests:**
  - `test_genre_queries_take_members`: songs in "Classic Rock" and "Progressive Rock" → `genre_tracks(Genre("Rock", ("Classic Rock","Progressive Rock")))` returns both; `genre_albums` both albums.
  - `test_simple_view_groups`: style simple, songs in "Big Beat", "Progressive Rock", none → root labels `["Electronic", "Rock", "(no genre)"]`, `border_title == "Genres (3)"`.
  - `test_simple_view_search_and_selection`: songs "Praise You" (Big Beat) and "Other" (House) and "Rocky" (Rock) → `load("praise")` shows `["Electronic"]`; its `selected_tracks()` returns both "Praise You" and "Other" (the search picks which groups are listed; a group always holds all its specific genres, as in the specific style a genre holds all its songs).
  - `test_specific_view_unchanged`: style specific → labels are the specific names (existing tests keep passing).
- [ ] **Step 2: Run** `uv run pytest tests/test_genre_view.py -q` — Expected: new tests FAIL.
- [ ] **Step 3: Implement.** In simple style: `groups = group_genres(search_genres(""), G.groups)`, then keep the groups whose name is the broad name of at least one genre in `search_genres(query)` (for `""` that is all of them).
- [ ] **Step 4: Run** `uv run pytest -q` — Expected: all pass.
- [ ] **Step 5: Commit** `git commit -m "Genres view: simple style groups genres"`

### Task 4: Show the user their grouping

- [ ] **Step 1:** `uv run python -c "from pld.library import search_genres; from pld.genre_groups import group_genres; [print(g.name, '<-', ', '.join(g.specific)) for g in group_genres(search_genres(''))]"` on the real index (read-only). Report the result to the user before merging; adjust the table if they ask.
