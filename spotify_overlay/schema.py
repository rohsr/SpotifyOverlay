"""Theme / element data model, defaults, editable-property schemas and presets.

A theme is plain JSON. Every element has a rect [x, y, w, h] in fractions of
the overlay (0..1), so the whole layout scales with the window. Text sizes are
fractions of the element's own height, so text scales too.
"""
from __future__ import annotations

import copy

# Draw order (later = on top). Also the order shown in the settings list.
ELEMENTS = [
    "art", "eq", "label", "title", "artist", "album", "status",
    "elapsed", "duration", "progress", "volume",
    "shuffle", "previous", "play_pause", "next", "repeat",
]

LABELS = {
    "art": "Album art", "eq": "Animated bars", "label": "Custom label",
    "title": "Song title", "artist": "Artist", "album": "Album", "status": "Status text",
    "elapsed": "Elapsed time", "duration": "Total / remaining time",
    "progress": "Progress bar", "volume": "Volume slider",
    "shuffle": "Shuffle button", "previous": "Previous button",
    "play_pause": "Play / pause button", "next": "Next button", "repeat": "Repeat button",
}

KIND = {
    "art": "art", "eq": "eq", "label": "text", "title": "text", "artist": "text",
    "album": "text", "status": "text", "elapsed": "text", "duration": "text",
    "progress": "progress", "volume": "volume", "shuffle": "button", "previous": "button",
    "play_pause": "button", "next": "button", "repeat": "button",
}

BUTTONS = {"shuffle", "previous", "play_pause", "next", "repeat"}
COMPACT_HEADER = {"art", "eq", "title", "artist"}

COMMON = {"visible": True, "rect": [0.05, 0.05, 0.2, 0.2], "show": "always", "opacity": 1.0}
TEXT = {"color": "#FFFFFF", "size": 0.78, "bold": False, "italic": False, "align": "left",
        "marquee": True, "uppercase": False}
BUTTON = {"color": "#FFFFFF", "style": "plain", "circle_color": "#FFFFFF",
          "icon_color": "#000000", "icon_scale": 0.62}

ELEMENT_DEFAULTS = {
    "art": {"radius": 0.12, "shadow": True, "fit": "square"},
    "eq": {"color": "accent", "bars": 4, "layout": "bars"},
    "label": {**TEXT, "text": "NOW PLAYING", "color": "accent", "size": 0.75, "bold": True,
              "marquee": False},
    "title": {**TEXT, "bold": True},
    "artist": {**TEXT, "color": "#B3B3B3"},
    "album": {**TEXT, "color": "#8A8A8A"},
    "status": {**TEXT, "color": "#B3B3B3", "size": 0.7, "marquee": False},
    "elapsed": {**TEXT, "color": "#B3B3B3", "size": 0.8, "marquee": False},
    "duration": {**TEXT, "color": "#B3B3B3", "size": 0.8, "align": "right", "marquee": False,
                 "remaining": False},
    "progress": {"color": "accent", "track_color": "#FFFFFF", "track_opacity": 0.22,
                 "thickness": 0.34, "knob": "hover", "rounded": True},
    "volume": {"color": "#FFFFFF", "track_color": "#FFFFFF", "track_opacity": 0.22,
               "thickness": 0.22, "show_icon": True},
    "shuffle": {**BUTTON, "active_color": "accent"},
    "previous": dict(BUTTON),
    "play_pause": {**BUTTON, "style": "circle", "icon_scale": 0.5},
    "next": dict(BUTTON),
    "repeat": {**BUTTON, "active_color": "accent"},
}

THEME_DEFAULTS = {
    "name": "Custom",
    "size": [360, 150],
    "font_family": "Segoe UI",
    "accent": "#1DB954",
    "text_shadow": True,
    "background": {
        "mode": "solid",
        "shape": "rounded",
        "color": "#141414",
        "color2": "#1DB954",
        "gradient_angle": 0,
        "opacity": 0.88,
        "radius": 0.10,           # fraction of the shorter side
        "border_width": 1.0,
        "border_color": "#FFFFFF",
        "border_opacity": 0.10,
        "dim": 0.45,              # darkening over album-art backgrounds
    },
    "elements": {},
}

