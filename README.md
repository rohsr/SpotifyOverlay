# Spotify Overlay

![Overlay settings showing the Sunburst layout](preview.png)

A customizable Spotify remote for Windows. Desktop mode shows a clickable player above desktop apps
and borderless games. Fullscreen mode sends the track title and artist to RivaTuner Statistics Server (RTSS),
the on-screen display used by MSI Afterburner.

It reads what is playing from the Spotify desktop app through Windows' own media controls (the same info the Windows volume flyout shows). That means **no Spotify Web API, no developer key, no login and no internet calls**.

## What it can do

- Song title, artist, album, album art, elapsed and total time, a progress bar you can click or drag to seek
- Play/pause, next, previous, shuffle, repeat, plus a volume slider (Spotify's own slider in the Windows volume mixer)
- **Never steals focus**: clicking it keeps your game or app as the active window
- **Hover to reveal**: any element can show always, only on hover, or only when not hovered (for example, animated bars that turn into playback buttons when you hover, like Game Bar)
- **Opacity** for normal, hovered and faded states, with optional auto-fade after a few seconds and a short light-up when the song changes
- **Click-through mode**: the mouse goes straight through to the game, and you control music with hotkeys
- **Scales with size**: resize the overlay and every element, text and icon scales with it
- **Layout editor on the overlay itself**: drag any element anywhere, resize it with handles, and snap to a grid
- **Per-element styling**: color (fixed or theme accent), size, bold/italic/uppercase, alignment, scrolling long text, corner rounding, button style (plain or circle), progress bar thickness, knob and track colour
- **Backgrounds**: solid, gradient, blurred album art, or none (floating text)
- 9 built-in presets, plus save/load/import/export of your own themes
- Global hotkeys that work inside games, a tray icon, and start with Windows
- Mouse wheel changes volume. Over the progress bar, the wheel seeks.

## Install (Windows 10/11, x64)

1. Double-click **SpotifyOverlay-2.1.0-Setup.exe**.
2. Complete the installer, then use the Spotify Overlay desktop or Start menu shortcut.
3. Open Spotify and play a song. Right-click the overlay for Settings.

The installer includes a private Python runtime and all dependencies. You do not
need Python, pip, an API key, or an internet connection during installation.
It installs for your Windows account without administrator privileges.
This build is unsigned, so Windows may display an unknown-publisher warning.

To update, quit the app from its tray menu and run the new installer. Existing
settings, themes and profiles remain in `%APPDATA%\SpotifyOverlay`.
Uninstall through Windows Settings > Apps; preferences are preserved.

### Running from source

Install Python 3.13 (x64), then use `install.bat`. This developer path downloads
packages and requires internet access. The setup EXE above does not.
Use `run.bat --demo` to preview without Spotify, or `run_debug.bat` for logs.
To enable RTSS from source, run `py -3 packaging/build_windows.py --rtss-only` once in the Visual Studio
x64 Native Tools Command Prompt. The installer already includes this component.

## Fullscreen games

1. Start [RivaTuner Statistics Server](https://www.guru3d.com/download/rtss-rivatuner-statistics-server-download/).
   If MSI Afterburner already installed RTSS, use that copy.
2. In RTSS, enable its on-screen display for your game. Open the game's profile if you use per-game settings.
3. In Spotify Overlay, open **Settings > Overlay > Display mode** and choose **Fullscreen via RivaTuner**.
4. Play a song and open the game. RTSS displays the song and artist in its OSD. Change its position and
   size in RTSS and control playback with the global hotkeys.

The connection status reflects whether Spotify Overlay can reach RTSS. In-game visibility depends on
the game, graphics API and anti-cheat. The app returns to the desktop overlay when RTSS is unavailable.
Select **Desktop / borderless** to use the interactive card, including the **Sunburst** preset with
round album art and animated rays.

## Using it

| Action | How |
|---|---|
| Move | Drag empty space on the overlay |
| Resize | Drag an edge or the corner grip. Proportions are kept; hold **Shift** to stretch |
| Seek | Click or drag the progress bar, or scroll over it |
| Volume | Scroll anywhere on the overlay, or use the volume element. Click the speaker to mute |
| Menu | Right-click the overlay or the tray icon |
| Settings | Tray icon > Settings, double-click the tray icon, or **Ctrl+Alt+S** |
| Open Spotify | Double-click the album art or title |

### Default hotkeys (change them in Settings > Hotkeys)

| Hotkey | Does |
|---|---|
| Ctrl+Alt+Space | Play / pause |
| Ctrl+Alt+Right / Left | Next / previous track |
| Ctrl+Alt+Up / Down | Volume up / down |
| Ctrl+Alt+H | Show / hide overlay |
| Ctrl+Alt+T | Toggle click-through |
| Ctrl+Alt+E | Toggle the layout editor |
| Ctrl+Alt+S | Open settings |
| Ctrl+Alt+I | Hold to interact in click-through mode |

Your keyboard's media keys keep working with Spotify as usual.

## Customising

- Choose a layout in **Settings > Overlay**, or right-click the overlay and choose **Themes**.
  **Gaming** has a compact header that expands on hover. **Sunburst** is a circular player based on the sketch.
- Use **Edit layout on overlay** to drag and resize elements. Hold Shift to skip the grid. The
  **Advanced > Elements** tab has exact positions, visibility and style. Undo, redo and cancel are available during editing.
- Set background, accent and font in **Advanced > Style**. Save, import or export a theme there, or save a profile
  that also includes placement and behavior. Startup, display mode and global hotkeys are shared across profiles.
- Use **Advanced > Behavior** for fading, the animation rate, snap-to-edges, position lock and media source.
  Animated bars and rays move during playback and settle when paused.

### Theme file format

Themes are plain JSON in `%APPDATA%\SpotifyOverlay\themes`. Each element has a `rect` of `[x, y, width, height]` as fractions of the overlay (0 to 1), which is why everything scales. Text `size` is a fraction of the element's own height. Colors are `#RRGGBB` or `accent`.

```json
"title": { "visible": true, "rect": [0.42, 0.11, 0.54, 0.16], "show": "always",
           "color": "#FFFFFF", "size": 0.78, "bold": true, "align": "left", "marquee": true }
```

## Troubleshooting

- **RTSS says connected but the track is missing:** check that RTSS can show its own OSD in the same game
  and that OSD support is enabled for that profile. If the game restricts RTSS, **Desktop / borderless**
  and the game's **Borderless** video option are the fallback.
- **"Spotify is not running" while Spotify is open:** play a song once. Also check that Windows' media flyout (press a volume key) shows Spotify. If it does not, update Spotify. Settings > Advanced > Help shows what the overlay sees.
- **Volume slider is greyed out:** Spotify only appears in the Windows mixer after it has played some audio.
- **A hotkey says unavailable:** another program already uses it. Pick a different one.
- **Nothing appears at all:** run `run_debug.bat` and read the console, or the log at `%APPDATA%\SpotifyOverlay\log.txt`. You can reset everything with `run.bat --reset`.
- **Overlay is off-screen:** Settings > Advanced > Behavior > Move to top-left.

## Rebuild the installer

In the Visual Studio x64 Native Tools Command Prompt with Python 3.10+ and NSIS 3 installed,
run `build_exe.bat` or:

```text
python packaging/build_windows.py --makensis <path-to-makensis>
```

The same script works on x86-64 Linux with NSIS, GCC and GNU binutils. It verifies all downloaded wheel hashes
and the official CPython embedded-runtime checksum, then builds a Windows launcher
and an offline NSIS installer. Output: `dist/SpotifyOverlay-2.1.0-Setup.exe`.
The payload includes `BUILD_MANIFEST.json`; output checksums are in `dist/SHA256SUMS.txt`.

The included GitHub Actions workflow runs Windows regression tests, checks native
backend imports, smoke-tests the bundled UI, and uploads the installer artifact.
It does not publish a release automatically.

### Tests

```text
python -m pip install PySide6-Essentials==6.8.3 pytest==8.3.5
python -m pytest tests -q
```

Tests cover configuration recovery, theme validation, profiles, history, monitor
geometry, playback failure/fallback, unavailable controls, temporary interaction,
and live preview. `run.pyw --smoke-test` opens the demo UI and exits automatically.

### Verification

The tests cover theme migration, playback animation, overlay output switching, and RTSS slot ownership.
The Windows bundle check exercises a separate shared-memory mapping to verify that the native component
publishes and clears the OSD text. Checking visibility in a real fullscreen game requires RTSS and Windows.

## Files

```
run.pyw                 start without a console window
install.bat / run.bat   setup and launch
spotify_overlay/
  media.py              reads Spotify from Windows media controls, plus mixer volume
  overlay.py            the overlay window: hover, drag, resize, layout editor
  render.py             draws every element; everything scales with the window
  rtss.py               publishes track metadata to RivaTuner
  schema.py             element options and the built-in presets
  settings.py           settings window
  win32.py              no-focus window styles, click-through, global hotkeys
  config.py             settings and saved themes (%APPDATA%\SpotifyOverlay)
  app.py                tray icon and wiring
```

For a source installation, turn off "Start with Windows" in settings, quit from the tray,
then delete the source folder. Preferences are stored separately in `%APPDATA%\SpotifyOverlay`.
