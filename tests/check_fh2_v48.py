"""Exercise the published FH2 mirror without a game or an installed PartyDeck."""
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import sys
import threading
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

import partydeck_dependencies as deps
import partydeck_fh2 as fh
import partydeck_fh2_assets as assets


def check_arena_counts(server):
    """Run the generated relay's arena planner up to its call to spawn the cars."""
    with patch.dict(sys.modules), patch.object(sys, 'path', [str(server), *sys.path]):
        import pd_rivals as drivers
        from gameopts import RACE_MODE_INFECTION, RACE_MODE_KING

        for tag, event, humans, expected in (
                ('Infection', None, 2, 7), ('King', None, 2, 4),
                ('King', RACE_MODE_INFECTION, 2, 7), ('Infection', RACE_MODE_KING, 2, 4),
                ('Infection', None, 8, 4), ('Infection', None, 12, 0)):
            peers = {i: SimpleNamespace(addr=i, index=i, synced=True, user=i+1) for i in range(humans)}
            trip = Mock(winner=0, cand={'classes': [255]}) if event is not None else None
            if trip:
                trip.race.return_value = 123
            relay = Mock(peers=peers, participants=list(peers.values()), free=list(range(humans, 11)),
                         bots=[], names={}, tag={'name': tag}, rt=trip, leader=0, lobby_log={}, kind='test')
            ai = Mock(styles={str(i): {} for i in range(10)}, cars={1: (1, 2, .5)})
            ai.fleet.side_effect = lambda cars, count, designs: [cars[0]] * count
            ai.candidates.return_value = [(1, 2, .5)]
            with patch.multiple(drivers.gameopts, merge=lambda _: (1, 1), fields=lambda *_: {}), \
                    patch.multiple(drivers, arena_data=lambda *_: (1, event, [], []), Arena=Mock(),
                                   DriveMap=Mock(), player_values=lambda *_: {103: 1}, objects=Mock(),
                                   pd_paint_fleet=lambda ai, r, src, fleet, *args: fleet):
                drivers.arena_begin(ai, relay, 12)
            if expected:
                relay.bots_add.assert_called_once()
                assert len(relay.bots_add.call_args.args[1]) == expected
            else:
                relay.bots_add.assert_not_called()


def check_online_races(base, packages, online):
    """Run the published relay without a socket, a game or an actual playit association."""
    area = base / 'internet-races' / 'j1' / 'fh2'
    plugins = area / 'mods/Forza Horizon 2/Horizon Connect/plugins'
    server = plugins / 'HorizonConnect/server'
    for mode in (1, 2):
        fh.setup_plugins(area, packages, 'J1', 'online', True, agent_id='1234567812345678',
                         internet=mode, rivals='average', grid_mode='last', king_count=4, infected_count=7,
                         ai_modes=(True, False, True, True), lobby_name="L'été #67")
        assert (plugins/'HorizonConnect.dll').read_bytes() == online
        cfg = fh.ini((plugins/'HorizonConnect.ini').read_bytes())
        assert cfg['online']['OpenToLan'] == cfg['PartyDeck']['Split'] == '0'
        assert cfg['PartyDeck']['InternetHost'] == str(mode)
        assert (server/'partydeck-rivals.txt').read_text() == 'average last'
        service = (server/'fh2srv.py').read_bytes()
        assert b"'profiles': DRIVATARS" in service and b'X-PartyDeck-Session' not in service
        script = (server/'relay.py').read_bytes()
        assert b'FH2O?' in script and not any(k in script for k in (b'PDH2?', b'PDS2?', b'PDT2', b'PDR2?'))
        assert not (server/'partydeck-designs.json').exists()
        for name, digest in assets.FILES.items():
            if name.endswith(('.nav', '.pdr')):
                assert sha256((server / Path(name).name).read_bytes()).hexdigest() == digest
        check_arena_counts(server)
        with patch.dict(sys.modules), patch.object(sys, 'path', [str(server), *sys.path]):
            import relay
            import pd_rivals
            udp = Mock()
            with patch.object(relay, 'open_socket', return_value=udp), patch.object(threading, 'Thread'), \
                    patch.object(pd_rivals, 'Rivals') as planner:
                planner.return_value.styles = {'driver': {}}
                planner.return_value.cars = {1: ()}
                planner.return_value.grid_mode = 'last'
                free = relay.start(None, threading.Lock(), leader_xuid=15, gamedb='test', profiles=['driver'])
                assert planner.call_count == 2
                planner.assert_called_with('average', 'test', ['driver'], 'last')
            trip = free.hub.worlds['roadtrip']
            assert free.pd_mode_enabled() == ('freeroam', True)
            assert trip.pd_mode_enabled() == ('roadtrip', False)
            assert hasattr(trip.rt, 'party_drive')
            # The public directory counts humans only, even when the grid is full of bots.
            free.peers = {i: SimpleNamespace(user=i, is_bot=i > 2) for i in range(1, 11)}
            address = ('127.0.0.1', 12345)
            udp.recvfrom.side_effect = [(b'FH2O?', address), StopIteration]
            try:
                free.hub.run()
            except StopIteration:
                pass
            udp.sendto.assert_called_once()
            data, target = udp.sendto.call_args.args
            assert target == address and data.startswith(b'FH2O!')
            info = json.loads(data[5:])
            assert info['room'] == "L'été #67"
            assert info['players'] == 2 and info['roadtrip'] == 0
        # A previous host may join as a guest. No local AI or LAN-only settings may survive.
        fh.setup_plugins(area, packages, 'J1', 'online', True, server='93.184.216.34:12345',
                         joining=mode, rivals='expert')
        assert (server/'partydeck-rivals.txt').read_text() == 'off'
        assert b'private_rivals' not in (server/'relay.py').read_bytes()
        assert b'party_drive' not in (server/'roadtrip.py').read_bytes()
        assert b'X-PartyDeck-Session' not in (server/'fh2srv.py').read_bytes()
        fh.setup_plugins(area, packages, 'J1', 'online', True, agent_id='1234567812345678',
                         internet=mode, rivals='average', ai_modes=(False,)*4)
        assert b'partydeck-room.txt' not in (server/'relay.py').read_bytes()
        assert not (server/'partydeck-room.txt').read_bytes()
        assert (server/'partydeck-rivals.txt').read_text() == 'off'
        assert b'private_rivals' not in (server/'relay.py').read_bytes()
        assert b'party_drive' in (server/'roadtrip.py').read_bytes()


