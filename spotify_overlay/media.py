"""Now-playing data source.

Reads Spotify's state from the Windows media session (System Media Transport
Controls, the same thing the Windows volume flyout shows). No Spotify Web API,
no login, no network: the Spotify desktop app publishes this itself.

Threading: every WinRT call happens on one background thread that owns an
asyncio loop. WinRT is never imported on the Qt main thread, because Qt needs
that thread to be single-threaded (STA) and WinRT wants multi-threaded (MTA).
Results reach the UI through Qt signals, which Qt queues across threads.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import queue
import sys
import threading
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

from PySide6.QtCore import QObject, QTimer, Signal

log = logging.getLogger(__name__)

REPEAT_NONE, REPEAT_TRACK, REPEAT_LIST = 0, 1, 2


@dataclass
class MediaState:
    available: bool = False          # a matching media session exists
    backend_ok: bool = True          # the backend itself is working
    message: str = "Waiting for Spotify"
    source_id: str = ""
    title: str = ""
    artist: str = ""
    album: str = ""
    track_key: str = ""
    playing: bool = False
    position: float = 0.0            # seconds, at anchor_mono
    anchor_mono: float = field(default_factory=time.monotonic)
    duration: float = 0.0            # seconds
    shuffle: bool | None = None
    repeat: int | None = None
    can_seek: bool = False
    can_next: bool = True
    can_prev: bool = True
    can_play_pause: bool = True
    can_shuffle: bool = False
    can_repeat: bool = False

    def supports(self, command: str) -> bool:
        return self.available and {
            "toggle": self.can_play_pause, "next": self.can_next,
            "previous": self.can_prev, "seek": self.can_seek,
            "shuffle": self.can_shuffle, "repeat": self.can_repeat,
        }.get(command, False)

    def position_now(self) -> float:
        pos = self.position
        if self.playing:
            pos += time.monotonic() - self.anchor_mono
        if self.duration > 0:
            pos = min(pos, self.duration)
        return max(0.0, pos)


def _secs(td) -> float:
    try:
        return float(td.total_seconds())
    except Exception:
        try:  # some builds hand back raw 100 ns ticks
            return float(td) / 10_000_000.0
        except Exception:
            return 0.0


def _opt(value):
    """WinRT IReference<T> arrives as the value or None; unwrap defensively."""
    if value is None:
        return None
    inner = getattr(value, "value", value)
    return inner


class MediaBackend(QObject):
    """Interface shared by the real backend and the demo backend."""

    commandFailed = Signal(str)
    stateChanged = Signal(object)        # MediaState
    artChanged = Signal(bytes, str)      # image bytes (may be empty), track_key

    def start(self):
        raise NotImplementedError

    def stop(self):
        pass

    # Commands. All are fire-and-forget.
    def play_pause(self):
        self.command("toggle")

    def next(self):
        self.command("next")

    def previous(self):
        self.command("previous")

    def seek(self, seconds: float):
        self.command("seek", seconds)

    def toggle_shuffle(self):
        self.command("shuffle")

    def cycle_repeat(self):
        self.command("repeat")

    def command(self, name: str, arg=None):
        raise NotImplementedError

    def set_source_filter(self, value: str):
        pass


class SmtcBackend(MediaBackend):
    """Spotify (or any player) through Windows' GlobalSystemMediaTransportControls."""

    POLL_PLAYBACK = 2.0   # seconds between playback/timeline reads
    POLL_PROPS = 3.0      # seconds between title/artist reads

    def __init__(self, source_filter: str = "spotify", parent=None):
        super().__init__(parent)
        self._filter = (source_filter or "spotify").lower()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wake: asyncio.Event | None = None
        self._thread = threading.Thread(target=self._run, name="smtc", daemon=True)
        self._stopping = False
        self._state = MediaState()
        self._session = None
        self._last_props = 0.0
        self._art_hash = ""
        self._manager_tokens = []
        self._session_tokens = []
        self._session_dirty = True
        self._command_lock = None
        self._art_retry: list[float] = []
        self._hold_play = (0.0, False)   # (until, value) after a local toggle
        self._hold_seek = (0.0, 0.0)     # (until, position) after a local seek

    # ---- lifecycle -------------------------------------------------------
    def start(self):
        self._thread.start()

    def stop(self):
        self._stopping = True
        self._poke()
        if self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def set_source_filter(self, value: str):
        value = (value or "spotify").lower()
        def change():
            self._filter = value
            self._session_dirty = True
            self._last_props = 0
            if self._wake:
                self._wake.set()
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(change)
        else:
            self._filter = value

    def command(self, name: str, arg=None):
        if self._loop and self._loop.is_running() and not self._stopping:
            future = asyncio.run_coroutine_threadsafe(self._dispatch(name, arg), self._loop)
            future.add_done_callback(self._command_done)

    def _command_done(self, future):
        try:
            future.result()
        except (asyncio.CancelledError, Exception) as exc:
            if not self._stopping:
                log.warning("media command failed: %s", exc)
                self.commandFailed.emit("Playback command could not be completed")

    async def _dispatch(self, name, arg):
        if self._command_lock is None:
            self._command_lock = asyncio.Lock()
        async with self._command_lock:
            try:
                await asyncio.wait_for(self._do(name, arg), timeout=5)
            except asyncio.TimeoutError:
                self._hold_play = (0.0, False)
                self._hold_seek = (0.0, 0.0)
                self._session_dirty = True
                self.commandFailed.emit("Media player did not respond; reconnecting")
                self._poke()

    def _watch(self, obj, event, callback, tokens):
        try:
            token = getattr(obj, "add_" + event)(callback)
            tokens.append((obj, event, token))
        except Exception as exc:
            log.debug("event %s unavailable; polling remains active: %s", event, exc)

    @staticmethod
    def _unwatch(tokens):
        for obj, event, token in tokens:
            try:
                getattr(obj, "remove_" + event)(token)
            except Exception:
                pass
        tokens.clear()

    def _event(self, sessions=False):
        def update():
            if sessions:
                self._session_dirty = True
            self._last_props = 0.0
            if self._wake:
                self._wake.set()
        if self._loop and self._loop.is_running() and not self._stopping:
            self._loop.call_soon_threadsafe(update)

    # ---- thread ---------------------------------------------------------
    def _run(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            loop.run_until_complete(self._main())
        except Exception:
            log.exception("media thread crashed")
        finally:
            self._unwatch(self._session_tokens)
            self._unwatch(self._manager_tokens)
            pending = asyncio.all_tasks(loop)
            for task in pending:
                task.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            self._loop = None
            loop.close()

    def _poke(self):
        if self._loop and self._loop.is_running() and self._wake:
            self._loop.call_soon_threadsafe(self._wake.set)

    async def _main(self):
        self._wake = asyncio.Event()
        try:
            try:
                from winrt.runtime import ApartmentType, init_apartment
                try:
                    init_apartment(ApartmentType.MULTI_THREADED)
                except Exception:
                    pass  # already initialised for this thread
            except Exception:
                pass
            from winrt.windows.media.control import (
                GlobalSystemMediaTransportControlsSessionManager as Manager,
                GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status,
            )
            from winrt.windows.media import MediaPlaybackAutoRepeatMode as RepeatMode
            from winrt.windows.storage.streams import DataReader
        except Exception as exc:  # missing package or not Windows
            log.error("WinRT import failed: %s", exc)
            self._emit(MediaState(backend_ok=False,
                                  message="Windows media packages missing (run install.bat)"))
            return

        self._Status, self._RepeatMode, self._DataReader = Status, RepeatMode, DataReader
        while not self._stopping:
            try:
                self._manager = await asyncio.wait_for(Manager.request_async(), timeout=8)
                break
            except Exception as exc:
                log.warning("SMTC manager failed: %s", exc)
                self._emit(MediaState(backend_ok=False, message="Reconnecting to Windows media controls"))
                try:
                    await asyncio.wait_for(self._wake.wait(), timeout=3)
                except asyncio.TimeoutError:
                    pass
                self._wake.clear()
        if self._stopping:
            return
        for event in ("sessions_changed", "current_session_changed"):
            self._watch(self._manager, event, lambda *_: self._event(True), self._manager_tokens)
        while not self._stopping:
            self._wake.clear()
            try:
                await asyncio.wait_for(self._poll(), timeout=8)
            except Exception as exc:
                log.debug("poll error: %s", exc)
                self._session_dirty = True
                self._art_retry = []
                self._emit(MediaState(backend_ok=False, message="Reconnecting to media player"))
            delay = self.POLL_PLAYBACK
            if self._art_retry:
                delay = min(delay, max(.1, self._art_retry[0] - time.monotonic()))
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass

    # ---- polling --------------------------------------------------------
    def _pick_session(self):
        sessions = list(self._manager.get_sessions())
        if self._filter in ("any", "*", ""):
            cur = self._manager.get_current_session()
            return cur or (sessions[0] if sessions else None)
        for s in sessions:
            try:
                if self._filter in (s.source_app_user_model_id or "").lower():
                    return s
            except Exception:
                continue
        return None

    async def _poll(self):
        candidate = self._pick_session()
        # WinRT can return a fresh Python wrapper on every enumeration. Compare
        # source identity, and rebind on manager events (including same-app restart).
        same_source = (candidate is not None and self._session is not None
                       and candidate.source_app_user_model_id == self._session.source_app_user_model_id)
        new_session = self._session_dirty or not same_source
        session = candidate if new_session else self._session
        self._session_dirty = False
        if new_session:
            self._unwatch(self._session_tokens)
            self._hold_play = (0.0, False)
            self._hold_seek = (0.0, 0.0)
            if session is not None:
                for event in ("media_properties_changed", "playback_info_changed", "timeline_properties_changed"):
                    self._watch(session, event, lambda *_: self._event(), self._session_tokens)
        if session is None:
            self._art_retry = []
            if self._state.available or self._state.message != "No matching media session":
                self._art_hash = ""
                self._emit(MediaState(available=False, message="No matching media session"))
                self.artChanged.emit(b"", "")
            self._session = None
            return
        self._session = session
        st = self._state
        now_mono = time.monotonic()

        info = session.get_playback_info()
        tl = session.get_timeline_properties()
        playing = int(info.playback_status) == int(self._Status.PLAYING)
        controls = info.controls
        shuffle = _opt(info.is_shuffle_active)
        repeat = _opt(info.auto_repeat_mode)
        start = _secs(tl.start_time)
        end = _secs(tl.end_time)
        duration = max(0.0, end - start)
        pos = max(0.0, _secs(tl.position) - start)

        # Spotify only refreshes the timeline on events (play, pause, seek,
        # track change) so extrapolate from when it was last updated.
        if playing:
            try:
                last = tl.last_updated_time
                if last.tzinfo is None:
                    last = last.replace(tzinfo=timezone.utc)
                age = (datetime.now(timezone.utc) - last).total_seconds()
                if last.year > 2000 and 0 <= age < max(duration, 1) + 5:
                    pos += age
            except Exception:
                pass
        if duration > 0:
            pos = min(pos, duration)
        # right after a local command Spotify may still report the old state
        if now_mono < self._hold_play[0] and playing != self._hold_play[1]:
            playing = self._hold_play[1]
            pos = st.position_now()
        if now_mono < self._hold_seek[0]:
            pos = st.position_now()

        # title/artist/album
        title, artist, album = st.title, st.artist, st.album
        props = None
        if new_session or now_mono - self._last_props >= self.POLL_PROPS or not st.available:
            props = await session.try_get_media_properties_async()
            self._last_props = now_mono
            if props is not None:
                title = props.title or ""
                artist = props.artist or props.album_artist or ""
                album = props.album_title or ""
        track_key = f"{title}\x1f{artist}\x1f{album}"
        track_changed = track_key != st.track_key

        # keep our own smooth clock unless the reading clearly disagrees
        predicted = st.position_now() if st.available else -999
        if (track_changed or playing != st.playing or new_session
                or abs(predicted - pos) > 1.25 or not st.available):
            position, anchor = pos, now_mono
        else:
            position, anchor = st.position, st.anchor_mono

        def flag(name, default=False):
            try:
                return bool(getattr(controls, name))
            except Exception:
                return default

        new = MediaState(
            available=True, backend_ok=True,
            message="Playing" if playing else "Paused",
            source_id=getattr(session, "source_app_user_model_id", "") or "",
            title=title, artist=artist, album=album, track_key=track_key,
            playing=playing, position=position, anchor_mono=anchor, duration=duration,
            shuffle=None if shuffle is None else bool(shuffle),
            repeat=None if repeat is None else int(repeat),
            can_seek=flag("is_playback_position_enabled") and duration > 0,
            can_next=flag("is_next_enabled", True),
            can_prev=flag("is_previous_enabled", True),
            can_play_pause=flag("is_play_pause_toggle_enabled", True)
            or flag("is_play_enabled", True) or flag("is_pause_enabled", True),
            can_shuffle=flag("is_shuffle_enabled"),
            can_repeat=flag("is_repeat_enabled"),
        )
        if new != st:
            self._emit(new)

        # album art: fetch on track change and re-check shortly after,
        # because Spotify sometimes publishes the new title before the new art
        if track_changed or new_session:
            self._art_retry = [now_mono + 1.2, now_mono + 3.5]
            await self._fetch_art(props, track_key)
        elif self._art_retry and now_mono >= self._art_retry[0]:
            self._art_retry.pop(0)
            if props is None:
                props = await session.try_get_media_properties_async()
            await self._fetch_art(props, track_key)

    async def _fetch_art(self, props, track_key):
        data = b""
        try:
            ref = props.thumbnail if props is not None else None
            if ref is not None:
                data = await self._read_stream(ref)
        except Exception as exc:
            log.debug("thumbnail read failed: %s", exc)
        digest = hashlib.md5(data).hexdigest() if data else ""
        if digest != self._art_hash:
            self._art_hash = digest
            self.artChanged.emit(data, track_key)

    async def _read_stream(self, ref) -> bytes:
        stream = await ref.open_read_async()
        size = int(stream.size)
        if size <= 0:
            return b""
        try:
            reader = self._DataReader(stream)
        except TypeError:
            reader = self._DataReader(stream.get_input_stream_at(0))
        await reader.load_async(size)
        try:
            buf = bytearray(size)
            reader.read_bytes(buf)
            return bytes(buf)
        except TypeError:
            return bytes(memoryview(reader.read_buffer(size)))
        finally:
            try:
                reader.close()
                stream.close()
            except Exception:
                pass

    # ---- commands -------------------------------------------------------
    async def _do(self, name, arg):
        s = self._session
        before = self._state
        if s is None or not before.supports(name):
            return
        desired_playing = not before.playing
        now = time.monotonic()
        if name == "toggle":
            self._hold_play = (now + 1.0, desired_playing)
            self._emit(replace(before, playing=desired_playing, position=before.position_now(), anchor_mono=now))
        elif name == "seek":
            arg = max(0.0, min(float(arg), before.duration))
            self._hold_seek = (now + 1.2, arg)
            self._emit(replace(before, position=arg, anchor_mono=now))
        ok = False
        try:
            if name == "toggle":
                ok = await s.try_toggle_play_pause_async()
                if not ok:
                    if desired_playing:
                        ok = await s.try_play_async()
                    else:
                        ok = await s.try_pause_async()
            elif name == "next":
                ok = await s.try_skip_next_async()
            elif name == "previous":
                ok = await s.try_skip_previous_async()
            elif name == "seek":
                start = _secs(s.get_timeline_properties().start_time)
                ticks = int((start + max(0.0, float(arg))) * 10_000_000)
                ok = await s.try_change_playback_position_async(ticks)
            elif name == "shuffle":
                cur = bool(self._state.shuffle)
                ok = await s.try_change_shuffle_active_async(not cur)
            elif name == "repeat":
                cur = self._state.repeat or REPEAT_NONE
                nxt = {REPEAT_NONE: REPEAT_LIST, REPEAT_LIST: REPEAT_TRACK,
                       REPEAT_TRACK: REPEAT_NONE}.get(cur, REPEAT_NONE)
                ok = await s.try_change_auto_repeat_mode_async(self._RepeatMode(nxt))
        except Exception as exc:
            log.warning("command %s failed: %s", name, exc)
        if not ok:
            self._hold_play = (0.0, False)
            self._hold_seek = (0.0, 0.0)
            self._emit(replace(before, position=before.position_now(), anchor_mono=time.monotonic()))
            self.commandFailed.emit("The player did not accept " + name.replace("_", " "))
        # refresh soon; Spotify needs a moment to publish the new state
        self._last_props = 0.0
        await asyncio.sleep(0.15)
        if self._wake:
            self._wake.set()

    def _emit(self, state: MediaState):
        self._state = state
        self.stateChanged.emit(state)


# ---------------------------------------------------------------------------
# Spotify's volume in the Windows mixer (per-app volume), via pycaw.
# ---------------------------------------------------------------------------
class VolumeController(QObject):
    """Reads and sets the Spotify.exe audio session volume (0..1)."""

    volumeChanged = Signal(float, bool)   # level (-1 = unknown), muted

    def __init__(self, process_name: str = "spotify.exe", parent=None):
        super().__init__(parent)
        self._proc = process_name.lower()
        self._q: queue.Queue = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="volume", daemon=True)
        self._stop = False
        self._generation = 0
        self.level = -1.0
        self.muted = False

    def start(self):
        if sys.platform == "win32":
            self._thread.start()

    def stop(self):
        self._stop = True
        self._q.put(("noop", None, self._generation))

    def set_source(self, source_id: str):
        source = (source_id or "").lower()
        # SMTC does not provide a general process ID. Only bind unambiguous IDs;
        # disable unknown sources instead of changing an unrelated app's volume.
        process = "spotify.exe" if "spotify" in source else None
        if source in ("vlc.exe", "chrome.exe", "msedge.exe", "firefox.exe"):
            process = source
        if process != self._proc:
            self._generation += 1
            self._proc = process
            self.level, self.muted = -1.0, False
            self.volumeChanged.emit(-1.0, False)
            self._q.put(("source", None, self._generation))

    def set_volume(self, level: float):
        if not self._proc or self.level < 0:
            return
        level = max(0.0, min(1.0, float(level)))
        self.level = level
        self._q.put(("set", level, self._generation))

    def change(self, delta: float):
        base = self.level if self.level >= 0 else 0.5
        self.set_volume(base + delta)

    def toggle_mute(self):
        if self._proc and self.level >= 0:
            self._q.put(("mute", not self.muted, self._generation))

    def _run(self):
        try:
            sys.coinit_flags = 0  # comtypes: initialise this thread as MTA
            import comtypes
            try:
                comtypes.CoInitializeEx(0)
            except OSError:
                pass  # already initialised for this thread
            from pycaw.pycaw import AudioUtilities
        except Exception as exc:
            log.error("pycaw unavailable: %s", exc)
            return
        volumes = []
        last_scan = 0.0
        last_emit = None
        while not self._stop:
            try:
                cmd, arg, generation = self._q.get(timeout=1.0)
            except queue.Empty:
                cmd, arg, generation = "poll", None, self._generation
            if generation != self._generation:
                continue
            if cmd == "source":
                volumes = []
                last_scan = 0.0
            if not self._proc:
                volumes = []
                continue
            # coalesce a burst of set commands (dragging the slider)
            while cmd == "set" and not self._q.empty():
                try:
                    nxt = self._q.get_nowait()
                except queue.Empty:
                    break
                if nxt[0] != "set" or nxt[2] != generation:
                    self._q.put(nxt)
                    break
                arg = nxt[1]
            if generation != self._generation:
                continue
            now = time.monotonic()
            if not volumes or now - last_scan > 5.0:
                volumes = []
                try:
                    sessions = AudioUtilities.GetAllSessions()
                except Exception as exc:
                    log.debug("session scan failed: %s", exc)
                    sessions = []
                for s in sessions:
                    try:
                        p = s.Process
                        if p is not None and p.name().lower() == self._proc:
                            volumes.append(s.SimpleAudioVolume)
                    except Exception:
                        continue  # process exited or access denied
                last_scan = now
            if not volumes:
                if last_emit != (-1.0, False):
                    last_emit = (-1.0, False)
                    self.volumeChanged.emit(-1.0, False)
                continue
            if generation != self._generation:
                continue
            try:
                if cmd == "set":
                    for v in volumes:
                        v.SetMasterVolume(float(arg), None)
                elif cmd == "mute":
                    for v in volumes:
                        v.SetMute(bool(arg), None)
                level = float(volumes[0].GetMasterVolume())
                muted = bool(volumes[0].GetMute())
            except Exception as exc:
                log.debug("volume call failed: %s", exc)
                volumes = []
                continue
            if generation != self._generation:
                continue
            self.level, self.muted = level, muted
            key = (round(level, 3), muted)
            if key != last_emit:
                last_emit = key
                self.volumeChanged.emit(level, muted)


