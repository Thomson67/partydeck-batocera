"""Exercise controller actions, modal text entry, persistence and SDL rendering."""
import os
os.environ['PARTYDECK_LANGUAGE'] = 'fr'  # Existing French UI contract checks.
import copy
import json
os.environ['SDL_VIDEODRIVER'] = 'dummy'
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from partydeck_couch import camera_distance_step
from partydeck_couch import App, DESKTOP_TITLES, D2R_RESTORE_DISPLAY, KEYS, Pads, get, put, fields, configure
from partydeck_profiles import defaults, save_profile, read_profile
from partydeck_borderlands2 import BL2_PORTRAIT_AUTO, validate as validate_willow

assert [camera_distance_step(185, 'right', t) for t in (0, 0.8, 1.5, 2.5)] == [190, 195, 210, 235]
assert camera_distance_step(187, 'left', 0) == 185
assert camera_distance_step(187, 'right', 0) == 190
assert camera_distance_step(880, 'right', 3) == 900
assert camera_distance_step(120, 'left', 3) == 100

with tempfile.TemporaryDirectory() as directory:
    base = Path(directory)
    for name in ('Mon jeu Windows', 'Super Mario 64 Coop Deluxe'):
        rom = base / (name+'.wsquashfs')
        rom.touch()
        save_profile(base, rom, defaults(rom))
    app = App(base, windowed=True)
    app.single = False
    with patch('partydeck_couch.default_dir', return_value=base/'backups'):
        app.open_desktop()
        app.desktop_row = DESKTOP_TITLES.index('Sauvegardes PartyDeck')
        app.action('ok')
        app.draw()
        assert app.running and app.backup_rows == [None]
        app.action('back')
        archive = base/'backups'/'test.zip'
        archive.parent.mkdir()
        archive.touch()
        app.action('ok')
        app.action('down')
        app.action('ok')
        app.draw()
        assert app.running and app.backup_confirm and app.storage_future is None
        app.action('back')
        app.action('back')
        app.action('back')
        assert app.running and not app.desktop_open
    assert not app.model.dirty()
    app.action('right')
    assert app.model.data['play_mode'] == 'split'
    app.action('ok')
    assert app.model.data['play_mode'] == 'lan' and app.model.data['lan_players'] == 'auto'
    assert app.model.data['lan_pairing'] == 'auto' and not app.model.data['lan_code']
    assert 'lan_code' not in [r[0] for r in app.current_fields()]
    app.row = next(i for i, row in enumerate(app.current_fields()) if row[0] == 'lan_players')
    app.draw()
    app.action('right')
    assert app.model.data['lan_players'] == '1'
    app.action('left')
    assert app.model.data['lan_players'] == 'auto'
    assert 'split' in [r[0] for r in app.current_fields()]
    app.row = 2
    app.draw()
    app.action('ok')
    assert app.model.data['lan_pairing'] == 'code' and app.current_fields()[3][0] == 'lan_code'
    manual = app.model.data['lan_code']
    assert len(manual) == 12
    app.action('ok')
    assert app.model.data['lan_pairing'] == 'auto' and app.model.data['lan_code'] == manual
    app.row = 1
    app.action('ok')
    assert app.model.data['lan_role'] == 'guest' and app.current_fields()[3][0] == 'lan_address'
    app.draw()
    app.action('ok')
    app.row = 0
    app.draw()
    app.action('left')
    app.action('down')
    app.action('ok')
    assert app.model.data['players'] == '1' and app.model.dirty()
    app.model.data['input'] = 'clavier-j2'
    app.row = 4
    app.action('ok')
    assert not app.model.data['keyboard_player'] and app.model.data['input'] == 'auto'
    app.row = 3
    app.action('right')
    assert app.model.data['input'] == 'auto'
    assert app.available_tabs() == (0,)
    app.row = next(i for i,(key,_,_) in enumerate(app.current_fields()) if key=='adapter')
    app.model.data['adapter'] = 'ocarina-story-coop'
    assert app.available_tabs() == (0,1,2,4,3)
    app.action('next')
    app.action('down')  # Room ID
    app.action('ok')
    assert app.keyboard is not None
    app.keyboard['value'] = ''
    for letter in 'test-room':
        r, c = next((r, row.index(letter)) for r, row in enumerate(KEYS) if letter in row)
        app.keyboard.update(row=r, col=c)
        app.action('ok')
    app.action('save')
    assert app.model.data['ocarina-story-coop']['room'] == 'test-room'
    app.action('ok')
    app.keyboard['value'] = 'cancelled'
    app.action('back')
    assert app.model.data['ocarina-story-coop']['room'] == 'test-room'
    # Every field is reachable and every tab is renderable with no desktop dialog.
    for i in range(4):
        app.tab = i
        app.draw()
    app.tab = 3
    keys = [field[0] for field in app.current_fields()]
    assert keys[keys.index('ocarina-story-coop.vertical_hud_mode') + 1] == 'ocarina-story-coop.graphics.music_j1_only'
    app.row = keys.index('ocarina-story-coop.graphics.volumes.Master')
    # Sliders start from the common mix, clamp at both ends, and reset to JSON.
    assert app.volume('ocarina-story-coop.graphics.volumes.Master') == 40
    for _ in range(3):
        app.action('right')
    assert app.keyboard is None
    assert get(app.model.data, 'ocarina-story-coop.graphics.volumes.Master') == 55
    for _ in range(30):
        app.action('right')
    assert get(app.model.data, 'ocarina-story-coop.graphics.volumes.Master') == 100
    for _ in range(30):
        app.action('left')
    assert get(app.model.data, 'ocarina-story-coop.graphics.volumes.Master') == 0
    app.action('ok')
    assert get(app.model.data, 'ocarina-story-coop.graphics.volumes.Master') == ''
    for _ in range(3):
        app.action('right')
    app.action('back')  # Library
    app.action('down')  # Dirty switch confirmation
    assert app.modal
    app.action('back')  # Cancel switching
    assert app.model.data['players'] == '1'
    with patch('partydeck_couch.subprocess.run', return_value=Mock(returncode=0)):
        app.action('save')
    saved = read_profile(base, app.model.rom)
    assert saved['players'] == '1' and saved['ocarina-story-coop']['graphics']['volumes']['Master'] == 55
    assert not app.model.dirty()
    # Never write invalid profiles or lose the previous file after launcher failure.
    prior = copy.deepcopy(saved)
    app.model.data['players'] = '2'
    with patch('partydeck_couch.subprocess.run', side_effect=subprocess.CalledProcessError(
            1, 'test', stderr='Erreur : Une session Windows Party est déjà en cours.\n')):
        assert not app.save()
    assert app.notice=='Enregistrement impossible : Erreur : Une session Windows Party est déjà en cours.'
    assert read_profile(base, app.model.rom) == prior
    app.model.select(app.model.rom)
    # Directory browser chooses ROMs without a desktop file picker.
    app.browse(base)
    app.row = app.browser_rows.index(base/'Super Mario 64 Coop Deluxe.wsquashfs')
    app.action('ok')
    assert app.model.rom.name.startswith('Super Mario') and app.browser is None
    # Fake standardized SDL controller: held buttons trigger once; hat navigation repeats.
    fake = Mock()
    fake.get_name.return_value = 'DualSense Wireless Controller'
    fake.get_guid.return_value = '0'*32
    buttons = {0}
    fake.get_button.side_effect = lambda n: n in buttons
    fake.get_axis.return_value = 0
    with patch.object(app.pg.joystick, 'get_count', return_value=1), \
         patch.object(app.pg.joystick, 'Joystick', return_value=fake), \
         patch.object(app.pads.controllers, 'is_controller', return_value=True), \
         patch.object(app.pads.controllers, 'Controller', return_value=fake):
        app.pads.refresh()
    fake.attached.return_value = False
    assert app.pads.poll() == []
    fake.get_button.assert_not_called()
    fake.attached.return_value = True
    app.pads.family = 'xbox'
    assert app.pads.poll() == ['ok']
    assert app.pads.family == 'ps'
    fake.get_name.assert_called_once()
    assert app.pads.poll() == []
    buttons.clear()
    app.pads.poll()
    buttons.add(12)
    assert app.pads.poll() == ['down']
    app.pads.timers['down'] = 0
    assert app.pads.poll() == ['down']
    # A click, not a held stick, toggles the current game's guide.
    buttons.clear()
    app.pads.poll()
    buttons.add(app.pg.CONTROLLER_BUTTON_RIGHTSTICK)
    original = copy.deepcopy(app.model.data)
    for visible in (True, False):
        actions = app.pads.poll()
        assert actions == ['guide']
        app.action(actions[0])
        assert (app.guide is not None) == visible
        app.pads.timers['guide'] = 0
        assert app.pads.poll() == []
        buttons.clear()
        assert app.pads.poll() == []
        buttons.add(app.pg.CONTROLLER_BUTTON_RIGHTSTICK)
    assert app.model.data == original
    buttons.update([5, 6])
    assert app.pads.poll() == ['quit']
    buttons.clear()
    app.pads.poll()
    # ES fallback reads hat/button indices instead of assuming model-specific numbers.
    fake.get_hat.return_value = (1, 0)
    app.pads.devices = [('es', fake, {'right':dict(type='hat',id='0',value='2')}, 'xbox')]
    app.pads.previous.clear()
    assert app.pads.poll() == ['right']
    assert app.pads.family == 'xbox'
    fake.get_hat.return_value = (0, 0)
    app.pads.devices = [('es', fake, {'r3':dict(type='button', id='17', value='1')}, 'xbox')]
    buttons.add(8)
    assert app.pads.poll() == []
    buttons.add(17)
    assert app.pads.poll() == ['guide']
    assert app.pads.poll() == []
    buttons.clear()
    app.pads.poll()
    app.edit('Room ID', 'windows-party', lambda value: None)
    app.action('guide')
    assert app.guide is None and app.keyboard['value'] == 'windows-party'
    app.draw()
    app.action('back')
    # Invalid profiles cannot trigger a launch. A valid launch exits SDL first.
    app.running = True
    app.model.data['players'] = 'invalid'
    app.launch()
    assert app.running and not app.launch_requested
    assert app.help_context() == 'storage-error' and 'Profil Windows Party invalide' in app.launch_error
    app.action('ok')
    assert app.launch_error is None
    app.model.data['players'] = '2'
    app.pads.devices = []
    app.pane = 'settings'
    app.row = len(fields(app.tab))
    app.pg.event.post(app.pg.event.Event(app.pg.KEYDOWN, key=app.pg.K_RETURN))
    with patch('partydeck_couch.subprocess.run', return_value=Mock(returncode=0)):
        assert app.run()
    assert app.launch_requested and not app.pg.display.get_init()
    with patch('partydeck_couch.App', return_value=app), patch.object(app, 'run', return_value=True), patch.object(app.library_pool, 'submit'), patch('partydeck_couch.os.execv') as execute:
        configure(base)
        assert execute.call_args.args[1][1:3] == ['party', str(app.model.rom)]
        assert 'profil' not in execute.call_args.args[1]