# ---------------------------------------------------------------------------
# Editable properties, used to build the settings form automatically.
#   (key, type, label, extra)   type: color | float | int | bool | choice | text
# ---------------------------------------------------------------------------
P_COMMON = [
    ("show", "choice", "Show", ["always", "hover", "idle"]),
    ("opacity", "float", "Opacity", (0.0, 1.0, 0.05)),
]
P_TEXT = [
    ("color", "color", "Color", None),
    ("size", "float", "Text size", (0.25, 1.4, 0.02)),
    ("bold", "bool", "Bold", None),
    ("italic", "bool", "Italic", None),
    ("uppercase", "bool", "Uppercase", None),
    ("align", "choice", "Align", ["left", "center", "right"]),
    ("marquee", "bool", "Scroll long text", None),
]
P_BUTTON = [
    ("color", "color", "Icon color", None),
    ("icon_scale", "float", "Icon size", (0.2, 1.0, 0.02)),
    ("style", "choice", "Style", ["plain", "circle"]),
    ("circle_color", "color", "Circle color", None),
    ("icon_color", "color", "Icon color in circle", None),
]
PROPS = {
    "art": [("radius", "float", "Corner rounding", (0.0, 0.5, 0.01)),
            ("fit", "choice", "Fit", ["square", "fill"]),
            ("shadow", "bool", "Drop shadow", None)],
    "eq": [("color", "color", "Color", None), ("bars", "int", "Density", (2, 12, 1)),
           ("layout", "choice", "Style", ["bars", "rays"])],
    "label": [("text", "text", "Text", None)] + P_TEXT,
    "title": P_TEXT, "artist": P_TEXT, "album": P_TEXT, "status": P_TEXT, "elapsed": P_TEXT,
    "duration": P_TEXT + [("remaining", "bool", "Show remaining (-1:23)", None)],
    "progress": [("color", "color", "Fill color", None),
                 ("track_color", "color", "Track color", None),
                 ("track_opacity", "float", "Track opacity", (0.0, 1.0, 0.02)),
                 ("thickness", "float", "Thickness", (0.05, 1.0, 0.01)),
                 ("knob", "choice", "Knob", ["hover", "always", "never"]),
                 ("rounded", "bool", "Rounded ends", None)],
    "volume": [("color", "color", "Fill color", None),
               ("track_color", "color", "Track color", None),
               ("track_opacity", "float", "Track opacity", (0.0, 1.0, 0.02)),
               ("thickness", "float", "Thickness", (0.05, 1.0, 0.01)),
               ("show_icon", "bool", "Speaker icon", None)],
    "shuffle": P_BUTTON + [("active_color", "color", "Active color", None)],
    "repeat": P_BUTTON + [("active_color", "color", "Active color", None)],
    "previous": P_BUTTON, "next": P_BUTTON, "play_pause": P_BUTTON,
}

BG_MODES = ["solid", "gradient", "art_blur", "none"]
BG_MODE_LABELS = {"solid": "Solid color", "gradient": "Gradient", "art_blur": "Blurred album art",
                  "none": "None (floating)"}


def element_default(key: str) -> dict:
    d = copy.deepcopy(COMMON)
    d.update(copy.deepcopy(ELEMENT_DEFAULTS.get(key, {})))
    return d


