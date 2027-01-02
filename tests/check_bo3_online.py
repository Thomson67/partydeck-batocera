"""Synthetic BOIII browser, UI and private launch. Never contact an external host."""
from contextlib import ExitStack, nullcontext
from dataclasses import replace
from io import BytesIO
import json
import os
from pathlib import Path
import queue
import socket
import struct
import sys
import tempfile
import threading
import time
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
os.environ['SDL_VIDEODRIVER'] = os.environ['SDL_AUDIODRIVER'] = 'dummy'
import partydeck_bo3 as bo3
import partydeck_bo3_online as ezz
import partydeck_couch as couch
import partydeck_fh2 as fh2
import partydeck_online as hub
import partydeck_profiles as profiles
import partydeck_umu as umu
import partydeck_managed_mods as mods
import partydeck_voice as voice
import partydeck_voice_audio as audio
import partydeck_voice_panel as panel

ADDR = '93.184.216.34:27017'
OTHER = '93.184.216.34:27018'
CODE = '18446744073709486079'
GROUP = 'pd:' + 'f'*32
LIST = ezz.PREFIX + b'getserversResponse\\'
SERVER = socket.inet_aton('93.184.216.34') + struct.pack('!H', 27017) + b'\\'
check = TestCase()


def packet(nonce='abc', mode=0, locked=1):
    return ezz.PREFIX + ('infoResponse\n\\challenge\\%s\\gamename\\T7\\hostname\\^2Soirée'
                         '\\protocol\\8\\sub_protocol\\1\\mapname\\zm_temple\\playmode\\%d'
                         '\\clients\\5\\bots\\3\\sv_maxclients\\8\\isPrivate\\%d'
                         '\\modName\\Workshop\\gametype\\zclassic' % (nonce, mode, locked)).encode()


def protocol():
    assert ezz.listings(LIST + SERVER + b'EOT') == [ADDR]
    assert ezz.listings(LIST + b'EOT') == []
    assert ezz.listings(LIST + SERVER[:-2]) is None
    assert ezz.listings(b'other') is None
    assert ezz.listings(LIST + socket.inet_aton('127.0.0.1') + SERVER[4:]) == []
    for bad in ('127.0.0.1:42', '::1', '224.0.0.1:80', '10.0.0.1:301', ADDR + ';quit', ADDR + '\n',
                '192.168.1.1:80', '93.184.216.34:0', '93.184.216.34:65536', '', 'host'):
        check.assertRaises(ValueError, ezz.address, bad)
    for mode, expected in enumerate(('zm', 'mp', 'cp', 'other')):
        info = ezz.status(packet(mode=mode), 'abc', 36)
        assert info.mode == expected and info.room_name == 'Soirée'
        assert (info.players, info.bots, info.capacity, info.ms) == (2, 3, 8, 36)
        assert info.locked and info.mod == 'Workshop'
    assert ezz.status(packet(), 'xyz', 12) is None
    assert ezz.join_action(None) == 'connect'
    for mode in (0,1,2):
        for locked, verb in ((1,'locked'), (0,'connect')):
            data = packet(mode=mode, locked=locked)
            assert ezz.join_action(ezz.status(data, 'abc', 36)) == verb
            info = ezz.status(data + b'\\dedicated\\1', 'abc', 36)
            for players in (0, 1, 2):
                action = ezz.join_action(replace(info,players=players))
                suffix = ('-zm' if players else '-zm-wait') if mode == 0 else ''
                assert action == verb + suffix
                with patch.dict(os.environ, {ezz.REQUEST: 'digest/'+action+'/'+ADDR}):
                    assert ezz.request('digest') == (action, ADDR)
                check.assertRaises(ValueError, ezz.selection, action, ADDR+';quit')
    check.assertRaises(ValueError, ezz.selection, 'owner-zm-wait', ADDR)
    assert ezz.map_label('zm_temple') == 'Shangri-La'
    assert ezz.map_label('zm_custom_2025') == 'zm_custom_2025'
    assert ezz.status(packet() + b'\\clients\\1', 'abc', 10) is None
    assert ezz.status(packet().replace(b'zm_temple', b''), 'abc', 10) is None
    assert ezz.status(packet().replace(b'zm_temple', b'core_frontend'), 'abc', 10) is None
    for old, new in ((b'protocol\\8', b'protocol\\7'), (b'bots\\3', b'bots\\6'),
                     (b'sub_protocol\\1', b'sub_protocol\\3'), (b'T7', b'different')):
        assert ezz.status(packet().replace(old, new), 'abc', 10) is None
    with patch.dict(os.environ, {ezz.REQUEST: 'digest/connect/'+ADDR+';quit'}):
        check.assertRaises(ValueError, ezz.request, 'digest')
        assert ezz.request('another') is None
    with patch.object(ezz.socket, 'socket') as create, patch.object(ezz.socket, 'gethostbyname', return_value='93.184.216.34'):
        sock = create.return_value
        sock.recv.side_effect = [LIST + SERVER, LIST + SERVER + b'EOT', OSError(), OSError()]
        with patch.object(ezz.select, 'select', side_effect=lambda sockets, *a: (list(sockets), [], [])):
            assert ezz.directory(threading.Event()) == (True, [ADDR])
        assert sock.send.call_count == 2 and sock.send.call_args.args == (ezz.LIST,)
        wire = sock.__enter__.return_value
        def receive(_):
            query, target = wire.sendto.call_args.args
            assert query.startswith(ezz.PREFIX + b'getInfo ') and target == ('93.184.216.34', 27017)
            return packet(query.split()[-1].decode()), target
        wire.recvfrom.side_effect = receive
        pending = queue.SimpleQueue()
        with patch.object(ezz, 'directory', return_value=(True, [ADDR])), \
                patch.object(ezz.select, 'select', return_value=([wire], [], [])):
            assert ezz.browse(pending, threading.Event())
            assert pending.get_nowait()[0] == ADDR and wire.sendto.call_count == 1
    print('BO3 · Ezz T7 listings, metadata, challenge and endpoints OK')