with tempfile.TemporaryDirectory() as directory:
    base = Path(directory)
    rom = base / 'Borderlands 2.wsquashfs'
    rom.touch()
    assert validate_willow(BL2_PORTRAIT_AUTO | {'weapon_fov_offset': 10})['portrait_mode'] == 'auto'
    assert validate_willow(BL2_PORTRAIT_AUTO)['portrait_mode'] == 'custom'  # a pre-selector manual offset of zero
    migrated = validate_willow({'hud_scale': 140})
    assert migrated['portrait_mode'] == 'custom'
    assert (migrated['hud_scale'], migrated['weapon_size'], migrated['weapon_left']) == (140, 100, 2)
    screenshot = dict(horizontal_fov=80, horizontal_hud_scale=120, horizontal_hud_spread=75, horizontal_menu_scale=104)
    assert validate_willow(screenshot)['horizontal_mode'] == 'auto'
    assert validate_willow({})['horizontal_mode'] == 'auto'
    old = validate_willow({'horizontal_fov': 80})
    assert (old['horizontal_mode'], old['horizontal_hud_scale'], old['horizontal_hud_spread']) == ('auto', 80, 50)
    old = validate_willow({'horizontal_hud_scale': 150})
    assert (old['horizontal_mode'], old['horizontal_hud_scale'], old['horizontal_hud_spread']) == ('custom', 150, 50)
    for invalid in ({'portrait_mode': 'unknown'}, {'horizontal_mode': 'unknown'}, {'weapon_down': 11}):
        try:
            validate_willow(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError(invalid)
    app = App(base, rom, windowed=True)
    app.tab, app.pane = 1, 'settings'
    mode_row = next(i for i, (key, _, _) in enumerate(app.current_fields()) if key == 'borderlands2.portrait_mode')
    assert len(app.current_fields()) == mode_row + 1
    app.row = mode_row
    app.action('right')
    assert app.model.data['borderlands2']['portrait_mode'] == 'custom'
    assert len(app.current_fields()) == mode_row + 8
    down_row = next(row for row in app.current_fields() if row[0] == 'borderlands2.weapon_down')
    assert down_row[2] == list(range(11))
    app.row = mode_row + 1
    app.action('right')
    app.row = mode_row
    for mode in ('game', 'auto', 'custom'):
        app.action('right')
        assert app.model.data['borderlands2']['portrait_mode'] == mode
        assert len(app.current_fields()) == mode_row + (8 if mode == 'custom' else 1)
    with patch('partydeck_couch.subprocess.run', return_value=Mock(returncode=0)):
        app.action('save')
    saved = read_profile(base, rom)['borderlands2']
    assert saved['portrait_mode'] == 'custom' and saved['world_fov'] == 115
    app.row = next(i for i, row in enumerate(app.current_fields()) if row[0] == 'borderlands2.horizontal_mode')
    horizontal_row = app.row
    for step, mode in enumerate(('custom', 'game', 'auto', 'custom')):
        app.action('right')
        assert app.model.data['borderlands2']['horizontal_mode'] == mode
        visible = {key for key, _, _ in app.current_fields()}
        assert all((f'borderlands2.{key}' in visible) == (mode == 'custom') for key in screenshot)
        assert 'borderlands2.world_fov' in visible
        if step == 0:
            assert app.model.data['borderlands2']['horizontal_hud_scale'] == 120
            app.row = next(i for i, row in enumerate(app.current_fields()) if row[0] == 'borderlands2.horizontal_hud_scale')
            app.action('right')
            app.row = horizontal_row
        assert app.model.data['borderlands2']['horizontal_hud_scale'] == 125
    with patch('partydeck_couch.subprocess.run', return_value=Mock(returncode=0)):
        app.action('save')
    saved = read_profile(base, rom)['borderlands2']
    assert (saved['horizontal_mode'], saved['horizontal_hud_scale'], saved['portrait_mode']) == ('custom', 125, 'custom')
    app.pg.quit()

with tempfile.TemporaryDirectory() as directory:
    base = Path(directory)
    rom = base / 'Diablo II Resurrected.wsquashfs'
    rom.touch()
    app = App(base, rom, windowed=True)
    app.pane = 'settings'
    def display_rows(tab):
        app.tab, app.row = tab, 0
        app.draw()
        return [get(app.model.data, key) for key, _, choices in app.current_fields() if choices]
    assert display_rows(3) == ['auto', 'on', 'medium', 'full']
    assert display_rows(2) == ['640x480', 3, 'right']
    for players, split in (('1', 'horizontal'), ('2', 'vertical'), ('3', 'horizontal'), ('4', 'horizontal')):
        app.model.data.update(players=players, split=split)
        assert display_rows(2) == ['keep', 0, 'keep']
        assert display_rows(3) == ['auto', 'keep', 'keep']
    app.model.data.update(players='2', split='horizontal')
    assert display_rows(3) == ['auto', 'on', 'medium', 'full']
    assert display_rows(2) == ['640x480', 3, 'right']
    app.row = 1
    app.action('right')
    assert display_rows(2)[1] == 4
    app.model.data.update(play_mode='lan', players='2', lan_players='1')
    assert display_rows(2) == ['keep', 0, 'keep']
    assert display_rows(3) == ['auto', 'keep', 'keep']
    app.model.data.update(lan_players='2', split='vertical')
    assert display_rows(2) == ['keep', 0, 'keep']
    app.model.data.update(split='horizontal')
    assert display_rows(3) == ['auto', 'on', 'medium', 'full']
    assert display_rows(2) == ['640x480', 4, 'right']
    app.action('right')
    with patch('partydeck_couch.subprocess.run', return_value=Mock(returncode=0)):
        app.action('save')
    saved = read_profile(base, rom)['d2rloader']
    assert saved['horizontal']['legacy_resolution'] == '800x600' and saved['legacy_resolution'] == 'keep'
    assert saved['horizontal']['fine_zoom'] == 4 and saved['fine_zoom'] == 0
    app.pg.quit()

with tempfile.TemporaryDirectory() as directory:
    base = Path(directory)
    rom = base / 'Diablo II Resurrected.wsquashfs'
    rom.touch()
    profile = defaults(rom)
    profile.update(players='2', split='vertical')
    profile['d2rloader'].update(automatic=False, music_j1_only=False, text_scale=130, panelScale=110)
    save_profile(base, rom, profile)
    app = App(base, rom, windowed=True)
    app.tab, app.pane = 3, 'settings'
    assert [key for key, _, _ in app.current_fields()] == [
        'd2rloader.hud_mode', 'd2rloader.large_font', 'd2rloader.chat_font',
    ]
    app.model.data['split'] = 'horizontal'
    assert 'd2rloader.ultrawide_hud' in {key for key, _, _ in app.current_fields()}
    app.model.data['d2rloader']['hud_mode'] = 'custom'
    assert 'd2rloader.text_scale' in {key for key, _, _ in app.current_fields()}
    app.model.data = copy.deepcopy(app.model.saved)
    app.tab, app.pane = 2, 'settings'
    app.row = next(index for index, (key, _, _) in enumerate(app.current_fields())
                   if key == D2R_RESTORE_DISPLAY)
    app.draw()
    app.action('left')
    assert not app.model.dirty()
    app.action('ok')
    assert app.model.dirty()
    assert read_profile(base, rom) == profile
    with patch('partydeck_couch.subprocess.run', return_value=Mock(returncode=0)):
        app.action('save')
    saved = read_profile(base, rom)
    assert saved['players'] == '2' and saved['split'] == 'vertical'
    reset = saved['d2rloader']
    assert reset['hud_mode'] == 'stock' and reset['text_scale'] == 100 and reset['panelScale'] == 100
    assert 'horizontal_ultrawide' not in reset and not reset['automatic'] and not reset['music_j1_only']
    assert len(reset['display_reset']) == 32
    app.pg.quit()

print('Interface : navigation, clavier virtuel, volumes, annulation, sauvegarde, navigateur et mappings vérifiés.')

# Joining a single host needs no input. Ambiguous games use the same keyboard
# and controller navigation as the configurator, including cancellation.
import pygame as pg
import partydeck_lan as lan
with patch.dict(os.environ, DISPLAY=':0'):
    settings = lan.DEFAULTS | dict(play_mode='lan', lan_role='guest')
    with lan.waiting(settings, lan.waiting_message(settings)) as pump:
        options = {('192.168.1.141',39754):b'a', ('192.168.1.138',39754):b'b'}
        for key in (pg.K_RIGHT, pg.K_RETURN):
            pg.event.post(pg.event.Event(pg.KEYDOWN, key=key))
        assert lan.choose_host(options, pump) == ('192.168.1.141',39754)
        pg.event.post(pg.event.Event(pg.KEYDOWN, key=pg.K_ESCAPE))
        try:
            lan.choose_host(options, pump)
            raise AssertionError('cancel ignored')
        except lan.Cancelled:
            pass
