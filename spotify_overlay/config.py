"""Settings file and saved themes (%APPDATA%\\SpotifyOverlay)."""
from __future__ import annotations

import copy
import json
import logging
import os
import re
import sys
from pathlib import Path

from . import schema

log = logging.getLogger(__name__)
APP_NAME = "SpotifyOverlay"

DEFAULT_BEHAVIOR = {
    "opacity": 0.92,              # normal opacity
    "hover_opacity": 1.0,         # while the mouse is over it
    "idle_opacity": 0.35,         # after auto-dim kicks in
    "auto_dim_after": 0,          # seconds without hover before dimming (0 = never)
    "ghost_opacity": 0.15,        # click-through mode: opacity while the cursor is over it
    "fade_ms": 180,
    "click_through": False,
    "locked": False,              # stop dragging / resizing
    "lock_aspect": True,          # keep proportions when resizing (hold Shift to free)
    "snap_to_edges": True,
    "hide_when_inactive": False,  # hide when Spotify is closed
    "flash_on_track_change": True,
    "scroll_volume": True,
    "volume_step": 0.05,
    "seek_step": 10,
    "fps": 30,
    "start_with_windows": False,
    "rtss_enabled": False,
    "source": "spotify",          # "spotify" or "any"
    "grid": 0.025,                # layout editor snap grid (fraction)
    "double_click_opens_spotify": True,
    "collapse_idle": True,
    "collapse_delay": 0.6,
}

DEFAULT_HOTKEYS = {
    "play_pause": "Ctrl+Alt+Space",
    "next": "Ctrl+Alt+Right",
    "previous": "Ctrl+Alt+Left",
    "volume_up": "Ctrl+Alt+Up",
    "volume_down": "Ctrl+Alt+Down",
    "toggle_overlay": "Ctrl+Alt+H",
    "toggle_click_through": "Ctrl+Alt+T",
    "toggle_edit": "Ctrl+Alt+E",
    "open_settings": "Ctrl+Alt+S",
    "hold_interact": "Ctrl+Alt+I",
}

HOTKEY_LABELS = {
    "play_pause": "Play / pause", "next": "Next track", "previous": "Previous track",
    "volume_up": "Volume up", "volume_down": "Volume down",
    "toggle_overlay": "Show / hide overlay", "toggle_click_through": "Toggle click-through",
    "toggle_edit": "Toggle layout editor", "open_settings": "Open settings",
    "hold_interact": "Hold to interact (in click-through)",
}


def config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    d = base / APP_NAME
    (d / "themes").mkdir(parents=True, exist_ok=True)
    return d


def _safe_name(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9 _\-]+", "", name).strip()
    return s or "Theme"