# ---------------------------------------------------------------------------
# Demo backend: fake tracks, used for previews and on non-Windows systems.
# ---------------------------------------------------------------------------
DEMO_TRACKS = [
    ("Midnight Drive", "Neon Harbor", "City Lights EP", 214, ("#ff5f6d", "#3a1c71")),
    ("Coastal Highway Sunrise Extended Mix", "The Velvet Satellites", "Long Roads", 263, ("#f7b733", "#fc4a1a")),
    ("Paper Planes", "Mira Sol", "Weightless", 187, ("#43cea2", "#185a9d")),
]


def make_demo_art(c1: str, c2: str, size: int = 300) -> bytes:
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF
    from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QRadialGradient

    img = QImage(size, size, QImage.Format_ARGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, QColor(c1))
    g.setColorAt(1, QColor(c2))
    p.fillRect(img.rect(), g)
    r = QRadialGradient(QPointF(size * 0.7, size * 0.3), size * 0.5)
    r.setColorAt(0, QColor(255, 255, 255, 110))
    r.setColorAt(1, QColor(255, 255, 255, 0))
    p.fillRect(img.rect(), r)
    p.setPen(QColor(255, 255, 255, 60))
    for i in range(6):
        p.drawEllipse(QPointF(size * 0.3, size * 0.72), size * (0.08 + i * 0.07), size * (0.08 + i * 0.07))
    p.end()
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


