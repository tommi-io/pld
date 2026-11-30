# pld

A music player for the terminal, built with [Textual](https://textual.textualize.io/) and
[mpv](https://mpv.io/). It plays your local library and, when a song isn't there, finds it on
YouTube Music and downloads it with the right tags into `Artist/Album/Title.ext`.

> The interface is in Italian.

## Features

- **Local library** indexed in SQLite (fast search, accent-insensitive, incremental rescans).
- **Views as modules**: albums, artists, songs, online. Choose which ones are active, and in what order, from the config file.
- **Queue** backed by mpv's playlist: add, *play next*, remove, clear, jump to a track.
- **Online search** on YouTube Music and **download** with yt-dlp as MP3, M4A or Opus, with title, artist, album artist, track number, year and cover art. Tracks are queued as soon as each one is ready, so an album starts playing after its first song.
- **Desktop notifications** when a song starts, with the album cover (optional).
- **Everything configurable** in one file: colors, pane width, views, seek and volume steps, download format and quality, notifications, and every keyboard shortcut.

## Requirements

- Linux (developed on Fedora, in Alacritty).
- Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).
- [mpv](https://mpv.io/) and [ffmpeg](https://ffmpeg.org/). MP3 output needs ffmpeg built with `libmp3lame` (on Fedora, the RPM Fusion build); M4A and Opus don't re-encode, so they don't.
- Optional: `notify-send` (package `libnotify`) and a running notification daemon, for notifications.

## Install

```bash
git clone https://github.com/<your-user>/pld.git
cd pld
uv tool install .      # puts `pld` on your PATH
# or, without installing:
uv run pld
```

## First run

```bash
pld config      # choose the folder with your music
pld scan        # build the index (re-run after adding files; only changed files are re-read)
pld             # open the interface
```

Press `?` inside the app for the list of shortcuts.

Other commands: `pld search <words>`, `pld play <words>`, `pld settings` (prints where the config file is).

## Configuration

`~/.config/pld/config.toml` is created on first run, with a comment on every line. Delete a line to get its default back; changes apply on the next start. Mistakes never stop the app: the offending line is ignored and a warning appears on startup.

```toml
[layout]
queue_width = 33            # % of the width

[views]
enabled = ["album", "artist", "online"]   # order of the tabs; the first is the start view

[playback]
seek_seconds = 10
volume_step = 5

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

- The index and caches live in `~/.cache/pld/`; your files are never modified.
- Recent versions of yt-dlp may need a JavaScript runtime (deno or node) for YouTube. If downloads fail with an error about it, install one.
- For personal use. Downloading from YouTube may go against its terms of service in your country or for your use: that is your responsibility.

## License

Choose one (for example MIT) and add a `LICENSE` file.
