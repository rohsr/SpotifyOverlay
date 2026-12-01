"""The overlay window: always on top, never steals focus, hover to reveal controls,
drag to move, drag edges to resize, and an on-overlay layout editor."""
from __future__ import annotations

import time
import copy

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from . import win32, placement
from .media import MediaState
from .render import Ctx, Renderer, elem_rect
from .schema import BUTTONS, COMPACT_HEADER, ELEMENTS, LABELS

EDGE = 7          # px from the border that resizes the window
HANDLE = 7        # editor handle size
MIN_W, MIN_H = 160, 48


class Overlay(QWidget):
    selectionChanged = Signal(str)
    layoutEdited = Signal()
    geometryEdited = Signal()
    contextMenuRequested = Signal(QPoint)
    editModeChanged = Signal(bool)
    visibilityPreferenceChanged = Signal()

    def __init__(self, cfg, backend, volume):
        flags = (Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                 | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        super().__init__(None, flags)
        self.temporary_interaction = False
        self._expanded_height = int(cfg.window["h"])
        self._collapse_t = 1.0
        self._notice = ""
        self._notice_until = 0.0
        self.cfg = cfg
        self.backend = backend
        self.volume = volume
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setWindowTitle("Spotify Overlay")

        w = cfg.window
        self.setGeometry(int(w["x"]), int(w["y"]), int(w["w"]), int(w["h"]))
        self._ensure_on_screen()

        self.renderer = Renderer()
        self.state = MediaState()
        self.vol_level, self.vol_muted = -1.0, False
        self.track_t0 = time.monotonic()

        self.hover_t = 0.0
        self.opacity = float(cfg.behavior["opacity"])
        self._hovered = False
        self._last_hover = time.monotonic()
        self._attention_until = 0.0
        self.hover_elem: str | None = None
        self.pressed_elem: str | None = None
        self.seek_preview: float | None = None
        self.volume_preview: float | None = None
        self.user_hidden = False
        self.rtss_active = False

        self.edit = False
        self.selected: str | None = None
        self._mode = None          # None | 'move' | 'resize' | 'seek' | 'volume' | 'button' | 'emove' | 'eresize'
        self._press_global = QPoint()
        self._start_geo = QRect()
        self._edges = ""
        self._start_rect = [0, 0, 0, 0]
        self._press_pos = QPointF()

        backend.stateChanged.connect(self.on_state)
        backend.artChanged.connect(self.on_art)
        volume.volumeChanged.connect(self.on_volume)

        self._last_tick = time.monotonic()
        self._last_paint = 0.0
        self._tick = QTimer(self)
        self._tick.setTimerType(Qt.PreciseTimer)
        self._tick.timeout.connect(self._on_tick)
        self._tick.start(33)
        self._top = QTimer(self)
        self._top.timeout.connect(lambda: self.isVisible() and win32.keep_topmost(self))
        self._top.start(2000)
        self._screen_timer = QTimer(self)
        self._screen_timer.setSingleShot(True)
        self._screen_timer.setInterval(150)
        self._screen_timer.timeout.connect(self.restore_placement)
        app = QGuiApplication.instance()
        app.screenAdded.connect(self._screen_added)
        app.screenRemoved.connect(lambda *_: self._screen_timer.start())
        for screen in app.screens():
            self._screen_added(screen)


    # ------------------------------------------------------------------ setup
    @property
    def b(self) -> dict:
        return self.cfg.behavior

    @property
    def theme(self) -> dict:
        return self.cfg.theme

    def showEvent(self, e):
        super().showEvent(e)
        self.apply_window_styles()

    def apply_window_styles(self):
        win32.make_overlay_window(self, click_through=self.click_through_active())
        win32.keep_topmost(self)

    def click_through_active(self) -> bool:
        return bool(self.b.get("click_through")) and not self.edit and not self.temporary_interaction

    def set_temporary_interaction(self, enabled):
        if self.temporary_interaction == bool(enabled):
            return
        self.temporary_interaction = bool(enabled)
        self.apply_window_styles()
        self.update()

    def notify(self, message, seconds=3):
        self._notice = message
        self._notice_until = time.monotonic() + seconds
        self._attention_until = self._notice_until
        self.update()

    def set_click_through(self, on: bool):
        self.b["click_through"] = bool(on)
        self.apply_window_styles()
        self.update()

    def set_edit(self, on: bool):
        on = bool(on)
        if on == self.edit:
            return
        self.edit = on
        if on:
            self.expand_immediately()
        if not on:
            self.selected = None
            self.selectionChanged.emit("")
        self.sync_visibility()
        self.apply_window_styles()
        self.editModeChanged.emit(on)
        self.update()

    def select(self, key: str | None):
        self.selected = key or None
        self.update()

    def apply_theme(self):
        if not self.theme.get("expandable") or not self.b.get("collapse_idle"):
            self.expand_immediately()
        self.renderer._cache.clear()
        self.update()

    def resize_to_theme(self):
        w, h = self.theme.get("size", [360, 150])
        g = self.geometry()
        self._expanded_height = int(h)
        self._collapse_t = 1.0
        self.setGeometry(g.x(), g.y(), int(w), int(h))
        self._ensure_on_screen()
        self.geometryEdited.emit()

    def _screen_added(self, screen):
        for signal in (screen.availableGeometryChanged, screen.geometryChanged, screen.logicalDotsPerInchChanged):
            signal.connect(lambda *_: self._screen_timer.start())
        self._screen_timer.start()

    def restore_placement(self):
        screens = QGuiApplication.screens()
        if not screens:
            return
        saved = self.cfg.window
        screen = next((s for s in screens if s.name() == saved.get("monitor")), None)
        screen = screen or QGuiApplication.primaryScreen() or screens[0]
        if saved.get("monitor"):
            area = screen.availableGeometry().getRect()
            x, y, w, h = placement.restore(saved, area)
        else:
            x, y, w, h = placement.clamp((saved["x"], saved["y"], saved["w"], saved["h"]),
                                         screen.availableGeometry().getRect())
        self._expanded_height = h
        self._collapse_t = 1.0
        self.setGeometry(x, y, w, h)
        self._ensure_on_screen()
        self._store_geometry()

    def _ensure_on_screen(self):
        screens = QGuiApplication.screens()
        if not screens:
            return
        g = self.geometry()
        screen = next((s for s in screens if s.availableGeometry().contains(g.center())), None)
        screen = screen or QGuiApplication.primaryScreen() or screens[0]
        rect = placement.clamp(g.getRect(), screen.availableGeometry().getRect())
        self.setGeometry(*rect)
        if hasattr(self, "_expanded_height"):
            self._expanded_height = min(self._expanded_height, screen.availableGeometry().height())

    def expand_immediately(self):
        old_h = self.height()
        new_h = self._expanded_height
        self._collapse_t = 1.0
        if self.cfg.window.get("anchor", "").startswith("bottom"):
            self.move(self.x(), self.y() + old_h - new_h)
        self.resize(self.width(), new_h)

    def saved_geometry(self):
        y = self.y()
        if self.cfg.window.get("anchor", "").startswith("bottom"):
            y -= self._expanded_height - self.height()
        return QRect(self.x(), y, self.width(), self._expanded_height)

    def toggle_visible(self):
        self.user_hidden = not self.user_hidden
        self.sync_visibility()
        self.visibilityPreferenceChanged.emit()

    def sync_visibility(self):
        inactive = (self.b["hide_when_inactive"] and not self.state.available
                    and self.opacity <= 0.01)
        visible = self.edit or not (self.user_hidden or self.rtss_active or inactive)
        if visible != self.isVisible():
            self.setVisible(visible)

    # ------------------------------------------------------------------ data in
    def on_state(self, st: MediaState):
        prev = self.state
        self.state = st
        if st.track_key != prev.track_key:
            self.track_t0 = time.monotonic()
            if self.b.get("flash_on_track_change") and st.available and prev.track_key:
                self._attention_until = time.monotonic() + 4.0
        self.update()

    def on_art(self, data: bytes, key: str):
        self.renderer.set_art(data, key)
        self.update()

    def on_volume(self, level: float, muted: bool):
        self.vol_level, self.vol_muted = level, muted
        if self.volume_preview is None:
            self.update()

    # ------------------------------------------------------------------ animation
    def _target_opacity(self, now: float) -> float:
        b = self.b
        if self.edit:
            return 1.0
        if b.get("hide_when_inactive") and not self.state.available:
            return 0.0
        if self.click_through_active():
            return float(b["ghost_opacity"]) if self._hovered else float(b["opacity"])
        if self._hovered or self._mode:
            return float(b["hover_opacity"])
        if now < self._attention_until:
            return max(float(b["opacity"]), float(b["hover_opacity"]))
        dim_after = float(b.get("auto_dim_after") or 0)
        if dim_after > 0 and now - max(self._last_hover, self._attention_until) > dim_after:
            return float(b["idle_opacity"])
        return float(b["opacity"])

    def _on_tick(self):
        now = time.monotonic()
        dt = min(0.2, now - self._last_tick)
        self._last_tick = now
        hovered = False
        if self.isVisible():
            hovered = self.frameGeometry().contains(QCursor.pos())
        if hovered:
            self._last_hover = now
        self._hovered = hovered
        fade = max(0.03, float(self.b.get("fade_ms", 180)) / 1000.0)
        step = dt / fade
        target_h = 1.0 if ((hovered and not self.click_through_active()) or self._mode or self.edit
                           or self.temporary_interaction) else 0.0
        changed = False
        if abs(self.hover_t - target_h) > 1e-3:
            self.hover_t += max(-step, min(step, target_h - self.hover_t))
            changed = True
        target_o = self._target_opacity(now)
        if abs(self.opacity - target_o) > 1e-3:
            self.opacity += max(-step, min(step, target_o - self.opacity))
            changed = True

        # Expand only themes designed with a compact header. Keep the saved
        # geometry at expanded size so transitions never corrupt preferences.
        expandable = self.theme.get("expandable") and self.b.get("collapse_idle")
        expanded = (not expandable or self.edit or self._mode is not None or
                    self.temporary_interaction or
                    (hovered and not self.click_through_active()) or
                    (not self.click_through_active() and now-self._last_hover < self.b["collapse_delay"]))
        target_c = 1.0 if expanded else 0.0
        if abs(self._collapse_t - target_c) > .001:
            self._collapse_t += max(-dt/.18, min(dt/.18, target_c-self._collapse_t))
            collapsed_h = max(48, round(self._expanded_height * 64/142))
            new_h = round(collapsed_h + (self._expanded_height-collapsed_h)*self._collapse_t)
            old_h = self.height()
            if self.cfg.window.get("anchor", "").startswith("bottom"):
                self.move(self.x(), self.y()+old_h-new_h)
            self.resize(self.width(), new_h)
            changed = True
        if self._notice and now >= self._notice_until:
            self._notice = ""
            changed = True

        self.sync_visibility()

        if not hovered and self.hover_elem and not self._mode:
            self.hover_elem = None
            changed = True
        fps = max(5, min(120, int(self.b.get("fps", 30))))
        fast = changed or self._mode is not None or self.edit
        level = 3 if fast else self.renderer.anim_level
        # redraw only as often as what is on screen actually changes
        period = {3: 1.0 / fps, 1: 0.25}.get(level)
        if period is not None and self.isVisible() and now - self._last_paint >= period - 0.004:
            self._last_paint = now
            self.update()
        if self.isVisible():
            interval = round(1000 / fps) if level == 3 or hovered else 65
        else:
            interval = 250
        interval = max(8, min(250, interval))
        if self._tick.interval() != interval:
            self._tick.setInterval(interval)

    # ------------------------------------------------------------------ painting
    def ctx(self) -> Ctx:
        theme = self.theme
        if theme.get("expandable") and self.b.get("collapse_idle") and not self.edit:
            theme = copy.deepcopy(theme)
            # Retain expanded pixel positions, revealing controls below the header.
            ratio = self._expanded_height / max(1, self.height())
            for key, e in theme["elements"].items():
                e["rect"][1] *= ratio
                e["rect"][3] *= ratio
                if key not in COMPACT_HEADER:
                    e["opacity"] *= self._collapse_t
        return Ctx(theme=theme, state=self.state, width=self.width(), height=self.height(),
                   hover_t=self.hover_t, hover_elem=self.hover_elem,
                   pressed_elem=self.pressed_elem, seek_preview=self.seek_preview,
                   volume_preview=self.volume_preview, volume=self.vol_level,
                   muted=self.vol_muted, edit=self.edit, now=time.monotonic(),
                   track_t0=self.track_t0)

    def paintEvent(self, _):
        p = QPainter(self)
        if not self.click_through_active():
            # near-invisible fill so the whole rectangle catches the mouse
            # (fully transparent pixels of a layered window let clicks through)
            p.fillRect(self.rect(), QColor(0, 0, 0, 1))
        p.setOpacity(max(0.0, min(1.0, self.opacity)))
        ctx = self.ctx()
        self.renderer.paint(p, ctx)
        if self.edit:
            self._paint_editor(p, ctx)
        elif self.hover_t > 0.05 and not self.b.get("locked") and not self.click_through_active():
            self._paint_grip(p)
        if self._notice and time.monotonic() < self._notice_until:
            p.setOpacity(1)
            p.fillRect(self.rect(), QColor(15, 19, 25, 240))
            p.setPen(QColor("#FFFFFF"))
            f = QFont("Segoe UI")
            f.setPixelSize(12)
            p.setFont(f)
            p.drawText(self.rect().adjusted(12, 6, -12, -6), Qt.AlignCenter | Qt.TextWordWrap, self._notice)
        p.end()

    def _paint_grip(self, p: QPainter):
        p.save()
        p.setOpacity(self.hover_t * 0.6)
        pen = QPen(QColor(255, 255, 255, 170), 1.4)
        p.setPen(pen)
        w, h = self.width(), self.height()
        for i in range(3):
            o = 4 + i * 4
            p.drawLine(QPointF(w - 3, h - o), QPointF(w - o, h - 3))
        p.restore()

    def _paint_editor(self, p: QPainter, ctx: Ctx):
        p.save()
        p.setOpacity(1.0)
        W, H = self.width(), self.height()
        grid = float(self.b.get("grid", 0.025) or 0)
        if grid > 0:
            p.setPen(QPen(QColor(255, 255, 255, 22), 1))
            n = int(round(1 / grid))
            for i in range(1, n):
                x = i * grid * W
                p.drawLine(QPointF(x, 0), QPointF(x, H))
                y = i * grid * H
                p.drawLine(QPointF(0, y), QPointF(W, y))
        p.setPen(QPen(QColor(255, 255, 255, 50), 1))
        p.drawLine(QPointF(W / 2, 0), QPointF(W / 2, H))
        p.drawLine(QPointF(0, H / 2), QPointF(W, H / 2))
        accent = QColor(self.renderer.art_accent or self.theme.get("accent", "#1DB954"))
        f = QFont(self.theme.get("font_family", "Segoe UI"))
        f.setPixelSize(10)
        p.setFont(f)
        for key in ELEMENTS:
            e = self.theme["elements"][key]
            if not e.get("visible", True):
                continue
            r = elem_rect(e, W, H)
            if key == self.selected:
                continue
            pen = QPen(QColor(255, 255, 255, 110), 1, Qt.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRect(r.adjusted(0.5, 0.5, -0.5, -0.5))
        if self.selected and self.theme["elements"][self.selected].get("visible", True):
            r = elem_rect(self.theme["elements"][self.selected], W, H)
            p.setPen(QPen(accent, 1.6))
            p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 30))
            p.drawRect(r)
            p.setBrush(QColor("#FFFFFF"))
            p.setPen(QPen(accent, 1.2))
            for hr in self._handles(r).values():
                p.drawRect(hr)
            label = LABELS.get(self.selected, self.selected)
            tw = p.fontMetrics().horizontalAdvance(label) + 8
            ty = r.top() - 15 if r.top() > 16 else r.bottom() + 2
            tag = QRectF(r.left(), ty, tw, 13)
            p.setPen(Qt.NoPen)
            p.setBrush(accent)
            p.drawRoundedRect(tag, 3, 3)
            p.setPen(QColor("#000000"))
            p.drawText(tag, Qt.AlignCenter, label)
        p.setPen(QPen(accent, 2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(1, 1, W - 2, H - 2))
        p.restore()

    @staticmethod
    def _handles(r: QRectF) -> dict[str, QRectF]:
        s = HANDLE
        pts = {"tl": r.topLeft(), "tr": r.topRight(), "bl": r.bottomLeft(), "br": r.bottomRight(),
               "t": QPointF(r.center().x(), r.top()), "b": QPointF(r.center().x(), r.bottom()),
               "l": QPointF(r.left(), r.center().y()), "r": QPointF(r.right(), r.center().y())}
        return {k: QRectF(v.x() - s / 2, v.y() - s / 2, s, s) for k, v in pts.items()}

    # ------------------------------------------------------------------ helpers
    def _edges_at(self, pos: QPointF) -> str:
        if self.b.get("locked"):
            return ""
        x, y, w, h = pos.x(), pos.y(), self.width(), self.height()
        e = ""
        if y < EDGE:
            e += "t"
        elif y > h - EDGE:
            e += "b"
        if x < EDGE:
            e += "l"
        elif x > w - EDGE:
            e += "r"
        if not e and x > w - 16 and y > h - 16:
            e = "br"
        return e

    @staticmethod
    def _edge_cursor(edges: str):
        if edges in ("tl", "br"):
            return Qt.SizeFDiagCursor
        if edges in ("tr", "bl"):
            return Qt.SizeBDiagCursor
        if edges in ("t", "b"):
            return Qt.SizeVerCursor
        if edges in ("l", "r"):
            return Qt.SizeHorCursor
        return Qt.ArrowCursor

    # ------------------------------------------------------------------ mouse
    def mousePressEvent(self, ev):
        pos = ev.position()
        gp = ev.globalPosition().toPoint()
        if ev.button() == Qt.RightButton:
            self.contextMenuRequested.emit(gp)
            return
        if ev.button() != Qt.LeftButton:
            return
        self._press_global = gp
        if self._edges_at(pos) and self._collapse_t < 1:
            self.expand_immediately()
        self._start_geo = self.geometry()
        if self.edit:
            self._edit_press(pos, ev.modifiers())
            return
        edges = self._edges_at(pos)
        if edges:
            self._mode, self._edges = "resize", edges
            return
        ctx = self.ctx()
        key = self.renderer.interactive_at(pos, ctx)
        if key == "progress" and self.state.can_seek:
            self._mode = "seek"
            self.seek_preview = self.renderer.progress_frac_at(pos.x(), ctx) * self.state.duration
        elif key == "volume":
            if self.renderer.volume_icon_hit(pos, ctx):
                self.volume.toggle_mute()
                self._mode = None
            else:
                self._mode = "volume"
                self.volume_preview = self.renderer.volume_frac_at(pos.x(), ctx)
                self.volume.set_volume(self.volume_preview)
        elif key in BUTTONS:
            self._mode = "button"
            self.pressed_elem = key
        elif not self.b.get("locked"):
            self._mode = "move"
            self.setCursor(Qt.SizeAllCursor)
        self.update()

    def mouseDoubleClickEvent(self, ev):
        pos = ev.position()
        if not self.edit and ev.button() == Qt.LeftButton:
            key = self.renderer.interactive_at(pos, self.ctx())
            if key is None and self.b.get("double_click_opens_spotify"):
                hit = self.renderer.any_at(pos, self.ctx())
                if hit in ("art", "title", "artist", "album"):
                    win32.open_spotify()
                    return
        self.mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        pos = ev.position()
        gp = ev.globalPosition().toPoint()
        mods = ev.modifiers()
        if self._mode == "move":
            self._move_window(gp)
            return
        if self._mode == "resize":
            self._resize_window(gp, mods)
            return
        if self._mode == "seek":
            self.seek_preview = self.renderer.progress_frac_at(pos.x(), self.ctx()) * self.state.duration
            self.update()
            return
        if self._mode == "volume":
            self.volume_preview = self.renderer.volume_frac_at(pos.x(), self.ctx())
            self.volume.set_volume(self.volume_preview)
            self.update()
            return
        if self._mode in ("emove", "eresize"):
            self._edit_drag(pos, mods)
            return
        if self._mode == "button":
            return
        # hover feedback + cursor
        if self.edit:
            self.setCursor(self._edit_cursor(pos))
            return
        edges = self._edges_at(pos)
        if edges:
            self.setCursor(self._edge_cursor(edges))
            new_hover = None
        else:
            new_hover = self.renderer.interactive_at(pos, self.ctx())
            self.setCursor(Qt.PointingHandCursor if new_hover else Qt.ArrowCursor)
        if new_hover != self.hover_elem:
            self.hover_elem = new_hover
            self.update()

    def mouseReleaseEvent(self, ev):
        if ev.button() != Qt.LeftButton:
            return
        mode = self._mode
        self._mode = None
        pos = ev.position()
        if mode == "button":
            key = self.pressed_elem
            self.pressed_elem = None
            if key and self.renderer.interactive_at(pos, self.ctx()) == key:
                self._trigger(key)
        elif mode == "seek":
            if self.seek_preview is not None:
                self.backend.seek(self.seek_preview)
            self.seek_preview = None
        elif mode == "volume":
            if self.volume_preview is not None:
                self.vol_level = self.volume_preview
            self.volume_preview = None
        elif mode in ("move", "resize"):
            self._store_geometry()
        elif mode in ("emove", "eresize"):
            self.layoutEdited.emit()
        self.setCursor(Qt.ArrowCursor)
        self.update()

    def wheelEvent(self, ev):
        if self.edit:
            return
        steps = ev.angleDelta().y() / 120.0
        if not steps:
            return
        key = self.renderer.interactive_at(ev.position(), self.ctx())
        if key == "progress" and self.state.can_seek:
            pos = self.state.position_now() + steps * float(self.b.get("seek_step", 10))
            self.backend.seek(max(0.0, min(self.state.duration - 1, pos)))
        elif self.b.get("scroll_volume", True) and self.vol_level >= 0:
            self.volume.change(steps * float(self.b.get("volume_step", 0.05)))
        self.update()

    def leaveEvent(self, _):
        if not self._mode:
            self.hover_elem = None
            self.update()

    def _trigger(self, key: str):
        if not self.state.supports("toggle" if key == "play_pause" else key):
            return
        if key == "play_pause":
            self.backend.play_pause()
        elif key == "next":
            self.backend.next()
        elif key == "previous":
            self.backend.previous()
        elif key == "shuffle":
            self.backend.toggle_shuffle()
        elif key == "repeat":
            self.backend.cycle_repeat()

    # ------------------------------------------------------------------ window move/resize
    def _move_window(self, gp: QPoint):
        target = self._start_geo.topLeft() + (gp - self._press_global)
        if self.b.get("snap_to_edges", True):
            scr = QGuiApplication.screenAt(gp) or QGuiApplication.primaryScreen()
            if scr:
                a = scr.geometry()
                w, h = self.width(), self.height()
                snap = 14
                x, y = target.x(), target.y()
                if abs(x - a.left()) < snap:
                    x = a.left()
                elif abs(x + w - (a.right() + 1)) < snap:
                    x = a.right() + 1 - w
                if abs(y - a.top()) < snap:
                    y = a.top()
                elif abs(y + h - (a.bottom() + 1)) < snap:
                    y = a.bottom() + 1 - h
                target = QPoint(x, y)
        self.move(target)

    def _resize_window(self, gp: QPoint, mods):
        d = gp - self._press_global
        g = self._start_geo
        x0, y0, w0, h0 = g.x(), g.y(), g.width(), g.height()
        x, y, w, h = x0, y0, w0, h0
        e = self._edges
        if "r" in e:
            w = w0 + d.x()
        if "l" in e:
            w = w0 - d.x()
        if "b" in e:
            h = h0 + d.y()
        if "t" in e:
            h = h0 - d.y()
        lock = bool(self.b.get("lock_aspect", True)) != bool(mods & Qt.ShiftModifier)
        if lock and h0 > 0:
            ratio = w0 / h0
            horiz = ("l" in e or "r" in e)
            vert = ("t" in e or "b" in e)
            if horiz and not vert:
                h = w / ratio
            elif vert and not horiz:
                w = h * ratio
            elif abs(w / w0 - 1) >= abs(h / h0 - 1):
                h = w / ratio
            else:
                w = h * ratio
            if w < MIN_W:
                w, h = MIN_W, MIN_W / ratio
            if h < MIN_H:
                w, h = MIN_H * ratio, MIN_H
        w, h = max(MIN_W, int(round(w))), max(MIN_H, int(round(h)))
        if "l" in e:
            x = x0 + w0 - w
        if "t" in e:
            y = y0 + h0 - h
        self._expanded_height = h
        self.setGeometry(int(x), int(y), w, h)
        self.update()

    def _store_geometry(self):
        if self._mode == "resize" or self._collapse_t >= .999:
            self._expanded_height = self.height()
        g = self.saved_geometry()
        self.cfg.window.update({"x": g.x(), "y": g.y(), "w": g.width(), "h": g.height()})
        screen = QGuiApplication.screenAt(g.center()) or QGuiApplication.primaryScreen()
        if screen:
            self.cfg.window["monitor"] = screen.name()
            self.cfg.window.update(placement.remember(g.getRect(), screen.availableGeometry().getRect()))
        self.geometryEdited.emit()

    # ------------------------------------------------------------------ layout editor
    def _edit_cursor(self, pos: QPointF):
        if self.selected:
            r = elem_rect(self.theme["elements"][self.selected], self.width(), self.height())
            for name, hr in self._handles(r).items():
                if hr.adjusted(-3, -3, 3, 3).contains(pos):
                    return self._edge_cursor({"tl": "tl", "br": "br", "tr": "tr", "bl": "bl",
                                              "t": "t", "b": "b", "l": "l", "r": "r"}[name])
        if self.renderer.any_at(pos, self.ctx()):
            return Qt.SizeAllCursor
        edges = self._edges_at(pos)
        return self._edge_cursor(edges) if edges else Qt.ArrowCursor

    def _edit_press(self, pos: QPointF, mods):
        W, H = self.width(), self.height()
        if self.selected:
            r = elem_rect(self.theme["elements"][self.selected], W, H)
            for name, hr in self._handles(r).items():
                if hr.adjusted(-3, -3, 3, 3).contains(pos):
                    self._mode, self._edges = "eresize", name
                    self._start_rect = list(self.theme["elements"][self.selected]["rect"])
                    self._press_pos = pos
                    return
        key = self.renderer.any_at(pos, self.ctx())
        if key:
            if key != self.selected:
                self.selected = key
                self.selectionChanged.emit(key)
            self._mode = "emove"
            self._start_rect = list(self.theme["elements"][key]["rect"])
            self._press_pos = pos
            self.update()
            return
        if self.selected:
            self.selected = None
            self.selectionChanged.emit("")
        edges = self._edges_at(pos)
        if edges:
            self._mode, self._edges = "resize", edges
        elif not self.b.get("locked"):
            self._mode = "move"
        self.update()

    def _snap(self, v: float, free: bool) -> float:
        g = float(self.b.get("grid", 0.025) or 0)
        if free or g <= 0:
            return v
        return round(v / g) * g

    def _edit_drag(self, pos: QPointF, mods):
        if not self.selected:
            return
        W, H = max(1, self.width()), max(1, self.height())
        free = bool(mods & Qt.ShiftModifier)
        dx = (pos.x() - self._press_pos.x()) / W
        dy = (pos.y() - self._press_pos.y()) / H
        x, y, w, h = self._start_rect
        if self._mode == "emove":
            nx = self._snap(x + dx, free)
            ny = self._snap(y + dy, free)
            nx = max(-w * 0.5, min(1 - w * 0.5, nx))
            ny = max(-h * 0.5, min(1 - h * 0.5, ny))
            rect = [nx, ny, w, h]
        else:
            l, t, r, b = x, y, x + w, y + h
            e = self._edges
            if "l" in e:
                l = self._snap(l + dx, free)
            if "r" in e:
                r = self._snap(r + dx, free)
            if "t" in e:
                t = self._snap(t + dy, free)
            if "b" in e:
                b = self._snap(b + dy, free)
            minw, minh = 6 / W, 6 / H
            if r - l < minw:
                if "l" in e:
                    l = r - minw
                else:
                    r = l + minw
            if b - t < minh:
                if "t" in e:
                    t = b - minh
                else:
                    b = t + minh
            rect = [l, t, r - l, b - t]
        self.theme["elements"][self.selected]["rect"] = [round(v, 4) for v in rect]
        self.layoutEdited.emit()
        self.update()
