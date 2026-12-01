"""Run with the bundled Windows runtime to verify native package imports."""
import mmap
import struct
import threading
from uuid import uuid4

from PySide6.QtWidgets import QApplication
from spotify_overlay.rtss import Publisher


def check_rtss():
    name = "SpotifyOverlay-Smoke-" + uuid4().hex
    publisher = Publisher(name)
    publisher.update(True, "Test track")
    assert not publisher.ready
    stride, offset, count = 5000, 48, 2
    with mmap.mmap(-1, offset + stride * count, tagname=name) as view:
        struct.pack_into("<10I", view, 0, 0x52545353, 0x2000e, 0, 0, 0, stride, offset,
                         count, 0, 2)
        publisher.update(True, "Test track")
        assert publisher.ready, publisher.status
        text_at = offset + stride + 512
        assert view[text_at:text_at + 11] == b"Test track\0"
        assert struct.unpack_from("<II", view, 32) == (1, 2)
        publisher.update(True, "Test track")
        assert struct.unpack_from("<II", view, 32) == (1, 2)
        publisher.close()
        assert not any(view[offset + stride:])
        assert struct.unpack_from("<II", view, 32) == (2, 2)
    print("RTSS output and cleanup OK")


app = QApplication([])
errors = []
def check():
    try:
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager
        from winrt.windows.storage.streams import DataReader
        from winrt.windows.media import MediaPlaybackAutoRepeatMode
        import comtypes
        from pycaw.pycaw import AudioUtilities
        import psutil
        assert GlobalSystemMediaTransportControlsSessionManager is not None
        assert DataReader is not None
        print('Windows backend imports OK')
    except Exception as exc:
        errors.append(exc)
t=threading.Thread(target=check)
t.start();t.join(20)
if t.is_alive(): raise RuntimeError('Backend import timed out')
if errors: raise errors[0]
print('Bundled runtime and Qt imports OK')
check_rtss()