def internet_route():
    ticket = b'friendPresence 1 abc ' + CODE.encode() + b' abcdef1234567890 '
    reply = ezz.PREFIX + ticket + ADDR.encode()
    lobby = packet(mode=2, locked=0).replace(b'zm_temple', b'core_frontend')
    lobby += b'\\dedicated\\0\\lobby\\party\\xuid\\FFFFFFFFFFFEFFFF'
    with patch.object(ezz.socket, 'socket') as create, \
            patch.object(ezz.socket, 'gethostbyname', return_value='93.184.216.35'), \
            patch.object(ezz.secrets, 'token_hex', return_value='abc'):
        sock = create.return_value.__enter__.return_value
        sock.recv.side_effect = [reply, lobby]
        assert ezz.public_route(CODE) == (ADDR,'cp')
        assert [c.args[0] for c in sock.send.call_args_list] == [
            ezz.PREFIX + b'friendLookup 1 abc ' + CODE.encode(), ezz.PREFIX + b'getInfo abc']
        assert [c.args[0] for c in sock.connect.call_args_list] == [
            ('93.184.216.35', 20810), ('93.184.216.34', 27017)]
        for value, name in [(0,'zm'), (1,'mp'), (3,'other')]:
            sock.recv.side_effect = [reply, lobby.replace(b'playmode\\2', b'playmode\\%d' % value)]
            assert ezz.public_route(CODE) == (ADDR, name)
        for bad in [TimeoutError(), reply.replace(b'1 abc ', b'1 wrong '), reply.replace(CODE.encode(), b'123'),
                    reply.replace(b'friendPresence', b'friendOffline'), reply + b' extra',
                    *(ezz.PREFIX + ticket + v for v in [b'192.168.1.2:27017', b'127.0.0.1:27017', b'10.0.0.7:27017',
                                                       b'93.184.216.34:80', b'93.184.216.34:27017;quit', b'\xff'])]:
            sock.recv.side_effect = [bad]
            assert ezz.public_route(CODE) is None
        for old, new in [(b'abc', b'wrong'), (b'party', b'game'), (b'FFFF', b'1234'),
                         (b'isPrivate\\0', b'isPrivate\\1'), (b'core_frontend', b'cp_prologue'),
                         (b'dedicated\\0', b'dedicated\\1'), (b'protocol\\8', b'protocol\\7')]:
            sock.recv.side_effect = [reply, lobby.replace(old, new)]
            assert ezz.public_route(CODE) is None
        sock.recv.side_effect = [reply, TimeoutError()]
        assert ezz.public_route(CODE) is None
    print('BO3 · Public Ezz presence, exact host and open party, no private route, native fallback OK')


