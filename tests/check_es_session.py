"""Simulate native ES game/system keys and real PartyDeck editor round trips."""
from pathlib import Path
import importlib
import os
import stat
import subprocess
import sys
import tempfile
from unittest.mock import patch

os.environ['SDL_VIDEODRIVER'] = 'dummy'
os.environ['PARTYDECK_LANGUAGE'] = 'fr'
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_couch as ui
import partydeck_es as es
import partydeck_profiles as p
from partydeck_catalog import COMMON
from partydeck_i18n import set_language


with tempfile.TemporaryDirectory() as tmp, patch.object(es, 'CONFIG', Path(tmp)/'batocera.conf'):
    base = Path(tmp)/'windows-party'
    rom = Path(tmp)/'Super Mario 64 Coop Deluxe #= test.wsquashfs'
    other = Path(tmp)/'Other.pc'
    rom.touch()
    other.mkdir()
    original = p.defaults(rom) | dict(players='2', lan_role='host', split='horizontal')
    p.save_profile(base, rom, original)
    p.save_profile(base, other, p.defaults(other))
    prefix = 'windows-party["' + p.party_entry_name(rom).replace('#','').replace('=','') + '"].party_'
    assert es.prefix(rom) == prefix
    untouched = b'# unchanged\r\nwindows.party_play_mode=lan\n;windows-party.party_play_mode=split\nother.key=\xff\n'
    es.CONFIG.write_bytes(untouched)
    es.CONFIG.chmod(0o640)
    app = ui.App(base, rom, windowed=True)
    with patch.object(ui, 'discover_outputs', return_value=[]), patch.object(ui, 'discover_gpus', return_value=[]):
        app.open_desktop()
    app.desktop_row = ui.DESKTOP_TITLES.index(es.GLOBAL['play_mode'])
    app.action('left')
    assert es.read()[0]['play_mode'] == app.model.data['play_mode'] == 'online'
    app.draw()
    for key, action in [('play_mode', 'left'), ('lan_role', 'left')]:
        app.desktop_row = ui.DESKTOP_TITLES.index(es.GLOBAL[key])
        app.action(action)
        for language in ('fr', 'en'):
            set_language(language)
            app.draw()
    app.action('back')
    assert not app.desktop_open and not app.model.dirty()
    assert app.model.data['play_mode'] == 'lan' and app.model.data['lan_role'] == 'guest'
    assert len(app.model.data['sm64coopdx']['names']) == 8
    assert 'lan_address' in [row[0] for row in app.current_fields()]
    assert es.read()[0] == {'play_mode':'lan', 'lan_role':'guest'}
    assert p.read_profile(base, other)['lan_role'] == 'guest'
    assert p.stored_profile(base, other)['play_mode'] == 'split'
    assert stat.S_IMODE(es.CONFIG.stat().st_mode) == 0o640
    assert es.CONFIG.read_bytes().startswith(untouched)
    before = es.CONFIG.read_bytes()
    with patch('partydeck_couch.subprocess.run'):
        app.model.save()
    assert es.CONFIG.read_bytes() == before and not es.read(rom)[1]
    assert p.stored_profile(base, rom)['play_mode'] == 'split'
    # One private code for every LAN game, with no bulk profile edits or
    # code in batocera.conf. Keep the original local codes for later use.
    p.save_profile(base, other, p.defaults(other) | dict(lan_pairing='code', lan_code='othercode123'))
    with patch.object(ui, 'discover_outputs', return_value=[]), patch.object(ui, 'discover_gpus', return_value=[]):
        app.open_desktop()
    app.desktop_row = ui.DESKTOP_TITLES.index(ui.GLOBAL_CODE)
    app.action('ok')
    assert app.keyboard['value'] == ''
    app.keyboard['value'] = 'too-short'
    app.action('save')
    assert app.keyboard and not ui.lan.global_code(base)
    app.keyboard['value'] = ' TestCode1234 '
    app.action('save')
    assert not app.keyboard and ui.lan.global_code(base) == 'testcode1234'
    assert stat.S_IMODE((base/'lan-code').stat().st_mode) == 0o600
    for language in ('fr', 'en'):
        set_language(language)
        with patch.object(app, 'text', wraps=app.text) as render:
            app.draw()
            assert 'testcode1234' not in str(render.call_args_list)
    app.action('back')
    assert not app.model.dirty() and app.model.data['lan_pairing'] == 'code'
    for game in (rom, other):
        ready = p.read_profile(base, game)
        assert ready['lan_pairing'] == 'code' and ready['lan_code'] == 'testcode1234'
        assert ready['_global_pairing'] and ready['play_mode'] == 'lan'
    app.row = 1
    for role in ('host', 'guest'):
        app.action('right')
        assert app.model.data['lan_role'] == role
        assert app.model.data['lan_code'] == ''
    with patch('partydeck_couch.subprocess.run'):
        app.model.save()
    assert es.CONFIG.read_bytes() == before
    assert p.stored_profile(base, rom)['lan_pairing'] == 'auto'
    assert p.stored_profile(base, rom)['lan_code'] == ''
    assert p.stored_profile(base, other)['lan_code'] == 'othercode123'
    # Explicit ES choices still win. The shared code cannot leak into Split.
    es.write({'lan_pairing':'auto'}, other)
    assert p.read_profile(base, other)['lan_pairing'] == 'auto'
    assert p.read_profile(base, other)['lan_code'] == 'othercode123'
    es.write({'play_mode':'split'}, rom)
    assert p.read_profile(base, rom)['lan_pairing'] == 'auto'
    assert p.read_profile(base, rom)['lan_code'] == ''
    es.write({'play_mode':None}, rom)
    es.write({'lan_pairing':None}, other)
    assert es.CONFIG.read_bytes() == before
    app.row = next(i for i, row in enumerate(app.current_fields()) if row[0] == 'lan_code')
    with patch.object(ui, 'discover_outputs', return_value=[]), patch.object(ui, 'discover_gpus', return_value=[]):
        app.action('ok')
    assert app.desktop_open and ui.DESKTOP_TITLES[app.desktop_row] == ui.GLOBAL_CODE
    app.action('ok')
    assert app.keyboard['value'] == 'testcode1234'
    app.keyboard['value'] = ''
    app.action('back')
    assert ui.lan.global_code(base) == 'testcode1234'
    app.action('ok')
    app.keyboard['value'] = ''
    app.action('save')
    app.action('back')
    assert not app.model.dirty() and app.model.data['lan_pairing'] == 'auto'
    assert not ui.lan.global_code(base) and es.CONFIG.read_bytes() == before
    assert p.read_profile(base, other)['lan_code'] == 'othercode123'
    assert p.read_profile(base, other)['lan_pairing'] == 'code'
    # Game values take precedence independently, including 0 and detect.
    with es.CONFIG.open('a') as out:
        out.write('windows-party.party_players=4\nwindows-party.party_input=clavier-j1\n'
                  'windows-party.party_configure_before_launch=1\nwindows-party.party_lan_pairing=code\n')
        for key, value in dict(play_mode='split', players='detect', input='detect', keyboard_player='0',
                               configure_before_launch='0', split='vertical', lan_players='3',
                               lan_role='host', lan_start='early', lan_pairing='detect',
                               lan_code='abcd1234abcd', lan_address='192.168.1.40', adapter='standard').items():
            out.write(prefix + key + '=' + value + '\n')
    app.model.select(rom)
    settings = p.read_profile(base, rom)
    assert all(settings[k] == app.model.data[k] for k in es.OPTIONS)
    assert settings['input'] == settings['players'] == settings['lan_pairing'] == 'auto'
    assert settings['play_mode'] == 'split' and not settings['keyboard_player']
    assert settings['lan_start'] == 'early' and settings['adapter'] == 'sm64coopdx'
    assert settings['lan_address'] == settings['lan_code'] == ''
    with patch.object(p,'edit_profile') as editor, patch.object(p.os,'execv') as launch:
        p.launch_profile(base, rom)
        assert launch.call_args.args[1][-3:] == ['auto','vertical','auto']
        editor.assert_not_called()
        editor.return_value = False
        p.launch_profile(base, other)
        editor.assert_called_once_with(base, other)
    # A change in the configurator updates only this game's ES settings.
    app.row = app.tab = 0
    app.action('right')
    assert app.model.data['play_mode'] == 'lan'
    app.action('down')
    app.action('right')
    assert app.model.data['lan_role'] == 'guest'
    prior = p.profile_path(base,rom).read_bytes(), es.CONFIG.read_bytes()
    with patch('partydeck_couch.subprocess.run', side_effect=subprocess.CalledProcessError(1,'ajouter')):
        try:
            app.model.save()
            raise AssertionError('failed registration')
        except subprocess.CalledProcessError:
            pass
    assert prior == (p.profile_path(base,rom).read_bytes(), es.CONFIG.read_bytes())
    with patch('partydeck_couch.subprocess.run'):
        app.model.save()
    assert es.read(rom)[1]['play_mode'] == 'lan'
    assert es.read(rom)[1]['lan_role'] == 'guest'
    assert es.read(rom)[1]['keyboard_player'] is False
    assert es.read(other)[1] == {}
    es.write({'play_mode':'split', 'lan_role':'host'})
    assert p.read_profile(base, rom)['play_mode'] == 'lan'
    assert p.read_profile(base, other)['play_mode'] == 'split'
    es.write({'play_mode': None, 'lan_role': None}, rom)
    assert p.read_profile(base, rom)['play_mode'] == 'split'
    es.write({'play_mode': None, 'lan_role': None})
    assert p.read_profile(base, rom)['play_mode'] == p.stored_profile(base, rom)['play_mode']
    # Old ES system and game values cannot override the local profile.
    with es.CONFIG.open('a') as out:
        out.write('windows-party.party_lan_address=invalid\nwindows-party.party_lan_code=oldcode12345\n'
                  'windows-party.party_adapter=standard\n')
    es.write({'play_mode':'lan', 'lan_role':'guest', 'lan_pairing':'code'}, rom)
    app.model.select(rom)
    assert app.model.data['lan_address'] == app.model.data['lan_code'] == ''
    assert app.model.data['adapter'] == 'sm64coopdx'
    assert {'lan_address', 'lan_code', 'adapter'} <= {row[0] for row in app.current_fields()}
    for scope in es.read(rom):
        assert not scope.keys() & {'lan_address', 'lan_code', 'adapter'}
    before = es.CONFIG.read_bytes()
    coop = importlib.import_module('partydeck-batocera-coop')
    def register(argv, **kwargs):
        assert argv[1] == 'ajouter'
        with patch.object(coop, 'PARTY_ROMS', base/'games'), patch.object(
                sys, 'argv', ['coop', 'prepare-party', 'app', str(base), 'ports', *argv[2:]]):
            assert coop.main() == 0
    app.model.data.update(lan_address='192.168.1.42', lan_code='localcode123')
    with patch('partydeck_couch.subprocess.run', side_effect=register):
        app.model.save()
    assert (base/'games'/p.party_entry_name(rom)).is_file()
    assert p.read_profile(base, rom)['lan_address'] == '192.168.1.42'
    assert es.CONFIG.read_bytes() == before
    app.model.select(rom)
    assert app.model.data['lan_code'] == p.read_profile(base, rom)['lan_code'] == 'localcode123'
    app.model.data['lan_address'] = ''
    with patch('partydeck_couch.subprocess.run'):
        app.model.save()
    assert es.CONFIG.read_bytes() == before
    assert app.model.data['lan_address'] == p.read_profile(base, rom)['lan_address'] == ''
    # The legacy editor must leave inherited settings untouched on save.
    es.CONFIG.write_text('windows-party.party_players=3\nwindows-party.party_split=vertical\n')
    result = subprocess.CompletedProcess([], 0, '3\x1fvertical\x1fclavier-j2\x1fFALSE\n')
    with patch.object(p, 'yad', return_value=result):
        assert p.edit_profile_legacy(base, other)
    assert es.read(other)[1] == {'input': 'clavier-j2'}
    assert p.stored_profile(base, other)['players'] == 'auto'
    app.pg.quit()

    # Local profile changes never alter ES, even when old keys are present.
    es.CONFIG.write_bytes(untouched + b'windows-party.party_play_mode=lan\n'
                          b'windows-party.party_adapter=sm64coopdx\n')
    with es.CONFIG.open('a') as out:
        out.write(es.prefix(other) + 'adapter=standard\n')
    assert p.read_profile(base, other).get('adapter', 'standard') == 'standard'
    before = es.CONFIG.read_bytes()
    for game in COMMON:
        p.save_profile(base, other, p.defaults(other))
        model = ui.Model(base, other)
        model.data['adapter'] = game.adapter
        with patch('partydeck_couch.subprocess.run'):
            model.save()
        assert es.CONFIG.read_bytes() == before
        es.CONFIG.write_bytes(before + b'windows-party.party_lan_players=4\n')
        model.select(other)
        effective = p.read_profile(base, other)
        es.CONFIG.write_bytes(before)
        assert model.data['adapter'] == effective['adapter'] == game.adapter
        assert model.data[game.id] == effective[game.id]
        assert effective['lan_players'] in ui.lan.local_counts(game.adapter)
        assert effective['play_mode'] == 'lan'
        if game.adapter == 'black-ops-3':
            assert not effective['keyboard_player']
        if game.adapter == 'fable3-coop':
            assert effective['lan_players'] == '1'
    assert p.read_profile(base, rom)['adapter'] == 'sm64coopdx'
    for changes in ({'play_mode':'invalid'}, {'lan_code':'localcode123'}, {'lan_address':'192.168.1.41'},
                    {'adapter':'standard'}, {'foreign':'1'}):
        try:
            es.write(changes, other)
            raise AssertionError(changes)
        except ValueError:
            pass
    assert es.CONFIG.read_bytes() == before
    linked = es.CONFIG.with_suffix('.linked')
    linked.symlink_to(es.CONFIG)
    with patch.object(es, 'CONFIG', linked):
        try:
            es.write({'play_mode':'lan'})
            raise AssertionError('symlink')
        except ValueError:
            pass
    assert es.CONFIG.read_bytes() == before
    # A user can correct an incompatible global choice for just this game.
    es.write({'play_mode': 'online'})
    model = ui.Model(base, rom)
    assert model.data['play_mode'] == 'online'
    model.data['play_mode'] = 'split'
    with patch('partydeck_couch.subprocess.run'):
        model.save()
    assert p.read_profile(base, rom)['play_mode'] == 'split'
    assert es.read()[0]['play_mode'] == 'online'
    assert es.read(rom)[1]['play_mode'] == 'split'
print('ES: system/game inheritance, UI, native launch, rollback and all catalogue profiles verified.')
