"""Entry point: wires the media backend, overlay, tray icon, hotkeys and settings."""
from __future__ import annotations

import argparse
import copy
import logging
import sys
import time
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import QLockFile, QObject, QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QColor, QCursor, QGuiApplication, QIcon,
                           QPainter, QPixmap)
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from . import rtss, schema, spotify_connect, win32
from .config import Config, config_dir
from .media import DemoBackend, DemoVolume, SmtcBackend, VolumeController
from .overlay import Overlay
from .volume_router import VolumeRouter
from .history import History
from .render import draw_icon

log = logging.getLogger("spotify_overlay")


def make_icon() -> QIcon:
    icon = QIcon()
    for s in (16, 24, 32, 48, 64, 256):
        pm = QPixmap(s, s)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1DB954"))
        p.drawEllipse(QRectF(0.5, 0.5, s - 1, s - 1))
        draw_icon(p, "note", QRectF(s * 0.12, s * 0.12, s * 0.76, s * 0.76), QColor("#0B0B0B"))
        p.end()
        icon.addPixmap(pm)
    return icon


class _HotkeyBridge(QObject):
    fired = Signal(str)


class Controller(QObject):
    def __init__(self, app: QApplication, cfg: Config, backend, volume):
        super().__init__()
        self.app = app
        self.cfg = cfg
        self.backend = backend
        self.volume = volume
        self.icon = make_icon()
        app.setWindowIcon(self.icon)
        self.settings = None
        self.layout_history = None
        self._history_restoring = False

        self.overlay = Overlay(cfg, backend, volume)
        self.overlay.contextMenuRequested.connect(self.show_menu)
        self.overlay.geometryEdited.connect(self._on_geometry)
        self.overlay.layoutEdited.connect(self.save_soon)
        self.overlay.editModeChanged.connect(self._sync_menu)
        self.overlay.editModeChanged.connect(self._refresh_output)
        self.overlay.visibilityPreferenceChanged.connect(self._sync_menu)
        self.overlay.visibilityPreferenceChanged.connect(self._refresh_output)
        backend.stateChanged.connect(self._on_state)
        backend.commandFailed.connect(self.overlay.notify)
        volume.volumeChanged.connect(self._update_media_status)
        self.rtss = rtss.Publisher()
        self._rtss_timer = QTimer(self)
        self._rtss_timer.setInterval(500)
        self._rtss_timer.timeout.connect(self._refresh_output)
        self._hold_key = None
        self._hold_timer = QTimer(self)
        self._hold_timer.setInterval(16)
        self._hold_timer.timeout.connect(self._check_hold)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(500)
        self._save_timer.timeout.connect(self._save)

        self._hk_bridge = _HotkeyBridge()
        self._hk_bridge.fired.connect(self._on_hotkey)
        self.hotkeys = win32.HotkeyListener(self._hk_bridge.fired.emit)
        self._invalid_hotkeys: list[str] = []

        self.menu = self._build_menu()
        self._menu_armed = False
        self._menu_watch = QTimer(self)
        self._menu_watch.setInterval(60)
        self._menu_watch.timeout.connect(self._watch_menu)
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(self.icon)
            self.tray.setToolTip("Spotify Overlay")
            self.tray.setContextMenu(self.menu)
            self.tray.activated.connect(self._tray_activated)
            self.tray.show()

    # ------------------------------------------------------------------ start / stop
    def start(self):
        self._refresh_output()
        self.backend.start()
        self.volume.start()
        self.hotkeys.start()
        self.apply_hotkeys()
        if self.cfg.behavior.get("start_with_windows"):
            win32.set_start_with_windows(True)  # keeps the path current if the folder moved
        self.app.aboutToQuit.connect(self.shutdown)

    def shutdown(self):
        self._end_hold()
        if self.overlay.edit:
            self.set_edit(False)
        self._rtss_timer.stop()
        self.rtss.close()
        try:
            self._save()
        except Exception:
            log.exception("save on exit failed")
        self.hotkeys.stop()
        self.backend.stop()
        self.volume.stop()

    # ------------------------------------------------------------------ menu
    def _build_menu(self) -> QMenu:
        m = QMenu()
        self.act_show = m.addAction("Hide overlay", self.overlay.toggle_visible)
        self.act_edit = QAction("Edit layout", m, checkable=True)
        self.act_edit.toggled.connect(self.set_edit)
        m.addAction(self.act_edit)
        self.act_ct = QAction("Click-through", m, checkable=True)
        self.act_ct.toggled.connect(lambda v: self._set_beh("click_through", v))
        m.addAction(self.act_ct)
        m.addSeparator()
        self.presets_menu = m.addMenu("Themes")
        self.presets_menu.aboutToShow.connect(self._fill_presets_menu)
        m.addSeparator()
        m.addAction("Play / pause", self.backend.play_pause)
        m.addAction("Next track", self.backend.next)
        m.addAction("Previous track", self.backend.previous)
        m.addSeparator()
        m.addAction("Settings...", self.open_settings)
        m.addAction("Quit", self.app.quit)
        m.aboutToShow.connect(self._sync_menu)
        return m

    def _fill_presets_menu(self):
        pm = self.presets_menu
        pm.clear()
        for name in schema.PRESETS:
            pm.addAction(name).triggered.connect(
                lambda _checked=False, n=name: self.set_theme(schema.preset(n), resize=True))
        saved = self.cfg.list_themes()
        if saved:
            pm.addSeparator()
            for name in saved:
                pm.addAction(name).triggered.connect(
                    lambda _checked=False, n=name: self._load_saved(n))

    def load_profile(self, name):
        if self.overlay.edit:
            self.set_edit(False)
        try:
            self.cfg.load_profile(name)
        except Exception as exc:
            QMessageBox.warning(self.settings, "Could not load profile", str(exc))
            return
        self.overlay._expanded_height = self.cfg.window["h"]
        self.overlay.restore_placement()
        self.backend.set_source_filter(self.cfg.behavior["source"])
        self.overlay.apply_window_styles()
        self.overlay.apply_theme()
        self._refresh_output()
        self._sync_menu()
        if self.settings:
            self.settings.load_from_config()
        self.save_soon()
        self.overlay.notify(name + " profile loaded", 1.5)

    def _load_saved(self, name):
        t = self.cfg.load_theme(name)
        if t:
            self.set_theme(t, resize=True)

    def _sync_menu(self, *_):
        for a, v in ((self.act_edit, self.overlay.edit), (self.act_ct, self.cfg.behavior["click_through"])):
            a.blockSignals(True)
            a.setChecked(bool(v))
            a.blockSignals(False)
        self.act_show.setText("Show overlay" if self.overlay.user_hidden else "Hide overlay")

    def show_menu(self, pos: QPoint):
        self.menu.popup(pos)
        # The overlay never becomes the active window, so Windows does not tell
        # the menu about clicks in the game. Close it ourselves on an outside click.
        self._menu_armed = False
        self._menu_watch.start()

    def _watch_menu(self):
        menus = [w for w in QApplication.topLevelWidgets() if isinstance(w, QMenu) and w.isVisible()]
        if not menus:
            self._menu_watch.stop()
            return
        down = win32.mouse_button_down()
        if not down:
            self._menu_armed = True  # wait for the right-click that opened it to end
            return
        if self._menu_armed:
            pos = QCursor.pos()
            if not any(m.geometry().contains(pos) for m in menus):
                for m in menus:
                    m.hide()
                self.menu.hide()
                self._menu_watch.stop()

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            if self.overlay.user_hidden:
                self.overlay.toggle_visible()
            if reason == QSystemTrayIcon.DoubleClick:
                self.open_settings()

    # ------------------------------------------------------------------ actions
    def open_settings(self):
        from .settings import SettingsWindow

        if self.settings is None:
            self.settings = SettingsWindow(self)
        else:
            self.settings.load_from_config()
        self.settings.show()
        self.settings.raise_()
        self.settings.activateWindow()

    def _layout_snapshot(self):
        return {"theme": copy.deepcopy(self.cfg.theme), "window": copy.deepcopy(self.cfg.window)}

    def set_edit(self, on: bool):
        if on and not self.overlay.edit:
            self.layout_history = History(self._layout_snapshot())
        self.overlay.set_edit(on)
        if on:
            self.open_settings()
        else:
            self.layout_history = None
        self._sync_menu()
        self.save_soon()

    def _restore_layout(self, snapshot):
        self._history_restoring = True
        try:
            self.cfg.theme = snapshot["theme"]
            self.cfg.data["window"] = copy.deepcopy(snapshot["window"])
            self.overlay.restore_placement()
            self.overlay.select(None)
            self.overlay.apply_theme()
            if self.settings:
                self.settings.load_from_config()
        finally:
            self._history_restoring = False
        self._save_timer.start()
        if self.settings:
            self.settings.update_history_buttons()

    def undo_layout(self):
        if self.layout_history:
            self._restore_layout(self.layout_history.undo())

    def redo_layout(self):
        if self.layout_history:
            self._restore_layout(self.layout_history.redo())

    def cancel_layout(self):
        if self.layout_history:
            original = copy.deepcopy(self.layout_history.original)
            self._restore_layout(original)
        self.set_edit(False)

    def set_theme(self, theme: dict, resize: bool = False):
        self.cfg.theme = theme
        if resize:
            self.overlay.resize_to_theme()
            self.overlay._store_geometry()
        self.overlay.select(None)
        self.overlay.apply_theme()
        if self.settings is not None:
            self.settings.load_from_config()
        self.save_soon()

    def theme_changed(self):
        self.overlay.apply_theme()
        self.save_soon()

    def _set_beh(self, key, value):
        self.cfg.behavior[key] = value
        self.behavior_changed(key)
        if self.settings is not None:
            self.settings.load_from_config()

    def behavior_changed(self, key):
        if key == "click_through":
            self.overlay.set_click_through(self.cfg.behavior["click_through"])
            if self.tray and self.cfg.behavior["click_through"]:
                hk = self.cfg.hotkeys.get("toggle_click_through") or "the tray menu"
                self.tray.showMessage("Click-through on",
                                      f"Mouse clicks now go to the window below. Turn it off with {hk}.",
                                      self.icon, 2500)
        if key == "rtss_enabled":
            self._refresh_output()
        self.overlay.update()
        self._sync_menu()
        self.save_soon()

    def reset_position(self):
        scr = QGuiApplication.primaryScreen()
        a = scr.availableGeometry() if scr else None
        self.overlay.move((a.x() if a else 0) + 40, (a.y() if a else 0) + 40)
        self.overlay._store_geometry()

    def _on_geometry(self):
        g = self.overlay.saved_geometry()
        self.cfg.window.update({"x": g.x(), "y": g.y(), "w": g.width(), "h": g.height()})
        if self.settings is not None:
            self.settings.sync_geometry()
        self.save_soon()

    def _on_state(self, st):
        self._refresh_output()
        self.volume.set_source(st.source_id if st.available else "")
        self._update_media_status()
        if self.tray:
            tip = f"{st.title} - {st.artist}" if st.available and st.title else st.message
            self.tray.setToolTip(("Spotify Overlay\n" + tip)[:120])

    def _update_media_status(self, *_):
        if self.settings is not None and self.settings.isVisible():
            self.settings.update_status(self.overlay.state)

    def _refresh_output(self, *_):
        enabled = self.cfg.behavior["rtss_enabled"]
        o = self.overlay
        text = (rtss.osd_text(o.state)
                if enabled and o.state.available and not (o.user_hidden or o.edit) else None)
        if enabled:
            self.rtss.update(True, text)
            if not self._rtss_timer.isActive():
                self._rtss_timer.start()
        elif self._rtss_timer.isActive():
            self._rtss_timer.stop()
            self.rtss.close()
        o.rtss_active = enabled and self.rtss.ready
        o.sync_visibility()
        if self.settings is not None:
            self.settings.update_output_status()

    # ------------------------------------------------------------------ hotkeys
    def apply_hotkeys(self):
        self._end_hold()
        mapping, invalid = {}, []
        for name, text in self.cfg.hotkeys.items():
            if not text:
                continue
            parsed = win32.parse_hotkey(text)
            if parsed is None:
                invalid.append(name)
            else:
                mapping[name] = parsed
        self._invalid_hotkeys = invalid
        self.hotkeys.set_hotkeys(mapping)

    def hotkey_problems(self):
        return list(self.hotkeys.failed), list(self._invalid_hotkeys)

    def _on_hotkey(self, name: str):
        if name == "__registered__":
            if self.settings is not None:
                self.settings.show_hotkey_status(*self.hotkey_problems())
            return
        if name == "hold_interact":
            if self.cfg.behavior["click_through"] and not self.overlay.edit:
                self._hold_key = win32.parse_hotkey(self.cfg.hotkeys.get(name, ""))
                self.overlay.set_temporary_interaction(True)
                self._hold_timer.start()
            return
        b = self.cfg.behavior
        step = float(b.get("volume_step", 0.05))
        actions = {
            "play_pause": self.backend.play_pause,
            "next": self.backend.next,
            "previous": self.backend.previous,
            "volume_up": lambda: self.volume.change(step),
            "volume_down": lambda: self.volume.change(-step),
            "toggle_overlay": self.overlay.toggle_visible,
            "toggle_click_through": lambda: self._set_beh("click_through", not b["click_through"]),
            "toggle_edit": lambda: self.set_edit(not self.overlay.edit),
            "open_settings": self.open_settings,
        }
        fn = actions.get(name)
        if fn:
            fn()
            if name.startswith("volume") or name in ("next", "previous", "play_pause"):
                self.overlay._attention_until = max(self.overlay._attention_until,
                                                    time.monotonic() + 2.0)

    def _end_hold(self):
        self._hold_timer.stop()
        self._hold_key = None
        self.overlay.set_temporary_interaction(False)

    def _check_hold(self):
        if not win32.hotkey_is_down(self._hold_key) or not self.cfg.behavior["click_through"]:
            self._end_hold()

    # ------------------------------------------------------------------ persistence
    def save_soon(self):
        if self.layout_history and not self._history_restoring:
            self.layout_history.push(self._layout_snapshot())
        if self.settings:
            self.settings.refresh_preview()
            self.settings.update_history_buttons()
        self._save_timer.start()

    def _save(self):
        try:
            self.cfg.save()
        except Exception:
            log.exception("could not save settings")