def groups():
    template = ROOT/'plugins/BO3/partydeck_online.lua'
    for bad in (42, None, '123', '1'*21, CODE+';quit', '18446744073709551616', '0'+CODE):
        check.assertRaises(ValueError, ezz.friend_code, bad)
    check.assertRaises(ValueError, ezz.selection, 'friend', 'pd:'+CODE)
    check.assertRaises(ValueError, ezz.selection, 'friend', ADDR)
    check.assertRaises(ValueError, ezz.selection, 'host-quick', 'test')
    check.assertRaises(ValueError, ezz.selection, 'host-menu', 'a;b')
    for action, target in [('friend', GROUP), ('host-cp', 'Soirée'), ('host-menu', 'Test')]:
        with patch.dict(os.environ, {ezz.REQUEST: 'abc/'+action+'/'+target}):
            assert ezz.request('abc') == (action, target)
            script = ezz.ui_script(template, (action, target), friend=CODE)
            assert (CODE.encode() in script) == (action == 'friend') and target.encode() not in script
            assert (b'local socialId = "FFFFFFFFFFFEFFFF"' in script) == (action == 'friend')
            assert (b'local guestText = {' in script) == (action == 'friend')
            assert script.decode('utf-8')
    with patch.object(ezz.net, 'endpoint', return_value='example.workers.dev'), \
            patch.object(ezz.net, 'request') as api:
        api.return_value = {'parties': [{'id':GROUP[3:], 'name':'Soirée', 'mode':'cp', 'modded':False},
                                        {'id':ADDR,'name':'Bad','mode':'zm','modded':False}, None]}
        assert ezz.parties() == {GROUP:ezz.Party('Soirée','cp',False)}
        api.assert_called_once_with('example.workers.dev', '/v1/bo3')
        api.return_value = {'code': CODE}
        assert ezz.resolve_party(GROUP) == CODE
        api.assert_called_with('example.workers.dev', '/v1/bo3/join/'+GROUP[3:])
        api.side_effect = OSError('HTTP 404')
        check.assertRaises(ValueError, ezz.resolve_party, GROUP)
        api.reset_mock()
        api.side_effect = ezz.net.DirectoryPause(30)
        check.assertRaises(ValueError, ezz.resolve_party, GROUP)
        assert api.call_count == 1
        api.side_effect = [TimeoutError(), {'code':CODE}]
        with ExitStack() as cleanup, patch.dict(os.environ, {ezz.REQUEST:'abc/friend/'+GROUP}), \
                patch.object(ezz, 'public_route', return_value=(ADDR,'cp')) as route:
            assert ezz.prepare_guest(cleanup,'different') is None
            staged = ezz.prepare_guest(cleanup,'abc')
            route.assert_called_once_with(CODE)
            assert CODE not in str(staged) and CODE not in os.environ[ezz.REQUEST]
            with patch.object(ezz, 'GUEST_FILE', staged), patch.object(ezz.net, 'request',side_effect=AssertionError):
                assert ezz.guest_invitation(GROUP) == (CODE, (ADDR,'cp'))
                check.assertRaises(ValueError, ezz.guest_invitation, 'pd:'+'a'*32)
                for mode in ('mp','zm','cp','other'):
                    script = ezz.ui_script(template, ('friend', GROUP), friend=CODE, public_party=(ADDR,mode))
                    assert b'local publicParty = "' + ADDR.encode() + b'"' in script
                    assert b'local publicMode = "' + mode.encode() + b'"' in script
                check.assertRaises(ValueError, ezz.ui_script, template, ('friend', GROUP),
                                   friend=CODE, public_party=(ADDR,'bad'))
                staged.write_bytes((GROUP+'\n'+CODE+'\n192.168.1.5:27017\ncp').encode())
                check.assertRaises(ValueError, ezz.guest_invitation, GROUP)
        assert not staged.exists()
    with patch.object(ezz.socket, 'socket') as create, patch.object(ezz.secrets, 'token_hex', return_value='abc'):
        sock = create.return_value.__enter__.return_value
        for mode, name in enumerate(('zm','mp','cp','other')):
            raw = packet(mode=mode, locked=0).replace(b'zm_temple', b'core_frontend')
            raw += b'\\dedicated\\0\\lobby\\party\\xuid\\FFFFFFFFFFFEFFFF'
            sock.recv.return_value = raw
            row = ezz.local_party('Soirée')
            assert row == dict(code=CODE, name='Soirée', mode=name, modded=True, shareOnJoin=True)
            sock.connect.assert_called_with(('127.0.0.1', bo3.PORT))
            for old, new in [(b'party',b''),(b'party',b'game'),(b'abc',b'wrong'),(b'core_frontend',b'cp_prologue')]:
                sock.recv.return_value = raw.replace(old,new)
                assert ezz.local_party('Soirée') is None
    with patch.object(ezz, 'local_party', return_value=row) as local, \
            patch.object(ezz.net, 'endpoint', return_value='example.workers.dev'), \
            patch.object(ezz.net, 'request') as api, patch.object(ezz.time, 'monotonic',return_value=1) as now:
        publisher = ezz.Publisher('Soirée')
        publisher.tick()
        publisher.tick()
        api.assert_called_once_with(publisher.host, ezz.ROUTE, row, 'PUT', publisher.token)
        now.return_value = 121
        publisher.tick()
        assert api.call_count == 2
        local.return_value = None
        publisher.tick()
        api.assert_called_with(publisher.host, ezz.ROUTE, {'code':CODE}, 'DELETE', publisher.token)
        assert publisher.current is None
        local.return_value = row
        now.return_value = 144
        api.side_effect = ezz.net.DirectoryPause(800)
        publisher.tick()
        now.return_value = 900
        publisher.tick()
        assert api.call_count == 4
    for action in ['menu/', 'cp/', 'quick/', 'friend/'+GROUP, 'connect/'+ADDR]:
        with patch.dict(os.environ, {ezz.REQUEST:'abc/'+action}), patch.object(ezz,'Publisher',side_effect=AssertionError):
            ezz.advertise(None,'abc')
    print('BO3 · Public host consent, all modes, redacted listing, expiry and renewal OK')


def finish(app):
    limit = time.monotonic() + 4
    while any(g.rooms.busy for g in app.games):
        assert time.monotonic() < limit
        app.poll_rooms()
        time.sleep(.005)


def sample(pending, closed):
    pending.put((ADDR, ezz.status(packet(), 'abc', 30)))
    pending.put((OTHER, ezz.status(packet(mode=1, locked=0), 'abc', 62)))
    return True


def filters(app):
    source = app.games[0]
    original = source.rooms.stats[ADDR]
    assert app.items()[0] == (0, '@options')
    with patch.object(source.rooms, 'refresh') as refresh:
        app.input_mode = 'xbox'
        app.pads.previous = {'search'}
        app.action('search')
        app.search_pressed -= .6
        app.poll_rooms()
        assert app.filter_draft == {}
        refresh.assert_not_called()
        app.action('back')
        app.action('search')
        app.pads.previous = set()
        app.poll_rooms()
        refresh.assert_called_once()
    app.action('filters')
    app.action('right')
    app.draw()
    app.action('ok')
    assert app.filters == {'source':'partydeck'} and app.items() == [(0, '@options')]
    app.draw()
    app.action('ok')
    assert app.bo_menu
    app.action('back')
    app.action('filters')
    app.action('right')
    app.action('back')
    assert app.filters == {'source':'partydeck'}
    app.action('filters')
    app.action('save')
    app.action('launch')
    assert not app.filters and len(app.items()) == 3
    assert app.items({'source':'ezz', 'access':'open'}) == [(0, '@options'), (0, OTHER)]
    assert app.items({'ping':30, 'access':'locked', 'players':'playing', 'seats':'free',
                      'mods':'modded'}) == [(0, '@options'), (0, ADDR)]
    source.rooms.stats[ADDR] = replace(original, room_name='PartyDeck', players=0, bots=8, mod='')
    assert not hub.matches_room(source, ADDR, {'source':'partydeck'})
    assert not hub.matches_room(source, ADDR, {'seats':'free'})
    assert hub.matches_room(source, ADDR, {'players':'empty', 'mods':'vanilla'})
    source.rooms.stats[ADDR] = original
    print('BO3 · first row, tap/hold, combined filters and bots OK')


