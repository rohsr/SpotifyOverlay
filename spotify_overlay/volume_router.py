"""Chooses the volume source: a connected music service first, the Windows mixer otherwise."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal


class VolumeRouter(QObject):
    volumeChanged = Signal(float, bool)   # level (-1 = unknown), muted

    def __init__(self, primary, fallback, parent=None):
        super().__init__(parent)
        self.primary = primary
        self.fallback = fallback
        self._primary_ok = False
        self._fallback_state = (-1.0, False)
        primary.volumeChanged.connect(self._on_primary)
        fallback.volumeChanged.connect(self._on_fallback)

    def _active(self):
        return self.primary if self._primary_ok else self.fallback

    def _on_primary(self, level: float, muted: bool):
        self._primary_ok = level >= 0
        if self._primary_ok:
            self.volumeChanged.emit(level, muted)
        else:
            self.volumeChanged.emit(*self._fallback_state)

    def _on_fallback(self, level: float, muted: bool):
        self._fallback_state = (level, muted)
        if not self._primary_ok:
            self.volumeChanged.emit(level, muted)

    def start(self):
        self.fallback.start()
        self.primary.start()

    def stop(self):
        self.primary.stop()
        self.fallback.stop()

    def set_source(self, source_id: str):
        self.fallback.set_source(source_id)

    def set_volume(self, level: float):
        self._active().set_volume(level)

    def change(self, delta: float):
        self._active().change(delta)

    def toggle_mute(self):
        self._active().toggle_mute()
