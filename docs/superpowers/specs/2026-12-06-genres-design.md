# Automatic genres — design

## Why
Only 236 of 2371 songs in the library have a genre. The user wants every song to have
one, written **in the files**, because the music folder is synced to their phone and
the genre must show up there too.

## Goals
- Every album gets one **specific** genre (e.g. "Progressive Rock", "Big Beat"),
  written into all of its files.
- The user can review and correct the genres before anything is written.
- Everything written can be undone.
- Songs downloaded from YouTube Music get a genre too, so the library stays complete.
- pld reads the genre from the files and keeps it in its index.

## Non-goals
- Genre per single song (it is per album).
- Using the genre in the TUI (filter, shuffle by genre): a later feature.
- Multiple genres per file.

## Anti-goals
- Lumping specific genres into broad ones ("Progressive Rock" must not become "Rock").
- Changing a file the user did not approve in the preview.
- Touching the audio or the other tags.

## Approaches (source)
- **A. MusicBrainz** — chosen. Curated genre list (no "seen live"-style noise), votes per
  genre, free, no key. Weak spot: little-known albums may have no votes.
- **B. Last.fm** — better coverage, but free-form noisy tags and an API key. Rejected.
- **C. Discogs** — precise styles, but needs an account token and per-edition matching. Rejected.

## Design
**Command `pld genres`**, three steps:

1. `pld genres` (preview): groups the indexed songs by (album artist, album). Albums whose
   files all already have a genre are skipped. For each other album it searches
   MusicBrainz for the release group (album artist + album title), takes the genre with
   the most votes; with no album genres it falls back to the artist's top genre; with
   nothing at all the album is left blank. Writes a preview file the user can edit:
   one line per album, `genre <TAB> album artist <TAB> album <TAB> source`
   (source = album / artist / not found). Prints where it is and a summary.
2. `pld genres apply`: reads the (possibly edited) preview file, saves an undo log with
   each file's previous genre, then writes the genre into every file of each album with a
   non-empty genre. Files that already have a genre are left alone.
3. `pld genres undo`: restores the previous genres from the undo log (removes the tag
   where there was none).

**Details**
- MusicBrainz names are lowercase: they are written in Title Case ("progressive rock" →
  "Progressive Rock"), matching the tags already in the library.
- At most one request per second, generic User-Agent; about 200 albums take 4–5 minutes,
  with progress printed. A failed request is retried once, then the album is marked
  "not found" instead of stopping the run.
- Only a match with a good search score is accepted (artist and album both matching);
  otherwise the album is "not found", better blank than wrong.
- Preview file and undo log go in pld's cache folder.
- Writing uses the same mutagen tag code as the downloader (mp3/m4a/opus).

**Downloader.** After downloading an album/song, the genre is looked up on MusicBrainz
the same way (once per album) and written with the other tags. If the lookup fails, the
download is not affected.

**Scanner.** `read_tags` also reads `genre`; the `tracks` table gets a `genre` column
(the existing index is migrated or rebuilt on the next scan).

## Left to the builder
- Exact search query and score threshold, tuned on the real library.
- Preview file format details (comments, header line).
- How the DB column is migrated.