def voice_choices(app, base, rom):
    path = app.games[0].rooms.path
    template = ROOT/'plugins/BO3/partydeck_online.lua'
    profile = dict(profiles.stored_profile(base, rom), play_mode='online')
    def session():
        return voice.plan_session(None, base, profile, None)
    assert app.bo_voice == {'mode': 'game'}
    with patch.object(audio, 'devices', side_effect=AssertionError), patch.object(voice, 'prepare', side_effect=AssertionError):
        for choice, expected in [('game', 'nil'), ('on', '1'), ('off', '0')]:
            app.action('voice')
            app.draw()
            if choice != 'game':
                app.action('down')
            app.action('ok')
            assert app.bo_voice == ezz.read_voice(path) == {'mode':choice}
            assert session() is None
            assert f'local nativeVoice = {expected}\n'.encode() in ezz.ui_script(template, ('menu', ''), choice)
    with patch.object(audio, 'devices', return_value={'input': [], 'output': [], 'driver': 'fake'}), \
            patch.object(voice, 'prepare', return_value={}) as prepare:
        app.action('voice')
        app.action('down')
        app.action('ok')
        assert app.voice_panel.private and app.voice_panel.role == 'join'
        app.draw()
        app.action('launch')
        assert app.voice_panel.warning and app.voice_panel.row == 2
        prepare.assert_not_called()
        app.action('up')
        app.action('up')
        app.action('right')
        assert app.voice_panel.role == 'host' and app.voice_panel.cfg['code']
        app.action('down')
        app.action('right')
        assert app.voice_panel.cfg['online'] == 'talk'
        app.action('launch')
        app.voice_panel.future.result(timeout=3)
        app.voice_panel.poll(app)
        assert app.voice_panel is None and app.bo_voice['mode'] == 'private'
        assert not (base/'voice.json').exists()
        script = ezz.ui_script(template, ('connect', ADDR), 'private')
        assert b'local nativeVoice = 0\n' in script and app.bo_voice['code'].encode() not in script
        for role, host in [('host', True), ('join', False)]:
            ezz.save_voice(path, dict(app.bo_voice, role=role))
            with patch.object(voice.threading, 'Thread') as thread:
                active = session()
                assert active.cfg['connection'] == 'private' and active.cfg['online'] == 'talk'
                assert thread.call_args.kwargs['args'][3] == host
        app.bo_voice = ezz.save_voice(path, {'mode':'game'})
        assert not session() and app.bo_voice['code']
    assert tuple(panel.BO3_VOICE) == ezz.VOICE_MODES
    print('BO3 · native voice settings and isolated private host/guest roles OK')