def normalize_theme(theme: dict | None) -> dict:
    """Validate external data and fill defaults without allowing invalid geometry."""
    from .validation import mapping, number, color
    theme = theme if isinstance(theme, dict) else {}
    out = mapping(theme, {k: v for k, v in THEME_DEFAULTS.items()
                          if k not in ("background", "elements", "size")})
    out["accent"] = color(out["accent"], THEME_DEFAULTS["accent"])
    size = theme.get("size")
    if not isinstance(size, (list, tuple)) or len(size) != 2:
        size = THEME_DEFAULTS["size"]
    out["size"] = [number(size[0], 360, 160, 3000), number(size[1], 150, 48, 3000)]
    bg = mapping(theme.get("background"), THEME_DEFAULTS["background"], {
        "opacity": (0, 1), "radius": (0, .5), "border_width": (0, 12),
        "border_opacity": (0, 1), "dim": (0, 1), "gradient_angle": (0, 360)})
    if bg["mode"] not in BG_MODES:
        bg["mode"] = "solid"
    if bg["shape"] not in ("rounded", "disc"):
        bg["shape"] = "rounded"
    for key in ("color", "color2", "border_color"):
        bg[key] = color(bg[key], THEME_DEFAULTS["background"][key])
    out["background"] = bg
    given = theme.get("elements")
    given = given if isinstance(given, dict) else {}
    elems = {}
    for key in ELEMENTS:
        defaults = element_default(key)
        raw = given.get(key)
        raw = raw if isinstance(raw, dict) else {}
        e = mapping(raw, defaults, {"opacity": (0, 1), "size": (.25, 1.4),
            "radius": (0, .5), "bars": (2, 12), "icon_scale": (.2, 1),
            "track_opacity": (0, 1), "thickness": (.05, 1)})
        if key not in given:
            e["visible"] = False
        r = raw.get("rect", defaults["rect"])
        if not isinstance(r, (list, tuple)) or len(r) != 4:
            r = defaults["rect"]
        x, y = [number(r[i], .05, 0, .98) for i in (0, 1)]
        e["rect"] = [x, y, number(r[2], .2, .02, 1-x), number(r[3], .2, .02, 1-y)]
        for prop, value in defaults.items():
            if "color" in prop:
                e[prop] = "accent" if raw.get(prop) == "album" else color(e[prop], value)
        for prop, allowed in {"show": ("always", "hover", "idle"),
                "align": ("left", "center", "right"), "fit": ("square", "fill"),
                "style": ("plain", "circle"), "knob": ("hover", "always", "never"),
                "layout": ("bars", "rays")}.items():
            if prop in e and e[prop] not in allowed:
                e[prop] = defaults.get(prop, allowed[0])
        elems[key] = e
    out["elements"] = elems
    # Compact view is opt-in per theme; arbitrary imported themes retain their layout.
    out["expandable"] = theme.get("expandable") is True
    return out


# ---------------------------------------------------------------------------
# Built-in presets. Rects are written in pixels for a design size and
# converted to fractions, which keeps them readable.
# ---------------------------------------------------------------------------
def _build(name, size, elements, **theme):
    W, H = size
    els = {}
    for key, spec in elements.items():
        spec = dict(spec)
        x, y, w, h = spec.pop("r")
        spec["rect"] = [round(x / W, 4), round(y / H, 4), round(w / W, 4), round(h / H, 4)]
        els[key] = spec
    t = {"name": name, "size": list(size), "elements": els}
    bg = theme.pop("background", {})
    t.update(theme)
    t["background"] = bg
    return normalize_theme(t)


def _game_bar():
    return _build("Game Bar", (360, 150), {
        "art": {"r": (14, 14, 122, 122), "radius": 0.08},
        "title": {"r": (150, 16, 196, 24)},
        "artist": {"r": (150, 42, 196, 19)},
        "progress": {"r": (150, 70, 196, 12)},
        "elapsed": {"r": (150, 84, 60, 14)},
        "duration": {"r": (286, 84, 60, 14)},
        "shuffle": {"r": (150, 104, 36, 32)},
        "previous": {"r": (190, 104, 36, 32)},
        "play_pause": {"r": (230, 102, 36, 36)},
        "next": {"r": (270, 104, 36, 32)},
        "repeat": {"r": (310, 104, 36, 32)},
    }, background={"mode": "solid", "color": "#1A1A1A", "opacity": 0.92, "radius": 0.07})


