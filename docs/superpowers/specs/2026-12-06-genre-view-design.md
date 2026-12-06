# Genre view and download-genre option — design (short)

## Why
Every song now has a genre (`pld genres`). The user wants to browse the library by genre
in the app, and to choose whether downloads look up a genre on MusicBrainz (off by default).

## Goals
- A **Genres** view: genre → album → songs, like the Album and Artist views.
- `a` (add) on a genre queues all its songs; play-next and add-to-playlist work on it too.
- `[download] genres = false` in config.toml: when true, downloads look up the album's
  genre on MusicBrainz (current behaviour); when false (default), they skip the lookup.

## Non-goals / anti-goals
- The search is **not** changed: `hay` does not include the genre.
- No genre lookup during scans; no writing genres outside `pld genres` and downloads.

## Approaches
Only one sensible way: views are pluggable (`views.AVAILABLE`, `LibraryTree`), so the
genre view is one more `LibraryTree` subclass with its library queries. Alternatives
(a genre filter on the Album view, a genre column in Songs) do not give genre → album → songs.

## Design
- **View** `GenreView`: `NAME = "genre"`, `LABEL = "Genres"`. Root children: genres that have
  at least one song matching the query (same `hay` filter as the Album view), sorted
  case-insensitively; songs with an empty genre go under a last node `(no genre)`.
  Expanding a genre lists its albums (`Album`, label `album  —  album artist`, sorted by
  album artist then album); expanding an album lists all its songs (existing behaviour).
  An album with songs in several genres appears under each of them.
- **Selection**: a genre node → all its songs ordered by album artist, album, track, title.
- **Settings**: `download.genres` (bool, default false) parsed like the other options,
  documented in the config template and the README. Downloader calls MusicBrainz only
  when it is true.
- **Defaults**: `"genre"` added to `DEFAULT_VIEWS` after `"artist"`. After implementation,
  add `"genre"` to the user's own `views.enabled` after `"artist"` (approved).

## Left to the builder
- Name of the genre data type (must be distinguishable from an artist `str`).
- Tests' exact shape.
