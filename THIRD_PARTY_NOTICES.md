# Third-party components

This application bundles unmodified upstream Windows distributions. Their full
license texts are included in the runtime directory and each package's dist-info
metadata/license directories. The Python application source is included alongside
the runtime so components remain inspectable and replaceable.

- CPython 3.13.17: Python Software Foundation License, runtime/LICENSE.txt.
  Source: https://www.python.org/downloads/release/python-31317/
- PySide6 / Shiboken6 / Qt 6.8.3: LGPLv3/GPLv3 and component-specific licenses.
  Qt libraries are dynamically linked and can be replaced by compatible builds.
  Source: https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.8.3-src/
  Qt source: https://download.qt.io/archive/qt/6.8/6.8.3/single/
- Python/WinRT: MIT; https://github.com/pywinrt/pywinrt
- pycaw: MIT; https://github.com/AndreMiras/pycaw
- comtypes: MIT; https://github.com/enthought/comtypes
- psutil: BSD-3-Clause; https://github.com/giampaolo/psutil
- typing_extensions: PSF-2.0; https://github.com/python/typing_extensions
- NSIS launcher/installer: zlib/libpng and component-specific licenses;
  https://nsis.sourceforge.io/License
- Microsoft runtime DLLs redistributed as supplied by CPython and the upstream Qt wheels.

The application is an independent utility and is not affiliated with Spotify.
