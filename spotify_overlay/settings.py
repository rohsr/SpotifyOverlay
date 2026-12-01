"""Settings window. Every change applies to the overlay immediately."""
from __future__ import annotations

import copy
import os

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFileDialog,
                               QFontComboBox, QFormLayout, QFrame, QGridLayout, QGroupBox,
                               QHBoxLayout, QInputDialog, QKeySequenceEdit, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton,
                               QScrollArea, QSlider, QSpinBox, QTabWidget, QToolButton,
                               QVBoxLayout, QWidget)

from . import schema, win32
from .config import HOTKEY_LABELS
from .preview import ThemePreview

STYLE = """
QWidget { font-size: 10pt; color: #DFE8EB; }
SettingsWindow, QScrollArea, QScrollArea > QWidget > QWidget { background: #141B21; }
QTabWidget::pane { border: 1px solid #293740; border-radius: 6px; background: #141B21; }
QTabBar::tab { padding: 8px 18px; color: #AEBFC6; background: #1D272E; }
QTabBar::tab:selected { color: #EBFFFA; background: #26383B; border-bottom: 2px solid #62DFBD; }
QGroupBox { font-weight: 600; border: 1px solid #293740; border-radius: 6px;
            margin-top: 10px; padding: 9px 8px 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; }
QPushButton, QToolButton, QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox, QKeySequenceEdit {
    background: #222D35; border: 1px solid #344751; border-radius: 5px; padding: 5px 8px; }
QComboBox, QSpinBox, QDoubleSpinBox { padding-right: 22px; }
QComboBox QAbstractItemView, QListWidget, QMenu {
    background: #222D35; selection-background-color: #395751; color: #EBFFFA; }
QPushButton:hover, QToolButton:hover, QComboBox:hover { border-color: #62DFBD; }
QPushButton:disabled, QToolButton:disabled { color: #849198; border-color: #293740; }
QPushButton:checked { background: #37554E; border-color: #62DFBD; }
QListWidget::item { padding: 4px; }
QLabel#muted { color: #B0C2C9; }
"""


# ---------------------------------------------------------------------------
# small widgets
# ---------------------------------------------------------------------------
class ColorButton(QToolButton):
    """Swatch button. Values are '#RRGGBB' or the theme accent."""

    changed = Signal(str)

    def __init__(self, value: str, tokens: bool = False, parent=None):
        super().__init__(parent)
        self._value = value
        self._tokens = tokens
        self.setFixedSize(QSize(64, 24))
        self.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.clicked.connect(self._pick if not tokens else self._menu)
        self._refresh()

    def value(self) -> str:
        return self._value

    def setValue(self, v: str):
        self._value = v
        self._refresh()

    def _refresh(self):
        v = self._value or "#FFFFFF"
        if v == "accent":
            self.setText("Accent")
            self.setStyleSheet("QToolButton { border: 1px dashed palette(mid); border-radius: 4px; }")
        else:
            c = QColor(v)
            fg = "#000" if c.lightnessF() > 0.55 else "#FFF"
            self.setText(c.name().upper())
            self.setStyleSheet(f"QToolButton {{ background: {c.name()}; color: {fg}; "
                               f"border: 1px solid palette(mid); border-radius: 4px; font-size: 8pt; }}")

    def _pick(self):
        start = QColor(self._value) if self._value != "accent" else QColor("#FFFFFF")
        c = QColorDialog.getColor(start, self, "Pick a color")
        if c.isValid():
            self.setValue(c.name())
            self.changed.emit(self._value)

    def _menu(self):
        m = QMenu(self)
        m.addAction("Pick a color...", self._pick)
        m.addAction("Use accent color", lambda: self._set_token("accent"))
        m.exec(self.mapToGlobal(self.rect().bottomLeft()))

    def _set_token(self, t):
        self.setValue(t)
        self.changed.emit(t)


class FloatSlider(QWidget):
    changed = Signal(float)

    def __init__(self, lo: float, hi: float, step: float, value: float, percent=False, parent=None):
        super().__init__(parent)
        self._lo, self._step, self._pct = lo, step, percent
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.s = QSlider(Qt.Horizontal)
        self.s.setRange(0, max(1, int(round((hi - lo) / step))))
        self.lbl = QLabel()
        self.lbl.setMinimumWidth(42)
        self.lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(self.s, 1)
        lay.addWidget(self.lbl)
        self.setValue(value)
        self.s.valueChanged.connect(self._on)

    def value(self) -> float:
        return round(self._lo + self.s.value() * self._step, 4)

    def setValue(self, v: float):
        self.s.blockSignals(True)
        self.s.setValue(int(round((float(v) - self._lo) / self._step)))
        self.s.blockSignals(False)
        self._label()

    def _label(self):
        v = self.value()
        self.lbl.setText(f"{v * 100:.0f}%" if self._pct else (f"{v:.2f}" if self._step < 1 else f"{v:.0f}"))

    def _on(self, _):
        self._label()
        self.changed.emit(self.value())


def _hline():
    f = QFrame()
    f.setFrameShape(QFrame.HLine)
    f.setFrameShadow(QFrame.Sunken)
    return f