def check_online_amd(launcher):
    from partydeck_display import GPU
    rx = GPU('0000:03:00.0', '1002:7550', 'RX 9070 XT')
    apu = GPU('0000:0a:00.0', '1002:15bf', '780M')
    intel = GPU('0000:00:02.0', '8086:1234', 'Intel')
    profile = dict(adapter='fh2', play_mode='online', fh2=fh.defaults())
    for cards, selectors, enabled in (
            ([rx], {}, True), ([apu], {}, True), ([rx, apu], {}, True), ([], {}, False),
            ([intel], {}, False), ([rx, intel], {}, False),
            ([rx, intel], {'DRI_PRIME': rx.prime}, True),
            ([rx, intel], {'DRI_PRIME': intel.prime}, False),
            ([rx, intel], {'MESA_VK_DEVICE_SELECT': '1002:7550!'}, True),
            ([rx], {'__NV_PRIME_RENDER_OFFLOAD': '1'}, False)):
        with patch.dict(os.environ, selectors, clear=True), patch('partydeck_display.discover_gpus', return_value=cards):
            assert fh.select_online_amd(profile, os.environ) is enabled
            assert fh.use_single_queue(profile) is enabled
            launch = launcher(enabled)
            for flag in ('VK_LAYER_FH2_measure47', 'single_queue', 'no_descriptor_heap',
                         'VK_EXT_descriptor_buffer', 'pipeline_library_app_cache'):
                assert (flag in launch) == enabled, flag
            for key in ('partydeck-vkd3d-', 'VKD3D_DEBUG=err', 'VKD3D_LOG_FILE', 'heap fault'):
                assert key not in launch, key
            disabled = dict(profile, fh2=dict(profile['fh2'], online_amd=False))
            assert not fh.select_online_amd(disabled, os.environ) and not fh.use_single_queue(disabled)
            assert fh.ONLINE_AMD not in os.environ
            assert not fh.select_online_amd(dict(profile, play_mode='lan'), os.environ)


