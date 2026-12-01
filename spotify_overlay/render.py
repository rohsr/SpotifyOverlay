"""Paints the overlay from a theme + media state. Pure QPainter, no widgets,
so every element can sit anywhere and scale with the window."""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QImage, QLinearGradient,
                           QPainter, QPainterPath, QPen, QPixmap, QTransform)
from PySide6.QtWidgets import QGraphicsBlurEffect, QGraphicsPixmapItem, QGraphicsScene

from .media import REPEAT_LIST, REPEAT_TRACK, MediaState, format_time
from .schema import BUTTONS, ELEMENTS, KIND


# ---------------------------------------------------------------------------
# colour helpers
# ---------------------------------------------------------------------------
def qcolor(value, ctx=None, alpha: float = 1.0) -> QColor:
    if isinstance(value, QColor):
        c = QColor(value)
    elif value == "accent" and ctx is not None:
        c = QColor(ctx.accent)
    else:
        c = QColor(str(value)) if value else QColor("#FFFFFF")
        if not c.isValid():
            c = QColor("#FFFFFF")
    c.setAlphaF(max(0.0, min(1.0, c.alphaF() * alpha)))
    return c


def blur_image(src: QImage, radius: float) -> QImage:
    scene = QGraphicsScene()
    item = QGraphicsPixmapItem(QPixmap.fromImage(src))
    eff = QGraphicsBlurEffect()
    eff.setBlurRadius(radius)
    eff.setBlurHints(QGraphicsBlurEffect.QualityHint)
    item.setGraphicsEffect(eff)
    scene.addItem(item)
    out = QImage(src.size(), QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    p = QPainter(out)
    scene.render(p, QRectF(0, 0, src.width(), src.height()),
                 QRectF(0, 0, src.width(), src.height()))
    p.end()
    return out


def cover_scaled(img: QImage, w: int, h: int) -> QImage:
    scaled = img.scaled(max(1, w), max(1, h), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    x = (scaled.width() - w) // 2
    y = (scaled.height() - h) // 2
    return scaled.copy(x, y, max(1, w), max(1, h))


# ---------------------------------------------------------------------------
# icons, drawn in a 1x1 box
# ---------------------------------------------------------------------------
def _tri(path, pts):
    path.moveTo(*pts[0])
    for p in pts[1:]:
        path.lineTo(*p)
    path.closeSubpath()


def icon_path(name: str) -> tuple[QPainterPath, bool]:
    """Returns (path, filled). Unfilled paths are stroked."""
    p = QPainterPath()
    if name == "play":
        _tri(p, [(0.30, 0.17), (0.30, 0.83), (0.84, 0.50)])
        return p, True
    if name == "pause":
        p.addRoundedRect(QRectF(0.24, 0.18, 0.17, 0.64), 0.04, 0.04)
        p.addRoundedRect(QRectF(0.59, 0.18, 0.17, 0.64), 0.04, 0.04)
        return p, True
    if name == "next":
        _tri(p, [(0.18, 0.20), (0.18, 0.80), (0.64, 0.50)])
        p.addRoundedRect(QRectF(0.68, 0.20, 0.12, 0.60), 0.03, 0.03)
        return p, True
    if name == "previous":
        _tri(p, [(0.82, 0.20), (0.82, 0.80), (0.36, 0.50)])
        p.addRoundedRect(QRectF(0.20, 0.20, 0.12, 0.60), 0.03, 0.03)
        return p, True
    if name == "shuffle":
        p.moveTo(0.12, 0.30); p.lineTo(0.30, 0.30)
        p.cubicTo(0.50, 0.30, 0.52, 0.70, 0.72, 0.70); p.lineTo(0.84, 0.70)
        p.moveTo(0.12, 0.70); p.lineTo(0.30, 0.70)
        p.cubicTo(0.50, 0.70, 0.52, 0.30, 0.72, 0.30); p.lineTo(0.84, 0.30)
        p.moveTo(0.74, 0.20); p.lineTo(0.86, 0.30); p.lineTo(0.74, 0.40)
        p.moveTo(0.74, 0.60); p.lineTo(0.86, 0.70); p.lineTo(0.74, 0.80)
        return p, False
    if name == "repeat":
        p.moveTo(0.18, 0.58); p.lineTo(0.18, 0.44)
        p.quadTo(0.18, 0.30, 0.32, 0.30); p.lineTo(0.82, 0.30)
        p.moveTo(0.72, 0.20); p.lineTo(0.84, 0.30); p.lineTo(0.72, 0.40)
        p.moveTo(0.82, 0.42); p.lineTo(0.82, 0.56)
        p.quadTo(0.82, 0.70, 0.68, 0.70); p.lineTo(0.18, 0.70)
        p.moveTo(0.28, 0.60); p.lineTo(0.16, 0.70); p.lineTo(0.28, 0.80)
        return p, False
    if name == "note":
        p.addEllipse(QRectF(0.22, 0.60, 0.26, 0.20))
        p.addRect(QRectF(0.42, 0.18, 0.06, 0.52))
        _tri(p, [(0.42, 0.18), (0.74, 0.28), (0.74, 0.40), (0.48, 0.32)])
        return p, True
    return p, True


def draw_icon(p: QPainter, name: str, rect: QRectF, color: QColor):
    path, filled = icon_path(name)
    s = min(rect.width(), rect.height())
    t = QTransform()
    t.translate(rect.center().x() - s / 2, rect.center().y() - s / 2)
    t.scale(s, s)
    mapped = t.map(path)
    if filled:
        p.setPen(QPen(color, max(1.0, s * 0.05), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(color)
    else:
        p.setPen(QPen(color, max(1.2, s * 0.085), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
    p.drawPath(mapped)


def draw_speaker(p: QPainter, rect: QRectF, color: QColor, level: float, muted: bool):
    s = min(rect.width(), rect.height())
    ox, oy = rect.center().x() - s / 2, rect.center().y() - s / 2
    body = QPainterPath()
    pts = [(0.14, 0.38), (0.30, 0.38), (0.50, 0.20), (0.50, 0.80), (0.30, 0.62), (0.14, 0.62)]
    body.moveTo(ox + pts[0][0] * s, oy + pts[0][1] * s)
    for x, y in pts[1:]:
        body.lineTo(ox + x * s, oy + y * s)
    body.closeSubpath()
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawPath(body)
    pen = QPen(color, max(1.2, s * 0.08), Qt.SolidLine, Qt.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    if muted or level == 0:
        p.drawLine(QPointF(ox + 0.62 * s, oy + 0.38 * s), QPointF(ox + 0.86 * s, oy + 0.62 * s))
        p.drawLine(QPointF(ox + 0.86 * s, oy + 0.38 * s), QPointF(ox + 0.62 * s, oy + 0.62 * s))
        return
    waves = 1 if level < 0.34 else (2 if level < 0.67 else 3)
    for i in range(waves):
        r = s * (0.14 + 0.12 * i)
        arc = QRectF(ox + 0.50 * s - r, oy + 0.5 * s - r, 2 * r, 2 * r)
        p.drawArc(arc, -45 * 16, 90 * 16)


# ---------------------------------------------------------------------------
# context
# ---------------------------------------------------------------------------
@dataclass
class Ctx:
    theme: dict
    state: MediaState
    width: float
    height: float
    hover_t: float = 0.0
    hover_elem: str | None = None
    pressed_elem: str | None = None
    seek_preview: float | None = None
    volume_preview: float | None = None
    volume: float = -1.0
    muted: bool = False
    edit: bool = False
    now: float = field(default_factory=time.monotonic)
    track_t0: float = 0.0
    accent: QColor = field(default_factory=lambda: QColor("#1DB954"))


def elem_rect(e: dict, W: float, H: float) -> QRectF:
    x, y, w, h = e["rect"]
    return QRectF(x * W, y * H, max(1.0, w * W), max(1.0, h * H))


def show_factor(e: dict, hover_t: float, edit: bool) -> float:
    if edit:
        return 1.0
    mode = e.get("show", "always")
    if mode == "hover":
        return hover_t
    if mode == "idle":
        return 1.0 - hover_t
    return 1.0


class Renderer:
    def __init__(self):
        self.art: QImage | None = None
        self.art_key = ""
        self._cache: dict = {}
        self._fonts: dict = {}
        self._icons: dict = {}
        # how often the last frame needs redrawing: 0 never, 1 slow (progress
        # clock, ~4 fps), 3 full fps (scrolling text and playback animation)
        self.anim_level = 0
        self._eq_last_time = None
        self._eq_strength = 0.0

    def _need(self, level: int):
        if level > self.anim_level:
            self.anim_level = level

    # ---- art ------------------------------------------------------------
    def set_art(self, data: bytes, key: str):
        img = QImage()
        if data and img.loadFromData(data):
            self.art = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
        else:
            self.art = None
        self.art_key = key
        self._cache.clear()

    def _cached(self, key, make):
        if key not in self._cache:
            if len(self._cache) > 24:
                self._cache.clear()
            self._cache[key] = make()
        return self._cache[key]

    def _font(self, family, px, bold, italic) -> QFont:
        k = (family, px, bold, italic)
        f = self._fonts.get(k)
        if f is None:
            f = QFont(family)
            f.setPixelSize(max(6, px))
            f.setBold(bold)
            f.setItalic(italic)
            f.setHintingPreference(QFont.PreferNoHinting)
            if len(self._fonts) > 200:
                self._fonts.clear()
            self._fonts[k] = f
        return f

    # ---- main entry -------------------------------------------------------
    def paint(self, p: QPainter, ctx: Ctx):
        self.anim_level = 0
        theme = ctx.theme
        ctx.accent = qcolor(theme.get("accent", "#1DB954"))
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.TextAntialiasing)
        elements = theme["elements"]
        eq = elements["eq"]
        rays = eq["layout"] == "rays"
        if rays and eq["visible"]:
            fade = show_factor(eq, ctx.hover_t, ctx.edit) * eq["opacity"]
            if fade > 0.01:
                p.save()
                p.setOpacity(p.opacity() * fade)
                self.paint_rays(p, eq, elem_rect(eq, ctx.width, ctx.height), ctx)
                p.restore()
        self.paint_background(p, ctx)
        base_opacity = p.opacity()
        p.save()
        if theme["background"].get("mode") != "none" and not ctx.edit:
            p.setClipPath(self.bg_path(ctx))
        for key in ELEMENTS:
            e = elements.get(key)
            if not e or not e.get("visible", True) or (key == "eq" and rays):
                continue
            f = show_factor(e, ctx.hover_t, ctx.edit) * float(e.get("opacity", 1.0))
            if f <= 0.01:
                continue
            p.save()
            p.setOpacity(base_opacity * f)
            r = elem_rect(e, ctx.width, ctx.height)
            kind = KIND[key]
            if kind == "text":
                self.paint_text(p, key, e, r, ctx)
            elif kind == "art":
                self.paint_art(p, e, r)
            elif kind == "progress":
                self.paint_progress(p, e, r, ctx)
            elif kind == "volume":
                self.paint_volume(p, e, r, ctx)
            elif kind == "button":
                self.paint_button(p, key, e, r, ctx)
            elif kind == "eq":
                self.paint_eq(p, e, r, ctx)
            p.restore()
        p.restore()

    # ---- background -----------------------------------------------------
    def bg_path(self, ctx: Ctx) -> QPainterPath:
        bg = ctx.theme["background"]
        W, H = ctx.width, ctx.height
        bw = float(bg.get("border_width", 0) or 0)
        rad = max(0.0, min(0.5, float(bg.get("radius", 0.1)))) * min(W, H)
        path = QPainterPath()
        inset = bw / 2
        if bg["shape"] == "disc":
            path.addEllipse(QRectF(W * .125, H * .125, W * .75, H * .75))
        else:
            path.addRoundedRect(QRectF(inset, inset, W - bw, H - bw), rad, rad)
        return path

    def paint_background(self, p: QPainter, ctx: Ctx):
        bg = ctx.theme["background"]
        mode = bg.get("mode", "solid")
        W, H = ctx.width, ctx.height
        op = max(0.0, min(1.0, float(bg.get("opacity", 0.9))))
        path = self.bg_path(ctx)
        p.save()
        base = p.opacity()
        if mode == "solid":
            p.fillPath(path, qcolor(bg.get("color", "#141414"), ctx, op))
        elif mode == "gradient":
            p.fillPath(path, self._gradient(bg, W, H, qcolor(bg.get("color"), ctx, op),
                                            qcolor(bg.get("color2"), ctx, op)))
        elif mode == "art_blur" and self.art is not None:
            key = ("bgblur", int(W), int(H), self.art_key)

            def make():
                sw, sh, m = max(8, int(W / 4)), max(8, int(H / 4)), 10
                small = cover_scaled(self.art, sw + 2 * m, sh + 2 * m)
                blurred = blur_image(small, 9).copy(m, m, sw, sh)
                return QPixmap.fromImage(blurred.scaled(int(W), int(H), Qt.IgnoreAspectRatio,
                                                        Qt.SmoothTransformation))
            pm = self._cached(key, make)
            p.setClipPath(path, Qt.IntersectClip)
            p.setOpacity(p.opacity() * op)
            p.drawPixmap(0, 0, pm)
            p.fillRect(QRectF(0, 0, W, H), QColor(0, 0, 0, int(255 * float(bg.get("dim", 0.45)))))
        elif mode == "art_blur":
            p.fillPath(path, qcolor(bg.get("color", "#141414"), ctx, op))
        bw = float(bg.get("border_width", 0) or 0)
        if bw > 0 and mode != "none":
            p.setClipping(False)
            p.setOpacity(base)
            p.setPen(QPen(qcolor(bg.get("border_color", "#FFFFFF"), ctx,
                                 float(bg.get("border_opacity", 0.1))), bw))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        p.restore()

    @staticmethod
    def _gradient(bg, W, H, c1, c2):
        a = math.radians(float(bg.get("gradient_angle", 0)))
        cx, cy = W / 2, H / 2
        dx, dy = math.cos(a), math.sin(a)
        half = abs(dx) * W / 2 + abs(dy) * H / 2
        g = QLinearGradient(cx - dx * half, cy - dy * half, cx + dx * half, cy + dy * half)
        g.setColorAt(0, c1)
        g.setColorAt(1, c2)
        return QBrush(g)

    # ---- text -------------------------------------------------------------
    def text_for(self, key: str, e: dict, ctx: Ctx) -> str:
        st = ctx.state
        if key == "label":
            txt = e.get("text", "")
        elif key in ("title", "artist", "album") and not st.available:
            if key == "title":
                txt = st.message if not st.backend_ok else "Nothing playing"
            elif key == "artist":
                txt = "Open Spotify to start" if st.backend_ok else "See README"
            else:
                txt = ""
        elif key == "title":
            txt = st.title or "Unknown title"
        elif key == "artist":
            txt = st.artist
        elif key == "album":
            txt = st.album
        elif key == "status":
            txt = st.message
        elif key == "elapsed":
            pos = ctx.seek_preview if ctx.seek_preview is not None else st.position_now()
            txt = format_time(pos) if st.available else "0:00"
        elif key == "duration":
            if not st.available:
                txt = "0:00"
            elif e.get("remaining"):
                pos = ctx.seek_preview if ctx.seek_preview is not None else st.position_now()
                txt = "-" + format_time(max(0.0, st.duration - pos))
            else:
                txt = format_time(st.duration)
        else:
            txt = ""
        if e.get("uppercase"):
            txt = txt.upper()
        return txt

    def paint_text(self, p: QPainter, key: str, e: dict, r: QRectF, ctx: Ctx):
        if key in ("elapsed", "duration") and ctx.state.playing:
            self._need(1)
        txt = self.text_for(key, e, ctx)
        if not txt:
            return
        theme = ctx.theme
        px = int(round(r.height() * float(e.get("size", 0.78))))
        font = self._font(theme.get("font_family", "Segoe UI"), px, bool(e.get("bold")),
                          bool(e.get("italic")))
        fm = QFontMetricsF(font)
        tw = fm.horizontalAdvance(txt)
        align = {"left": Qt.AlignLeft, "center": Qt.AlignHCenter,
                 "right": Qt.AlignRight}.get(e.get("align", "left"), Qt.AlignLeft)
        color = qcolor(e.get("color", "#FFFFFF"), ctx)
        shadow = bool(theme.get("text_shadow", True))
        p.setFont(font)
        overflow = tw - r.width()
        if overflow > 1 and e.get("marquee", True):
            self._need(3)
            speed = max(18.0, px * 1.4)
            pause = 1.8
            run = overflow / speed
            cycle = 2 * pause + 2 * run
            t = (ctx.now - ctx.track_t0) % cycle
            if t < pause:
                off = 0.0
            elif t < pause + run:
                off = (t - pause) * speed
            elif t < 2 * pause + run:
                off = overflow
            else:
                off = overflow - (t - 2 * pause - run) * speed
            p.setClipRect(r.adjusted(0, -px * 0.2, 0, px * 0.2), Qt.IntersectClip)
            tr = QRectF(r.x() - off, r.y(), tw + 2, r.height())
            self._draw_text(p, tr, Qt.AlignLeft | Qt.AlignVCenter, txt, color, shadow, px)
        else:
            if overflow > 1:
                txt = fm.elidedText(txt, Qt.ElideRight, r.width())
            self._draw_text(p, r, align | Qt.AlignVCenter, txt, color, shadow, px)

    @staticmethod
    def _draw_text(p, r, flags, txt, color, shadow, px):
        if shadow:
            off = max(1.0, px * 0.07)
            sc = QColor(0, 0, 0, int(150 * color.alphaF()))
            p.setPen(sc)
            p.drawText(r.translated(0, off), int(flags) | int(Qt.TextSingleLine), txt)
        p.setPen(color)
        p.drawText(r, int(flags) | int(Qt.TextSingleLine), txt)

    # ---- art ----------------------------------------------------------------
    def paint_art(self, p: QPainter, e: dict, r: QRectF):
        if e.get("fit", "square") == "square":
            s = min(r.width(), r.height())
            r = QRectF(r.center().x() - s / 2, r.center().y() - s / 2, s, s)
        rad = max(0.0, min(0.5, float(e.get("radius", 0.12)))) * min(r.width(), r.height())
        path = QPainterPath()
        path.addRoundedRect(r, rad, rad)
        if e.get("shadow", True):
            unit = max(1.0, min(r.width(), r.height()) * 0.012)
            m = int(math.ceil(unit * 5 * 1.8)) + 2

            def make_shadow():
                pm = QPixmap(int(r.width()) + 2 * m, int(r.height()) + 2 * m)
                pm.fill(Qt.transparent)
                sp_ = QPainter(pm)
                sp_.setRenderHint(QPainter.Antialiasing)
                sp_.setPen(Qt.NoPen)
                base = QRectF(m, m, r.width(), r.height())
                for i in range(5, 0, -1):
                    g = i * unit
                    sp = QPainterPath()
                    sp.addRoundedRect(base.adjusted(-g, -g + g * 0.8, g, g + g * 0.8), rad + g, rad + g)
                    sp_.setBrush(QColor(0, 0, 0, 16))
                    sp_.drawPath(sp)
                sp_.end()
                return pm
            key = ("shadow", int(r.width()), int(r.height()), round(rad, 1))
            p.drawPixmap(QPointF(r.x() - m, r.y() - m), self._cached(key, make_shadow))
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        if self.art is not None:
            w, h = int(round(r.width())), int(round(r.height()))
            pm = self._cached(("art", w, h, self.art_key),
                              lambda: QPixmap.fromImage(cover_scaled(self.art, w, h)))
            p.drawPixmap(r.topLeft(), pm)
        else:
            p.fillRect(r, QColor("#2B2B2B"))
            s = min(r.width(), r.height()) * 0.55
            draw_icon(p, "note", QRectF(r.center().x() - s / 2, r.center().y() - s / 2, s, s),
                      QColor("#7A7A7A"))
        p.restore()

    # ---- progress / volume -------------------------------------------------
    def _bar(self, p, r: QRectF, frac: float, e: dict, ctx: Ctx, knob_on: float):
        th = max(2.0, r.height() * float(e.get("thickness", 0.3)))
        y = r.center().y() - th / 2
        rad = th / 2 if e.get("rounded", True) else 0.0
        track = QRectF(r.x(), y, r.width(), th)
        p.setPen(Qt.NoPen)
        p.setBrush(qcolor(e.get("track_color", "#FFFFFF"), ctx, float(e.get("track_opacity", 0.22))))
        p.drawRoundedRect(track, rad, rad)
        frac = max(0.0, min(1.0, frac))
        if frac > 0:
            p.setBrush(qcolor(e.get("color", "accent"), ctx))
            p.drawRoundedRect(QRectF(r.x(), y, max(th if rad else 1.0, r.width() * frac), th), rad, rad)
        if knob_on > 0.01:
            kr = min(r.height() / 2, max(th * 1.15, 4.0)) * (0.6 + 0.4 * knob_on)
            c = QColor("#FFFFFF")
            c.setAlphaF(knob_on)
            p.setBrush(QColor(0, 0, 0, int(70 * knob_on)))
            p.drawEllipse(QPointF(r.x() + r.width() * frac, r.center().y() + 1), kr, kr)
            p.setBrush(c)
            p.drawEllipse(QPointF(r.x() + r.width() * frac, r.center().y()), kr, kr)

    def paint_progress(self, p, e, r, ctx: Ctx):
        st = ctx.state
        if st.playing:
            self._need(1)
        pos = ctx.seek_preview if ctx.seek_preview is not None else st.position_now()
        frac = pos / st.duration if st.available and st.duration > 0 else 0.0
        knob = e.get("knob", "hover")
        if knob == "always":
            k = 1.0
        elif knob == "never":
            k = 0.0
        else:
            k = 1.0 if (ctx.hover_elem == "progress" or ctx.seek_preview is not None) else 0.0
        self._bar(p, r, frac, e, ctx, k if st.can_seek or ctx.edit or knob == "always" else 0.0)

    def volume_rects(self, e: dict, r: QRectF) -> tuple[QRectF | None, QRectF]:
        if e.get("show_icon", True):
            s = min(r.height(), r.width() * 0.4)
            icon = QRectF(r.x(), r.center().y() - s / 2, s, s)
            bar = QRectF(r.x() + s * 1.15, r.y(), max(4.0, r.width() - s * 1.15 - s * 0.15), r.height())
            return icon, bar
        return None, r

    def paint_volume(self, p, e, r, ctx: Ctx):
        level = ctx.volume_preview if ctx.volume_preview is not None else ctx.volume
        unknown = level is None or level < 0
        icon, bar = self.volume_rects(e, r)
        if unknown:
            p.setOpacity(p.opacity() * 0.45)
            level = 0.0
        if icon is not None:
            draw_speaker(p, icon, qcolor(e.get("color", "#FFFFFF"), ctx), level, ctx.muted)
        k = 1.0 if (ctx.hover_elem == "volume" or ctx.volume_preview is not None) else 0.0
        if ctx.muted:
            p.setOpacity(p.opacity() * 0.5)
        self._bar(p, bar, level, e, ctx, k)

    # ---- buttons ----------------------------------------------------------------
    def paint_button(self, p, key, e, r: QRectF, ctx: Ctx):
        st = ctx.state
        icon = {"play_pause": "pause" if st.playing else "play"}.get(key, key)
        enabled = st.supports("toggle" if key == "play_pause" else key)
        s = min(r.width(), r.height())
        hovered = ctx.hover_elem == key and enabled
        pressed = ctx.pressed_elem == key and enabled
        scale = 0.94 if pressed else (1.06 if hovered else 1.0)
        c = r.center()
        if not enabled and not ctx.edit:
            p.setOpacity(p.opacity() * 0.4)
        color = qcolor(e.get("color", "#FFFFFF"), ctx)
        active = (key == "shuffle" and st.shuffle) or (key == "repeat" and st.repeat in (REPEAT_LIST, REPEAT_TRACK))
        if active:
            color = qcolor(e.get("active_color", "accent"), ctx)
        if e.get("style") == "circle":
            rad = s / 2 * 0.94 * scale
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 60))
            p.drawEllipse(QPointF(c.x(), c.y() + max(1.0, s * 0.03)), rad, rad)
            p.setBrush(qcolor(e.get("circle_color", "#FFFFFF"), ctx))
            p.drawEllipse(c, rad, rad)
            color = qcolor(e.get("icon_color", "#000000"), ctx)
        elif hovered or pressed:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 60 if pressed else 34))
            p.drawEllipse(c, s / 2 * 0.95, s / 2 * 0.95)
        isz = s * float(e.get("icon_scale", 0.62)) * scale
        ir = QRectF(c.x() - isz / 2, c.y() - isz / 2, isz, isz)
        if key == "play_pause" and icon == "play" and e.get("style") == "circle":
            ir.translate(isz * 0.03, 0)
        self._draw_icon_cached(p, icon, ir, color)
        if active:
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawEllipse(QPointF(c.x(), ir.bottom() + max(1.5, s * 0.06)), max(1.2, s * 0.035),
                          max(1.2, s * 0.035))
            if key == "repeat" and st.repeat == REPEAT_TRACK:
                br = max(5.0, isz * 0.36)
                badge = QRectF(ir.right() - br * 0.7, ir.top() - br * 0.25, br, br)
                p.setBrush(color)
                p.drawEllipse(badge)
                f = self._font(ctx.theme.get("font_family", "Segoe UI"), int(br * 0.8), True, False)
                p.setFont(f)
                p.setPen(QColor("#000000"))
                p.drawText(badge, Qt.AlignCenter, "1")

    def _draw_icon_cached(self, p: QPainter, name: str, ir: QRectF, color: QColor):
        try:
            dpr = float(p.device().devicePixelRatioF())
        except Exception:
            dpr = 1.0
        side = max(1, int(math.ceil(ir.width())))
        key = ("icon", name, side, color.rgba(), round(dpr, 2))

        def make():
            pm = QPixmap(int(math.ceil(side * dpr)) + 2, int(math.ceil(side * dpr)) + 2)
            pm.setDevicePixelRatio(dpr)
            pm.fill(Qt.transparent)
            q = QPainter(pm)
            q.setRenderHint(QPainter.Antialiasing)
            draw_icon(q, name, QRectF(0.5, 0.5, side, side), color)
            q.end()
            return pm
        if len(self._icons) > 160:
            self._icons.clear()
        pm = self._icons.get(key)
        if pm is None:
            pm = self._icons[key] = make()
        p.drawPixmap(QPointF(ir.center().x() - side / 2 - 0.5, ir.center().y() - side / 2 - 0.5), pm)

    # ---- eq -----------------------------------------------------------------
    def _playback_strength(self, ctx: Ctx) -> float:
        target = float(ctx.state.available and ctx.state.playing)
        dt = ctx.now - self._eq_last_time if self._eq_last_time is not None else float("inf")
        self._eq_last_time = ctx.now
        self._eq_strength += (target - self._eq_strength) * (1 - math.exp(-max(0., dt) * 16))
        if target or self._eq_strength > 0.01:
            self._need(3)
        return self._eq_strength if self._eq_strength > 0.01 else 0.0

    def paint_eq(self, p, e, r: QRectF, ctx: Ctx):
        n = max(2, min(12, int(e.get("bars", 4))))
        gap = r.width() / (n * 2.6)
        bw = (r.width() - gap * (n - 1)) / n
        p.setPen(Qt.NoPen)
        p.setBrush(qcolor(e.get("color", "accent"), ctx))
        strength = self._playback_strength(ctx)
        t = max(0.0, ctx.now - ctx.track_t0)
        for i in range(n):
            wave = .55 + .26 * math.sin(t * (8 + i * .6) + i * 1.7)
            wave += .15 * math.sin(t * 13 - i * 1.2)
            hh = r.height() * (.16 + strength * .84 * wave)
            x = r.x() + i * (bw + gap)
            p.drawRoundedRect(QRectF(x, r.bottom() - hh, bw, hh), bw / 2, bw / 2)

    def paint_rays(self, p, e, r: QRectF, ctx: Ctx):
        strength = self._playback_strength(ctx)
        t = max(0.0, ctx.now - ctx.track_t0)
        count = e["bars"] * 5
        center = r.center()
        path = QPainterPath()
        for i in range(count * 2):
            a = i * math.pi / count
            # Long, uneven tips with a low ring of valleys tucked under the card.
            wave = .5 + .30 * math.sin(a * 11 + t * 6) + .18 * math.cos(a * 17 - t * 7)
            resting = .5 + .3 * math.sin(a * 11) + .18 * math.cos(a * 17)
            radius = .365 if i % 2 == 0 else .395 + .046 * resting + .047 * strength * wave
            point = QPointF(center.x() + math.cos(a) * r.width() * radius,
                            center.y() + math.sin(a) * r.height() * radius)
            (path.moveTo if i == 0 else path.lineTo)(point)
        path.closeSubpath()
        color = qcolor(e["color"], ctx)
        glow = QLinearGradient(r.topLeft(), r.bottomRight())
        glow.setColorAt(0, qcolor(color, alpha=.9))
        glow.setColorAt(1, qcolor(color.darker(185), alpha=.8))
        p.fillPath(path, glow)

    # ---- hit testing ------------------------------------------------------------
    def interactive_at(self, pos: QPointF, ctx: Ctx) -> str | None:
        """Topmost clickable element under pos (buttons, progress, volume)."""
        els = ctx.theme["elements"]
        for key in reversed(ELEMENTS):
            if key not in BUTTONS and key not in ("progress", "volume"):
                continue
            e = els.get(key)
            if not e or not e.get("visible", True):
                continue
            if show_factor(e, ctx.hover_t, False) * float(e.get("opacity", 1)) < 0.35:
                continue
            command = {"play_pause": "toggle", "progress": "seek"}.get(key, key)
            if key == "volume":
                if ctx.volume < 0:
                    continue
            elif not ctx.state.supports(command):
                continue
            r = elem_rect(e, ctx.width, ctx.height)
            if key in ("progress", "volume") and r.height() < 14:
                r = r.adjusted(0, -(14 - r.height()) / 2, 0, (14 - r.height()) / 2)
            if r.contains(pos):
                return key
        return None

    def any_at(self, pos: QPointF, ctx: Ctx) -> str | None:
        els = ctx.theme["elements"]
        for key in reversed(ELEMENTS):
            e = els.get(key)
            if e and e.get("visible", True) and elem_rect(e, ctx.width, ctx.height).contains(pos):
                return key
        return None

    def progress_frac_at(self, x: float, ctx: Ctx) -> float:
        r = elem_rect(ctx.theme["elements"]["progress"], ctx.width, ctx.height)
        return max(0.0, min(1.0, (x - r.x()) / max(1.0, r.width())))

    def volume_frac_at(self, x: float, ctx: Ctx) -> float:
        e = ctx.theme["elements"]["volume"]
        _, bar = self.volume_rects(e, elem_rect(e, ctx.width, ctx.height))
        return max(0.0, min(1.0, (x - bar.x()) / max(1.0, bar.width())))

    def volume_icon_hit(self, pos: QPointF, ctx: Ctx) -> bool:
        e = ctx.theme["elements"]["volume"]
        icon, _ = self.volume_rects(e, elem_rect(e, ctx.width, ctx.height))
        return icon is not None and icon.adjusted(-2, -2, 2, 2).contains(pos)
