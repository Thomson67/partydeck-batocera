"""Dedicated BOIII runtime checks. Only loopback traffic, no real game or Steam install."""
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import partydeck_bo3_dedicated as ds
import partydeck_bo3_online as ezz


class SteamInstall(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.wine = Path('/usr/wine/wine-tkg/bin/wine')
        binaries = patch.object(ds, 'STEAM_FILES', {ds.BINARY:hashlib.sha256(b'official').hexdigest()})
        binaries.start()
        self.addCleanup(binaries.stop)

    def payload(self, path, binary=b'official'):
        server = path/'UnrankedServer'
        (server/'zone').mkdir(parents=True)
        for f in ('core_common.ff','mp_common.ff'):
            (server/'zone'/f).write_bytes(b'content')
        (server/ds.BINARY).write_bytes(binary)
        return server

    def test_auto_install_from_panel(self):
        from partydeck_bo3_host import Panel
        game = SimpleNamespace(rooms=SimpleNamespace(path=self.root/'rooms.json'),rom=self.root/'BO3.wine')
        def fetch(client, library, wine, emit, native):
            self.assertEqual(client.parent, library.parent)
            self.assertNotEqual(client, library)
            self.assertFalse(native)
            self.payload(library)
            (client/'logs').mkdir()
            (client/'logs/console_log.txt').write_bytes(b"Success! App '545990' fully installed.\r\n")
            return 7
        with patch.object(ds,'ROOT',self.root), patch.object(ds,'Service') as service, \
                patch.object(ds.shutil,'disk_usage',return_value=SimpleNamespace(free=8<<30)), \
                patch.object(ds,'steam_client'), patch.object(ds,'download_server',side_effect=fetch) as steam:
            panel = Panel(game)
            self.assertFalse(panel.installed)
            screen = Mock()
            panel.action(screen,'launch')
            self.assertTrue(service.call_args.kwargs['setup'])
            result = ds.install(self.root,self.wine,Mock())
            self.assertEqual(result['layout'],'library')
            service.return_value.state = dict(stage='installed',**result)
            service.return_value.poll.return_value = True
            panel.poll(screen)
            self.assertTrue(panel.installed)
            self.assertEqual(panel.rows()[0][1],ds.tr('Démarrer le serveur'))
            screen.join_owner.assert_not_called()
            self.assertTrue(ds.installed(self.root))
            ds.install(self.root,self.wine,Mock())
            for _ in range(3):
                reopened = Panel(game)
                reopened.action(screen, 'launch')
                service.assert_called_with(game.rom, reopened.cfg, setup=False)
                reopened.close()
            steam.assert_called_once()

    def test_client_fallback(self):
        def fetch(client, library, wine, emit, native):
            if native:
                return 1
            self.payload(client/'steamapps/common/Call of Duty Black Ops III')
            return 0
        with patch.object(ds.shutil,'disk_usage',return_value=SimpleNamespace(free=8<<30)), \
                patch.object(ds,'steam_client'),patch.object(ds,'download_server',side_effect=fetch) as steam:
            result = ds.install(self.root,Path('/usr/wine/wine-tkg/lib/wine/x86_64-unix/wine64'),Mock())
            self.assertEqual([c.args[-1] for c in steam.call_args_list],[True,False])
            self.assertEqual(result['layout'],'common')
            self.assertTrue(ds.installed(self.root))

    def test_incomplete_or_unverified(self):
        client, library = self.root/'client', self.root/'library'
        client.mkdir()
        (client/'output.txt').write_bytes(b'FAILED (Service Unavailable)')
        server = self.payload(library)
        with self.assertRaises(ValueError):
            ds.finish_install(self.root,client,library,7)
        (client/'output.txt').write_bytes(b"Success! App '545990' fully installed.")
        (server/ds.BINARY).write_bytes(b'changed')
        with self.assertRaises(ValueError):
            ds.finish_install(self.root,client,library,7)
        (server/'zone/core_common.ff').unlink()
        with self.assertRaises(ValueError):
            ds.finish_install(self.root,client,library,0)
        self.assertFalse(ds.installed(self.root))

    def test_progress(self):
        self.assertEqual(ds.steam_progress(b'Update state (0x61) downloading, progress: 9.25 (360874880 / 3900040220)'),('steam',9))
        self.assertEqual(ds.steam_progress(b'downloading, progress: 99.1%\nverifying update, progress: 18.00 (12 / 66)'),('verify',18))
        self.assertIsNone(ds.steam_progress(b'Loading Steam API...'))

    def test_partial_install_preserved_on_retry(self):
        client, library = self.root/'client', self.root/'library'
        client.mkdir()
        old = self.payload(self.root)
        (old/'zone/core_common.ff').write_bytes(b'')
        (old/'custom.cfg').write_text('keep')
        self.assertFalse(ds.installed(self.root))
        new = self.payload(library)
        rename = Path.rename
        def fail_move(path, target):
            if path == new:
                raise OSError('move failed')
            return rename(path, target)
        with patch.object(Path, 'rename', fail_move), self.assertRaises(OSError):
            ds.finish_install(self.root, client, library, 0)
        self.assertEqual((old/'custom.cfg').read_text(), 'keep')
        self.assertEqual(ds.finish_install(self.root, client, library, 0), 'library')
        self.assertTrue(ds.installed(self.root))
        backup, = self.root.glob('UnrankedServer.incomplete-*')
        self.assertEqual((backup/'custom.cfg').read_text(), 'keep')

    def test_native_loader(self):
        actual = Path('/usr/wine/wine-tkg/lib/wine/x86_64-unix/wine64')
        with patch.object(Path,'is_file',return_value=True),patch.object(ds.subprocess,'run') as check:
            check.side_effect = [OSError(), OSError(), None]
            self.assertEqual(ds.wine_binary(), actual)
            self.assertEqual(ds.wine_tools(actual), self.wine.parent)
            self.assertEqual(ds.wine_tools(self.wine), self.wine.parent)


class Dedicated(unittest.TestCase):
    def test_zombies_command(self):
        wine = Path('wine')
        original = [wine, './boiii.exe', '-dedicated', '-noupdate', '-no-mod-update',
                    '-nosnd', '-headless', '-quiet-crash']
        for public in (False, True):
            for port in ds.PORTS:
                options = ['+set', 'net_port', str(port), '+set', 'sv_lanOnly', '1',
                           '+exec', 'partydeck.cfg']
                mp = ds.Settings(port=port, public=public, key='Test-67')
                self.assertEqual(ds.server_command(wine, mp), original + options)
                zm = ds.Settings(mode='zm', rule='zclassic', players=4, port=port,
                                 public=public, maps=('zm_castle', 'zm_temple'), key='Test-67')
                self.assertEqual(ds.server_command(wine, zm), original + ['-mitigatepacketspam'] + options)
                self.assertIn('map zm_castle map zm_temple', zm.config())
                self.assertNotIn('mitigatepacketspam', zm.config())

    def test_native_worker(self):
        # A stock Batocera image may lack the util-linux unshare executable.
        cfg = ds.Settings(key='Test-67', public=True)
        process = Mock(stdin=io.BytesIO(), stdout=io.BytesIO(b''))
        with patch.object(ds.subprocess, 'Popen', return_value=process) as launch:
            worker = ds.Service(Path('BO3.wine'), cfg)
            self.assertEqual(launch.call_args.args[0][0], sys.executable)
            self.assertNotIn(cfg.key, repr(launch.call_args))
            self.assertEqual(json.loads(process.stdin.getvalue())['key'], cfg.key)
            worker.close()
            self.assertTrue(process.stdin.closed)
        # Never continue with public mounts when Linux declines isolation.
        with patch('ctypes.CDLL') as system, patch('os.fork') as fork:
            system.return_value.unshare.return_value = -1
            with self.assertRaises(OSError):
                ds.isolate()
            system.return_value.mount.assert_not_called()
            fork.assert_not_called()

    def test_ezz_data(self):
        with tempfile.TemporaryDirectory() as work:
            prefix = Path(work)
            for user in ('steamuser','root'):
                data = ds.data_target(prefix, 'C:\\users\\'+user+'\\AppData\\Local')
                self.assertEqual(data, prefix/'drive_c/users'/user/'AppData/Local/boiii/data')
            for invalid in (r'Z:\users\root\AppData\Local', r'C:\users\..\AppData\Local', '%LOCALAPPDATA%'):
                with self.assertRaises(ValueError):
                    ds.data_target(prefix, invalid)

    def test_validation(self):
        for change in (dict(title='x\nquit'),dict(title='a"'),dict(title='   '),dict(key='abc'),
                       dict(key='abc;quit'),dict(key='a"bc'),dict(key='xx\nxx'),dict(rule='tdm;quit'),
                       dict(maps=['../mp_x']),dict(maps=()),dict(maps=ds.MP[:9]),dict(maps=[ds.MP[1]]*2),
                       dict(maps=['zm_zod']),dict(mode='cp'),dict(port=1),dict(public=1),dict(players=True),
                       dict(players=19),dict(bots=12),dict(minutes=9999),dict(score=-1),
                       dict(upnp=True),dict(upnp=1,public=True),
                       dict(mode='zm',rule='zclassic',maps=['zm_tomb'],players=4,bots=1)):
            with self.subTest(field=next(iter(change))), self.assertRaises(ValueError):
                ds.Settings(**change).config()

    def test_maps(self):
        for rule in ds.RULES:
            for n in range(18):
                cfg = ds.Settings(maps=ds.MP[:8], rule=rule, players=18, bots=n)
                data = cfg.config()
                self.assertIn('set sv_lanOnly "1"', data)
                self.assertIn('gametype '+rule+' map mp_biodome map mp_sector', data)
                total = n+1 if n else 0
                self.assertIn('set bot_maxFree "%d"' % (total if rule == 'dm' else 0), data)
                self.assertIn('set bot_maxAxis "%d"' % (0 if rule == 'dm' else (total+1)//2), data)
                self.assertIn('set bot_maxAllies "%d"' % (0 if rule == 'dm' else total//2), data)
        for m in ds.ZM:
            cfg = ds.Settings(mode='zm', rule='zclassic', players=4, maps=(m,), key='Ty_8', public=True)
            data = cfg.config()
            self.assertIn('set sv_lanOnly "0"', data)
            self.assertIn('set g_password "Ty_8"', data)
            self.assertIn('gametype zclassic map '+m, data)
            self.assertNotIn('Ty_8', repr(cfg))
            self.assertNotIn('bot_', data)
            self.assertNotIn('rcon', data)

    def test_ready(self):
        cfg = ds.Settings(key='Ty_8')
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind(('127.0.0.1',0))
            sock.settimeout(2)
            def server():
                payload, addr = sock.recvfrom(1024)
                nonce = payload.split(b' ')[1]
                sock.sendto(ezz.PREFIX+b'infoResponse\n\\challenge\\'+nonce+
                            rb'\gamename\T7\dedicated\1\protocol\8\mapname\mp_biodome\playmode\1'
                            rb'\gametype\tdm\hostname\PartyDeck BO3\clients\5\bots\3\sv_maxclients\12\isPrivate\1', addr)
            t = threading.Thread(target=server)
            t.start()
            info = ds.probe(sock.getsockname()[1])
            t.join()
        self.assertTrue(ds.ready(cfg, info))
        self.assertEqual((info.players, info.bots), (2,3))
        for change in (dict(locked=False),dict(map_name='core_frontend'),dict(mode='zm'),dict(room_name='Elsewhere')):
            self.assertFalse(ds.ready(cfg, replace(info, **change)))

    def test_view(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            server, client, data = root/'UnrankedServer',root/'client',root/'data'
            for path in (server/'zone', client/'zone', data/'lobby_scripts'):
                path.mkdir(parents=True)
            (server/ds.BINARY).write_bytes(b'steam')
            (client/'extra.dll').write_bytes(b'client')
            (client/'zone/zm_zod.ff').write_bytes(b'game')
            (client/'zone/partydeck.cfg').write_text('original')
            (server/'zone/mp_sector.ff').write_bytes(b'steam')
            (client/'zone/mp_sector.ff').write_bytes(b'game')
            cfg = ds.Settings(mode='zm', rule='zclassic', players=4, maps=('zm_zod',))
            with patch.object(ds,'STEAM_FILES',{ds.BINARY:hashlib.sha256(b'steam').hexdigest()}):
                view = ds.game_view(root,server,client,data,cfg,b'ezz')
            self.assertEqual((view/'zone/zm_zod.ff').read_bytes(), b'game')
            self.assertEqual((view/'zone/mp_sector.ff').read_bytes(), b'steam')
            self.assertEqual((client/'zone/partydeck.cfg').read_text(), 'original')
            self.assertFalse((view/'extra.dll').exists())
            self.assertEqual((view/'zone/partydeck.cfg').read_text(), cfg.config())

    def test_owner(self):
        cfg = ds.Settings(key='Ty_8')
        template = ROOT/'plugins/BO3/partydeck_online.lua'
        with self.assertRaises(ValueError):
            ezz.selection('connect','127.0.0.1:27018')
        with self.assertRaises(ValueError):
            ezz.selection('owner','127.0.0.1:27018')
        with ds.owner_ticket(cfg) as token:
            self.assertNotIn(cfg.key, token)
            ticket = ds.owner_file(token)
            self.assertEqual(ticket.stat().st_mode & 0o777, 0o600)
            with patch.object(ezz, 'GUEST_FILE', ticket):
                script = ezz.ui_script(template, ('owner',token))
                self.assertIn(b'127.0.0.1:27018',script)
                self.assertNotIn(cfg.key.encode(), script)
                with self.assertRaises(ValueError):
                    ezz.ui_script(template, ('owner','27019-'+token[6:]))
        self.assertFalse(ticket.exists())

    def test_port_lease(self):
        with patch.object(ds, 'Gateway') as gateway, patch.object(ds.time, 'monotonic', return_value=0) as clock:
            router = gateway.return_value
            lease = ds.PortLease(27018)
            owned = (True, lease.label, True, 300)
            router.read.side_effect = [None, owned, owned, owned, owned, None]
            router.add.return_value = 0
            self.assertEqual(lease.update(), 'active')
            gateway.assert_called_once_with(27018)
            clock.return_value = 149
            self.assertEqual(lease.update(), 'active')
            router.add.assert_called_once_with(lease.label)
            clock.return_value = 151
            self.assertEqual(lease.update(), 'active')
            self.assertEqual(router.add.call_count, 2)
            lease.close()
            lease.close()
            router.remove.assert_called_once()

    def test_leave_existing_rules_alone(self):
        for same in (True, False):
            with patch.object(ds,'Gateway') as gateway:
                router = gateway.return_value
                router.read.return_value = (same, b'Manual', True, 0)
                lease = ds.PortLease(27018)
                self.assertEqual(lease.update(), 'existing' if same else 'busy')
                lease.close()
                router.add.assert_not_called()
                router.remove.assert_not_called()
        with patch.object(ds,'Gateway') as gateway:
            router = gateway.return_value
            lease = ds.PortLease(27018)
            router.add.return_value = 0
            router.read.side_effect = [None, (True, lease.label, True, 300)] + [(True,b'Other',True,0)]*2
            self.assertEqual(lease.update(), 'active')
            lease.close()
            router.remove.assert_not_called()
        with patch.object(ds,'Gateway',side_effect=OSError):
            self.assertEqual(ds.PortLease(27018).update(), 'unavailable')

    def test_refuse_permanent_lease(self):
        with patch.object(ds,'Gateway') as gateway:
            router = gateway.return_value
            lease = ds.PortLease(27018)
            router.add.return_value = 0
            permanent = (True, lease.label, True, 0)
            router.read.side_effect = [None, permanent, permanent, None]
            self.assertEqual(lease.update(), 'unavailable')
            router.remove.assert_called_once()

    def test_upnp_opt_in(self):
        from partydeck_bo3_host import Panel
        with tempfile.TemporaryDirectory() as work:
            game = SimpleNamespace(rooms=SimpleNamespace(path=Path(work)/'rooms.json'))
            panel = Panel(game)
            self.assertNotIn('upnp', dict((k,v) for k,_,v in panel.rows()))
            panel.cycle('public', 1)
            self.assertFalse(panel.cfg.upnp)
            panel.cycle('upnp', 1)
            self.assertTrue(panel.cfg.upnp)
            panel.cfg.key = 'Dial-99'
            panel.remember()
            saved = json.loads(panel.path.read_text())
            self.assertNotIn('key', saved)
            self.assertNotIn('Dial-99', panel.path.read_text())
            restored = Panel(game)
            self.assertTrue(restored.cfg.public and restored.cfg.upnp and restored.needs_password)
            self.assertFalse(restored.cfg.key)
            self.assertIsNone(restored.service)
            panel.cycle('public', -1)
            self.assertFalse(panel.cfg.upnp)
            panel.remember()
            self.assertFalse(Panel(game).cfg.upnp)

    def test_saved_modes_and_old_settings(self):
        from partydeck_bo3_host import Panel, lobby_settings
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)/'rooms.json'
            game = SimpleNamespace(rooms=SimpleNamespace(path=path))
            file = path.with_suffix('.dedicated.json')
            file.write_text(json.dumps(dict(title='Team', mode='mp', maps=list(ds.MP[1:4]),
                players=8, bots=5, skill=3, rule='dom', minutes=20, score=150, port=27021, join=False)))
            panel = Panel(game)
            self.assertFalse(panel.cfg.public or panel.cfg.upnp or panel.cfg.join)
            mp = replace(panel.cfg)
            self.assertEqual((mp.maps, mp.port, mp.bots), (ds.MP[1:4], 27021, 5))
            panel.cycle('mode', 1)
            panel.cycle('count', 1)
            panel.cycle('map0', 1)
            panel.cycle('players', -1)
            zm = replace(panel.cfg)
            panel.remember()
            again = Panel(game)
            self.assertEqual(again.cfg, zm)
            again.cycle('mode', -1)
            self.assertEqual(again.cfg, mp)
            again.remember()
            back = Panel(game)
            back.cycle('mode', 1)
            self.assertEqual(back.cfg, zm)
            file.write_text('{"public": "yes", "upnp": true, "key": "bad"}')
            self.assertEqual(Panel(game).cfg, ds.Settings())
            file.write_text('not json')
            self.assertEqual(Panel(game).cfg, ds.Settings())
            path.with_suffix('.host.json').write_text('{"public":true,"mode":"friend","dedicated":false}')
            self.assertFalse(lobby_settings(path)['public'])

    def test_roundtrip(self):
        import partydeck_online as hub
        from partydeck_bo3_host import Panel
        with tempfile.TemporaryDirectory() as work:
            base = Path(work)
            rom = base/'Black Ops III.wsquashfs'
            rom.touch()
            game = hub.Source('BO3', rom, SimpleNamespace(path=base/'settings.json'), ds.bo3.ADAPTER)
            screen = Mock()
            screen.run.return_value = True
            screen.join_owner.side_effect = lambda selected: setattr(screen, 'invitation', hub.Invitation(selected,'owner'))
            screen.dedicated = panel = Panel(game)
            panel.cfg.key = 'Test-67'
            panel.installed = True
            with patch.object(ds,'Service') as service:
                panel.action(screen,'launch')
                service.assert_called_once_with(rom,panel.cfg,setup=False)
            live = service.return_value
            live.state = {'stage':'boot'}
            live.poll.return_value = True
            panel.poll(screen)
            screen.join_owner.assert_not_called()
            live.state = {'stage':'ready'}
            panel.poll(screen)
            panel.poll(screen)
            screen.join_owner.assert_called_once_with(game)
            returned = Mock()
            returned.selected_source.return_value = game
            returned.filter = 1
            returned.run.return_value = False
            def start(args, env):
                self.assertNotIn(panel.cfg.key, repr(args)+repr(env))
                token = env[ezz.REQUEST].split('/')[-1]
                self.assertTrue(ds.owner_file(token).is_file())
                live.close.assert_not_called()
                return SimpleNamespace(returncode=0)
            with patch.object(hub,'Online',side_effect=[screen,returned]), \
                    patch.object(hub,'stored_profile',return_value={'adapter':game.adapter,'split':'auto'}), \
                    patch.object(hub.subprocess,'run',side_effect=start):
                self.assertEqual(hub.launch(base,rom),0)
            self.assertIs(returned.dedicated,panel)
            live.close.assert_called_once()
            self.assertIsNone(panel.service)


if __name__ == '__main__':
    unittest.main()
