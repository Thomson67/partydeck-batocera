"""Render every page in both languages, then exercise the configurator modal."""
import copy
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

os.environ['SDL_VIDEODRIVER'] = 'dummy'
repo = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo / 'scripts'))
from partydeck_catalog import COMMON
from partydeck_couch import App, tab_title, control_label
from partydeck_game_guide import GameGuide, PROFILES, SIZE, CLOSE, SWITCH_PAGE, connection_summary
from partydeck_i18n import set_language, tr
from partydeck_profiles import defaults, save_profile
from partydeck_lan import CAPACITIES


assert {item.adapter for item in COMMON} | {'standard'} == set(PROFILES) == set(CAPACITIES)
titles = {'borderlands-goty': 'Borderlands Game of the Year Enhanced',
          'dont-starve-together': 'Dont Starve Together', 'ocarina-story-coop': 'Ship of Harkinian Story Co-op',
          'hollowknight-hkmultiplayer': 'Hollow Knight HKMultiplayer', 'd2rloader': 'Diablo II Resurrected',
          'nfsmw-lan': 'Need for Speed Most Wanted 2005', 'nfsu2-lan': 'Need for Speed Underground 2'}


class MeasuredGuide(GameGuide):
    def layout(self, blocks, width, height, size):
        result = super().layout(blocks, width, height, size)
        font_size, advance, lines, heights, extra = result
        assert extra >= 0 and font_size >= 24, (self.adapter, font_size, extra)
        assert all(self.font(font_size).size(s)[0] <= width for group in lines for s in group)
        return result

    def text(self, message, x, y, size, color=(247, 250, 255), bold=False, align='midleft'):
        assert '•' not in message, (self.adapter, message)
        bounds = self.pg.Rect((0, 0), self.font(size, bold).size(message))
        setattr(bounds, align, (x, y))
        if 240 < y < 950:
            area = self.pg.Rect(68, 242, 1002, 700) if x < 1100 else self.pg.Rect(1100, 242, 750, 696)
            assert area.contains(bounds), (self.adapter, message, bounds)
        elif y < 215:
            assert bounds.right < 1430, (self.adapter, message, bounds)
        else:
            assert bounds.right <= 1850, (self.adapter, message, bounds)
            button = self.first_button
            if x < button[0]:
                assert size >= 24
                assert bounds.right <= button[0] - 28 and bounds.bottom <= 1070, (self.adapter, message, bounds)
        for other in self.labels:
            assert not bounds.colliderect(other), (self.adapter, message, bounds, other)
        self.labels.append(bounds)
        super().text(message, x, y, size, color, bold, align)


