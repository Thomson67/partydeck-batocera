"""FH2 smoke test, no game required. Set FH2_MIRROR to a local fh2/ mirror
for an additional test with the real ZIPs and private UMU mounts on Linux.
"""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import partydeck_dependencies as deps
import partydeck_es as es
import partydeck_fh2 as fh
import partydeck_profiles as profiles
import partydeck_umu as umu
from partydeck_private_lan import PrivateLAN


def rejects(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(fn)


def runner(root, name, direct=True):
    path = root/name
    (path/'bin').mkdir(parents=True)
    (path/'proton').touch()
    binary = path/'bin/wine'
    binary.write_text('#!/bin/bash\n' + ('# UMU_DIRECT_GAME\n' if direct else '') +
                      'echo "$UMU_DIRECT_GAME|$WINEDLLOVERRIDES|$OTHER|$*"\n')
    if not direct:
        binary.write_text('#!/bin/bash\nexit 1\n')
    binary.chmod(0o755)
    return binary


def launchers(root):
    runners = root/'custom'
    runner(runners, 'GE-Proton12-1-UMU', False)
    runner(runners, 'Proton-14-UMU')
    rejects(fh.select_runner, None, runners)
    old = runner(runners, 'GE-Proton11-9-UMU')
    chosen = runner(runners, 'GE-Proton11-16-UMU')
    assert fh.select_runner(old.parents[1].name, runners) == old.parents[1].name
    assert fh.select_runner('wine-tkg', runners) == chosen.parents[1].name
    game = root/'Game with spaces'
    game.mkdir()
    (game/'Azimuth.exe').touch()
    line = ' (cd "${WINEPOINT}/${WINE_DIR}" && WINEPREFIX=$WINEPOINT eval "${WINE_ENV}" "${WINE}" ${VDESKTOP} ${WINE_CMD})\n'
    template = '() {\n if [[ -n "$WINE_LANG" ]]; then\n' + line + ' else\n' + line + ' fi\n}\n'
    src = ''.join('play_'+name + (template.replace('WINEPOINT}/', 'GAMENAME}/') if name=='pc' else template)
                  for name in ('pc', 'wine', 'winetgz', 'squashfs'))
    rejects_source = src.replace('play_wine()', 'legacy()')
    try:
        fh.instrument(rejects_source, ['true'])
    except RuntimeError:
        pass
    else:
        raise AssertionError('unsupported launcher')
    preamble = """WINEPOINT=$1
GAMENAME=$1
WINE_DIR=.
WINE=$2
VDESKTOP=desktop
WINE_CMD=wrong.exe
WINE_ENV='UMU_DIRECT_GAME=0 OTHER=kept WINEDLLOVERRIDES=dxgi=n'
"""
    script = fh.instrument(src, ['true']) + preamble + 'play_pc\nplay_wine\nWINE_LANG=C\nplay_squashfs'
    lines = subprocess.check_output(['bash', '-c', script, 'test', game, chosen], text=True).splitlines()
    assert lines == ['1|dxgi=n;winmm=n,b|kept|Azimuth.exe --skip-launcher --game=1a96545b'] * 3, lines


def sessions(root):
    from partydeck_couch import Model
    rom = root/'Forza Horizon 2 (Azimuth).wsquashfs'
    rom.touch()
    assert fh.matches(rom) and fh.matches(root/'FH2.pc')
    assert not any(fh.matches(root/name) for name in ('FH20.pc', 'Forza Horizon 5.wine',
                                                       'Forza Horizon 2 Presents Fast & Furious.pc'))
    with patch.object(es, 'CONFIG', root/'batocera.conf'), patch.object(subprocess, 'run'):
        es.CONFIG.touch()
        es.write({'play_mode':'lan'})
        es.write({'play_mode':'split'}, rom)
        model = Model(root, rom)
        assert model.data['adapter'] == 'fh2'
        model.data['play_mode'] = 'online'
        model.data['fh2']['server'] = ' FRIEND.ply.gg:12345 '
        model.save()
        profile = profiles.read_profile(root, rom)
        assert fh.online(profile) and es.read(rom) == ({'play_mode':'lan'}, {})
        assert profile['fh2']['server'] == 'friend.ply.gg:12345'
        assert fh.sandbox(profile, None, 0, 'ge')[-1] == 'online'
        rejects(fh.sandbox, profile, PrivateLAN(2), 0, 'ge')
        rejects(fh.sandbox, profile, None, 1, 'ge')
        es.write({'play_mode':'lan'}, rom)
        lan = profiles.read_profile(root, rom)
        assert lan['play_mode'] == 'lan' and len(lan['fh2']['names']) == 8
        rejects(fh.sandbox, lan, None, 0, 'ge')
        assert fh.sandbox(lan, PrivateLAN(2), 1, 'ge')[-1] == '192.168.247.11'
    for bad in ('abc', 'example.com:1\n[bad]', 'bad:0', 'a:70000', 'foo bar:12', None):
        rejects(fh.server_address, bad)
    for name in ('', 'bad-name', 'a\nb', 'a'*16):
        rejects(fh.validate, {'names': [name] + fh.defaults()['names'][1:]})


def downloads(root):
    # A missing chunk or a complete but corrupted assembly falls back to the original.
    data = b'abcdef'
    asset = replace(deps.RESOURCES[fh.CONNECT], parts=2, size=len(data), sha256=sha256(data).hexdigest())
    for i, second in enumerate((b'def', b'bad', b'overflow', OSError('absent'))):
        path = root/str(i)
        responses = [BytesIO(b'abc'), BytesIO(second) if isinstance(second, bytes) else second, BytesIO(data)]
        with patch.object(deps, 'urlopen', side_effect=responses) as get:
            assert deps.ensure(path, asset).read_bytes() == data
            assert deps.ensure(path, asset, fetch=False).read_bytes() == data
            assert [c.args[0] for c in get.call_args_list] == [
                asset.origin+'.part00', asset.origin+'.part01'] + ([] if not i else [asset.fallback])


def installation(directory):
    (directory/'data').mkdir(parents=True)
    (directory/'Azimuth.exe').touch()
    (directory/'data/azimuth.ini').write_text('[launcher]\ngame=other\n[video]\nheight=720\n', encoding='utf-16')
    title = directory.parent/'Forza Horizon 2'
    (title/'Mount').mkdir(parents=True)
    (title/'Mount'/fh.EXE).touch()


def plugins(root):
    game = root/'FH2.pc'/'Azimuth'
    installation(game)
    fh.configure_azimuth(game, game.parent, 'Éric')
    cfg = fh.ini((game/'data/azimuth.ini').read_bytes())
    assert cfg['video']['height'] == '720' and cfg['launcher']['player_name'] == 'Éric'
    assert cfg['title-'+fh.TITLE]['folder'].startswith('Z:\\')
    eo, hc, dll = (root/name for name in (fh.LOADER, fh.CONNECT, fh.PLUGIN))
    with ZipFile(eo, 'w') as archive:
        archive.writestr('winmm.dll', b'loader')
        archive.writestr('FH2_ExtraOptions.ini', b'[Frontend]\nEnableSocial=0')
    dll.write_bytes(b'patched')
    with ZipFile(hc, 'w') as archive:
        archive.writestr('Horizon Connect/plugins/HorizonConnect.ini', '[xbl]\nXuid=auto\n[servers]\nS1=Original')
        archive.writestr('Horizon Connect/plugins/HorizonConnect.dll', b'original')
    ids = set()
    for i in (1, 2):
        area = root/f'j{i}'
        def configure(host, server=''):
            fh.setup_plugins(area, (eo, hc, dll), f'J{i}', host, i==1, server)
            settings = area/'mods/Forza Horizon 2/Horizon Connect/plugins/HorizonConnect.ini'
            assert settings.with_suffix('.dll').read_bytes() == b'patched'
            return fh.ini(settings.read_bytes())
        cfg = configure('192.168.247.11', 'unused.invalid:1')
        assert cfg['online']['OpenToLan'] == str(int(i==1))
        assert cfg['PartyDeck']['Relay'] == '192.168.247.11:5101'
        assert cfg['servers']['S1'] == 'Original'
        ids.add(cfg['xbl']['Xuid'])
        if i==1:
            online = configure('online', 'friend.ply.gg:12345')
            assert online['online']['OpenToLan'] == '0' and online['PartyDeck']['Relay'] == 'friend.ply.gg:12345'
            chooser = configure('online')
            assert not chooser['PartyDeck']['Relay'] and chooser['xbl']['Xuid'] == cfg['xbl']['Xuid']
    assert len(ids)==2
    with ZipFile(hc, 'a') as archive:
        archive.writestr('Horizon Connect/../../escaped', b'bad')
    rejects(fh.setup_plugins, root/'j3', (eo, hc, dll), 'J3', '192.168.247.11', False)


def check_relay(server):
    """Run the verified mod's Python relay, with one network namespace per seat."""
    import select
    server_code = """import sys, threading
sys.path.insert(0,sys.argv[1])
import relay
relay.start(None, threading.Lock(), 5101, host='::')
print('READY',flush=True)
sys.stdin.buffer.read()
"""
    probe = """import json, socket
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.settimeout(3)
sock.bind(('', 5100))
sock.sendto(b'FH2O?', ('192.168.247.11', 5101))
data, sender = sock.recvfrom(1400)
assert sender == ('192.168.247.11',5101) and data.startswith(b'FH2O!')
info = json.loads(data[5:])
assert info['players']==0 and info['roadtrip']==0 and info['max']>=8
"""
    if not os.getenv('FH2_NETNS'):
        # Restricted CI machines may forbid the netlink socket needed by ip.
        # Keep the relay local and use four separate loopback client addresses.
        import socket
        import threading
        sys.path.insert(0,str(server))
        import relay
        # The communication stays in this one process until the child exits.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as port:
            port.bind(('127.0.0.1', 0))
            number = port.getsockname()[1]
        relay.start(None, threading.Lock(), number, host='127.0.0.1')
        for idx in range(1,5):
            client = probe.replace('192.168.247.11','127.0.0.1').replace('5101',str(number))
            client = client.replace("('', 5100)", f"('127.0.0.{idx}', 0)")
            subprocess.run([sys.executable,'-c',client],check=True)
        print('Free Roam and Road Trip status received by four loopback clients.')
        return
    network = PrivateLAN(4)
    try:
        network.start()
        with subprocess.Popen([*network.prefix(0),sys.executable,'-I','-B','-u','-c',server_code,str(server)],
                              pass_fds=(network.fds[0],), stdin=subprocess.PIPE, stdout=subprocess.PIPE) as host:
            try:
                while select.select([host.stdout],[],[],5)[0]:
                    line = host.stdout.readline()
                    assert line, 'Horizon Connect relay exited'
                    if line == b'READY\n':
                        break
                else:
                    raise RuntimeError('Horizon Connect relay timeout')
                for i in network.indices:
                    network.command(i,[sys.executable,'-c',probe])
                print('Four isolated seats received Free Roam and Road Trip status on UDP 5101.')
            finally:
                host.terminate()
    finally:
        network.close()



def linux_test(source):
    from check_umu_mounts import aliases, mount, runtime_command
    mount('--make-rprivate', '/')
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        mount('-t', 'tmpfs', 'none', base)
        try:
            def local(url, timeout):
                return (source/url.rsplit('/',1)[1]).open('rb')
            with patch.object(deps, 'urlopen', side_effect=local) as get:
                for key in (fh.LOADER, fh.CONNECT, fh.PLUGIN):
                    deps.package(key, base)
                assert get.call_count == 10
            binary = runner(base/'custom', 'GE-Proton11-16-UMU')
            player, rom = base/'j2', base/'FH2.wsquashfs'
            stage = player/'.proton-test'
            stage.mkdir(parents=True)
            rom.touch()
            profiles.save_profile(base, rom, profiles.defaults(rom))
            lower, prefix = base/'solo', base/'native'
            installation(lower/'drive_c/game/Azimuth')
            for d in (base/'upper',base/'work',prefix):
                d.mkdir()
            mount('-t','overlay','-o',f'lowerdir={lower},upperdir={base}/upper,workdir={base}/work,userxattr',
                  'overlay',prefix)
            with patch.object(fh,'RUNNERS',base/'custom'), patch.object(umu,'GAME_MOUNTS',base/'mounts.json'), \
                    patch.dict(os.environ, PARTYDECK_PRIVATE_PLAYER=str(player), PARTYDECK_UMU_GAME_STAGE=str(stage),
                               PARTYDECK_FH2_RUNNER=binary.parents[1].name, PARTYDECK_FH2_RELAY='192.168.247.11',
                               PRESSURE_VESSEL_FILESYSTEMS_RO='', PRESSURE_VESSEL_FILESYSTEMS_RW=''):
                game = prefix/'drive_c/game'
                fh.prepare(base, player, rom, game/'Azimuth', prefix, str(binary))
                direct, target = aliases(base, game)
                os.chdir(direct/'Azimuth')
                applied = umu.prepare_game_mounts(player)
                assert len(applied) == 6, applied
                for folder in (direct/'Azimuth', target/'Azimuth'):
                    cfg = fh.ini((folder/'data/azimuth.ini').read_bytes())
                    assert cfg['title-'+fh.TITLE]['folder'] == r'C:\game\Forza Horizon 2'
                    assert cfg['launcher']['player_name'] == 'J2'
                    assert str(folder/'mods') in os.environ['PRESSURE_VESSEL_FILESYSTEMS_RW'].split(':')
                    assert str(folder/'winmm.dll') in os.environ['PRESSURE_VESSEL_FILESYSTEMS_RO'].split(':')
                    dll = folder/'mods/Forza Horizon 2/Horizon Connect/plugins/HorizonConnect.dll'
                    assert subprocess.check_output([*runtime_command(), 'cat', dll]) == (source/fh.PLUGIN).read_bytes()
                    assert (dll.parent/'HorizonConnect/python/python.exe').is_file()
                check_relay(dll.parent/'HorizonConnect/server')
                assert not (lower/'drive_c/game/Azimuth/mods').exists()
                assert 'game=other' in (lower/'drive_c/game/Azimuth/data/azimuth.ini').read_text(encoding='utf-16')
        finally:
            os.chdir('/')
            subprocess.run(['umount','-l',base], check=True)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp:
        for index, check in enumerate((launchers, sessions, downloads, plugins)):
            path = Path(temp)/str(index)
            path.mkdir()
            check(path)
    if os.environ.get('FH2_MIRROR'):
        subprocess.run(['unshare','-Urm',sys.executable,'-B','-c',
                        'import sys; from pathlib import Path; from check_fh2 import linux_test; linux_test(Path(sys.argv[1]))',
                        Path(os.environ['FH2_MIRROR']).resolve()], cwd=Path(__file__).resolve().parent, check=True)
    print('FH2 profile, native launcher, runner, mirror, private and online settings passed.')