def launcher(base):
    rom = base/'Black Ops III.wsquashfs'
    rom.touch()
    profile = profiles.defaults(rom)
    assert profile['adapter'] == bo3.ADAPTER
    profile.update(players='3', play_mode='split')
    profile['bo3'].update(offline=True, lan_offline=True)
    profiles.save_profile(base, rom, profile)
    path = profiles.profile_path(base, rom)
    original = path.read_bytes()
    with patch.object(profiles.es, 'overrides', return_value={'play_mode': 'online'}), \
            patch.object(hub, 'launch', return_value=0) as launched:
        assert profiles.launch_profile(base, rom) == 0
        launched.assert_called_once_with(base, rom=rom)
    with patch.object(profiles, 'read_profile', side_effect=[
            dict(profile, configure_before_launch=True), dict(profile, play_mode='online')]), \
            patch.object(profiles, 'edit_profile', return_value=True), patch.object(hub, 'launch', return_value=0) as launched:
        assert profiles.launch_profile(base, rom) == 0
        launched.assert_called_once_with(base, rom=rom)
    session = dict(play_mode='online')
    assert all(row[0] not in ('split', 'players') for row in couch.fields(0, bo3.ADAPTER, session=session))
    assert {row[0] for row in couch.fields(1, bo3.ADAPTER, session=session)} == {'bo3.language', 'bo3.native_download'}
    with patch.object(ezz, 'browse', side_effect=sample), patch.object(ezz, 'parties', return_value={}), \
            patch.object(hub.net, 'Browser', side_effect=AssertionError):
        app = hub.Online(base, windowed=True, rom=rom)
        finish(app)
        app.draw()
        assert app.selection == (0, '@options') and len(app.items()) == 3
        filters(app)
        voice_choices(app, base, rom)
        app.action('nickname')
        app.keyboard['value'] = 'Léa 67'
        app.action('save')
        assert profiles.online_name(base) == 'Léa 67' and ezz.game_name(app.online_name) == 'Lea 67'
        with patch.object(app, 'text', wraps=app.text) as labels:
            app.draw()
            assert 'Lea 67' in [item.args[0] for item in labels.call_args_list]
        app.action('nickname')
        app.keyboard['value'] = ''
        app.action('save')
        assert profiles.online_name(base) == ''
        app.action('online_guide')
        assert not app.guide.has_lan_page and len(app.guide.online_pages) == 4
        for _ in range(4):
            app.draw()
            app.action('right')
        app.action('back')
        for mode, length in [('mp', 2), ('zm', 2), ('cp', 1), ('other', 1), ('all', 3)]:
            app.action('right')
            assert app.bo_mode == mode and len(app.items()) == length
            app.draw()
        app.action('save')
        assert app.games[0].rooms.saved() == [ADDR]
        app.action('next')
        assert app.items() == [(0, ADDR)]
        app.action('prev')
        assert app.selection == (0, '@options')
        app.action('guide')
        assert app.bo_menu and not app.host
        assert not app.bo_public and app.selection == (0, '@visibility')
        app.draw()
        app.action('ok')
        app.draw()
        assert app.bo_public and (0,'@quick') not in app.items()
        app.action('down')
        assert app.selection == (0, '@dedicated')
        app.action('down')
        app.action('ok')
        app.keyboard['value'] = "Équipe 67"
        app.action('launch')
        assert app.bo_room['room_name'] == "Équipe 67"
        for mode in ezz.HOST_MODES:
            app.action('down')
            app.draw()
            with patch.object(app,'storage_job') as launch:
                app.action('launch')
                assert app.bo_confirm and not app.invitation
                app.action('ok')  # No second event can accept an unseen prompt.
                app.draw()
                app.action('back')
                launch.assert_not_called()
                assert not app.bo_confirm and not app.launch_pending
                app.action('launch')
                app.draw()
                app.action('ok', .001)
                launch.assert_called_once_with('launch')
                assert app.invitation == hub.Invitation(app.games[0], 'host-'+mode, 'Équipe 67', True)
                app.draw()
                app.action('back')
        app.action('back')
        app.close_fh2_panel()
        app = hub.Online(base, windowed=True, rom=rom)
        finish(app)
        app.action('guide')
        assert app.bo_public and app.selection == (0, '@menu')
        assert app.bo_room['room_name'] == 'Équipe 67' and not app.invitation
        app.action('down')  # wrap to visibility
        app.action('down')
        assert app.selection == (0, '@dedicated')
        app.action('ok')
        app.draw()
        server = app.dedicated
        assert not server.cfg.public and server.cfg.join
        app.action('down')
        app.action('ok')
        app.keyboard['value'] = 'Test 67'
        app.action('launch')
        assert server.cfg.title == 'Test 67'
        app.action('down')
        app.action('ok')
        assert app.keyboard['masked']
        app.keyboard['value'] = 'Ab23'
        app.action('launch')
        app.action('down')
        app.action('right')
        app.draw()
        assert server.cfg.public and server.cfg.key == 'Ab23'
        server.cycle('upnp', 1)
        app.action('back')
        assert 'Ab23' not in server.path.read_text()
        app.action('back')
        app.close_fh2_panel()
        app = hub.Online(base, windowed=True, rom=rom)
        finish(app)
        app.action('guide')
        assert app.selection == (0, '@dedicated') and app.bo_public and app.bo_room['room_name'] == 'Équipe 67'
        app.action('ok')
        server = app.dedicated
        assert server.cfg.title == 'Test 67' and server.cfg.public and server.cfg.upnp
        assert server.needs_password and not server.cfg.key and not server.service
        server.installed = True
        with patch('partydeck_bo3_dedicated.Service') as service:
            app.action('launch')
            assert app.keyboard['masked']
            app.action('launch')
            assert app.keyboard and not app.bo_confirm
            app.action('back')
            assert server.needs_password
            app.action('launch')
            app.keyboard['value'] = 'New-67'
            app.action('launch')
            assert not app.keyboard and app.bo_confirm and '27018' in app.bo_confirm[3]
            app.draw()
            app.action('back')
            service.assert_not_called()
            app.action('launch')
            app.draw()
            app.action('launch', .001)
            service.assert_called_once_with(rom,server.cfg,setup=False)
            assert 'New-67' not in server.path.read_text()
            for stage, message in [('files', 'Préparation des fichiers locaux…'),
                                   ('steam_download', 'Téléchargement du composant Steam'),
                                   ('steam_verify', 'Vérification du composant Steam')]:
                service.return_value.state = {'stage':stage}
                with patch.object(app, 'text', wraps=app.text) as labels:
                    app.draw()
                    assert hub.tr(message) in [call.args[0] for call in labels.call_args_list]
            server.close()
        app.action('back')
        # A previously protected server can be unlocked only from the password row.
        app.action('ok')
        assert app.dedicated.needs_password
        app.action('down')
        app.action('down')
        app.action('ok')
        app.action('launch')
        assert not app.dedicated.needs_password
        app.action('back')
        assert not json.loads(server.path.read_text())['protected']
        app.action('up')
        assert app.selection == (0, '@visibility')
        app.action('ok')
        assert not app.bo_public
        app.action('down')
        app.action('down')
        for key in ezz.NATIVE:
            app.draw()
            with patch.object(app, 'storage_job'):
                app.action('ok')
                assert app.invitation.activity == key and not app.invitation.server
                app.action('back')
            app.action('down')
        app.action('back')
        assert not app.bo_menu and app.selection == (0, '@options')
        rooms = app.games[0].rooms
        for mode in ezz.MODES[1:]:
            rooms.pending.put(('parties', {GROUP:ezz.Party('Équipe 67',mode,False)}))
            app.poll_rooms()
            app.bo_mode = mode
            assert app.items({'source':'partydeck'}) == [(0,'@options'),(0,GROUP)]
            assert (0,GROUP) not in app.items({'source':'ezz'})
            assert (0,GROUP) not in app.items({'ping':150})
            app.action('down')
            assert app.selection == (0,GROUP)
            app.draw()
            with patch.object(app, 'storage_job'):
                app.action('ok')
                assert app.invitation == hub.Invitation(app.games[0], 'friend', GROUP)
                app.action('back')
            app.action('up')
        app.bo_mode = 'all'
        rooms.pending.put(('parties',None))
        app.poll_rooms()
        assert not rooms.public and GROUP not in rooms.stats
        app.action('down')
        assert app.selection == (0, ADDR)
        app.action('down')
        with patch.object(app, 'storage_job'):
            app.action('ok')
            assert app.invitation.activity == 'connect' and app.invitation.server == OTHER
            app.action('back')
        app.action('up')
        # A listed favourite uses the server data available when the player
        # presses A. The launcher passes it through to just this game process.
        original_info = rooms.stats[ADDR]
        for count, desired in ((0, 'locked-zm-wait'), (1, 'locked-zm')):
            rooms.stats[ADDR] = replace(original_info, dedicated=True, players=count)
            with patch.object(app, 'storage_job'), patch.object(os, 'execve') as execute:
                app.action('ok')
                assert app.invitation == hub.Invitation(app.games[0], desired, ADDR)
                hub.launch_selection(base, app)
                with patch.dict(os.environ, execute.call_args.args[2]):
                    assert ezz.request(path.stem) == (desired, ADDR)
                app.action('back')
        rooms.stats[ADDR] = original_info
        with patch.object(couch, 'prepare_launch', return_value=None):
            app.action('launch')
            assert app.invitation.activity == 'locked' and app.invitation.server == ADDR
            app.storage_future.result(timeout=3)
            with patch.object(hub, 'Online', return_value=app), patch.object(os, 'execve') as execute, \
                    patch.dict(os.environ, {fh2.HOST_REQUEST: 'stale', fh2.JOIN_REQUEST: 'stale'}):
                assert hub.launch(base) == 0
                _, args, env = execute.call_args.args
                assert args[1:4] == ['party', str(rom), '1'] and args[-1] == 'auto'
                assert fh2.HOST_REQUEST not in env and fh2.JOIN_REQUEST not in env
        assert app.games[0].rooms.closed.is_set()
    with patch.dict(os.environ, env, clear=True), patch.object(profiles.es, 'overrides', return_value={'play_mode': 'lan'}):
        selected = profiles.read_profile(base, rom)
        assert selected['play_mode'] == 'online' and selected['players'] == '1'
        assert selected['bo3']['offline'] and selected['bo3']['lan_offline']
        assert ezz.request(path.stem) == ('locked', ADDR)
    assert path.read_bytes() == original
    print('BO3 · ES, controller, guide, filters, native modes, favorites and one-session join OK')

    racer = base/'FH2.wsquashfs'
    racer.touch()
    profiles.save_profile(base, racer, profiles.defaults(racer))
    with patch.object(ezz, 'browse', side_effect=OSError), patch.object(ezz,'parties',side_effect=OSError), \
            patch.object(hub.net, 'fetch_rooms', return_value=[]), \
            patch.object(hub.net, 'endpoint', return_value='example.workers.dev'):
        app = hub.Online(base, windowed=True)
        finish(app)
        assert [g.adapter for g in app.games] == [fh2.ADAPTER, bo3.ADAPTER]
        assert app.selection == (1, ADDR)
        app.draw()
        racer_rooms = app.games[0].rooms
        racer_rooms.public = ['public.tun.ply.gg:12345']
        racer_rooms.favorites = ['unlisted.tun.ply.gg:12346']
        racer_rooms.rebuild()
        assert app.items({'source':'partydeck'}) == [(0, 'public.tun.ply.gg:12345')]
        assert not app.items({'source':'ezz'})
        assert not app.items({'source':'partydeck','ping':50})
        racer_rooms.public.clear()
        assert not app.items({'source':'partydeck'})
        app.action('next')
        assert app.selected_source().adapter == fh2.ADAPTER
        app.action('next')
        assert app.selected_source().adapter == bo3.ADAPTER
        assert app.selection == (1, '@options')
        app.action('down')
        app.action('save')
        assert app.items() == [(1, '@options')]
        app.action('ok')
        assert app.bo_menu
        app.action('back')
        app.add_address(OTHER)
        assert app.selection == (1, OTHER)
        app.draw()
        app.close_fh2_panel()
    print('BO3 · Combined FH2/Ezz library and offline fallback OK')