assert 'partydeck_game_guide.py' in (repo / 'scripts/install-windows-party.sh').read_text()
with tempfile.TemporaryDirectory() as directory:
    base = Path(directory)
    rom = base / 'Dying Light.wsquashfs'
    rom.touch()
    save_profile(base, rom, defaults(rom))
    app = App(base, rom, windowed=True)
    pg = app.pg
    for language in ('fr', 'en'):
        set_language(language)
        for adapter in PROFILES:
            data = defaults(base / (titles.get(adapter, PROFILES[adapter].title) + '.wsquashfs'))
            assert data.get('adapter', 'standard') == adapter, adapter
            data['adapter'] = adapter
            if adapter == 'black-ops-3':
                data['bo3'] = dict(language='portuguese', orientation='horizontal', view='bars', offline=True)
            if adapter == 'nfsmw-lan':
                data['nfsmw'] = dict(private_lan=True, auto_lan=False, multiplayer='ask')
            guide = MeasuredGuide(pg, data, tab_title)
            for mode in ('keyboard', 'ps', 'xbox'):
                guide.labels = []
                art = (pg.Surface((120, 166)), pg.Surface((170, 80)))
                guide.render(control_label('back', mode), control_label('ok', mode),
                             art[:('keyboard', 'ps', 'xbox').index(mode)], None)
                subtitle = [r for r in guide.labels if r.centery == 174]
                assert len(subtitle) == len(tr(guide.profile.modes).split('•'))
                for left, right in zip(subtitle, subtitle[1:]):
                    assert guide.surface.get_at(((left.right + right.left)//2, 174)) == guide.accent
            if adapter in ('fh2', 'black-ops-3'):
                for mode in ('keyboard', 'ps', 'xbox'):
                    guide = MeasuredGuide(pg, dict(data, play_mode='online'), tab_title)
                    pages = 4 if adapter == 'black-ops-3' else 3
                    assert len(guide.online_pages) == pages and not guide.has_lan_page
                    for index, action in enumerate(('right', 'next', 'ok', 'right')[:pages]):
                        assert guide.online_page == index
                        guide.labels = []
                        guide.render(control_label('back', mode), control_label('ok', mode), art, None)
                        guide.navigate(action)
                    assert guide.online_page == 0
                    guide.navigate('left')
                    assert guide.online_page == pages-1
            for role, count in (('host', 'auto'), ('guest', '2')):
                lan = dict(data, play_mode='lan', lan_role=role, lan_players=count)
                guide = MeasuredGuide(pg, lan, tab_title)
                guide.labels = []
                guide.render('B', 'A', (), None)
                assert guide.lan_page == (adapter == 'black-ops-3')
                limit = guide.first_button[0]
                footer = [r for r in guide.labels if r.top >= 955 and r.left < limit]
                assert len(footer) == 2*len(guide.summary), (adapter, role, guide.summary)
                assert len({r.centery for r in footer}) <= 2
                if adapter == 'borderlands2' and language == 'fr' and role == 'host':
                    assert len(guide.summary) == 5 and len({r.centery for r in footer}) == 2
                if adapter == 'black-ops-3':
                    for mode in ('keyboard', 'ps', 'xbox'):
                        for action in ('right', 'ok', 'next', 'prev'):
                            guide.navigate(action)
                            guide.labels = []
                            guide.render(control_label('back', mode), control_label('ok', mode), art, None)
                            assert guide.lan_page == (action in ('right', 'next'))
    network = dict(play_mode='lan', lan_role='host', lan_players='auto')
    assert dict(connection_summary('sm64coopdx', network))['Players on this PC'] == 'Automatic'
    assert dict(connection_summary('fable3-coop', network))['Players on this PC'] == '1'
    data = {'players': '2', 'dying-light': {'host_player': 2, 'private_lan': True, 'auto_join': True}}
    assert list(connection_summary('dying-light', data)) == [
        ('Private LAN', 'Enabled'), ('Host player', 'P2'), ('Automatic joining', 'Enabled')]
    data['players'] = '3'
    assert len(list(connection_summary('dying-light', data))) == 3
    data['dying-light']['private_lan'] = False
    assert list(connection_summary('dying-light', data)) == [('Private LAN', 'Disabled')]
    app.action('next')
    app.action('right')
    original = copy.deepcopy(app.model.data)
    tab, row = app.tab, app.row
    assert app.model.dirty()
    app.action('guide')
    app.action('guide')
    assert app.guide is None and (app.tab, app.row) == (tab, row)
    assert app.model.data == original and app.model.dirty()
    app.action('guide')
    assert app.guide.adapter == 'dying-light'
    with patch.object(app, 'launch') as launch, patch.object(app, 'save') as save:
        for action in ('launch', 'ok', 'save', 'prev', 'next', 'up', 'down', 'add', 'search'):
            app.action(action)
        assert app.help_context() == 'guide'
        launch.assert_not_called()
        save.assert_not_called()
    for size in ((1280, 720), (1024, 768), (1920, 800)):
        app.screen = pg.display.set_mode(size)
        app.draw()
        app.guide_click((0, 0))
        assert app.help_context() == 'guide'
        area = pg.Rect((0, 0), SIZE).fit(app.screen.get_rect())
        app.guide_click(tuple(start + v * length // full for v, length, full, start in
                              zip(pg.Rect(CLOSE).center, area.size, SIZE, area.topleft)))
        assert app.guide is None and (app.tab, app.row) == (tab, row)
        assert app.model.data == original and app.model.dirty()
        app.action('guide')
    app.action('guide')
    assert app.guide is None
    app.model.select(COMMON[0])
    app.model.rows = [COMMON[0]]
    app.library, app.pane = 0, 'library'
    app.action('guide')
    assert app.guide.adapter == COMMON[0].adapter
    app.action('guide')
    assert app.guide is None and app.pane == 'library'
    app.action('next')
    app.draw()
    assert app.guide.adapter == COMMON[0].adapter and app.model.data is None
    app.action('back')
    assert app.guide is None and app.model.rom is None

    bo3 = next(row for row in COMMON if row.adapter == 'black-ops-3')
    app.model.select(bo3)
    app.model.rows = [bo3]
    app.action('guide')
    assert app.guide.has_lan_page and not app.guide.lan_page
    with patch.object(app, 'launch') as launch, patch.object(app, 'save') as save:
        for size in ((1280, 720), (1024, 768), (1920, 800)):
            app.screen = pg.display.set_mode(size)
            app.draw()
            local = app.guide.page
            app.action('ok')
            app.draw()
            assert app.guide.lan_page and app.guide.page is not local
            area = pg.Rect((0, 0), SIZE).fit(app.screen.get_rect())
            app.guide_click(tuple(start + v * length // full for v, length, full, start in
                                  zip(pg.Rect(SWITCH_PAGE).center, area.size, SIZE, area.topleft)))
            assert not app.guide.lan_page
        app.action('right')
        assert app.guide.lan_page
        app.action('back')
        assert app.guide is None and app.model.data is None
        launch.assert_not_called()
        save.assert_not_called()

print('Game guide — layout, both locales, mouse, controller, keyboard and pending edits OK')