def _compact():
    return _build("Compact bar", (440, 76), {
        "art": {"r": (8, 8, 60, 60), "radius": 0.14},
        "title": {"r": (78, 11, 222, 24)},
        "artist": {"r": (78, 37, 222, 19)},
        "progress": {"r": (78, 60, 222, 8), "thickness": 0.5, "knob": "never"},
        "eq": {"r": (372, 24, 28, 28), "show": "idle"},
        "previous": {"r": (318, 20, 36, 36), "show": "hover"},
        "play_pause": {"r": (358, 18, 40, 40), "show": "hover"},
        "next": {"r": (400, 20, 36, 36), "show": "hover"},
    }, background={"mode": "solid", "color": "#121212", "opacity": 0.85, "radius": 0.18})


def _mini_square():
    return _build("Mini square", (200, 200), {
        "art": {"r": (50, 14, 100, 100), "radius": 0.1},
        "title": {"r": (10, 121, 180, 22), "align": "center"},
        "artist": {"r": (10, 143, 180, 17), "align": "center"},
        "progress": {"r": (20, 168, 160, 10), "show": "idle", "knob": "never"},
        "previous": {"r": (46, 163, 34, 30), "show": "hover"},
        "play_pause": {"r": (82, 161, 36, 34), "show": "hover"},
        "next": {"r": (120, 163, 34, 30), "show": "hover"},
    },
        background={"mode": "art_blur", "opacity": 0.95, "radius": 0.1, "dim": 0.5})


def _vertical():
    return _build("Vertical card", (240, 344), {
        "art": {"r": (24, 22, 192, 192), "radius": 0.06},
        "title": {"r": (18, 224, 204, 26), "align": "center"},
        "artist": {"r": (18, 251, 204, 19), "align": "center"},
        "progress": {"r": (24, 278, 192, 12)},
        "elapsed": {"r": (24, 290, 60, 14)},
        "duration": {"r": (156, 290, 60, 14)},
        "shuffle": {"r": (24, 306, 38, 30)},
        "previous": {"r": (62, 306, 38, 30)},
        "play_pause": {"r": (101, 303, 38, 36)},
        "next": {"r": (140, 306, 38, 30)},
        "repeat": {"r": (178, 306, 38, 30)},
    }, background={"mode": "gradient", "color": "#202020", "color2": "#0B0B0B",
                   "gradient_angle": 90, "opacity": 0.92, "radius": 0.07})


def _minimal():
    return _build("Minimal floating text", (380, 50), {
        "eq": {"r": (6, 13, 24, 24)},
        "title": {"r": (38, 5, 250, 22), "size": 0.82},
        "artist": {"r": (38, 27, 250, 18), "color": "#E0E0E0"},
        "progress": {"r": (38, 45, 250, 4), "thickness": 1.0, "knob": "never", "track_opacity": 0.3},
        "previous": {"r": (294, 9, 28, 32), "show": "hover"},
        "play_pause": {"r": (322, 7, 34, 36), "show": "hover"},
        "next": {"r": (352, 9, 28, 32), "show": "hover"},
    }, text_shadow=True, background={"mode": "none", "opacity": 0.0, "border_width": 0})


def _album_glow():
    return _build("Album glow", (420, 150), {
        "art": {"r": (14, 14, 122, 122), "radius": 0.08},
        "label": {"r": (150, 15, 200, 13), "size": 0.85},
        "title": {"r": (150, 30, 256, 27)},
        "artist": {"r": (150, 58, 256, 19), "color": "#E6E6E6"},
        "progress": {"r": (150, 84, 256, 10), "color": "#FFFFFF", "track_opacity": 0.3},
        "elapsed": {"r": (150, 95, 60, 13), "color": "#E6E6E6"},
        "duration": {"r": (346, 95, 60, 13), "color": "#E6E6E6", "remaining": True},
        "shuffle": {"r": (150, 113, 30, 26)},
        "previous": {"r": (190, 111, 32, 30)},
        "play_pause": {"r": (226, 109, 34, 34)},
        "next": {"r": (264, 111, 32, 30)},
        "repeat": {"r": (304, 113, 30, 26)},
        "volume": {"r": (342, 116, 64, 20)},
    },
        background={"mode": "art_blur", "opacity": 0.96, "radius": 0.1, "dim": 0.42,
                    "border_width": 1.0, "border_opacity": 0.12})