def check_mangohud_lookup(binary):
    """Repeat the Vulkan query made by Batocera's MangoHud before device creation."""
    if sys.platform != 'linux' or os.uname().machine != 'x86_64':
        return
    import ctypes as c

    # VkNegotiateLayerInterface from vk_layer.h. No Vulkan driver or GPU needed.
    lookup = c.CFUNCTYPE(c.c_void_p, c.c_void_p, c.c_char_p)

    class Interface(c.Structure):
        _fields_ = [('sType', c.c_int), ('pNext', c.c_void_p), ('version', c.c_uint32),
                    ('get_instance_proc', lookup), ('get_device_proc', c.c_void_p),
                    ('get_physical_device_proc', c.c_void_p)]

    layer = c.CDLL(str(binary))
    negotiate = layer.vkNegotiateLoaderLayerInterfaceVersion
    negotiate.argtypes = [c.POINTER(Interface)]
    negotiate.restype = c.c_int
    interface = Interface(sType=1, version=2)
    assert negotiate(c.byref(interface)) == 0 and interface.version == 2
    assert interface.get_instance_proc(None, b'vkCreateInstance')
    assert interface.get_instance_proc(None, b'vkCreateDevice')
    assert not interface.get_instance_proc(None, b'vkDestroyInstance')


def check_release(source):
    def local(url, timeout):
        return (source / url.rsplit('/', 1)[1]).open('rb')

    with tempfile.TemporaryDirectory() as folder, patch.object(deps, 'urlopen', side_effect=local) as get:
        base = Path(folder).resolve()
        root = base / 'dependencies/fh2'
        assets.prepare(base)
        assert get.call_count == 1
        assert len(assets.FILES) == 105
        for name, digest in assets.FILES.items():
            assert sha256((root / name).read_bytes()).hexdigest() == digest
        layer = root / assets.LAYER
        binary, manifest = layer / 'sonde47.so', layer / 'sonde47.json'
        check_mangohud_lookup(binary)
        with patch.object(assets, 'package', side_effect=AssertionError('unexpected fetch')):
            assets.prepare(base)
        marker = layer / 'local.txt'
        marker.write_bytes(b'keep')
        # Exercise the production layer lookup without installing anything in /userdata.
        def redirected(*parts):
            path = Path(*parts)
            if path == Path('/userdata/system/windows-party/dependencies/fh2') / assets.LAYER:
                return layer
            return path

        def launcher(enabled=True):
            anchor = 'true "$PWD" "${WINEPOINT:-${GAMENAME}}" "${WINE}" && '
            with patch('partydeck_anchor.instrument_native', return_value=anchor * 8), \
                    patch('pathlib.Path', side_effect=redirected):
                return fh.instrument('', ['true'], single_queue=enabled, amd_layer=True)

        assert 'VK_LAYER_FH2_measure47' in launcher()
        check_online_amd(launcher)
        assert f'VK_ADD_LAYER_PATH="/userdata/system/windows-party/dependencies/fh2/{assets.LAYER}$' in launcher()
        # Upgrading from the pre-MangoHud v48 must leave the previous layer intact.
        previous = layer.parent / 'sonde47.so'
        previous.write_bytes(b'old v48')
        binary.unlink()
        assert 'VK_LAYER_FH2_measure47' not in launcher()
        assets.prepare(base)
        assert previous.read_bytes() == b'old v48' and 'VK_LAYER_FH2_measure47' in launcher()
        manifest.unlink()
        assert 'VK_LAYER_FH2_measure47' not in launcher()
        binary.write_bytes(b'broken')
        assets.prepare(base)
        assert marker.read_bytes() == b'keep'
        assert 'VK_LAYER_FH2_measure47' in launcher()
        assert get.call_count == 1
        assert binary.read_bytes().startswith(b'\x7fELF') and manifest.is_file()
        if os.name == 'posix':
            manifest.unlink()
            manifest.symlink_to(marker)
            try:
                assets.prepare(base)
            except ValueError:
                assert marker.read_bytes() == b'keep'
            else:
                raise AssertionError('redirected layer manifest accepted')
            manifest.unlink()
            assets.prepare(base)

        # The installed module lives next to dependencies. Test that same layout.
        packages = [deps.package(name, base) for name in (fh.LOADER, fh.CONNECT, fh.PLUGIN)]
        with ZipFile(packages[2]) as bundle:
            original = bundle.read('HorizonConnect-PartyDeck.dll')
            online = bundle.read('HorizonConnect-Online.dll')
            assert sha256(online).hexdigest() == 'bc06267b45007f898eff3a210e135e85c6e244d15962e8b10134ac47288a5e88'
            protected = bundle.read('HorizonConnect-Protected.dll')
            assert sha256(protected).hexdigest() == 'c253e26c8aa7f1beaa6f5b61000fd17e69fefe277419ab0761841dfe184b78fe'
        for mode in (1, 2):
            area = base / 'internet' / 'j1' / 'fh2'
            _, options = fh.setup_plugins(area, packages, 'J1', 'online', True,
                                         agent_id='1234567812345678', internet=mode)
            plugins = area / 'mods/Forza Horizon 2/Horizon Connect/plugins'
            assert (plugins/'HorizonConnect.dll').read_bytes() == online
            assert fh.ini(options)['Compatibility']['DisableParentalLocks'] == '1'
            cfg = fh.ini((plugins/'HorizonConnect.ini').read_bytes())
            assert cfg['PartyDeck']['InternetHost'] == str(mode) and not cfg['PartyDeck']['Relay']
            assert cfg['online']['OpenToLan'] == '0' and cfg['online']['SecretName'] == 'partydeck-playit.txt'
            assert cfg['PartyDeck']['InternetJoin'] == '0'
            endpoint = (socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP, '', ('93.184.216.34', 12345))
            with patch.object(socket, 'getaddrinfo', return_value=[endpoint]) as resolve:
                fh.setup_plugins(area, packages, 'J1', 'online', True, server='example.ply.gg:12345', joining=mode)
            resolve.assert_called_once_with('example.ply.gg', 12345, socket.AF_INET, socket.SOCK_DGRAM)
            cfg = fh.ini((plugins/'HorizonConnect.ini').read_bytes())
            assert (plugins/'HorizonConnect.dll').read_bytes() == online
            assert cfg['PartyDeck']['InternetJoin'] == str(mode) and cfg['PartyDeck']['InternetHost'] == '0'
            fh.setup_plugins(area, packages, 'J1', 'online', True, agent_id='1234567812345678',
                             internet=mode, locked_port=32194, room_voice=True, lobby_name="Club 67")
            named = (plugins/'HorizonConnect/server/relay.py').read_bytes()
            assert b"info['room']" in named and b"info['voice']" in named
            assert (plugins/'HorizonConnect.dll').read_bytes() == protected
            locked = fh.ini((plugins/'HorizonConnect.ini').read_bytes())
            assert locked['online']['LocalPort']=='32194' and locked['online']['OpenToLan']=='0'
            assert locked['PartyDeck']['InternetHost']==str(mode) and locked['PartyDeck']['Voice']=='2'
            fh.setup_plugins(area, packages, 'J1', 'online', True, server='example.ply.gg:12345',
                             joining=mode, locked_port=32195)
            assert (plugins/'HorizonConnect.dll').read_bytes() == online
            protected_guest = fh.ini((plugins/'HorizonConnect.ini').read_bytes())
            assert protected_guest['PartyDeck']['Relay']=='127.0.0.1:32195'
            assert protected_guest['online']['LocalPort']=='5101'
            assert cfg['PartyDeck']['Relay'] == '93.184.216.34:12345'
            assert cfg['PartyDeck']['HostMode'] == cfg['PartyDeck']['AutoJoin'] == cfg['online']['OpenToLan'] == '0'
        with patch.object(fh, '__file__', str(base / 'partydeck_fh2.py')):
            check_online_races(base, packages, online)
            for seat, digest in (
                    ('j1', '34914fe080ff3999c7dd5ba27799e836596617e56a11e24ce96fc4520ee064cd'),
                    ('j2', 'd4b616bb8549afcb54321bacc82104f3219acbbb7481fc57b500b23e83f5dce0')):
                area = base / 'game' / seat / 'area'
                fh.setup_plugins(area, packages, seat, '192.168.247.11', seat == 'j1',
                                 split=True, host_mode='roadtrip', rivals='average', king_count=4, infected_count=7)
                plugins = area / 'mods/Forza Horizon 2/Horizon Connect/plugins'
                dll = (plugins / 'HorizonConnect.dll').read_bytes()
                assert dll != original and sha256(dll).hexdigest() == digest
                if seat == 'j1':
                    server = plugins / 'HorizonConnect/server'
                    assert (server / 'partydeck-rivals.txt').read_text() == 'average random'
                    for name in ('relay.py', 'pd_rivals.py', 'pd_routes.py', 'fh2srv.py'):
                        compile((server / name).read_bytes(), name, 'exec')
                    assert b'PD_KING_COUNT = 4' in (server / 'pd_rivals.py').read_bytes()
                    assert b'PD_INFECTED_COUNT = 7' in (server / 'pd_rivals.py').read_bytes()
                    check_arena_counts(server)
                    for name, expected in assets.FILES.items():
                        if name.endswith(('.nav', '.pdr')):
                            assert sha256((server / Path(name).name).read_bytes()).hexdigest() == expected
        print('FH2 v48 installation, offline reuse, repair, host, guest and AI navigation passed.')
