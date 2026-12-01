import asyncio
import copy
import json
import math
import os
import time
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication
from spotify_overlay import schema, placement, rtss
from spotify_overlay.config import Config
from spotify_overlay.history import History
from spotify_overlay.media import MediaState, SmtcBackend, DemoBackend, DemoVolume, VolumeController
from spotify_overlay.render import Renderer, Ctx, elem_rect
from spotify_overlay.app import Controller


@pytest.fixture(scope='session')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ctl(app, tmp_path):
    c = Controller(app, Config(tmp_path), DemoBackend(), DemoVolume())
    c.start()
    app.processEvents()
    yield c
    c.shutdown()
    c.overlay._tick.stop()
    c.overlay._top.stop()
    c.overlay._screen_timer.stop()
    if c.settings:
        c.settings.close()
    if c.tray:
        c.tray.hide()
    c.overlay.close()
    c.backend._timer.stop()
    app.processEvents()


@pytest.mark.parametrize('raw', ['[]', 'null', '42', '{invalid'])
def test_bad_config_recovers(tmp_path, raw):
    (tmp_path/'config.json').write_text(raw)
    c = Config(tmp_path)
    assert c.window['w'] > 0
    assert list(tmp_path.glob('config.broken-*.json'))


def test_reset_bypasses_broken_config(tmp_path):
    (tmp_path/'config.json').write_text('{invalid')
    c = Config(tmp_path, reset=True)
    c.save()
    assert json.loads((tmp_path/'config.json').read_text())['version'] == 2


def test_invalid_nested_data(tmp_path):
    raw = {'window': {'w': -10, 'h': None}, 'behavior': {'fps': 'oops', 'opacity': float('nan')},
           'theme': {'size': None, 'background': [], 'elements': {'title': {'rect': None, 'size': 'bad'}}}}
    (tmp_path/'config.json').write_text(json.dumps(raw))
    c = Config(tmp_path)
    assert c.window['w'] >= 160
    assert math.isfinite(c.behavior['opacity'])
    assert len(c.theme['elements']['title']['rect']) == 4
    assert isinstance(c.theme['elements']['title']['size'], float)


@pytest.mark.parametrize('name', list(schema.PRESETS))
def test_preset_geometry_valid(name):
    t = schema.preset(name)
    for e in t['elements'].values():
        x,y,w,h = e['rect']
        assert 0 <= x < 1 and 0 <= y < 1
        assert 0 < w <= 1-x+.00001 and 0 < h <= 1-y+.00001
    assert schema.normalize_theme(t) == t


def test_profile_roundtrip_keeps_global_preferences(tmp_path):
    c = Config(tmp_path)
    c.behavior.update(click_through=True, opacity=.62, start_with_windows=False)
    c.window.update(x=-1200, monitor='Side', anchor='bottom-right', offset_x=20)
    c.save_profile('My setup')
    expected = copy.deepcopy(c.data)
    c.behavior.update(opacity=.2, start_with_windows=True, rtss_enabled=True)
    c.hotkeys['next'] = 'Ctrl+Alt+N'
    c.load_profile('My setup')
    assert c.window == expected['window']
    assert c.behavior['opacity'] == .62
    assert c.behavior['start_with_windows'] is True
    assert c.behavior['rtss_enabled'] is True
    assert c.hotkeys['next'] == 'Ctrl+Alt+N'


def test_builtin_profiles(tmp_path):
    c=Config(tmp_path)
    for name in ('Gaming', 'Desktop', 'Minimal'):
        c.load_profile(name)
        assert c.theme['name'] == {'Gaming':'Gaming','Desktop':'Game Bar','Minimal':'Minimal floating text'}[name]
    c.load_profile('Gaming')
    assert c.behavior['click_through']


def test_history_branch_and_copy():
    h = History({'x': 1})
    value = {'x': 2}; h.push(value); value['x'] = 8
    assert h.undo() == {'x': 1}
    assert h.redo() == {'x': 2}
    h.undo(); h.push({'x': 3})
    assert h.redo() == {'x': 3}
    assert h.original == {'x': 1}


@pytest.mark.parametrize('area', [(-1920,0,1920,1080), (0,0,1280,720), (0,-1440,2560,1440)])
def test_monitor_anchor_roundtrip(area):
    x,y,w,h=area
    rect=(x+w-380, y+h-162, 360,142)
    saved={'w':360,'h':142, **placement.remember(rect,area)}
    assert saved['anchor'] == 'bottom-right'
    assert placement.restore(saved,area) == rect


def test_monitor_clamps_partial_and_oversized():
    assert placement.clamp((-800, 700, 5000, 1600), (0,0,1920,1080)) == (0,0,1920,1080)


