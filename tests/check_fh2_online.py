"""Offline contract tests. No real account, tunnel or external server is used."""
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_fh2 as fh2
import partydeck_fh2_online as net
import partydeck_fh2_playit as playit
import partydeck_i18n as lang

HOST = 'fh2.example.workers.dev'
ROOM = 'room.tun.ply.gg:12345'
ROOM_IP = '93.184.216.34'
LOBBY = "L'équipe du soir #67"


def finish(rooms):
    deadline = time.monotonic() + 5
    while rooms.busy:
        assert time.monotonic() < deadline
        rooms.poll()
        time.sleep(0.005)


def protocol():
    assert fh2.validate({})['room_name'] == ''
    assert fh2.room_name('  Cafe\u0301  ') == 'Café'
    assert fh2.room_name('é'*32) == 'é'*32
    for bad in (None, 42, 'x'*33, '\n', 'x\x00y', 'a\u202eb', 'a/b'):
        assert not fh2.advertised_name({'room': bad})
        try:
            fh2.validate({'room_name': bad})
        except ValueError:
            continue
        raise AssertionError(bad)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as local:
        local.bind(('127.0.0.1', 0))
        local.settimeout(4)

        def reply():
            for payload in (b'FH2O!' + json.dumps(dict(players=2, max=11, roadtrip=3, voice=2,
                                                       room=LOBBY, names=['ignored'])).encode(),
                            b'FH2O!{"players":1,"max":11,"room":["ignored"],"voice":2}',
                            b'FH2O!{"players":1,"max":11}', b'FH2O!{"players":true,"max":11}', b'other'):
                body, peer = local.recvfrom(1024)
                assert body == b'FH2O?'
                local.sendto(payload, peer)
        worker = threading.Thread(target=reply, daemon=True)
        worker.start()
        with patch.object(fh2, 'PORT', local.getsockname()[1]):
            active = net.status('', local=True)
            assert (active.free, active.trip, active.capacity) == (2, 3, 11) and active.ms > 0
            assert active.room_name == LOBBY
            malformed = net.status('', local=True)
            assert malformed.voice and not malformed.room_name
            legacy = net.status('', local=True)
            assert not legacy.room_name
            assert active.voice and not legacy.voice and legacy.trip is None
            assert net.status('', local=True) is None
            assert net.status('', local=True) is None
        worker.join(timeout=2)
        assert not worker.is_alive()
    assert net.status('127.0.0.1:5101') is None
    for bad in ('127.0.0.1:1', 'foo.ply.gg:0', 'a.ply.gg:65536', 'bad.ply.gg.org:1', {}, None):
        assert not net.tunnel(bad)
    assert net.directory(' https://' + HOST + '/ ') == HOST
    for bad in ('http://' + HOST, 'test.workers.dev', HOST + '/foo', HOST + '@example.org'):
        try:
            net.directory(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def guest_relay():
    """Only locally mocked DNS and UDP, including Wine's failed DNS case."""
    def endpoint(ip):
        return (socket.AF_INET, socket.SOCK_DGRAM, 17, '', (ip, 12345))

    replies = [endpoint('127.0.0.1'), endpoint(ROOM_IP)]
    numeric = ROOM_IP + ':12345'
    with patch.object(socket, 'getaddrinfo', return_value=replies) as dns, \
            patch.object(socket, 'socket') as udp:
        sock = udp.return_value.__enter__.return_value
        sock.recv.return_value = b'FH2O!{"players":2,"max":12}'
        with patch.object(time, 'monotonic', return_value=100):
            info = net.status(ROOM)
        sock.connect.assert_called_once_with((ROOM_IP, 12345))
        assert info.ipv4 == ROOM_IP
        dns.reset_mock()
        with patch.object(time, 'monotonic', return_value=120):
            assert net.guest_address(ROOM, info) == numeric
        assert net.guest_address(numeric) == numeric
        assert net.guest_address('custom.example:9876') == 'custom.example:9876'
        dns.assert_not_called()
        # A stale status must not point the next game at yesterday's address.
        dns.return_value = [endpoint('93.184.216.35')]
        with patch.object(time, 'monotonic', return_value=200):
            assert net.guest_address(ROOM, info) == '93.184.216.35:12345'
        assert net.guest_address(ROOM) == '93.184.216.35:12345'
        for result in ([], [endpoint('10.0.0.1')], socket.gaierror()):
            if isinstance(result, Exception):
                dns.side_effect = result
            else:
                dns.return_value = result
            try:
                net.guest_address(ROOM)
            except ValueError as error:
                assert 'playit.gg' in str(error) and ROOM not in str(error)
            else:
                raise AssertionError('No valid public endpoint')


def browser(root):
    track = root / 'install-source'
    stable = '/Thomson67/partydeck-batocera/main/servers/fh2/directory.json'
    assert net.directory_path(track) == stable
    for channel in ('main', 'test/fh2', 'v1.6.0', 'unknown'):
        track.write_text(channel + '\n' + 'a' * 40 + '\n')
        expected = stable.replace('/main/', '/test/fh2/') if channel == 'test/fh2' else stable
        assert net.directory_path(track) == expected
    path = root / net.INI
    path.parent.mkdir(parents=True)
    path.write_text('[online]\nHostAddress=' + ROOM + '\n[servers]\nS1=Buddy|buddy.ply.gg:44\n'
                    'S2=PartyDeck LAN|192.168.247.11:5101\nS3=Invalid\n', encoding='utf-16')
    assert net.read_servers(root) == (ROOM, ['buddy.ply.gg:44'])
    options = fh2.validate({'favorites': ['buddy.ply.gg:44']})
    assert options['publish'] and not options['directory']
    assert fh2.defaults()['publish'] is True
    assert fh2.validate({'publish': False})['publish'] is False
    assert fh2.validate({'server': ROOM})['publish'] is False
    feed = [{'endpoint': HOST}, {'servers': [ROOM, ROOM, 'localhost:12345', '127.0.0.1:5101']}]
    with patch.object(net, 'request', side_effect=feed) as call, patch.object(net, 'status', return_value=None):
        rooms = net.Browser(root, options)
        finish(rooms)
        assert call.call_args_list[0].args == ('raw.githubusercontent.com', net.SHARED)
        assert call.call_args_list[1].args == (HOST, net.ROUTE)
        assert rooms.addresses == ['buddy.ply.gg:44', ROOM] and rooms.active and not rooms.problem
        rooms.index = 1
        rooms.favorite()
        assert rooms.selected() == ROOM and ROOM in options['favorites']
    for error, problem in ((OSError(), True), ({'endpoint': ''}, False)):
        with patch.object(net, 'request', side_effect=[error]), patch.object(net, 'status', return_value=None):
            rooms.refresh()
            finish(rooms)
            assert not rooms.active and rooms.problem == problem and ROOM in rooms.addresses

    with patch.dict(net._retry_at, {}, clear=True), patch.object(net.http.client, 'HTTPSConnection') as connect, \
            patch.object(net, 'status', return_value=None), patch.object(net, 'time') as clock:
        clock.monotonic.return_value = 100
        response = connect.return_value.getresponse.return_value
        response.status = 429
        response.getheader.return_value = '7200'
        paused = net.Browser(root, dict(options, directory=HOST))
        finish(paused)
        assert paused.limited and ROOM in paused.addresses and not paused.active
        paused.refresh()
        finish(paused)
        assert paused.limited and connect.call_count == 1
        clock.monotonic.return_value = 7301
        response.status = 200
        response.read.return_value = b'{"servers":[]}'
        paused.refresh()
        finish(paused)
        assert paused.active and not paused.limited and connect.call_count == 2

    profile = {'adapter': 'fh2', 'fh2': options, 'play_mode': 'online'}
    with ExitStack() as stack, patch.object(net, 'Publisher') as publisher:
        net.advertise(stack, root, dict(profile, fh2=dict(options, publish=False)))
        net.advertise(stack, root, dict(profile, fh2=dict(options, server=ROOM)))
        for mode in ('lan', 'split'):
            net.advertise(stack, root, dict(profile, play_mode=mode))
        publisher.assert_not_called()
        net.advertise(stack, root, profile)
        publisher.assert_called_once_with(root / 'fh2', '')
        publisher.return_value.thread.start.assert_called_once()
    publisher.return_value.close.assert_called_once()
    pub = net.Publisher(root, HOST)
    pub.host = HOST
    with patch.object(net, 'request') as call, patch.object(net, 'status', side_effect=[None, True, True, None]):
        pub.tick()
        assert not call.called
        assert pub.tick() == 60 and pub.current == ROOM
        pub.tick()
        assert not pub.current
        assert [c.args for c in call.call_args_list] == [
            (HOST, net.ROUTE, {'address': ROOM}, verb, pub.token) for verb in ('PUT', 'DELETE')]
    with patch.object(net, 'request', return_value={'renew': 120, 'ttl': 270}), patch.object(net, 'status', return_value=True):
        assert pub.tick() == 120
    with patch.dict(net._retry_at, {}, clear=True), patch.object(net.http.client, 'HTTPSConnection') as connect, \
            patch.object(net, 'status', return_value=True):
        response = connect.return_value.getresponse.return_value
        response.status = 429
        response.getheader.return_value = '3600'
        for _ in range(2):
            try:
                pub.tick()
            except net.DirectoryPause as pause:
                assert 3590 < pause.seconds <= 3600
            else:
                raise AssertionError('missing directory backoff')
        assert connect.call_count == 1
        response.status = 200
        response.read.return_value = b'{}'
        pub.withdraw()
        assert not pub.current and connect.call_count == 2


def pairing(root):
    # Reference version 3-L, byte encoding, mask zero, independently decoded with ZXing.
    matrix = playit.qr('https://playit.gg/claim/0000000000')
    assert sha256(bytes(b for row in matrix for b in row)).hexdigest() == (
        'defaadbcc03c3ccdfb80fa82a25c8f2a6992528a7c6dfa72daf8f8fa478f65eb')
    path = root / 'fh2-playit/demo.json'
    link = playit.Pairing(path)
    fake = 'test-device-only-0000'
    answers = [{'status': 'success', 'data': x} for x in ('UserAccepted', {'secret_key': fake})]
    with patch.object(playit, 'request', side_effect=answers) as call:
        link.start()
        assert link.ready.wait(4)
        assert call.call_args_list[0].args[2]['agent_type'] == 'self-managed'
        assert [c.args[1] for c in call.call_args_list] == ['/claim/setup', '/claim/exchange']
        link.poll()
        assert link.state == 'linked' and playit.Pairing(path).state == 'paired'
        if os.name == 'posix':
            assert path.stat().st_mode & 0o777 == 0o600
    for result, state in [('UserRejected', 'rejected'), ('CodeExpired', 'expired')]:
        with patch.object(playit, 'request', return_value={'status': 'success', 'data': result}):
            link.start()
            assert link.ready.wait(4)
            link.poll()
            assert link.state == state
    before = path.read_bytes()
    with patch.object(playit, 'request', side_effect=answers):
        link.start()
        assert link.ready.wait(4)
        link.stop.set()
        link.poll()
        assert path.read_bytes() == before
    for user in ('root', 'steamuser'):
        prefix = root / user
        folder = prefix / 'drive_c/users' / user / 'AppData/Local/HorizonConnect'
        folder.mkdir(parents=True)
        old = folder / 'playit-secret.txt'
        old.write_text('existing')
        for _ in range(2):
            assert playit.install_agent(path, prefix) == json.loads(before)['id']
            assert (folder / playit.AGENT_FILE).read_text() == fake and old.read_text() == 'existing'


def controller(root):
    os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
    from partydeck_couch import App, configure, profile_path
    rom = root / 'FH2.wsquashfs'
    rom.touch()
    app = App(root, rom, windowed=True)
    try:
        app.tab = 1
        app.pane = 'settings'
        app.model.data['play_mode'] = 'online'
        opts = app.model.data['fh2']
        assert opts['publish'] is True and opts['online_auto_host'] is True
        agent = root / 'fh2-playit' / profile_path(root, rom).name
        game = root / 'runtime' / agent.stem
        import partydeck_profiles as profiles
        import partydeck_couch as ui
        app.tab, app.row = 2, 0
        assert app.current_fields()[0][0] == 'online_name'
        app.action('guide')
        assert app.guide.online_pages and app.guide.online_page == 0
        app.action('next')
        app.draw()
        assert app.guide.online_page == 1
        app.action('back')
        app.action('ok')
        app.keyboard['value'] = '  Pilote 67  '
        app.action('launch')
        assert app.keyboard and not app.launch_pending
        app.action('save')
        assert app.online_name == profiles.online_name(root) == 'Pilote 67'
        assert opts['names'][0] == 'J1'
        app.tab, app.row = 3, 5
        assert app.current_fields()[5][0] == 'fh2.online_amd' and opts['online_amd']
        app.action('right')
        assert not opts['online_amd'] and opts['single_queue']
        app.action('left')
        app.tab = 1
        app.desktop_open = True
        app.display_menu_open = False
        app.desktop_row = ui.DESKTOP_TITLES.index(ui.ONLINE_NAME)
        app.action('ok')
        assert app.keyboard['value'] == 'Pilote 67'
        app.keyboard['value'] = ''
        app.action('save')
        app.action('back')
        assert not app.desktop_open and not profiles.online_name(root)

        def launch(expected, action='launch'):
            with patch.object(app, 'save', return_value=True), patch.object(app, 'storage_job') as job, \
                    patch.dict(os.environ, {fh2.HOST_REQUEST: agent.stem}), \
                    patch('partydeck_couch.App', return_value=app), patch.object(app, 'run', return_value=True):
                app.action(action)
                job.assert_called_once_with('launch')
                assert app.launch_pending and app.fh2_host_requested is bool(expected)
                assert configure(root, rom, single=True) == rom
                assert fh2.internet_host(app.model.data, game/'j1', 'agent') == expected
                assert fh2.internet_host(app.model.data, game/'j2', 'agent') == 0
                assert fh2.internet_host(app.model.data, game/'j1', '') == 0
                assert fh2.internet_host(app.model.data, root/'other/j1', 'agent') == 0
                app.action('back')
                assert not app.launch_pending and not app.fh2_host_requested

        launch(0)  # No paired device yet.
        app.row = next(i for i, row in enumerate(app.current_fields()) if row[0]=='fh2.room_name')
        app.action('ok')
        app.keyboard['value'] = 'x'*33
        app.action('launch')
        assert app.keyboard and not opts['room_name']
        app.keyboard['value'] = LOBBY
        app.draw()
        app.action('launch')
        assert opts['room_name'] == LOBBY and not app.keyboard and not app.launch_pending
        app.action('ok')
        app.keyboard['value'] = ''
        app.action('save')
        assert not opts['room_name']
        app.row = next(i for i, row in enumerate(app.current_fields()) if row[0]=='fh2.password')
        app.action('ok')
        assert app.keyboard['masked']
        app.keyboard['value'] = '123'
        app.action('launch')
        assert app.keyboard and not app.keyboard['value'] and not app.launch_pending
        app.keyboard['value'] = '0x7Z'
        app.action('launch')
        assert not app.keyboard and not app.launch_pending
        assert app.hosting_ticket and '0x7Z' not in str(app.model.data)
        app.draw()
        app.action('ok')
        app.action('save')
        assert app.hosting_ticket is None
        for language in ('fr', 'en'):
            lang.set_language(language)
            app.row = 1
            with patch.object(net, 'endpoint', return_value=HOST), patch.object(net, 'fetch_rooms', return_value=[ROOM]), \
                    patch.object(net, 'status', return_value=net.Status(3, 2, 11, 40, room_name=LOBBY)):
                app.action('ok')
                finish(app.fh2_rooms)
                with patch.object(app, 'text', wraps=app.text) as labels:
                    app.draw()
                    assert LOBBY in [call.args[0] for call in labels.call_args_list]
                app.draw()
                app.action('right')
                assert opts['join_activity'] == 'freeroam'
                app.action('left')
                assert opts['join_activity'] == 'auto'
                app.action('save')
                app.action('ok')
                assert opts['server'] == ROOM and not opts['publish']
            app.row = 3
            app.action('ok')
            with patch.object(playit.Pairing, 'worker'):
                app.action('ok')
                assert app.help_context() == 'fh2-wait'
                app.draw()
                app.action('back')
            app.row = 5
            app.action('ok')
            app.draw()
            app.action('back')
            assert not opts['publish']
            app.action('ok')
            app.action('ok')
            assert opts['publish'] and not opts['server']
            app.action('ok')
            assert not opts['publish']
            app.row = 7
            app.action('ok')
            assert app.tab == 2 and app.current_fields()[app.row][0] == 'fh2.online_rivals'
            app.action('right')
            assert opts['online_rivals'] == 'novice' and opts['rivals'] == 'off'
            app.draw()
            app.action('left')
            assert opts['online_rivals'] == 'off'
            app.action('prev')
            assert app.tab == 1
            app.row = 8
            if not agent.exists():
                app.action('ok')
                assert app.fh2_link and not app.fh2_host_requested
                app.action('back')
                playit.save_agent(agent, 'test-device-only-0000')
            launch(1)  # START, including unlisted sessions.
            assert not opts['publish']
            app.row = 6
            app.action('right')
            opts['publish'] = True
            launch(2)  # START on the activity setting, public Road Trip.
            app.row = len(app.current_fields())
            launch(2, 'ok')  # Launch button at the bottom of the configurator.
            app.row = 1
            with patch.object(net, 'endpoint', return_value=HOST), patch.object(net, 'fetch_rooms', return_value=[ROOM]), \
                    patch.object(net, 'status', return_value=net.Status(3, 2, 11, 40)):
                app.action('ok')
                finish(app.fh2_rooms)
                launch(0)  # START from the server browser joins the selected room.
            assert opts['server'] == ROOM and not opts['publish']
            app.row = 8
            launch(0)  # An existing address takes priority even on the Host row.
            assert opts['server'] == ROOM
            opts.update(server='', online_activity='freeroam')
            app.row = 4
            app.action('left')
            assert not opts['online_auto_host']
            app.draw()
            launch(0)
            app.row = 8
            launch(1, 'ok')  # Explicit one-time Host still works with the preference off.
            assert not opts['online_auto_host']
            app.row = 4
            app.action('right')
            app.draw()
            launch(1)
            app.model.data['play_mode'] = 'split'
            launch(0)
            app.model.data['play_mode'] = 'online'
    finally:
        app.close_fh2_panel()
        app.library_pool.shutdown(wait=True)
        app.artwork_pool.shutdown(wait=True)
        app.pg.quit()


def online_launcher(root):
    import partydeck_online as hub
    import partydeck_profiles as profiles
    root.mkdir()
    rom = root / 'FH2.wsquashfs'
    rom.touch()
    data = profiles.defaults(rom)
    data.update(players='2', play_mode='split')
    profiles.save_profile(root, rom, data)
    path = profiles.profile_path(root, rom)
    other = 'other.tun.ply.gg:12345'
    j1 = root / 'runtime' / path.stem / 'j1'
    with patch.object(net, 'endpoint', return_value=HOST), \
            patch.object(net, 'fetch_rooms', return_value=[ROOM, other]) as fetch, \
            patch.object(net, 'status', return_value=net.Status(0, 3, 12, 21, ROOM_IP, time.monotonic())) as status:
        app = hub.Online(root, windowed=True)
        rooms = app.games[0].rooms
        finish(rooms)
        app.draw()
        assert app.selection == (0, ROOM) and app.activity() == 'roadtrip'
        import partydeck_fh2_lock as lock
        from dataclasses import replace
        plain = rooms.stats[ROOM]
        assert hub.room_title(ROOM, plain) == 'Room'
        rooms.stats[ROOM] = replace(plain, salt='11'*16, room_name=LOBBY)
        with patch.object(app, 'text', wraps=app.text) as labels:
            app.draw()
            shown = [call.args[0] for call in labels.call_args_list]
            assert LOBBY in shown and ROOM in shown
        app.action('ok')
        assert app.keyboard['masked'] and not app.launch_pending
        with patch.object(net,'public_endpoint',return_value=('93.184.216.34',12345)), \
                patch.object(lock,'verify',side_effect=ValueError('bad password')):
            app.keyboard['value'] = '1234'
            app.action('launch')
            assert app.keyboard and not app.launch_pending
        with patch.object(net,'public_endpoint',return_value=('93.184.216.34',12345)), \
                patch.object(lock,'verify',return_value='authorized'), patch.object(app,'storage_job') as launch:
            app.keyboard['value'] = '0427'
            app.action('launch')
            assert app.room_ticket=='authorized' and not app.keyboard
            launch.assert_called_once_with('launch')
            app.action('back')
            assert app.room_ticket is None
        rooms.stats[ROOM] = plain
        app.action('next')
        app.action('down')
        assert app.selection == (0, other)
        app.action('right')
        assert app.activity() == 'freeroam'
        app.action('up')
        assert app.activity() == 'roadtrip'
        app.action('save')
        assert profiles.stored_profile(root, rom)['fh2']['favorites'] == [ROOM]
        app.action('next')
        assert app.items() == [(0, ROOM)]
        app.action('save')
        app.draw()
        assert not app.items() and not profiles.stored_profile(root, rom)['fh2']['favorites']
        app.action('ok')
        assert app.filter == 0
        fetch.assert_called_once_with(HOST)
        app.action('save')
        fetch.side_effect = OSError('offline')
        app.action('search')
        finish(rooms)
        app.draw()
        assert rooms.problem and app.items() == [(0, ROOM)]
        app.action('add')
        app.draw()
        app.keyboard['value'] = other
        app.action('save')
        finish(rooms)
        assert not app.keyboard and app.selection == (0, other)
        app.action('up')
        assert app.selection == (0, ROOM)
        before = path.read_bytes()
        assert profiles.stored_profile(root, rom)['play_mode'] == 'split'
        with patch('partydeck_couch.prepare_launch', return_value=None):
            app.action('ok')
            app.action('back')
            app.storage_future.result(timeout=3)
            app.draw()
            assert app.running and not app.accepted and app.invitation is None
            app.action('launch')
            app.storage_future.result(timeout=3)
            with patch.object(hub, 'Online', return_value=app), patch.object(hub.os, 'execve') as execute, \
                    patch.dict(os.environ, {fh2.HOST_REQUEST: path.stem}):
                with patch.object(socket, 'getaddrinfo', side_effect=AssertionError('second DNS lookup')):
                    assert hub.launch(root) == 0
                launcher, args, env = execute.call_args.args
                assert args[:4] == [str(root/'windows-party'), 'party', str(rom), '1']
                assert launcher == args[0] and fh2.HOST_REQUEST not in env
        assert rooms.closed.is_set()
        with patch.dict(os.environ, env, clear=True), patch.object(profiles.es, 'overrides', return_value={'play_mode': 'lan'}):
            selected = profiles.read_profile(root, rom)
            assert selected['play_mode'] == 'online' and selected['players'] == '1'
            assert selected['fh2']['server'] == ROOM_IP + ':12345' and not selected['fh2']['publish']
            assert not selected['fh2']['online_auto_host']
            assert fh2.internet_join(selected, j1) == 2 and fh2.internet_host(selected, j1, 'paired') == 0
            assert fh2.internet_join(selected, j1.parent/'j2') == 0
            for mode in ('split', 'lan'):
                assert not fh2.internet_join(dict(selected, play_mode=mode), j1)
            untouched = profiles.stored_profile(root, rom)
            fh2.online_invitation(untouched, 'another-game')
            assert untouched['play_mode'] == 'split' and not untouched['fh2']['server']
        assert path.read_bytes() == before
        assert ROOM in profiles.stored_profile(root, rom)['fh2']['favorites']
        # Existing configurator profiles default to automatic activity detection.
        opts = selected['fh2']
        opts.pop('join_activity')
        selected['fh2'] = opts = fh2.validate(opts)
        assert opts['join_activity'] == 'auto'
        for info, expected in [(None, 1), (net.Status(1, None, 12, 31), 1),
                               (net.Status(2, 4, 12, 20), 1), (net.Status(0, 4, 12, 20), 2)]:
            status.return_value = info
            assert fh2.internet_join(selected, j1) == expected
        status.reset_mock()
        for activity, expected in [('freeroam', 1), ('roadtrip', 2), ('manual', 0)]:
            opts['join_activity'] = activity
            assert fh2.internet_join(selected, j1) == expected
        opts.update(server='', join_activity='auto')
        assert not fh2.internet_join(selected, j1)
        status.assert_not_called()
        rom.unlink()
        fetch.side_effect = None
        fetch.return_value = []
        app = hub.Online(root, windowed=True)
        finish(app.games[0].rooms)
        app.draw()
        assert not app.items() and app.games[0].rom is None
        app.action('ok')
        with patch.object(hub, 'Online', return_value=app), patch.object(hub.os, 'execv') as configure:
            assert hub.launch(root) == 0
            assert configure.call_args.args[1] == [str(root/'windows-party'), 'configurer']


def online_host(root):
    """Use a regular ES entry, including with another FH2 profile sorted first."""
    import partydeck_online as hub
    import partydeck_couch as ui
    import partydeck_profiles as profiles
    root.mkdir()
    first = root / 'A.wsquashfs'
    rom = root / 'FH2.wsquashfs'
    other = root / 'Other.wsquashfs'
    for path in (first, rom, other):
        path.touch()
        data = profiles.defaults(path)
        if path != other:
            data.update(adapter='fh2', players='2', configure_before_launch=True)
            data['fh2'] = fh2.defaults()
        if path == rom:
            data['fh2'].update(server=ROOM, online_auto_host=False, rivals='pro', online_rivals='easy')
        profiles.save_profile(root, path, data)
    path = profiles.profile_path(root, rom)
    original = path.read_bytes()
    j1 = root / 'runtime' / path.stem / 'j1'
    config = root / 'batocera.conf'
    global_online = 'windows-party.party_play_mode=online\n'
    config.write_text(global_online)
    with patch.object(ui.es, 'CONFIG', config), patch.object(net, 'endpoint', return_value=HOST), \
            patch.object(net, 'fetch_rooms', return_value=[]) as fetch, patch.object(net, 'status', return_value=None):
        for language in ('fr', 'en'):
            lang.set_language(language)
            with patch.object(profiles.os, 'execv') as run:
                try:
                    profiles.launch_profile(root, other)
                    raise AssertionError('unsupported game launched')
                except ValueError as exc:
                    assert str(exc) == ui.lan.online_error()
                    assert ('Mode de jeu' if language == 'fr' else 'Game mode') in str(exc)
                run.assert_not_called()
        editor = ui.App(root, other, windowed=True)
        assert editor.model.data['play_mode'] == 'online'
        editor.draw()
        editor.launch()
        assert editor.launch_error == ui.lan.online_error() and not editor.launch_pending
        editor.draw()
        editor.action('back')
        editor.action('right')
        assert editor.model.data['play_mode'] == 'split'
        editor.running = False
        editor.run()
        # A game override wins over the inherited mode in both directions.
        config.write_text(global_online + ui.es.prefix(other) + 'play_mode=split\n')
        assert profiles.read_profile(root, other)['play_mode'] == 'split'
        config.write_text('windows-party.party_play_mode=lan\n' + ui.es.prefix(rom) + 'play_mode=online\n')
        assert fh2.online(profiles.read_profile(root, rom))
        with patch.object(hub, 'launch', return_value=0) as browser, patch.object(profiles, 'edit_profile') as edit:
            assert profiles.launch_profile(root, rom) == 0
            browser.assert_called_once_with(root, rom=rom)
            edit.assert_not_called()
        config.write_text(global_online)
        fetch.reset_mock()
        profiles.save_online_name(root, 'Joueur_67')
        app = hub.Online(root, rom=rom, windowed=True)
        finish(app.games[0].rooms)
        assert app.games[0].rom == rom and app.filter == 1
        assert app.online_name == 'Joueur_67'
        assert ui.control_label('voice', 'keyboard') == 'F7'
        assert ui.control_label('voice', 'ps') == 'L2'
        assert ui.control_label('voice', 'xbox') == 'LT'
        with patch('partydeck_voice_audio.devices', return_value=dict(input=['USB'], output=['TV'])):
            app.action('voice')
            app.action('right')
            assert app.voice_panel.cfg['online'] == 'listen'
            assert app.voice_panel.cfg['connection'] == 'room'
            assert app.voice_panel.cfg['code'] == '' and 'address' not in app.voice_panel.rows()
            app.action('down')
            app.action('right')
            assert app.voice_panel.cfg['connection'] == 'private'
            app.draw()
            app.action('left')
            app.action('save')
            assert app.voice_panel.mic_row == 0 and not app.voice_panel.testing
            app.action('down')
            app.action('right')
            assert app.voice_panel.cfg['activation'] == 'voice'
            app.draw()
            app.action('back')
            assert app.voice_panel.mic_row is None
            app.draw()
            app.action('back')
            assert not app.voice_panel and app.voice_config['online'] == 'off'
            assert app.filter == 1 and app.games[0].rom == rom
        assert ui.control_label('online_guide', 'keyboard') == 'F6'
        assert ui.control_label('online_guide', 'ps') == 'R2'
        assert ui.control_label('online_guide', 'xbox') == 'RT'
        app.action('online_guide')
        assert app.guide.online_page == 0
        app.action('next')
        app.draw()
        assert app.guide.online_page == 1
        app.action('online_guide')
        assert app.guide is None and not app.host
        app.action('nickname')
        assert app.keyboard['value'] == 'Joueur_67'
        app.keyboard['value'] = 'Annulation'
        app.action('back')
        assert profiles.online_name(root) == 'Joueur_67' and not app.keyboard
        app.action('guide')
        with patch('partydeck_voice_audio.devices', return_value=dict(input=[], output=[])):
            app.action('voice')
            assert app.host and app.voice_panel
            app.action('back')
            assert app.host and not app.voice_panel
        app.action('online_guide')
        assert app.guide.online_page == 1
        app.action('back')
        app.action('nickname')
        for invalid in ('u' * 16, 'Bad/Name', 'two\nlines'):
            app.keyboard['value'] = invalid
            app.action('save')
            assert app.keyboard and profiles.online_name(root) == 'Joueur_67'
        app.keyboard['value'] = 'Léa.67'
        app.action('save')
        assert app.host and not app.keyboard and profiles.online_name(root) == 'Léa.67'
        assert profiles.stored_profile(root, rom)['fh2']['names'][0] == 'J1'
        assert ui.control_label('nickname', 'keyboard') == 'F4'
        assert ui.control_label('nickname', 'xbox') == ui.control_label('nickname', 'ps') == 'L3'
        app.draw()
        assert app.host.game.rom == rom and not app.host.publish
        with patch.object(playit.Pairing, 'worker'):
            app.action('launch')
            link = app.fh2_link
            assert link.state == 'waiting' and not app.launch_pending
            app.draw()
            app.action('back')
            assert link.stop.is_set() and app.host and not app.fh2_link
            assert not app.games[0].rooms.closed.is_set()
        app.action('back')
        assert app.filter == 1 and not app.host
        app.action('next')
        assert not app.items()
        app.action('next')
        assert app.host and app.agent_path().name == path.name
        # A stale empty marker is not a valid association. No playit.gg request.
        app.agent_path().parent.mkdir(exist_ok=True)
        app.agent_path().touch()
        with patch.object(playit.Pairing, 'worker'):
            app.action('save')
            link = app.fh2_link
            assert link.state == 'waiting' and link.matrix and link.url.startswith('https://playit.gg/claim/')
            link.result = ('linked', 'test-device-only-0000')
            link.ready.set()
            link.poll()
            app.action('ok')
            assert app.host.paired and not app.fh2_link and not app.launch_pending
        app.action('save')
        assert app.fh2_link.state == 'paired'
        app.action('back')
        app.action('right')
        app.action('down')
        app.action('ok')
        assert app.host.publish and app.host.activity == 'roadtrip'
        app.draw()
        app.action('down')
        app.action('down')
        app.action('ok')
        assert app.keyboard['masked']
        app.keyboard['value'] = '0x7Z'
        app.draw()
        app.action('launch')
        assert not app.keyboard and not app.launch_pending
        assert app.host.ticket and '0x7Z' not in str(app.host)
        app.draw()
        app.action('ok')
        app.action('launch')
        assert not app.host.ticket and not app.launch_pending
        app.action('down')
        app.action('ok')
        assert app.keyboard and not app.keyboard.get('masked')
        app.keyboard['value'] = LOBBY
        app.action('launch')
        assert not app.keyboard and not app.launch_pending and app.host.rules['room_name'] == LOBBY
        app.action('ok')
        app.keyboard['value'] = 'cancel'
        app.action('back')
        assert app.host.rules['room_name'] == LOBBY
        app.draw()
        app.action('up')
        app.action('up')
        app.action('ok')
        assert app.host.rule_row == 0 and app.host.rules['online_rivals'] == 'easy'
        app.action('online_guide')
        assert app.guide.online_page == 2
        app.action('back')
        assert app.host.rule_row == 0
        app.action('right')
        app.action('down')
        app.action('left')
        assert app.host.rules['online_rivals'] == 'average' and not app.host.rules['online_ai_free']
        app.action('down')
        app.action('down')
        app.action('ok')
        assert not app.host.rules['online_ai_king']
        app.action('down')
        app.action('down')
        app.action('left')
        assert app.host.rules['online_infected_count'] == 9
        app.action('down')
        app.action('right')
        app.draw()
        app.action('back')
        assert app.host.rule_row is None and app.host.rules['online_grid_mode'] == 'last'
        assert app.games[0].rooms.options['online_rivals'] == 'easy'
        fetch.assert_called_once_with(HOST)
        with patch.object(ui, 'prepare_launch', return_value=None), patch.dict(os.environ, {fh2.JOIN_REQUEST: 'old'}):
            app.action('launch')
            app.action('back')
            app.storage_future.result(timeout=3)
            app.draw()
            assert app.running and app.invitation is None
            remembered = hub.host_path(root, rom)
            assert not remembered.exists()
            last_rules = app.host.rules.copy()
            for public, expected in ((True, 2), (False, 1)):
                if not public:
                    app = hub.Online(root, rom=rom, windowed=True)
                    finish(app.games[0].rooms)
                    app.action('guide')
                    assert app.host.publish and app.host.activity == 'roadtrip'
                    assert app.host.rules == last_rules and not app.host.ticket
                    app.action('left')
                    app.action('down')
                    app.action('ok')
                    app.action('up')
                    app.action('up')
                    assert app.host.row == 5 and not app.host.publish and app.host.paired
                    assert app.online_name == 'Léa.67'
                app.action('launch' if public else 'ok')
                app.storage_future.result(timeout=3)
                with patch.object(hub, 'Online', return_value=app), patch.object(hub.os, 'execve') as execute:
                    assert profiles.launch_profile(root, rom) == 0
                    execute.assert_called_once()
                    launcher, args, env = execute.call_args.args
                    assert args[:4] == [launcher, 'party', str(rom), '1']
                    assert fh2.JOIN_REQUEST not in env
                with patch.dict(os.environ, env, clear=True):
                    session = profiles.read_profile(root, rom)
                    assert session['players'] == '1' and fh2.online(session)
                    assert not session['fh2']['server'] and session['fh2']['publish'] is public
                    assert session['fh2']['room_name'] == LOBBY
                    assert fh2.internet_join(session, j1) == 0
                    assert fh2.internet_host(session, j1, 'linked') == expected
                    assert fh2.online_assets(session, path.stem) and not fh2.online_assets(session, 'another')
                    assert session['fh2']['rivals'] == 'pro'
                    rules = fh2.race_rules(session['fh2'], True)
                    assert rules['rivals'] == 'average' and rules['infected_count'] == 9
                    assert rules['grid_mode'] == 'last'
                    assert rules['ai_free'] is rules['ai_king'] is False
                    for broken in ({'server': ROOM}, dict(app.invitation.rules, room_name='x'*33),
                                   dict(app.invitation.rules, online_infected_count=11),
                                   dict(app.invitation.rules, online_ai_free=1)):
                        request = path.stem + '/freeroam/public/' + json.dumps(broken)
                        with patch.dict(os.environ, {fh2.HOST_REQUEST: request}):
                            try:
                                profiles.read_profile(root, rom)
                            except ValueError:
                                pass
                            else:
                                raise AssertionError('invalid host rules')
                    assert not fh2.internet_host(session, j1, '')
                    assert not fh2.internet_host(session, j1.parent/'j2', 'linked')
                    assert not fh2.internet_host(session, root/'another/j1', 'linked')
                    assert not fh2.online_invitation(profiles.stored_profile(root, first), 'another')
                    with patch.object(net, 'Publisher') as publisher, ExitStack() as cleanup:
                        net.advertise(cleanup, j1, session)
                        assert publisher.called is public
                assert path.read_bytes() == original and config.read_text() == global_online
                assert profiles.read_profile(root, rom)['fh2']['server'] == ROOM
                assert json.loads(remembered.read_text()) == dict(last_rules, publish=public,
                    online_activity='roadtrip' if public else 'freeroam')
            saved = hub.host_options(root, app.games[0])
            assert not saved['publish'] and saved['online_activity'] == 'freeroam'
            assert fh2.server_rules(saved) == last_rules
            previous = json.loads(remembered.read_text())
            del previous['room_name']
            remembered.write_text(json.dumps(previous))
            migrated = hub.host_options(root, app.games[0])
            assert migrated['online_rivals'] == last_rules['online_rivals'] and not migrated['room_name']
            remembered.write_text('{')
            assert hub.host_options(root, app.games[0])['online_rivals'] == 'easy'
        # A genuinely empty list also allows hosting; return must never start the game.
        app = hub.Online(root, rom=first, windowed=True)
        finish(app.games[0].rooms)
        assert not app.items()
        app.action('guide')
        assert app.host.publish and app.host.activity == 'freeroam'
        app.action('back')
        app.action('back')
        assert not app.run()


def check_online():
    previous = lang.get_language()
    try:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            protocol()
            guest_relay()
            browser(root)
            pairing(root)
            controller(root)
            online_launcher(root / 'online')
            online_host(root / 'hosting')
    finally:
        lang.set_language(previous)
    print('FH2 online directory, HC status, controller and device pairing passed.')


if __name__ == '__main__':
    check_online()
