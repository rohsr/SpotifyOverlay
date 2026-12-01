"""Live appearance previews using the exact overlay renderer."""
import time
from copy import deepcopy
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPainter, QColor
from PySide6.QtWidgets import QWidget
from .render import Renderer, Ctx
from .media import MediaState, make_demo_art
from .schema import COMPACT_HEADER


class ThemePreview(QWidget):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.ctl = controller
        self.setMinimumHeight(206)
        self.setMaximumHeight(220)
        self.setAccessibleName("Overlay preview")
        self.setToolTip("Hover to preview playback controls")
        self.hovered = False
        self.setMouseTracking(True)
        self.renderer = Renderer()
        self.demo_art = make_demo_art('#187F78', '#163052')
        self.demo_track = demo_state()
        self.renderer.set_art(self.demo_art, 'preview')
        self.art_key = None
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.update)

    def showEvent(self, event):
        self.timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def enterEvent(self, event):
        self.hovered = True
        self.update()

    def leaveEvent(self, event):
        self.hovered = False
        self.update()

    def paintEvent(self, event):
        overlay = self.ctl.overlay
        theme = deepcopy(self.ctl.cfg.theme)
        st = overlay.state
        demo = not st.available
        if demo:
            st = self.demo_track
        source = overlay.renderer
        if self.art_key != (source.art_key, id(source.art)):
            self.art_key = (source.art_key, id(source.art))
            if source.art is None:
                self.renderer.set_art(self.demo_art, 'preview')
            else:
                self.renderer.art = source.art
                self.renderer.art_key = source.art_key
                self.renderer._cache.clear()
        w, h = self.ctl.cfg.window['w'], self.ctl.cfg.window['h']
        if theme.get('expandable') and self.ctl.cfg.behavior.get('collapse_idle') and not self.hovered:
            compact_height = min(h, max(48, round(h * 64 / 142)))
            ratio = h / compact_height
            h = compact_height
            for key, e in theme['elements'].items():
                e['rect'][1] *= ratio
                e['rect'][3] *= ratio
                if key not in COMPACT_HEADER:
                    e['visible'] = False
        scale = min((self.width()-24)/w, (self.height()-24)/h, 1.3)
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#131C23'))
        p.translate((self.width()-w*scale)/2, (self.height()-h*scale)/2)
        p.scale(scale, scale)
        self.renderer.paint(p, Ctx(theme=theme, state=st, width=w, height=h,
            hover_t=float(self.hovered), volume=.65 if demo else overlay.vol_level,
            muted=overlay.vol_muted, track_t0=overlay.track_t0))
        p.end()


def demo_state():
    return MediaState(available=True, title='Midnight Drive', artist='Neon Harbor',
        playing=True, position=71, duration=214, can_seek=True, can_shuffle=True,
        can_repeat=True, shuffle=False, repeat=0)