class DemoBackend(MediaBackend):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._i = 0
        self._state = MediaState()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def start(self):
        self._load(0, playing=True, position=71.0)
        self._timer.start(500)

    def _load(self, i, playing=True, position=0.0):
        self._i = i % len(DEMO_TRACKS)
        t, a, al, d, cols = DEMO_TRACKS[self._i]
        st = self._state
        self._state = MediaState(
            available=True, message="Playing" if playing else "Paused",
            source_id="Demo", title=t, artist=a, album=al, track_key=f"{t}|{a}",
            playing=playing, position=position, anchor_mono=time.monotonic(), duration=d,
            shuffle=bool(st.shuffle) if st.shuffle is not None else False,
            repeat=st.repeat if st.repeat is not None else REPEAT_NONE,
            can_seek=True, can_shuffle=True, can_repeat=True)
        self.stateChanged.emit(self._state)
        self.artChanged.emit(make_demo_art(*cols), self._state.track_key)

    def _tick(self):
        st = self._state
        if st.playing and st.position_now() >= st.duration - 0.05:
            self._load(self._i + 1)

    def command(self, name, arg=None):
        st = self._state
        now = time.monotonic()
        if name == "toggle":
            self._state = replace(st, playing=not st.playing, position=st.position_now(),
                                  anchor_mono=now, message="Paused" if st.playing else "Playing")
        elif name == "next":
            self._load(self._i + 1, st.playing)
            return
        elif name == "previous":
            if st.position_now() > 3:
                self._state = replace(st, position=0.0, anchor_mono=now)
            else:
                self._load(self._i - 1, st.playing)
                return
        elif name == "seek":
            self._state = replace(st, position=max(0.0, min(float(arg), st.duration)), anchor_mono=now)
        elif name == "shuffle":
            self._state = replace(st, shuffle=not st.shuffle)
        elif name == "repeat":
            nxt = {REPEAT_NONE: REPEAT_LIST, REPEAT_LIST: REPEAT_TRACK, REPEAT_TRACK: REPEAT_NONE}
            self._state = replace(st, repeat=nxt.get(st.repeat or 0, 0))
        self.stateChanged.emit(self._state)


class DemoVolume(VolumeController):
    def set_source(self, source_id):
        pass

    def start(self):
        self.level = 0.65
        QTimer.singleShot(0, lambda: self.volumeChanged.emit(self.level, False))

    def set_volume(self, level):
        self.level = max(0.0, min(1.0, float(level)))
        self.volumeChanged.emit(self.level, self.muted)

    def toggle_mute(self):
        self.muted = not self.muted
        self.volumeChanged.emit(self.level, self.muted)


def format_time(seconds: float) -> str:
    if seconds is None or math.isnan(seconds) or seconds < 0:
        seconds = 0
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