class FakeSession:
    def __init__(self, success=True):
        self.calls=[]
        self.success=success
    async def try_toggle_play_pause_async(self):
        self.calls.append('toggle'); return False
    async def try_play_async(self):
        self.calls.append('play'); return self.success
    async def try_pause_async(self):
        self.calls.append('pause'); return self.success
    async def try_skip_next_async(self):
        self.calls.append('next'); return self.success


@pytest.mark.parametrize('playing,expected', [(False,'play'),(True,'pause')])
def test_toggle_fallback_targets_intended_state(app, playing, expected):
    b=SmtcBackend(); b._session=FakeSession()
    b._state=MediaState(available=True, playing=playing)
    asyncio.run(b._do('toggle',None))
    assert b._session.calls == ['toggle',expected]
    assert b._state.playing is not playing


def test_failed_command_rolls_back_and_reports(app):
    b=SmtcBackend(); b._session=FakeSession(False)
    b._state=MediaState(available=True,playing=False)
    errors=[]; b.commandFailed.connect(errors.append)
    asyncio.run(b._do('toggle',None))
    assert not b._state.playing
    assert b._hold_play[0] == 0
    assert errors


def test_unsupported_command_never_reaches_backend(app):
    b=SmtcBackend(); b._session=FakeSession()
    b._state=MediaState(available=True,can_next=False)
    asyncio.run(b._do('next',None))
    assert not b._session.calls


def test_event_subscription_cleanup(app):
    calls=[]
    class Session:
        def add_playback_info_changed(self, fn): calls.append('add'); return 7
        def remove_playback_info_changed(self, token): calls.append(token)
    b=SmtcBackend(); tokens=[]
    b._watch(Session(), 'playback_info_changed', lambda: None, tokens)
    b._unwatch(tokens)
    assert calls == ['add',7] and not tokens


def test_unknown_player_does_not_control_spotify(app):
    v=VolumeController(); v.level=.5
    v.set_source('unknown-player')
    v.set_volume(.8); v.toggle_mute()
    assert v._proc is None and v.level == -1
    assert v._q.qsize() == 1 # source change only
    v.set_source('SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify')
    assert v._proc == 'spotify.exe'


def test_disabled_controls_are_not_hit_targets(app):
    theme=schema.preset('Game Bar')
    ctx=Ctx(theme=theme,state=MediaState(available=True,can_next=False),width=360,height=150,hover_t=1)
    r=elem_rect(theme['elements']['next'],360,150)
    renderer=Renderer()
    assert renderer.interactive_at(r.center(),ctx) is None
    ctx.state.can_next=True
    assert renderer.interactive_at(r.center(),ctx) == 'next'


def test_unknown_volume_not_clickable(app):
    theme=schema.preset('Gaming');ctx=Ctx(theme=theme,state=MediaState(available=True),width=360,height=142,hover_t=1,volume=-1)
    r=elem_rect(theme['elements']['volume'],360,142)
    assert Renderer().interactive_at(r.center(),ctx) is None


def test_edit_undo_redo_cancel(ctl):
    ctl.overlay._store_geometry()
    original=copy.deepcopy(ctl.cfg.theme)
    ctl.set_edit(True)
    ctl.cfg.theme['elements']['title']['bold']=False
    ctl.theme_changed()
    assert ctl.layout_history.index > 0
    ctl.undo_layout()
    assert ctl.cfg.theme['elements']['title']['bold'] is True
    ctl.redo_layout()
    assert ctl.cfg.theme['elements']['title']['bold'] is False
    ctl.cancel_layout()
    assert ctl.cfg.theme == original
    assert not ctl.overlay.edit


def test_compact_view_preserves_saved_geometry(ctl):
    o=ctl.overlay
    ctl.cfg.behavior['click_through']=True
    o._last_hover=0
    h=o._expanded_height
    for _ in range(8):
        o._last_tick=time.monotonic()-.05
        o._on_tick()
    assert o.height() < h
    o._store_geometry()
    assert ctl.cfg.window['h'] == h
    o.set_temporary_interaction(True)
    for _ in range(8):
        o._last_tick=time.monotonic()-.05
        o._on_tick()
    assert o.height() == h
    assert not o.click_through_active()
    o.set_temporary_interaction(False)
    assert o.click_through_active()


def test_hold_shortcut_restores_clickthrough(ctl, monkeypatch):
    ctl.cfg.behavior['click_through']=True
    ctl._on_hotkey('hold_interact')
    assert ctl.overlay.temporary_interaction
    monkeypatch.setattr('spotify_overlay.win32.hotkey_is_down',lambda key:False)
    ctl._check_hold()
    assert not ctl.overlay.temporary_interaction
    assert ctl.cfg.behavior['click_through']


