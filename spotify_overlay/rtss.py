"""Publish song metadata through the RTSS SDK's V2 shared-memory OSD interface."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import struct
import sys
from pathlib import Path

# RTSS SDK layout, v2.14+. Array positions and stride come from the mapped header.
_HEADER = struct.Struct("<9I")
_SIGNATURE = 0x52545353  # 'RTSS' as a multi-character C integer
_FRAME = 32
_BUSY = 36
_OWNER = b"SpotifyOverlay"
_OWNER_START = 256
_EXTENDED_TEXT = 512
_TEXT_BYTES = 4096
_MIN_ENTRY = _EXTENDED_TEXT + _TEXT_BYTES
_MAX_VIEW = 64 * 1024 * 1024
_MAP_WRITE = 0x0002  # includes read access for a read/write mapping


def osd_text(state) -> str:
    def clean(value):
        value = "".join(c if c.isprintable() else " " for c in value)
        # Angle brackets are reserved for RTSS markup.
        value = " ".join(value.split()).translate(str.maketrans("<>", "[]"))
        return value if len(value) <= 90 else value[:87] + "..."

    title = clean(state.title) or "Unknown track"
    artist = clean(state.artist)
    text = f"{title} - {artist}" if artist else title
    return text if state.playing else f"{text} (paused)"


def slot_positions(view):
    if len(view) < _BUSY + 4:
        raise ValueError("RTSS mapping header is incomplete")
    sig, version, _, _, _, stride, start, count, _ = _HEADER.unpack_from(view)
    if sig != _SIGNATURE or version >> 16 != 2 or version < 0x0002000E:
        raise ValueError("Unsupported RTSS shared-memory version")
    if (start < _BUSY + 4 or stride < _MIN_ENTRY or not count
            or start + stride * count > len(view)):
        raise ValueError("RTSS OSD entries fall outside the mapping")
    # RTSS reserves slot zero for its primary OSD client.
    return range(start + stride, start + stride * count, stride)


def update_slot(view, slots, text: bytes | None) -> tuple[bool, bool]:
    """Return (slot available, frame changed). Caller holds the RTSS OSD lock."""
    slot = None
    for start in slots:
        owner_at = start + _OWNER_START
        owner = bytes(view[owner_at:owner_at + 256]).partition(b"\0")[0]
        if owner == _OWNER:
            slot = start
            break
        if not owner and slot is None and text is not None:
            slot = start
    if slot is None:
        return text is None, False

    owner_at = slot + _OWNER_START
    text_at = slot + _EXTENDED_TEXT
    if text is None:
        view[slot:text_at + _TEXT_BYTES] = bytes(_MIN_ENTRY)
        return True, True

    claimed = view[owner_at] != 0
    text = text[:_TEXT_BYTES - 1]
    if claimed and bytes(view[text_at:text_at + _TEXT_BYTES]).partition(b"\0")[0] == text:
        return True, False
    if not claimed:
        view[slot:text_at] = bytes(_EXTENDED_TEXT)
    view[text_at:text_at + _TEXT_BYTES] = text.ljust(_TEXT_BYTES, b"\0")
    if not claimed:
        view[owner_at:owner_at + len(_OWNER)] = _OWNER
    return True, True


class _MemoryInfo(ctypes.Structure):
    _fields_ = [
        ("base", ctypes.c_void_p), ("allocation_base", ctypes.c_void_p),
        ("allocation_protect", wintypes.DWORD), ("partition_id", wintypes.WORD),
        ("size", ctypes.c_size_t), ("state", wintypes.DWORD),
        ("protect", wintypes.DWORD), ("type", wintypes.DWORD),
    ]


class Publisher:
    """Use short-lived mappings so RTSS can stop and restart independently."""

    def __init__(self, mapping_name="RTSSSharedMemoryV2"):
        self._mapping_name = mapping_name
        self._kernel = self._atomics = None
        self.ready = False
        self.status = "Desktop mode"
        self._owns_slot = False

    def _init(self):
        if self._kernel is not None:
            return True
        if sys.platform != "win32":
            self.status = "RivaTuner requires Windows"
            return False
        try:
            atomics = ctypes.WinDLL(str(Path(__file__).with_name("rtss_atomics.dll")))
        except OSError:
            self.status = "RivaTuner component unavailable"
            return False
        for name in ("try_lock", "unlock", "advance"):
            fn = getattr(atomics, name)
            fn.argtypes = [ctypes.c_void_p]
            fn.restype = ctypes.c_int if name == "try_lock" else None

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        kernel.OpenFileMappingW.restype = wintypes.HANDLE
        kernel.MapViewOfFile.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD,
                                         wintypes.DWORD, ctypes.c_size_t]
        kernel.MapViewOfFile.restype = ctypes.c_void_p
        kernel.VirtualQuery.argtypes = [ctypes.c_void_p, ctypes.POINTER(_MemoryInfo), ctypes.c_size_t]
        kernel.VirtualQuery.restype = ctypes.c_size_t
        kernel.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self._kernel, self._atomics = kernel, atomics
        return True

    def update(self, enabled: bool, text: str | None):
        if not enabled and not self._owns_slot:
            self.ready, self.status = False, "Desktop mode"
            return
        if not self._init():
            self.ready = False
            return
        kernel = self._kernel
        handle = kernel.OpenFileMappingW(_MAP_WRITE, False, self._mapping_name)
        if not handle:
            error = ctypes.get_last_error()
            self._owns_slot = False
            self.ready = False
            self.status = ("Desktop mode" if not enabled else "Open RivaTuner to use fullscreen mode"
                           if error in (2, 3) else "RivaTuner is inaccessible")
            return
        try:
            addr = kernel.MapViewOfFile(handle, _MAP_WRITE, 0, 0, 0)
            if not addr:
                self.ready, self.status = False, "RivaTuner is inaccessible"
                return
            try:
                payload = text.encode("mbcs", errors="replace") if enabled and text else None
                self._publish(addr, enabled, payload)
            finally:
                kernel.UnmapViewOfFile(addr)
        finally:
            kernel.CloseHandle(handle)

    def _publish(self, addr, enabled, payload):
        info = _MemoryInfo()
        if not self._kernel.VirtualQuery(addr, ctypes.byref(info), ctypes.sizeof(info)):
            self.ready, self.status = False, "RivaTuner is inaccessible"
            return
        view = memoryview((ctypes.c_ubyte * min(info.size, _MAX_VIEW)).from_address(addr)).cast("B")
        try:
            slots = slot_positions(view)
        except ValueError:
            self.ready, self._owns_slot = False, False
            self.status = "Update RivaTuner to use fullscreen mode" if enabled else "Desktop mode"
            return
        if not self._atomics.try_lock(addr + _BUSY):
            # Keep the last status during a renderer update. The next tick retries.
            return
        try:
            active, changed = update_slot(view, slots, payload)
            self._owns_slot = payload is not None and active
        finally:
            self._atomics.unlock(addr + _BUSY)
        if changed:
            self._atomics.advance(addr + _FRAME)
        self.ready = enabled and active
        if not enabled:
            self.status = "Desktop mode"
        else:
            self.status = "RivaTuner connected" if active else "RivaTuner has no free overlay slot"

    def close(self):
        # Allow a few frames for RTSS to release its renderer lock during shutdown.
        import time
        for _ in range(8):
            self.update(False, None)
            if not self._owns_slot:
                break
            time.sleep(0.005)