def _remote():
    return _build("Big remote", (300, 300), {
        "art": {"r": (0, 0, 300, 300), "radius": 0.0, "shadow": False, "opacity": 0.35,
                "fit": "fill"},
        "title": {"r": (20, 26, 260, 30), "align": "center"},
        "artist": {"r": (20, 58, 260, 22), "align": "center"},
        "shuffle": {"r": (24, 118, 44, 44)},
        "previous": {"r": (72, 112, 52, 56)},
        "play_pause": {"r": (124, 106, 52, 68), "icon_scale": 0.56},
        "next": {"r": (176, 112, 52, 56)},
        "repeat": {"r": (232, 118, 44, 44)},
        "progress": {"r": (24, 196, 252, 14)},
        "elapsed": {"r": (24, 212, 70, 16)},
        "duration": {"r": (206, 212, 70, 16)},
        "volume": {"r": (40, 248, 220, 28)},
    }, background={"mode": "solid", "color": "#0E0E0E", "opacity": 0.94, "radius": 0.08})


def _sunburst():
    centered = {"align": "center", "marquee": False}
    return _build("Sunburst", (288, 288), {
        "eq": {"r": (4, 4, 280, 280), "layout": "rays", "bars": 8},
        "art": {"r": (108, 55, 72, 72), "radius": 0.5, "shadow": False},
        "title": {"r": (54, 132, 180, 24), **centered},
        "artist": {"r": (67, 156, 154, 15), **centered},
        "previous": {"r": (90, 175, 28, 28)},
        "play_pause": {"r": (127, 172, 34, 34)},
        "next": {"r": (170, 175, 28, 28)},
        "elapsed": {"r": (111, 210, 66, 13), **centered},
        "progress": {"r": (88, 226, 112, 10), "knob": "always", "thickness": 0.24},
    }, accent="#48DBB5", text_shadow=False,
        background={"shape": "disc", "mode": "gradient", "color": "#1D2931",
                    "color2": "#0B1419", "gradient_angle": 90, "opacity": 0.99,
                    "border_color": "#B4FCE9", "border_opacity": 0.38})


PRESETS = {
    "Game Bar": _game_bar,
    "Compact bar": _compact,
    "Mini square": _mini_square,
    "Vertical card": _vertical,
    "Album glow": _album_glow,
    "Minimal floating text": _minimal,
    "Sunburst": _sunburst,
    "Big remote": _remote,
}

DEFAULT_PRESET = "Game Bar"


def preset(name: str) -> dict:
    return PRESETS.get(name, PRESETS[DEFAULT_PRESET])()


def gaming_theme():
    t = _build("Gaming", (360, 142), {
        "art": {"r": (12, 12, 48, 48)},
        "title": {"r": (72, 12, 239, 22)},
        "artist": {"r": (72, 37, 239, 16)},
        "eq": {"r": (322, 24, 24, 24)},
        "progress": {"r": (14, 68, 332, 12)},
        "elapsed": {"r": (14, 82, 55, 14)},
        "duration": {"r": (291, 82, 55, 14)},
        "previous": {"r": (87, 101, 32, 32)},
        "play_pause": {"r": (126, 99, 36, 36)},
        "next": {"r": (169, 101, 32, 32)},
        "shuffle": {"r": (14, 101, 32, 32)},
        "repeat": {"r": (210, 101, 32, 32)},
        "volume": {"r": (259, 106, 87, 22)},
    }, background={"color": "#11151B", "radius": .12, "opacity": .96}, expandable=True)
    return t

PRESETS["Gaming"] = gaming_theme
DEFAULT_PRESET = "Gaming"
