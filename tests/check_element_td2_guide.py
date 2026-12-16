"""Element TD 2 controls overlay, without requiring the game or hardware."""
import copy
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

os.environ['SDL_VIDEODRIVER'] = 'dummy'
repo = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo / 'scripts'))
from partydeck_couch import App
from partydeck_profiles import defaults, save_profile
from partydeck_element_td2_guide import TABS, CLOSE, SIZE
from partydeck_game_guide import GameGuide, CONTROLS
import partydeck_element_td2_guide as guide

installer = (repo / 'scripts/install-windows-party.sh').read_text()
assert 'partydeck_element_td2_guide.py' in installer and 'assets/element-td2-pad.png' in installer

with tempfile.TemporaryDirectory() as directory:
    base = Path(directory)
    rom = base / 'Element TD 2.wsquashfs'
    rom.touch()
    save_profile(base, rom, defaults(rom))
    app = App(base, rom, windowed=True)
    pg = app.pg
    app.action('guide')
    app.action('ok')
    assert isinstance(app.guide, GameGuide) and app.guide.error
    app.draw()  # missing artwork must leave the guide usable
    app.action('back')
    (base / 'assets').symlink_to(repo / 'assets')
    app.action('next')
    app.action('right')
    assert app.model.dirty()
    original = copy.deepcopy(app.model.data)
    app.action('up')
    assert app.row == len(app.current_fields()) + 3
    app.action('right')
    assert app.row == len(app.current_fields())
    app.action('left')
    app.action('ok')
    assert isinstance(app.guide, GameGuide) and app.guide.controls
    app.action('ok')
    assert app.help_context() == 'guide' and not app.guide.shifted
    with patch.object(guide, 'view_symbol', wraps=guide.view_symbol) as symbol, \
            patch.object(guide, 'command', wraps=guide.command) as commands:
        app.draw()
        symbol.assert_called_once()
        commands.assert_any_call('R3', False)
        commands.reset_mock()
        app.action('next')
        app.draw()
        commands.assert_any_call('R3', True)
        symbol.assert_called_once()  # Select is a direct command, not an LB combination.
    assert app.guide.shifted
    app.action('prev')
    assert not app.guide.shifted
    app.action('right')
    with patch.object(app, 'launch') as launch, patch.object(app, 'save') as save:
        for action in ('launch', 'save', 'add', 'search', 'down'):
            app.action(action)
        assert app.guide.shifted and app.help_context() == 'guide'
        launch.assert_not_called()
        save.assert_not_called()
    app.action('back')
    assert isinstance(app.guide, GameGuide)
    app.action('back')
    assert app.help_context() == 'main' and app.model.data == original and app.model.dirty()
    assert app.tab == 1 and app.row == len(app.current_fields()) + 3
    app.action('next')
    assert app.tab == 0 and app.row == 0
    app.action('prev')
    assert app.model.data == original and app.tab == 1

    # Hit test both the logical configurator layout and the letterboxed diagram.
    for size in ((1280, 720), (1280, 800), (1024, 768), (1920, 800)):
        app.screen = pg.display.set_mode(size)
        app.draw()
        rect = pg.Rect(app.layout_rect(app.footer_rect(3)))
        app.guide_click(tuple(v * target // logical for v, target, logical in
                              zip(rect.center, size, app.canvas.get_size())))
        assert isinstance(app.guide, GameGuide)
        app.draw()
        area = pg.Rect((0, 0), SIZE).fit(app.screen.get_rect())
        for target in (CONTROLS, TABS[1], CLOSE, CLOSE):
            point = tuple(start + v * length // full for v, length, full, start in
                          zip(pg.Rect(target).center, area.size, SIZE, area.topleft))
            app.guide_click(point)
            if target == CONTROLS:
                assert isinstance(app.guide, guide.Guide) and not app.guide.shifted
            if target == TABS[1]:
                assert app.guide.shifted
                app.draw()
        assert app.guide is None and app.model.data == original
    app.model.data['adapter'] = 'standard'
    app.action('guide')
    assert isinstance(app.guide, GameGuide) and not app.guide.controls
    app.action('back')
    app.row = 0
    app.action('up')
    assert app.row == len(app.current_fields()) + 3
    app.model.data = original
    app.model.saved = copy.deepcopy(original)
    # F1 opens the guide, Escape closes it, a second Escape exits single-game mode.
    for key in (pg.K_F1, pg.K_ESCAPE, pg.K_ESCAPE):
        pg.event.post(pg.event.Event(pg.KEYDOWN, key=key))
    with patch.object(app, 'open_guide', wraps=app.open_guide) as open_guide:
        app.run(single=True)
        open_guide.assert_called_once()
        assert app.guide is None and not app.running

print('Element TD 2 guide — pages, navigation, focus, input isolation and aspect ratios OK')