class Config:
    def __init__(self, directory: Path | None = None, reset: bool = False):
        self.dir = Path(directory) if directory else config_dir()
        (self.dir / "themes").mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "config.json"
        self.data = self._defaults()
        if not reset:
            self.load()
        (self.dir / "profiles").mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _defaults() -> dict:
        theme = schema.preset(schema.DEFAULT_PRESET)
        w, h = theme["size"]
        return {
            "version": 2,
            "window": {"x": 60, "y": 60, "w": w, "h": h,
                       "monitor": "", "anchor": "top-left", "offset_x": 60, "offset_y": 60},
            "behavior": copy.deepcopy(DEFAULT_BEHAVIOR),
            "hotkeys": copy.deepcopy(DEFAULT_HOTKEYS),
            "theme": theme,
        }

    # convenient accessors
    @property
    def behavior(self) -> dict:
        return self.data["behavior"]

    @property
    def hotkeys(self) -> dict:
        return self.data["hotkeys"]

    @property
    def theme(self) -> dict:
        return self.data["theme"]

    @theme.setter
    def theme(self, value: dict):
        self.data["theme"] = schema.normalize_theme(value)

    @property
    def window(self) -> dict:
        return self.data["window"]

    @classmethod
    def validate(cls, raw):
        from .validation import mapping
        raw = raw if isinstance(raw, dict) else {}
        d = cls._defaults()
        d["window"] = mapping(raw.get("window"), d["window"], {
            "w": (160, 3000), "h": (48, 3000), "offset_x": (0, 100000), "offset_y": (0, 100000)})
        if d["window"]["anchor"] not in ("top-left", "top-right", "bottom-left", "bottom-right"):
            d["window"]["anchor"] = "top-left"
        d["behavior"] = mapping(raw.get("behavior"), DEFAULT_BEHAVIOR, {
            "opacity": (.05, 1), "hover_opacity": (.05, 1), "idle_opacity": (0, 1),
            "ghost_opacity": (0, 1), "auto_dim_after": (0, 600), "fade_ms": (0, 2000),
            "volume_step": (.01, .25), "seek_step": (1, 60), "fps": (5, 120),
            "grid": (0, .25), "collapse_delay": (.1, 5)})
        if d["behavior"]["source"] not in ("spotify", "any"):
            d["behavior"]["source"] = "spotify"
        d["hotkeys"] = mapping(raw.get("hotkeys"), DEFAULT_HOTKEYS)
        if isinstance(raw.get("theme"), dict):
            d["theme"] = schema.normalize_theme(raw["theme"])
        return d

    def load(self):
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("settings must be an object")
            self.data = self.validate(raw)
        except Exception as exc:
            log.warning("config unreadable, using defaults: %s", exc)
            try:
                import time
                self.path.replace(self.path.with_name(f"config.broken-{time.time_ns()}.json"))
            except OSError:
                log.exception("could not preserve broken settings")
            self.data = self._defaults()

    def profile_names(self):
        names = ["Gaming", "Desktop", "Minimal"]
        for path in sorted((self.dir / "profiles").glob("*.json")):
            if path.stem not in names:
                names.append(path.stem)
        return names

    def save_profile(self, name):
        name = _safe_name(name)
        path = self.dir / "profiles" / f"{name}.json"
        data = copy.deepcopy(self.data)
        # Startup and global shortcuts remain application-wide preferences.
        for key in ("start_with_windows", "rtss_enabled"):
            data["behavior"].pop(key, None)
        data.pop("hotkeys", None)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(path)
        return name

    def load_profile(self, name):
        path = self.dir / "profiles" / f"{_safe_name(name)}.json"
        if path.exists():
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("Profile must be an object")
            data = self.validate(raw)
        else:
            data = self._defaults()
            preset = {"Gaming": "Gaming", "Desktop": "Game Bar", "Minimal": "Minimal floating text"}
            if name not in preset:
                raise ValueError("Profile not found")
            data["theme"] = schema.preset(preset[name])
            data["window"].update(self.window)
            data["window"]["w"], data["window"]["h"] = data["theme"]["size"]
            data["behavior"].update({"click_through": name == "Gaming",
                "locked": name != "Desktop", "auto_dim_after": 4 if name != "Desktop" else 0})
        data["hotkeys"] = copy.deepcopy(self.hotkeys)
        for key in ("start_with_windows", "rtss_enabled"):
            data["behavior"][key] = self.behavior[key]
        self.data = data

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    # ---- saved themes ---------------------------------------------------
    def theme_path(self, name: str) -> Path:
        return self.dir / "themes" / f"{_safe_name(name)}.json"

    def list_themes(self) -> list[str]:
        out = []
        for p in sorted((self.dir / "themes").glob("*.json")):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    name = data.get("name")
                    out.append(name if isinstance(name, str) and name else p.stem)
            except Exception:
                continue
        return out

    def save_theme(self, name: str, theme: dict | None = None) -> Path:
        t = copy.deepcopy(theme or self.theme)
        t["name"] = name
        p = self.theme_path(name)
        p.write_text(json.dumps(t, indent=2), encoding="utf-8")
        return p

    def load_theme(self, name: str) -> dict | None:
        for p in (self.dir / "themes").glob("*.json"):
            try:
                t = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(t, dict) and (t.get("name") or p.stem) == name:
                return schema.normalize_theme(t)
        return None

    def delete_theme(self, name: str) -> None:
        for p in (self.dir / "themes").glob("*.json"):
            try:
                t = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                t = {}
            if isinstance(t, dict) and (t.get("name") or p.stem) == name:
                p.unlink(missing_ok=True)

    @staticmethod
    def read_theme_file(path: str) -> dict:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("Theme must be a JSON object")
        return schema.normalize_theme(raw)

    def write_theme_file(self, path: str, theme: dict | None = None) -> None:
        Path(path).write_text(json.dumps(theme or self.theme, indent=2), encoding="utf-8")