def nickname(base):
    game, player = base/'nickname', base/'j1'
    prefix = base/'test-wine'
    legacy = prefix/'drive_c/users/steamuser/AppData/Local/boiii/user/properties.json'
    legacy.parent.mkdir(parents=True)
    original = b'\xef\xbb\xbf{"playerName":"Usual","launcherUiSettings":"test"}'
    legacy.write_bytes(original)
    target = game/'boiii_players/properties.json'
    with patch.dict(os.environ, PARTYDECK_PRIVATE_PLAYER=str(player), PARTYDECK_BO3_PREFIX=str(prefix)):
        with patch.object(umu, 'private_game_file', side_effect=AssertionError):
            assert not bo3.online_properties(player, game, '') and not target.exists()
        for name in ('Hélène 67', 'Team_Test.42'):
            data = BytesIO()
            with patch.object(umu, 'private_game_file', return_value=nullcontext(data)) as mounted:
                assert bo3.online_properties(player, game, ezz.game_name(name)) == target
                mounted.assert_called_once_with(player, target)
            assert json.loads(data.getvalue()) == dict(playerName=ezz.game_name(name), launcherUiSettings='test')
            assert target.read_bytes() == legacy.read_bytes() == original
        friends = game/'boiii_players/user/friends.json'
        friends.parent.mkdir(parents=True, exist_ok=True)
        for existing in ([], [{'steam_id':int(CODE),'name':'Ami'}], [{'steam_id':i} for i in range(1,201)]):
            raw = json.dumps(existing).encode()
            friends.write_bytes(raw)
            data = BytesIO()
            with patch.object(umu, 'private_game_file', return_value=nullcontext(data)):
                assert bo3.online_friends(player, game, CODE) == friends
            entries = json.loads(data.getvalue())
            assert str(entries[0]['steam_id']) == CODE and len(entries) <= 200 and friends.read_bytes() == raw
            if len(existing) == 1:
                assert entries == existing
    print('BO3 · first launch, legacy properties, accent handling and blank nickname OK')


