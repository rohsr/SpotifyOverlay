"""Desktop launcher with a useful error message even without a console."""
import os
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
# Runtime is private to this application; no changes to the user's Python/PATH.
_DLL_HANDLES = []
if sys.platform == 'win32' and hasattr(os, 'add_dll_directory'):
    for folder in (ROOT/'runtime', ROOT/'runtime/site-packages/PySide6',
                   ROOT/'runtime/site-packages/shiboken6'):
        if folder.is_dir():
            _DLL_HANDLES.append(os.add_dll_directory(str(folder)))

try:
    from spotify_overlay.app import main
    sys.exit(main())
except Exception:
    detail = traceback.format_exc()
    log_path = Path(os.environ.get('APPDATA', str(Path.home()))) / 'SpotifyOverlay' / 'startup-error.txt'
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(detail, encoding='utf-8')
    except OSError:
        pass
    if sys.stderr:
        sys.stderr.write(detail)
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.user32.MessageBoxW(None,
            'Spotify Overlay could not start.\n\nDetails: ' + str(log_path),
            'Spotify Overlay', 0x10)
    sys.exit(1)
