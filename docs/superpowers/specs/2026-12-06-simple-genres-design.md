# Simple or specific genres in the Genres view — design (short)

## Why
pld writes specific genres (MusicBrainz's most voted: "Progressive Rock", "Big Beat").
Some people prefer broad genres ("Rock", "Electronic"). Each user should be able to choose,
without changing their files.

## Goals
- `[genres] style = "specific"` (default, today's behaviour) or `"simple"` in config.toml.
- With `"simple"`, the Genres view groups specific genres under broad ones: "Rock" holds
  Progressive Rock, Classic Rock, Rock…; under it the albums, then the songs. `a` on a broad
  genre queues all the songs of all its specific genres.
- A built-in mapping specific → broad, correctable per genre in `[genres.groups]`:
  `"New Wave" = "Rock"`.

## Non-goals / anti-goals
- **Files are never changed**: tags keep the specific genre; `pld genres` and downloads are
  unchanged. Switching style is reversible by editing one line.
- No switching key in the app (config only, applied on next start, like every setting).
- Search unchanged.

## Approaches
- A. Built-in table only — not overridable; broad grouping is a matter of taste.
- **B. Built-in table + per-genre overrides in config.toml** — chosen by the user.
- C. External hierarchy (Wikidata, Discogs) — network/account dependency. Rejected.
  (MusicBrainz's API was checked: it exposes no genre → parent-genre relations.)

## Design
- **Mapping** `broad_genre(name, overrides) -> str`, case-insensitive on the specific name:
  1. the user's override, if any;
  2. an explicit built-in table for names that do not say what they are
     (Big Beat, Trip Hop, IDM, House, Downtempo, Ambient → Electronic; Grunge, Emo → Rock…);
  3. keyword rules, most specific family first: metal → Metal, hip hop/rap → Hip Hop,
     jazz → Jazz, punk → Punk, electro/techno/house/edm → Electronic, rock → Rock,
     pop → Pop, folk, blues, soul/r&b/funk, country, classical, reggae, …;
  4. otherwise the genre stays as it is (its own group).
  The empty genre stays "(no genre)".
- **Settings**: section `[genres]` with `style` (`"specific"` | `"simple"`, anything else →
  warning, specific) and sub-table `groups` (string → string; a non-string value → warning,
  ignored). Both documented in the config template (groups as a commented example) and README.
- **View**: in simple style the genre nodes are the broad names (sorted case-insensitively,
  "(no genre)" last); each node carries the specific genres it stands for, and the album and
  track queries take that set. In specific style nothing changes.

## Left to the builder (my calls, correctable)
- The exact built-in table and keyword list, tuned so the user's 56 current genres land
  sensibly; the result is shown to the user before merging.
- Where the mapping lives (a small `genre_groups.py` module is the obvious place).