def _setup_logging(debug: bool):
    level = logging.DEBUG if debug else logging.INFO
    handlers = [logging.StreamHandler(sys.stderr)] if sys.stderr else []
    try:
        handlers.append(RotatingFileHandler(config_dir() / "log.txt", maxBytes=512_000,
                                            backupCount=1, encoding="utf-8"))
    except Exception:
        pass
    logging.basicConfig(level=level, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Spotify overlay for Windows")
    parser.add_argument("--demo", action="store_true", help="use fake tracks (no Spotify needed)")
    parser.add_argument("--reset", action="store_true", help="restore default settings")
    parser.add_argument("--debug", action="store_true", help="verbose log")
    parser.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    _setup_logging(args.debug)

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("SpotifyOverlay")
    app.setQuitOnLastWindowClosed(False)

    lock = QLockFile(str(config_dir() / "instance.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(200):
        QMessageBox.information(None, "Spotify Overlay",
                                "Spotify Overlay is already running. Look for its icon in the "
                                "system tray (near the clock).")
        return 0

    cfg = Config(reset=args.reset)
    if args.reset:
        cfg.save()

    demo = args.demo or args.smoke_test or sys.platform != "win32"
    backend = DemoBackend() if demo else SmtcBackend(cfg.behavior.get("source", "spotify"))
    if demo:
        volume = DemoVolume()
    elif spotify_connect.load_tokens():
        volume = VolumeRouter(spotify_connect.SpotifyConnectVolume(), VolumeController())
    else:
        volume = VolumeController()
    ctl = Controller(app, cfg, backend, volume)
    ctl.start()
    if not cfg.path.exists():
        cfg.save()
        if ctl.tray:
            ctl.tray.showMessage("Spotify Overlay is running",
                                 "Right-click the overlay or this tray icon for settings and themes.",
                                 ctl.icon, 5000)
    if args.smoke_test:
        ctl.open_settings()
        QTimer.singleShot(1200, app.quit)
    code = app.exec()
    lock.unlock()
    return code


if __name__ == "__main__":
    sys.exit(main())