def test_settings_previews_and_all_profiles(ctl, app):
    ctl.open_settings()
    settings=ctl.settings
    index = settings.theme_combo.findText("Sunburst")
    assert index >= 0
    settings.theme_combo.setCurrentIndex(index)
    settings.theme_combo.activated.emit(index)
    assert ctl.cfg.theme["name"] == "Sunburst"
    for name in ctl.cfg.profile_names():
        ctl.load_profile(name)
        app.processEvents()
        assert not settings.preview.grab().isNull()


def test_profile_restores_size_without_monitor_metadata(ctl):
    ctl.cfg.window['monitor']=''
    ctl.load_profile('Desktop')
    assert ctl.overlay.saved_geometry().height() == 150
    assert ctl.cfg.window['h'] == 150


def test_corrupt_theme_cannot_inject_nonfinite_dimensions():
    t=schema.normalize_theme({'size':[float('inf'),-2], 'elements':{
        'title':{'rect':[float('nan'), 2, -1, None], 'color':None}}})
    assert t['size'] == [360,48]
    assert all(math.isfinite(x) for x in t['elements']['title']['rect'])


def test_legacy_album_colors_are_migrated():
    theme = schema.normalize_theme({"accent_from_art": True, "background": {"mode": "art_color"},
                                    "elements": {"title": {"color": "album"}}})
    assert "accent_from_art" not in theme
    assert theme["background"]["mode"] == "solid"
    assert theme["elements"]["title"]["color"] == "accent"


@pytest.mark.parametrize("preset", ["Compact bar", "Sunburst"])
def test_playback_animation_moves_then_settles(app, preset):
    theme = schema.preset(preset)
    for key, element in theme["elements"].items():
        element["visible"] = key == "eq"
    width, height = theme["size"]
    state = MediaState(available=True, playing=True)
    renderer = Renderer()

    def frame(now):
        image = QImage(width, height, QImage.Format_ARGB32)
        image.fill(0)
        painter = QPainter(image)
        renderer.paint(painter, Ctx(theme, state, width, height, now=now, track_t0=1))
        painter.end()
        return image

    assert frame(1) != frame(1.033)
    assert renderer.anim_level == 3
    state.playing = False
    assert frame(1.066) != frame(1.099)
    assert frame(2) == frame(3)
    assert renderer.anim_level == 0


def test_rtss_does_not_touch_other_clients_or_claim_on_clear():
    import struct
    stride, offset, count = 5000, 48, 3
    memory = bytearray(offset + stride * count)
    struct.pack_into("<9I", memory, 0, 0x52545353, 0x2000e, 0, 0, 0, stride, offset, count, 0)
    slots = rtss.slot_positions(memory)
    assert list(slots) == [offset + stride, offset + stride * 2]
    occupied = offset + stride + 256
    memory[occupied:occupied + 9] = b"Afterburn"
    assert rtss.update_slot(memory, slots, None) == (True, False)
    assert rtss.update_slot(memory, slots, b"Song") == (True, True)
    assert rtss.update_slot(memory, slots, b"Song") == (True, False)
    assert rtss.update_slot(memory, slots, b"Next") == (True, True)
    assert memory[offset + 2 * stride + 512:][:5] == b"Next\0"
    assert rtss.update_slot(memory, slots, None) == (True, True)
    assert memory[occupied:occupied + 9] == b"Afterburn"
    assert not any(memory[offset + stride * 2:])
    with pytest.raises(ValueError):
        rtss.slot_positions(memory[:-1])


def test_rtss_escapes_markup_and_newlines():
    state = MediaState(available=True, title="Song\n<C=FF>\x00", artist="Artist", playing=False)
    assert rtss.osd_text(state) == "Song [C=FF] - Artist (paused)"


def test_fullscreen_mode_fallback_and_global_show_hide(ctl, monkeypatch):
    class FakePublisher:
        ready = False
        status = "Open RivaTuner"
        text = None

        def update(self, enabled, text):
            self.text = text

        def close(self):
            self.ready = False
            self.text = None

    publisher = FakePublisher()
    monkeypatch.setattr(ctl, "rtss", publisher)
    ctl.open_settings()
    ctl.settings.output.setCurrentIndex(1)
    assert ctl.cfg.behavior["rtss_enabled"]
    assert ctl.overlay.isVisible()

    publisher.ready = True
    ctl._refresh_output()
    assert publisher.text == rtss.osd_text(ctl.overlay.state)
    assert not ctl.overlay.isVisible()
    ctl._on_hotkey("toggle_overlay")
    assert publisher.text is None
    ctl._on_hotkey("toggle_overlay")
    assert publisher.text
    ctl.set_edit(True)
    assert publisher.text is None
    assert ctl.overlay.isVisible()
    ctl.set_edit(False)
    assert publisher.text
    assert not ctl.overlay.isVisible()

    ctl.settings.output.setCurrentIndex(0)
    assert ctl.overlay.isVisible()
    assert publisher.text is None