def browser_masters(base):
    player = base/'browser-player'
    game = base/'browser-game'
    path = game/'boiii_players/user/master_servers.txt'
    path.parent.mkdir(parents=True)
    original = b'master.ezz.lol:20810\r\nm.ezz.lol:20810\r\n'
    path.write_bytes(original)
    output = BytesIO()
    with patch.object(umu, 'private_game_file', return_value=nullcontext(output)) as mounted, \
            patch.object(socket, 'gethostbyname', return_value='93.184.216.34') as lookup, \
            patch.dict(os.environ, PARTYDECK_PRIVATE_PLAYER=str(player)):
        assert bo3.online_masters(base/'other', game) is None
        path.write_text('custom.example:20810\n')
        assert bo3.online_masters(player, game) is None
        lookup.assert_not_called()
        path.write_bytes(original)
        lookup.side_effect = [OSError(), '127.0.0.1']
        assert bo3.online_masters(player, game) is None
        mounted.assert_not_called()
        lookup.side_effect = None
        assert bo3.online_masters(player, game) == path
        mounted.assert_called_once_with(player, path)
        assert output.getvalue() == b'93.184.216.34:20810\n'
        assert path.read_bytes() == original
        local = BytesIO()
        with patch.dict(os.environ, PARTYDECK_BO3_DIRECTORY_PORT='40231'), \
                patch.object(umu, 'private_game_file', return_value=nullcontext(local)):
            assert bo3.online_masters(player, game) == path
            assert local.getvalue() == b'93.184.216.34:20810\n127.0.0.1:40231\n'
            assert path.read_bytes() == original
            assert ezz.session_masters('custom:20810', local_port='40231') is None
            for invalid in ('0', '65536', '53', '40231\nother', 'localhost:40231'):
                assert ezz.session_masters(original.decode(), local_port=invalid) == output.getvalue()
        lookup.side_effect = ['93.184.216.34', OSError()]
        assert ezz.session_masters(original.decode()) == b'93.184.216.34:20810\nm.ezz.lol:20810\n'
        wait = threading.Event()
        lookup.side_effect = lambda _: (wait.wait(2), '93.184.216.34')[1]
        try:
            assert ezz.session_masters(original.decode(), timeout=.02) is None
            assert ezz.session_masters(original.decode(), timeout=.02, local_port='40231') == (
                original.replace(b'\r', b'') + b'127.0.0.1:40231\n')
        finally:
            wait.set()
    print('BO3 · temporary Ezz master addresses, custom lists, invalid responses and DNS timeout OK')


def browser_directory():
    # Real loopback datagrams, synthetic masters only. Ezz 3.1 reads the first
    # response per directory, so preserve all distinct entries in one packet.
    prefix = ezz.PREFIX + b'getserversResponse \\'
    end = b'EOT\0\0\0'
    assert ezz._browser_response([]) == prefix + end
    assert ezz._browser_response([ADDR, '127.0.0.1:27018', 'bad']) == prefix + SERVER + end
    assert ezz.listings(ezz._browser_response([ADDR, OTHER])) == [ADDR, OTHER]
    pages = [f'93.184.216.34:{n}' for n in range(27000, 27600)]
    assert ezz.listings(ezz._browser_response(pages)) == pages[:ezz.MAX_LISTINGS]
    with patch.object(socket, 'socket', side_effect=OSError()), ExitStack() as stack:
        assert ezz.start_browser_directory(stack) is None
    with patch.object(ezz, 'directory', return_value=(True, pages[:135])) as listing, \
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as game, \
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as unrelated:
        for port in (27019, 27017, *range(27020, 27029)):
            try:
                game.bind(('127.0.0.1', port))
                break
            except OSError:
                continue
        else:
            raise AssertionError('No free local test client port')
        game.settimeout(2)
        with ExitStack() as stack:
            port = ezz.start_browser_directory(stack)
            assert port
            peer = ('127.0.0.1', port)
            unrelated.bind(('127.0.0.1', 0))
            unrelated.sendto(ezz.LIST, peer)
            for packet in (b'', ezz.PREFIX + b'getInfo', ezz.LIST + b'not-a-list', b'x' * 1024):
                game.sendto(packet, peer)
            game.settimeout(.12)
            check.assertRaises(socket.timeout, game.recvfrom, 4096)
            listing.assert_not_called()
            game.settimeout(2)
            for _ in range(3):
                game.sendto(ezz.LIST, peer)
                packet, source = game.recvfrom(4096)
                assert source == peer and ezz.listings(packet) == pages[:135]
            assert listing.call_count == 1
            stopped = listing.call_args.args[0]
            assert not stopped.is_set()
        assert stopped.is_set()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as freed:
            freed.bind(peer)
    print('BO3 · loopback listing, native wire format, ignored messages, refresh burst and teardown OK')