# ---------------------------------------------------------------------------
class SettingsWindow(QWidget):
    def __init__(self, ctl):
        super().__init__(None, Qt.Window)
        self.ctl = ctl
        self.cfg = ctl.cfg
        self.setWindowTitle("Spotify Overlay - Settings")
        self.setWindowIcon(ctl.icon)
        self.resize(670, 612)
        self.setStyleSheet(STYLE)
        self._loading = False
        self._elem_widgets: dict = {}
        self._beh_widgets = {}

        root = QVBoxLayout(self)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs)
        self.tabs.addTab(self._scroll(self._build_main()), "Overlay")
        self.tabs.addTab(self._scroll(self._build_hotkeys()), "Hotkeys")
        self.advanced = QTabWidget()
        self.advanced.addTab(self._scroll(self._build_appearance()), "Style")
        self.advanced.addTab(self._build_layout(), "Elements")
        self.advanced.addTab(self._scroll(self._build_behavior()), "Behavior")
        self.advanced.addTab(self._scroll(self._build_about()), "Help")
        self.tabs.addTab(self.advanced, "Advanced")

        bottom = QHBoxLayout()
        self.edit_btn = QPushButton("Edit layout on overlay")
        self.edit_btn.setCheckable(True)
        self.edit_btn.toggled.connect(self.ctl.set_edit)
        bottom.addWidget(self.edit_btn)
        self.undo_btn = QPushButton("Undo")
        self.redo_btn = QPushButton("Redo")
        self.cancel_btn = QPushButton("Cancel edits")
        for button, callback in ((self.undo_btn, ctl.undo_layout), (self.redo_btn, ctl.redo_layout),
                                 (self.cancel_btn, ctl.cancel_layout)):
            button.clicked.connect(callback)
            bottom.addWidget(button)
        self.undo_shortcut = QShortcut(QKeySequence.Undo, self)
        self.undo_shortcut.activated.connect(ctl.undo_layout)
        self.redo_shortcut = QShortcut(QKeySequence.Redo, self)
        self.redo_shortcut.activated.connect(ctl.redo_layout)
        bottom.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        bottom.addWidget(close)
        root.addLayout(bottom)

        ctl.overlay.selectionChanged.connect(self._on_overlay_select)
        ctl.overlay.layoutEdited.connect(self._sync_rect)
        ctl.overlay.editModeChanged.connect(self._on_edit_mode)
        self.load_from_config()

    @staticmethod
    def _scroll(w):
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setWidget(w)
        return sa

    def _behavior_check(self, name, text):
        check = QCheckBox(text)
        check.toggled.connect(lambda value: self._beh(name, value))
        self._beh_widgets[name] = check
        return check

    def _behavior_slider(self, name, lo, hi, step, percent=True):
        slider = FloatSlider(lo, hi, step, self.cfg.behavior[name], percent=percent)
        slider.changed.connect(lambda value: self._beh(name, value))
        self._beh_widgets[name] = slider
        return slider

    def _build_main(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)
        self.preview = ThemePreview(self.ctl)
        layout.addWidget(self.preview)

        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.theme_combo = QComboBox()
        self.theme_combo.setMinimumContentsLength(22)
        self.theme_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.theme_combo.setPlaceholderText("Choose a layout")
        self.theme_combo.activated.connect(lambda _: self._apply_theme_choice())
        form.addRow("Layout", self.theme_combo)

        self.output = QComboBox()
        self.output.addItem("Desktop / borderless", False)
        self.output.addItem("Fullscreen via RivaTuner", True)
        self.output.currentIndexChanged.connect(lambda _: self._beh("rtss_enabled", self.output.currentData()))
        form.addRow("Display mode", self.output)
        self.output_status = QLabel()
        self.output_status.setObjectName("muted")
        self.output_status.setWordWrap(True)
        self.output_status.setOpenExternalLinks(True)
        self.output_status.setTextFormat(Qt.RichText)
        form.addRow(self.output_status)
        form.addRow("Desktop opacity", self._behavior_slider("opacity", .05, 1, .01))
        form.addRow(self._behavior_check("click_through", "Let mouse clicks pass through"))
        form.addRow(self._behavior_check("hide_when_inactive", "Hide when no player is connected"))
        self.startup = QCheckBox("Start with Windows")
        self.startup.toggled.connect(self._on_startup)
        form.addRow(self.startup)
        layout.addLayout(form)
        layout.addStretch(1)
        return w

    def update_output_status(self):
        enabled = self.cfg.behavior["rtss_enabled"]
        self.output_status.setVisible(enabled)
        if self.ctl.rtss.ready:
            text = "RivaTuner connected. It shows the track and artist in supported games. Use Hotkeys for playback."
        else:
            link = '<a style="color:#80E9CE" href="https://www.guru3d.com/download/rtss-rivatuner-statistics-server-download/">Get RivaTuner</a>'
            text = f"{self.ctl.rtss.status}. Using Desktop mode as a fallback. {link}"
        if self.output_status.text() != text:
            self.output_status.setText(text)

    # ------------------------------------------------------------------ appearance
    def _build_appearance(self):
        w = QWidget()
        lay = QVBoxLayout(w)

        profiles = QGroupBox("Profiles")
        row = QHBoxLayout(profiles)
        self.profile_combo = QComboBox()
        row.addWidget(self.profile_combo, 1)
        load_profile = QPushButton("Load")
        load_profile.clicked.connect(lambda: self.ctl.load_profile(self.profile_combo.currentText()))
        row.addWidget(load_profile)
        save_profile = QPushButton("Save as…")
        save_profile.clicked.connect(self._save_profile)
        row.addWidget(save_profile)
        lay.addWidget(profiles)

        g = QGroupBox("Theme files")
        row = QHBoxLayout(g)
        for text, callback in (("Save as…", self._save_theme), ("Delete saved theme", self._delete_theme),
                               ("Import…", self._import_theme), ("Export…", self._export_theme)):
            button = QPushButton(text)
            button.clicked.connect(callback)
            row.addWidget(button)
        lay.addWidget(g)

        g = QGroupBox("Background")
        f = QFormLayout(g)
        self.bg_mode = QComboBox()
        for m in schema.BG_MODES:
            self.bg_mode.addItem(schema.BG_MODE_LABELS[m], m)
        self.bg_form = f
        self.bg_mode.currentIndexChanged.connect(lambda _: self._bg("mode", self.bg_mode.currentData()))
        f.addRow("Style", self.bg_mode)
        self.bg_color = ColorButton("#141414")
        self.bg_color.changed.connect(lambda v: self._bg("color", v))
        self.bg_color2 = ColorButton("#1DB954")
        self.bg_color2.changed.connect(lambda v: self._bg("color2", v))
        f.addRow("Color", self.bg_color)
        f.addRow("End color", self.bg_color2)
        self.bg_angle = QSpinBox()
        self.bg_angle.setRange(0, 359)
        self.bg_angle.setSuffix(" deg")
        self.bg_angle.valueChanged.connect(lambda v: self._bg("gradient_angle", v))
        f.addRow("Gradient angle", self.bg_angle)
        self.bg_opacity = FloatSlider(0, 1, 0.01, 0.9, percent=True)
        self.bg_opacity.changed.connect(lambda v: self._bg("opacity", v))
        f.addRow("Background opacity", self.bg_opacity)
        self.bg_dim = FloatSlider(0, 1, 0.01, 0.45, percent=True)
        self.bg_dim.changed.connect(lambda v: self._bg("dim", v))
        f.addRow("Darken artwork", self.bg_dim)
        self.bg_radius = FloatSlider(0, 0.5, 0.01, 0.1)
        self.bg_radius.changed.connect(lambda v: self._bg("radius", v))
        f.addRow("Corner rounding", self.bg_radius)
        self.bg_bw = QDoubleSpinBox()
        self.bg_bw.setRange(0, 12)
        self.bg_bw.setSingleStep(0.5)
        self.bg_bw.setSuffix(" px")
        self.bg_bw.valueChanged.connect(lambda v: self._bg("border_width", v))
        self.bg_bc = ColorButton("#FFFFFF")
        self.bg_bc.changed.connect(lambda v: self._bg("border_color", v))
        row = QHBoxLayout()
        row.addWidget(self.bg_bw)
        row.addWidget(self.bg_bc)
        row.addStretch(1)
        self.border_row = QWidget()
        row.setContentsMargins(0, 0, 0, 0)
        self.border_row.setLayout(row)
        f.addRow("Border", self.border_row)
        self.bg_bo = FloatSlider(0, 1, 0.01, 0.1, percent=True)
        self.bg_bo.changed.connect(lambda v: self._bg("border_opacity", v))
        f.addRow("Border opacity", self.bg_bo)
        lay.addWidget(g)

        g = QGroupBox("Colors and text")
        f = QFormLayout(g)
        self.accent = ColorButton("#1DB954")
        self.accent.changed.connect(lambda v: self._theme("accent", v))
        f.addRow("Accent color", self.accent)
        self.font_combo = QFontComboBox()
        self.font_combo.currentFontChanged.connect(lambda fnt: self._theme("font_family", fnt.family()))
        f.addRow("Font", self.font_combo)
        self.shadow = QCheckBox("Text shadow")
        self.shadow.toggled.connect(lambda v: self._theme("text_shadow", v))
        f.addRow("", self.shadow)
        lay.addWidget(g)
        lay.addStretch(1)
        return w

    # ------------------------------------------------------------------ layout tab
    def _build_layout(self):
        w = QWidget()
        lay = QHBoxLayout(w)
        left = QVBoxLayout()
        left.addWidget(QLabel("Elements (tick to show)"))
        self.elem_list = QListWidget()
        self.elem_list.setMinimumWidth(210)
        self.elem_list.currentItemChanged.connect(self._on_list_select)
        self.elem_list.itemChanged.connect(self._on_item_check)
        left.addWidget(self.elem_list, 1)
        tip = QLabel("Turn on <b>Edit layout on overlay</b> (bottom left), then drag elements on "
                     "the overlay. Drag the white squares to resize. Hold <b>Shift</b> to ignore "
                     "the snap grid.")
        tip.setWordWrap(True)
        left.addWidget(tip)
        grid_row = QHBoxLayout()
        grid_row.addWidget(QLabel("Snap grid"))
        self.grid_spin = QDoubleSpinBox()
        self.grid_spin.setRange(0, 25)
        self.grid_spin.setSingleStep(0.5)
        self.grid_spin.setSuffix(" %")
        self.grid_spin.setToolTip("0 turns snapping off")
        self.grid_spin.valueChanged.connect(lambda v: self._beh("grid", round(v / 100, 4)))
        grid_row.addWidget(self.grid_spin)
        left.addLayout(grid_row)
        lay.addLayout(left)

        self.prop_area = QScrollArea()
        self.prop_area.setWidgetResizable(True)
        self.prop_area.setFrameShape(QFrame.NoFrame)
        lay.addWidget(self.prop_area, 1)
        return w

    def _fill_elem_list(self):
        self._loading = True
        cur = self.elem_list.currentItem().data(Qt.UserRole) if self.elem_list.currentItem() else None
        self.elem_list.clear()
        for key in schema.ELEMENTS:
            it = QListWidgetItem(schema.LABELS[key])
            it.setData(Qt.UserRole, key)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if self.cfg.theme["elements"][key].get("visible") else Qt.Unchecked)
            self.elem_list.addItem(it)
            if key == cur:
                self.elem_list.setCurrentItem(it)
        self._loading = False
        if self.elem_list.currentItem() is None:
            self.elem_list.setCurrentRow(0)
        else:
            self._build_props(cur)

    def _on_item_check(self, it):
        if self._loading:
            return
        key = it.data(Qt.UserRole)
        self.cfg.theme["elements"][key]["visible"] = it.checkState() == Qt.Checked
        self.ctl.theme_changed()

    def _on_list_select(self, cur, _prev):
        if self._loading or cur is None:
            return
        key = cur.data(Qt.UserRole)
        self._build_props(key)
        self.ctl.overlay.select(key)

    def _on_overlay_select(self, key):
        if not key:
            return
        for i in range(self.elem_list.count()):
            if self.elem_list.item(i).data(Qt.UserRole) == key:
                self.elem_list.setCurrentRow(i)
                break

    def _build_props(self, key):
        e = self.cfg.theme["elements"][key]
        w = QWidget()
        f = QFormLayout(w)
        title = QLabel(f"<b>{schema.LABELS[key]}</b>")
        title.setStyleSheet("font-size: 12pt;")
        f.addRow(title)
        self._elem_widgets = {"__key__": key}

        pos = QGridLayout()
        self._rect_spins = []
        for i, name in enumerate(("X", "Y", "Width", "Height")):
            sp = QDoubleSpinBox()
            sp.setRange(0 if i < 2 else 2, 98 if i < 2 else 100)
            sp.setDecimals(1)
            sp.setSingleStep(0.5)
            sp.setSuffix(" %")
            sp.setValue(e["rect"][i] * 100)
            sp.valueChanged.connect(lambda _v, k=key: self._rect_from_spins(k))
            self._rect_spins.append(sp)
            pos.addWidget(QLabel(name), i // 2, (i % 2) * 2)
            pos.addWidget(sp, i // 2, (i % 2) * 2 + 1)
        f.addRow("Position / size", pos)
        f.addRow(_hline())

        for prop in schema.P_COMMON + schema.PROPS.get(key, []):
            pkey, ptype, label, extra = prop
            val = e.get(pkey, schema.element_default(key).get(pkey))
            wid = self._make_prop_widget(key, pkey, ptype, extra, val)
            f.addRow(label, wid)
            self._elem_widgets[pkey] = wid
        if key in ("title", "artist", "album"):
            note = QLabel("Text that does not fit scrolls slowly when 'Scroll long text' is on, "
                          "otherwise it is cut with an ellipsis.")
            note.setWordWrap(True)
            note.setStyleSheet("color: palette(mid);")
            f.addRow(note)
        if key == "eq":
            note = QLabel("Decorative bars that move while music plays (they do not follow the audio).")
            note.setWordWrap(True)
            note.setStyleSheet("color: palette(mid);")
            f.addRow(note)
        show_note = QLabel("<i>Show</i>: <b>always</b>, only while the mouse is over the overlay "
                           "(<b>hover</b>), or only while it is not (<b>idle</b>). Pair hover and idle "
                           "elements in the same spot to swap them, like a Game Bar widget.")
        show_note.setWordWrap(True)
        show_note.setStyleSheet("color: palette(mid);")
        f.addRow(show_note)
        reset = QPushButton("Reset this element's style")
        reset.clicked.connect(lambda: self._reset_element(key))
        f.addRow(reset)
        self.prop_area.setWidget(w)

    def _make_prop_widget(self, key, pkey, ptype, extra, val):
        def setter(v, k=key, pk=pkey):
            self.cfg.theme["elements"][k][pk] = v
            self.ctl.theme_changed()

        if ptype == "color":
            wid = ColorButton(str(val), tokens=True)
            wid.changed.connect(setter)
        elif ptype == "float":
            lo, hi, st = extra
            wid = FloatSlider(lo, hi, st, float(val), percent=(pkey in ("opacity", "track_opacity")))
            wid.changed.connect(setter)
        elif ptype == "int":
            lo, hi, st = extra
            wid = QSpinBox()
            wid.setRange(lo, hi)
            wid.setValue(int(val))
            wid.valueChanged.connect(setter)
        elif ptype == "bool":
            wid = QCheckBox()
            wid.setChecked(bool(val))
            wid.toggled.connect(setter)
        elif ptype == "choice":
            wid = QComboBox()
            for opt in extra:
                wid.addItem(opt, opt)
            i = wid.findData(val)
            wid.setCurrentIndex(max(0, i))
            wid.currentIndexChanged.connect(lambda _i, w_=wid: setter(w_.currentData()))
        else:
            wid = QLineEdit(str(val))
            wid.textChanged.connect(setter)
        return wid

    def _rect_from_spins(self, key):
        if self._loading:
            return
        x, y, width, height = (sp.value() / 100 for sp in self._rect_spins)
        self.cfg.theme["elements"][key]["rect"] = [
            round(v, 4) for v in (x, y, min(width, 1 - x), min(height, 1 - y))]
        self._sync_rect()
        self.ctl.theme_changed()

    def _sync_rect(self):
        key = self._elem_widgets.get("__key__")
        if not key or not getattr(self, "_rect_spins", None):
            return
        r = self.cfg.theme["elements"][key]["rect"]
        self._loading = True
        for sp, v in zip(self._rect_spins, r):
            sp.blockSignals(True)
            sp.setValue(v * 100)
            sp.blockSignals(False)
        self._loading = False

    def _reset_element(self, key):
        rect = self.cfg.theme["elements"][key]["rect"]
        vis = self.cfg.theme["elements"][key].get("visible", True)
        d = schema.element_default(key)
        d["rect"], d["visible"] = rect, vis
        self.cfg.theme["elements"][key] = d
        self.ctl.theme_changed()
        self._build_props(key)

    # ------------------------------------------------------------------ behavior tab
    def _build_behavior(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        slider = self._behavior_slider
        check = self._behavior_check

        g = QGroupBox("Opacity")
        f = QFormLayout(g)
        f.addRow("When the mouse is over it", slider("hover_opacity", 0.05, 1, 0.01))
        self.dim_spin = QSpinBox()
        self.dim_spin.setRange(0, 600)
        self.dim_spin.setSuffix(" s  (0 = never)")
        self.dim_spin.valueChanged.connect(lambda v: self._beh("auto_dim_after", v))
        f.addRow("Fade out after", self.dim_spin)
        f.addRow("Faded opacity", slider("idle_opacity", 0.0, 1, 0.01))
        f.addRow("", check("flash_on_track_change", "Light up for a few seconds when the song changes"))
        self.fade_spin = QSpinBox()
        self.fade_spin.setRange(0, 2000)
        self.fade_spin.setSuffix(" ms")
        self.fade_spin.valueChanged.connect(lambda v: self._beh("fade_ms", v))
        f.addRow("Fade speed", self.fade_spin)
        lay.addWidget(g)

        g = QGroupBox("Interaction")
        f = QFormLayout(g)
        f.addRow("", check("collapse_idle", "Collapse the Gaming theme when idle"))
        f.addRow("Collapse delay (seconds)", slider("collapse_delay", .1, 5, .1, False))
        f.addRow("Opacity in click-through when hovered", slider("ghost_opacity", 0.0, 1, 0.01))
        f.addRow("", check("scroll_volume", "Scroll to change volume or seek"))
        self.vol_step = QSpinBox()
        self.vol_step.setRange(1, 25)
        self.vol_step.setSuffix(" %")
        self.vol_step.valueChanged.connect(lambda v: self._beh("volume_step", v / 100))
        f.addRow("Volume step", self.vol_step)
        self.seek_step = QSpinBox()
        self.seek_step.setRange(1, 60)
        self.seek_step.setSuffix(" s")
        self.seek_step.valueChanged.connect(lambda v: self._beh("seek_step", v))
        f.addRow("Seek step", self.seek_step)
        self.fps = QComboBox()
        for v in (10, 15, 30, 60):
            self.fps.addItem(f"{v} fps" + ("  (lowest CPU)" if v == 10 else ""), v)
        self.fps.currentIndexChanged.connect(lambda _: self._beh("fps", self.fps.currentData()))
        f.addRow("Animation smoothness", self.fps)
        lay.addWidget(g)

        g = QGroupBox("Window")
        f = QFormLayout(g)
        f.addRow("", check("locked", "Lock position and size"))
        f.addRow("", check("lock_aspect", "Keep proportions when resizing (hold Shift to stretch)"))
        f.addRow("", check("snap_to_edges", "Snap to screen edges"))
        f.addRow("", check("double_click_opens_spotify", "Double-click the art or title to open Spotify"))
        size_row = QHBoxLayout()
        self.w_spin = QSpinBox()
        self.w_spin.setRange(160, 3000)
        self.h_spin = QSpinBox()
        self.h_spin.setRange(48, 3000)
        apply_size = QPushButton("Set size")
        apply_size.clicked.connect(self._apply_size)
        reset_pos = QPushButton("Move to top-left")
        reset_pos.clicked.connect(self.ctl.reset_position)
        size_row.addWidget(self.w_spin)
        size_row.addWidget(QLabel("x"))
        size_row.addWidget(self.h_spin)
        size_row.addWidget(apply_size)
        size_row.addWidget(reset_pos)
        size_row.addStretch(1)
        f.addRow("Size (px)", size_row)
        lay.addWidget(g)

        g = QGroupBox("General")
        f = QFormLayout(g)
        self.source = QComboBox()
        self.source.addItem("Spotify only", "spotify")
        self.source.addItem("Any media player (whatever Windows shows)", "any")
        self.source.currentIndexChanged.connect(self._on_source)
        f.addRow("Follow", self.source)
        lay.addWidget(g)
        lay.addStretch(1)
        return w

    def _apply_size(self):
        g = self.ctl.overlay.saved_geometry()
        self.ctl.overlay._expanded_height = self.h_spin.value()
        self.ctl.overlay._collapse_t = 1.0
        self.ctl.overlay.setGeometry(g.x(), g.y(), self.w_spin.value(), self.h_spin.value())
        self.ctl.overlay._ensure_on_screen()
        self.ctl.overlay._store_geometry()

    def _on_source(self, _):
        if self._loading:
            return
        v = self.source.currentData()
        self._beh("source", v)
        self.ctl.volume.set_source("")
        self.ctl.backend.set_source_filter(v)

    def _on_startup(self, v):
        if self._loading:
            return
        if win32.set_start_with_windows(v):
            self._beh("start_with_windows", v)
        else:
            self.startup.blockSignals(True)
            self.startup.setChecked(self.cfg.behavior["start_with_windows"])
            self.startup.blockSignals(False)
            QMessageBox.warning(self, "Start with Windows", "Could not update the Windows startup setting.")

    # ------------------------------------------------------------------ hotkeys tab
    def _build_hotkeys(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        g = QGroupBox("Global hotkeys (work inside games)")
        f = QFormLayout(g)
        self._hk_edits = {}
        for name, label in HOTKEY_LABELS.items():
            row = QHBoxLayout()
            ed = QKeySequenceEdit()
            try:
                ed.setMaximumSequenceLength(1)
            except AttributeError:
                pass
            ed.editingFinished.connect(lambda n=name, e=ed: self._set_hotkey(n, e))
            clr = QToolButton()
            clr.setText("Clear")
            clr.clicked.connect(lambda _=False, n=name, e=ed: (e.clear(), self._set_hotkey(n, e)))
            row.addWidget(ed, 1)
            row.addWidget(clr)
            f.addRow(label, row)
            self._hk_edits[name] = ed
        lay.addWidget(g)
        self.hk_status = QLabel()
        self.hk_status.setWordWrap(True)
        lay.addWidget(self.hk_status)
        note = QLabel("Your keyboard's media keys already control Spotify directly. Use a modifier "
                      "(Ctrl, Alt, Shift) so hotkeys don't clash with game controls. If a hotkey "
                      "shows as unavailable, another program already uses it.")
        note.setWordWrap(True)
        note.setStyleSheet("color: palette(mid);")
        lay.addWidget(note)
        lay.addStretch(1)
        return w

    def _set_hotkey(self, name, ed):
        seq = ed.keySequence().toString(QKeySequence.PortableText)
        self.cfg.hotkeys[name] = seq
        self.ctl.apply_hotkeys()
        self.ctl.save_soon()

    def show_hotkey_status(self, failed: list[str], invalid: list[str]):
        msgs = []
        if failed:
            msgs.append("Unavailable (used by another app): " + ", ".join(HOTKEY_LABELS[n] for n in failed))
        if invalid:
            msgs.append("Not understood: " + ", ".join(HOTKEY_LABELS[n] for n in invalid))
        self.hk_status.setText("<span style='color:#e57373'>" + "<br>".join(msgs) + "</span>"
                               if msgs else "<span style='color:#81c784'>All hotkeys registered.</span>")

    # ------------------------------------------------------------------ about tab
    def _build_about(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.status_lbl = QLabel()
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.status_lbl)
        btn = QPushButton("Open settings folder")
        btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.cfg.dir))))
        lay.addWidget(btn, 0, Qt.AlignLeft)
        helptext = QLabel(
            "<h3>Fullscreen games</h3>"
            "Run RivaTuner Statistics Server and enable its On-Screen Display for your game. "
            "Then choose Fullscreen via RivaTuner on the Overlay tab. Position and size the text in RivaTuner. "
            "Game compatibility depends on RivaTuner and the game's anti-cheat."
            "<h3>Desktop and borderless</h3>"
            "Drag a blank part of the overlay to move it or drag an edge to resize. "
            "Right-click for the menu. Use Hotkeys if a game captures the cursor."
            "<h3>Media controls</h3>"
            "Controls depend on what your player provides to Windows. "
            "The playback animation moves while a track plays.")
        helptext.setWordWrap(True)
        helptext.setTextFormat(Qt.RichText)
        lay.addWidget(helptext)
        lay.addStretch(1)
        return w

    def update_status(self, st):
        import html
        src = html.escape(st.source_id or "-")
        if not st.backend_ok:
            txt = f"<b>Problem:</b> {html.escape(st.message)}"
        elif not st.available:
            txt = f"<b>Status:</b> {html.escape(st.message)}. Start Spotify and play something."
        else:
            txt = (f"<b>Connected to:</b> {src}<br><b>Now:</b> {html.escape(st.title)} - {html.escape(st.artist)} "
                   f"({'playing' if st.playing else 'paused'})<br>"
                   f"<b>Seeking:</b> {'yes' if st.can_seek else 'not offered by this player'} &nbsp; "
                   f"<b>Shuffle/repeat:</b> {'yes' if (st.can_shuffle or st.can_repeat) else 'not offered'}")
        if self.ctl.overlay.vol_level < 0:
            txt += "<br><b>Volume:</b> unavailable for this source; other apps will not be changed."
        self.status_lbl.setText(txt)

    # ------------------------------------------------------------------ data helpers
    def _theme(self, key, value):
        if self._loading:
            return
        self.cfg.theme[key] = value
        self.ctl.theme_changed()

    def _bg(self, key, value):
        if self._loading:
            return
        self.cfg.theme["background"][key] = value
        self._sync_background_controls()
        self.ctl.theme_changed()

    def _sync_background_controls(self):
        bg = self.cfg.theme["background"]
        mode = bg["mode"]
        controls = (
            (self.bg_color, mode != "none"),
            (self.bg_color2, mode == "gradient"),
            (self.bg_angle, mode == "gradient"),
            (self.bg_opacity, mode != "none"),
            (self.bg_dim, mode == "art_blur"),
            (self.bg_radius, mode != "none" and bg["shape"] == "rounded"),
            (self.border_row, mode != "none"),
            (self.bg_bo, mode != "none" and bg["border_width"] > 0),
        )
        for widget, visible in controls:
            self.bg_form.setRowVisible(widget, visible)

    def _beh(self, key, value):
        if self._loading:
            return
        self.cfg.behavior[key] = value
        self.ctl.behavior_changed(key)

    def _on_edit_mode(self, on):
        self.edit_btn.blockSignals(True)
        self.edit_btn.setChecked(on)
        self.edit_btn.blockSignals(False)
        self.edit_btn.setText("Keep edits" if on else "Edit layout on overlay")
        self.update_history_buttons()
        if on:
            self.tabs.setCurrentWidget(self.advanced)
            self.advanced.setCurrentIndex(1)

    # ------------------------------------------------------------------ themes
    def refresh_preview(self):
        if hasattr(self, "preview"):
            self.preview.update()

    def update_history_buttons(self):
        if not hasattr(self, "undo_btn"):
            return
        history = self.ctl.layout_history
        for button in (self.undo_btn, self.redo_btn, self.cancel_btn):
            button.setVisible(history is not None)
        self.undo_btn.setEnabled(bool(history and history.index > 0))
        self.redo_btn.setEnabled(bool(history and history.index < len(history.items)-1))
        self.cancel_btn.setEnabled(history is not None)

    def _save_profile(self):
        name, ok = QInputDialog.getText(self, "Save profile", "Profile name:")
        if not ok or not name.strip():
            return
        from .config import _safe_name
        if _safe_name(name) in self.cfg.profile_names():
            if QMessageBox.question(self, "Replace profile", "Replace this profile?") != QMessageBox.Yes:
                return
        try:
            self.cfg.save_profile(name)
        except OSError as exc:
            QMessageBox.warning(self, "Could not save profile", str(exc))
        self.load_from_config()

    def _fill_theme_combo(self):
        previous = self.theme_combo.currentData()
        self.theme_combo.blockSignals(True)
        self.theme_combo.clear()
        for name in schema.PRESETS:
            self.theme_combo.addItem(name, ("preset", name))
        for name in self.cfg.list_themes():
            self.theme_combo.addItem(f"{name} (saved)", ("saved", name))
        cur = self.cfg.theme.get("name")
        matches = [i for i in range(self.theme_combo.count()) if self.theme_combo.itemData(i)[1] == cur]
        selected = next((i for i in matches if self.theme_combo.itemData(i) == previous), None)
        self.theme_combo.setCurrentIndex(selected if selected is not None else next(iter(matches), -1))
        self.theme_combo.blockSignals(False)

    def _apply_theme_choice(self):
        data = self.theme_combo.currentData()
        if not data:
            return
        kind, name = data
        theme = schema.preset(name) if kind == "preset" else self.cfg.load_theme(name)
        if theme:
            self.ctl.set_theme(theme, resize=True)

    def _save_theme(self):
        name, ok = QInputDialog.getText(self, "Save theme", "Theme name:",
                                        text=self.cfg.theme.get("name", "My theme"))
        if not ok or not name.strip():
            return
        g = self.ctl.overlay.saved_geometry()
        self.cfg.theme["size"] = [g.width(), g.height()]
        self.cfg.theme["name"] = name.strip()
        self.cfg.save_theme(name.strip())
        self.ctl.save_soon()
        self._fill_theme_combo()
        self.theme_combo.setCurrentIndex(self.theme_combo.findData(("saved", name.strip())))

    def _delete_theme(self):
        data = self.theme_combo.currentData()
        if not data or data[0] != "saved":
            QMessageBox.information(self, "Delete theme", "Built-in presets can't be deleted.")
            return
        if QMessageBox.question(self, "Delete theme", f"Delete the saved theme '{data[1]}'?") \
                == QMessageBox.Yes:
            self.cfg.delete_theme(data[1])
            self._fill_theme_combo()

    def _import_theme(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import theme", "", "Theme (*.json)")
        if not path:
            return
        try:
            theme = self.cfg.read_theme_file(path)
        except Exception as exc:
            QMessageBox.warning(self, "Import theme", f"Could not read that file:\n{exc}")
            return
        name = theme.get("name") or os.path.splitext(os.path.basename(path))[0]
        self.cfg.save_theme(name, theme)
        self.ctl.set_theme(theme, resize=True)
        self._fill_theme_combo()
        self.theme_combo.setCurrentIndex(self.theme_combo.findData(("saved", name)))

    def _export_theme(self):
        name = self.cfg.theme.get("name", "theme")
        path, _ = QFileDialog.getSaveFileName(self, "Export theme", f"{name}.json", "Theme (*.json)")
        if path:
            g = self.ctl.overlay.saved_geometry()
            t = copy.deepcopy(self.cfg.theme)
            t["size"] = [g.width(), g.height()]
            self.cfg.write_theme_file(path, t)

    # ------------------------------------------------------------------ sync from config
    def load_from_config(self):
        selected_profile = self.profile_combo.currentText()
        self.profile_combo.clear()
        self.profile_combo.addItems(self.cfg.profile_names())
        self.profile_combo.setCurrentText(selected_profile)
        self._loading = True
        t, bg, b = self.cfg.theme, self.cfg.theme["background"], self.cfg.behavior
        self._fill_theme_combo()
        i = self.bg_mode.findData(bg.get("mode"))
        self.bg_mode.setCurrentIndex(max(0, i))
        self.bg_color.setValue(bg.get("color", "#141414"))
        self.bg_color2.setValue(bg.get("color2", "#1DB954"))
        self.bg_angle.setValue(int(bg.get("gradient_angle", 0)))
        self.bg_opacity.setValue(bg.get("opacity", 0.9))
        self.bg_dim.setValue(bg.get("dim", 0.45))
        self.bg_radius.setValue(bg.get("radius", 0.1))
        self.bg_bw.setValue(float(bg.get("border_width", 0)))
        self.bg_bc.setValue(bg.get("border_color", "#FFFFFF"))
        self.bg_bo.setValue(bg.get("border_opacity", 0.1))
        self.accent.setValue(t.get("accent", "#1DB954"))
        self.font_combo.setCurrentFont(QFont(t.get("font_family", "Segoe UI")))
        self.shadow.setChecked(bool(t.get("text_shadow", True)))
        for name, wid in self._beh_widgets.items():
            if isinstance(wid, QCheckBox):
                wid.setChecked(bool(b.get(name)))
            else:
                wid.setValue(b.get(name))
        self.dim_spin.setValue(int(b.get("auto_dim_after", 0)))
        self.fade_spin.setValue(int(b.get("fade_ms", 180)))
        self.vol_step.setValue(int(round(float(b.get("volume_step", 0.05)) * 100)))
        self.seek_step.setValue(int(b.get("seek_step", 10)))
        fps = int(b["fps"])
        i = self.fps.findData(fps)
        if i < 0:
            self.fps.addItem(f"{fps} fps", fps)
            i = self.fps.count() - 1
        self.fps.setCurrentIndex(i)
        self.source.setCurrentIndex(max(0, self.source.findData(b.get("source", "spotify"))))
        self.startup.setChecked(bool(b.get("start_with_windows")))
        self.grid_spin.setValue(float(b.get("grid", 0.025)) * 100)
        self.output.setCurrentIndex(int(b["rtss_enabled"]))
        g = self.ctl.overlay.saved_geometry()
        self.w_spin.setValue(g.width())
        self.h_spin.setValue(g.height())
        for name, ed in self._hk_edits.items():
            ed.setKeySequence(QKeySequence(self.cfg.hotkeys.get(name, ""), QKeySequence.PortableText))
        self._loading = False
        self._fill_elem_list()
        self._sync_background_controls()
        self.update_output_status()
        self.update_status(self.ctl.overlay.state)
        self.show_hotkey_status(*self.ctl.hotkey_problems())
        self._on_edit_mode(self.ctl.overlay.edit)
        self.refresh_preview()

    def sync_geometry(self):
        g = self.ctl.overlay.saved_geometry()
        self.w_spin.setValue(g.width())
        self.h_spin.setValue(g.height())

    def closeEvent(self, e):
        if self.ctl.overlay.edit:
            self.ctl.set_edit(False)
        self.ctl.save_soon()
        super().closeEvent(e)
