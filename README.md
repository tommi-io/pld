# pld

A music player for the terminal, built with [Textual](https://textual.textualize.io/) and
[mpv](https://mpv.io/). It plays your local library and, when a song isn't there, finds it on
YouTube Music and downloads it with the right tags into `Artist/Album/Title.ext`.

## Features

- **Local library** indexed in SQLite (fast search, accent-insensitive, incremental rescans).
- **Views as modules**: albums, artists, songs, online. Choose which ones are active, and in what order, from the config file.
- **Queue** backed by mpv's playlist: add, *play next*, remove, clear, jump to a track, **shuffle** the songs still to come, **repeat** the queue or one song.
- **Session resume**: reopen pld and the queue is back where you left it, paused at the same point.
- **Online search** on YouTube Music and **download** with yt-dlp as MP3, M4A or Opus, with title, artist, album artist, track number, year and cover art. Tracks are queued as soon as each one is ready, so an album starts playing after its first song.
- **Media keys** (Linux): the keyboard's play/pause/next/previous keys, the desktop's media controls (GNOME, KDE...) and `playerctl` drive pld, and show the song with its cover. It uses MPRIS over D-Bus.
- **Desktop notifications** when a song starts, with the album cover (optional).
- **Playlists** kept as plain M3U8 files in `<music folder>/Playlists/`: add songs from anywhere with `P`, reorder them, remove them.
- **Everything configurable** in one file: colors, pane width, views, seek and volume steps, download format and quality, notifications, and every keyboard shortcut.

## Requirements

- Linux (developed on Fedora, in Alacritty) or Windows 10/11 (use Windows Terminal). macOS should work apart from notifications, but is untested.
- Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).
- [mpv](https://mpv.io/) and [ffmpeg](https://ffmpeg.org/), both on your `PATH`. MP3 output needs ffmpeg built with `libmp3lame` (on Fedora, the RPM Fusion build; the usual Windows builds include it); M4A and Opus don't re-encode, so they don't.
- Optional, for notifications: `notify-send` (package `libnotify`) and a running notification daemon on Linux; the `winotify` package on Windows (installed automatically).

### Windows setup

```powershell
winget install astral-sh.uv
winget install Gyan.FFmpeg
scoop bucket add extras
scoop install mpv      # or any mpv build that puts mpv.exe on your PATH
```

Check with `mpv --version` and `ffmpeg -version`, then continue with the install steps below.

#### Smart App Control

Windows 11's Smart App Control only runs programs that are signed or that Microsoft already
knows, and it has no per-app exceptions. Some of what pld uses is unsigned: the `pld.exe`
launcher that `uv tool install` builds on your machine, the Python that uv downloads, and
most mpv and ffmpeg builds. To keep Smart App Control on:

- install Python from [python.org](https://www.python.org/downloads/) or the Microsoft Store
  (both are signed), and tell uv to use it: `setx UV_PYTHON_PREFERENCE only-system`
  (open a new terminal afterwards);
- start pld with `uv run python -m pld` from the project folder instead of `pld`.

If something is still blocked, this PowerShell command lists which files it stopped:

```powershell
Get-WinEvent -LogName "Microsoft-Windows-CodeIntegrity/Operational" |
  Where-Object Id -in 3033,3034,3077 |
  Select-Object -First 20 TimeCreated, Message | Format-List
```

Think twice before turning Smart App Control off: on many Windows 11 versions it can only be
turned back on by resetting Windows.

## Install

```bash
git clone https://github.com/tommi-io/pld.git
cd pld
uv tool install .      # puts `pld` on your PATH
# or, without installing:
uv run pld
# or, without the pld launcher (see Smart App Control above):
uv run python -m pld
```

On Linux and macOS, install the manual page so `man pld` works:

```bash
install -Dm644 man/pld.1 ~/.local/share/man/man1/pld.1
```

Or read it without installing: `man -l man/pld.1` (macOS: `man ./man/pld.1`).

## First run

```bash
pld config      # choose the folder with your music
pld scan        # build the index (re-run after adding files; only changed files are re-read)
pld             # open the interface
```

Press `?` inside the app for the list of shortcuts.

Other commands: `pld search <words>`, `pld play <words>`, `pld settings` (prints where the config file is).

### Genres

`pld genres` looks up a genre on [MusicBrainz](https://musicbrainz.org) for every album
that has songs without one (the album's most voted genre, or else the artist's), and
writes a preview file you can edit: nothing is changed yet. Then:

```bash
pld genres apply   # write the genres into the files (songs that have a genre are left alone)
pld genres undo    # put the files back as they were before 'apply'
```

In the Genres view, genres can be shown as they are in the files (`style = "specific"`,
the default) or grouped into broad ones (`"simple"`: Progressive Rock and Classic Rock
under Rock, Big Beat under Electronic…). Files are never changed. To move a genre to
another group:

```toml
[genres]
style = "simple"

[genres.groups]
"New Wave" = "Pop"
```

Downloads can get their album's genre automatically: set `genres = true` in the
`[download]` section of the config file (off by default).

## Configuration

`~/.config/pld/config.toml` (Windows: `%APPDATA%\pld\config.toml`) is created on first run, with a comment on every line. Delete a line to get its default back; changes apply on the next start. Mistakes never stop the app: the offending line is ignored and a warning appears on startup.

```toml
[layout]
queue_width = 33            # % of the width

[views]
enabled = ["album", "artist", "genre", "playlists", "online"] # order of the tabs; the first is the start view

[playback]
seek_seconds = 10
volume_step = 5
resume = true               # reopen with the last queue, song and position (paused)
media_keys = true           # Linux: media keys and desktop controls (MPRIS)

[download]
format = "opus"             # "mp3", "m4a" or "opus"
mp3_bitrate = 256           # mp3 only

[notifications]
enabled = true
cover = true

[keys]
play_pause = "space"
quit = "ctrl+q,f10"
```

## Library layout

Downloads are saved as:

```
<music folder>/<album artist>/<album>/<title>.<ext>
```

Albums are grouped by *album artist* (the `albumartist` tag, or the artist without
"feat." / "ft."), so a song with guests stays in its album.

## Notes

- The index and caches live in `~/.cache/pld/` (Windows: `%LOCALAPPDATA%\pld\cache`); your files are never modified.
- The queue is saved in `session.json`, next to `config.toml`. Delete it to start with an empty queue.
- Recent versions of yt-dlp may need a JavaScript runtime (deno or node) for YouTube. If downloads fail with an error about it, install one.
- For personal use. Downloading from YouTube may go against its terms of service in your country or for your use: that is your responsibility.

## License

MIT licence
