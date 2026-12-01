from PySide6.QtCore import QObject, Signal

from spotify_overlay.volume_router import VolumeRouter


class FakeSource(QObject):
    volumeChanged = Signal(float, bool)

    def __init__(self):
        super().__init__()
        self.calls = []

    def start(self):
        self.calls.append("start")

    def stop(self):
        self.calls.append("stop")

    def set_source(self, source_id):
        self.calls.append(("set_source", source_id))

    def set_volume(self, level):
        self.calls.append(("set_volume", level))

    def change(self, delta):
        self.calls.append(("change", delta))

    def toggle_mute(self):
        self.calls.append("toggle_mute")


def make():
    primary, fallback = FakeSource(), FakeSource()
    router = VolumeRouter(primary, fallback)
    seen = []
    router.volumeChanged.connect(lambda level, muted: seen.append((level, muted)))
    return primary, fallback, router, seen


def test_windows_mixer_used_when_no_service_reports_volume():
    primary, fallback, router, seen = make()
    fallback.volumeChanged.emit(0.4, False)
    assert seen == [(0.4, False)]


def test_service_volume_takes_over_from_the_mixer():
    primary, fallback, router, seen = make()
    fallback.volumeChanged.emit(0.4, False)
    primary.volumeChanged.emit(0.7, True)
    assert seen[-1] == (0.7, True)


def test_falls_back_to_last_mixer_value_when_service_has_no_device():
    primary, fallback, router, seen = make()
    fallback.volumeChanged.emit(0.4, False)
    primary.volumeChanged.emit(0.7, False)
    primary.volumeChanged.emit(-1.0, False)
    assert seen[-1] == (0.4, False)


def test_controls_go_to_the_active_source():
    primary, fallback, router, seen = make()
    router.set_volume(0.2)
    assert fallback.calls == [("set_volume", 0.2)] and primary.calls == []
    primary.volumeChanged.emit(0.5, False)
    router.change(0.05)
    router.toggle_mute()
    assert primary.calls == [("change", 0.05), "toggle_mute"]
    assert fallback.calls == [("set_volume", 0.2)]


def test_lifecycle_and_source_are_forwarded():
    primary, fallback, router, seen = make()
    router.start()
    router.set_source("spotify.exe")
    router.stop()
    assert primary.calls == ["start", "stop"]
    assert fallback.calls == ["start", ("set_source", "spotify.exe"), "stop"]