def private_session(base):
    game = base/'game'
    template = ROOT/'plugins/BO3/partydeck_online.lua'
    check.assertRaises(ValueError, ezz.ui_script, template, ('connect', ADDR+';quit'))
    check.assertRaises(ValueError, ezz.ui_script, template, ('unknown', ''))
    for key in ezz.NATIVE:
        assert ('"'+key+'"').encode() in ezz.ui_script(template, (key, ''))
    for relative in bo3.FILES:
        dest = game/relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b'local')
    views = {}
    def directory(seat, name, target, omit):
        view = seat/name
        view.mkdir(parents=True)
        views[target.name] = view, omit
        return view
    invitation = base/'invitation'
    invitation.write_bytes((GROUP+'\n'+CODE).encode('ascii'))
    friends = BytesIO()
    owner = '27018-' + 'b'*32
    intents = [('owner', owner), ('connect', ADDR), ('locked', ADDR), ('friend', GROUP)]
    intents.extend((action, ADDR) for action in ezz.ZOMBIES_GUESTS)
    intents.extend(('host-'+mode, 'Soirée') for mode in ezz.HOST_MODES)
    intents.extend((mode, '') for mode in ezz.NATIVE)
    with patch.object(ezz, 'GUEST_FILE', invitation), patch.object(profiles, 'online_name', return_value=''), \
            patch.object(umu, 'private_game_file', return_value=nullcontext(friends)) as mount_file, \
            patch.object(bo3, 'packages', return_value={bo3.CLIENT: b'client'}), \
            patch.object(umu, 'remember_game_mounts', return_value=nullcontext(set())), \
            patch.object(mods, 'private_directory', side_effect=directory), patch.object(mods, 'activate'), \
            patch.object(bo3, 'apply_names', side_effect=AssertionError), \
            patch.object(bo3, 'mount_folder', side_effect=AssertionError):
        for action, target in intents:
            if action == 'owner':
                invitation.write_bytes((owner+'\n'+'testOnly').encode('ascii'))
            elif action == 'friend':
                invitation.write_bytes((GROUP+'\n'+CODE).encode('ascii'))
            player = base/action
            opts = dict(bo3.defaults(), offline=True, orientation='horizontal', _online=ezz.selection(action, target))
            # A PartyDeck invite works without LAN. Stale LAN flags must not affect other Online roles.
            guest = action == 'friend'
            with patch.dict(os.environ, PARTYDECK_PRIVATE_PLAYER=str(player), PARTYDECK_BO3_WINE='',
                            PARTYDECK_TWO_PC='0' if guest else '1', PARTYDECK_BO3_GUEST='1'):
                _, command = bo3.prepare_launch(ROOT, player, game, opts, bo3.CHECKSUM, lambda *_: None)
            alias = guest or action == 'owner'
            extra = ' +set net_port 27019' if action in ezz.ZOMBIES_GUESTS else ''
            assert command == './boiii.exe -launch -noupdate' + (' -alias' if alias else '') + extra, action
            view, omit = views['ui_scripts']
            assert {'zz_mplan', 'zz_splitscreen'} <= omit and Path(bo3.PLUGIN).name in views['plugins'][1]
            script = (view/'partydeck_online/__init__.lua').read_bytes()
            assert (b'local startupNotice = "' in script) == action.endswith('-zm-wait')
            assert b'local browserText = {empty="' in script and b'",details="' in script
            if action in ezz.ZOMBIES_GUESTS:
                assert ('= "' + action.split('-')[0] + '",').encode() in script.splitlines()[0]
            assert (ADDR.encode() in script) == (target == ADDR)
            assert (b'127.0.0.1:27018' in script) == (action == 'owner')
            assert owner.encode() not in script and b'testOnly' not in script
            assert (CODE.encode() in script) == guest
    target = game/'boiii_players/user/friends.json'
    mount_file.assert_called_once_with(base/'friend', target)
    assert str(json.loads(friends.getvalue())[0]['steam_id']) == CODE and target.read_bytes() == b'[]'
    assert not (game/'boiii/ui_scripts/partydeck_online').exists()
    assert all((game/path).read_bytes() == b'local' for path in bo3.FILES)
    print('BO3 · Online UI isolated from local and LAN add-ons OK')


if __name__ == '__main__':
    protocol()
    browser_directory()
    internet_route()
    groups()
    with tempfile.TemporaryDirectory() as work:
        launcher(Path(work))
        nickname(Path(work))
        browser_masters(Path(work))
        private_session(Path(work))
