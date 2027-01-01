"""Linux integration test. Run with python3 tests/check_umu_mounts.py.

Exercise real unprivileged OverlayFS, bind mounts and bwrap, never a user's prefix.
Use a fresh user and mount namespace even when invoked by a privileged test runner.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_umu as umu
from partydeck_borderlands2 import GOTY, goty_mounts
from partydeck_celestenet import unmount_variant
from partydeck_storage import mounted_paths


def mount(*args):
    subprocess.run(['mount', *args], check=True)


def runtime_command():
    # Steam Runtime exports each path separately, even inside a previously
    # rebound directory. Only checking the recursive mount misses ENOENT on
    # files that the native adapter unlinked before bwrap started.
    command = ['bwrap', '--ro-bind', '/', '/']
    exports = {}
    for mode, option in (('RW', '--bind'), ('RO', '--ro-bind')):
        for path in os.environ['PRESSURE_VESSEL_FILESYSTEMS_' + mode].split(':'):
            if path:
                exports[path] = option
    assert exports
    for path in sorted(exports):
        command.extend([exports[path], path, path])
    return [*command, '--']


def aliases(root, game):
    """Reproduce prefix -> merged alias -> gameview -> compatdata C:."""
    alias, view, prefix = root/'alias', root/'gameview', root/'compatdata'
    target = prefix/'pfx/drive_c'/game.name
    for path in (alias, view, target):
        path.mkdir(parents=True)
    mount('--bind', root/'native', alias)
    direct = alias/'drive_c'/game.name
    mount('--bind', direct, view)
    mount('--bind', view, target)
    os.environ['WINEPREFIX'] = str(prefix)
    return direct, target


def check_game(root, player, executable, direct):
    game = root/'native/drive_c/Game with spaces'
    game.mkdir(parents=True)
    stock = b'stock\x72\x05' if executable == 'Fable3.exe' else b'stock'
    (game/executable).write_bytes(stock)
    (game/'xlive.dll').write_text('2014')
    (game/'saves').mkdir()
    (game/'saves/hero.bin').write_text(player.name)
    with umu.remember_game_mounts(game, player, executable):
        if executable == 'Fable3.exe':
            upper, work = root/'upper', root/'work'
            upper.mkdir()
            work.mkdir()
            mount('-t', 'overlay', '-o', f'lowerdir={game},upperdir={upper},workdir={work},userxattr',
                  'overlay', game)
            (game/'xlive.dll').write_text('coop')
            (game/'pdnet.dll').write_text(player.name)
            (game/'pdmovie.dat').touch()
            state = root/'state'
            state.write_text('audio')
            mount('--bind', state, game/'pdmovie.dat')
            import partydeck_fable3_display as display
            with patch.multiple(display, GAME_HASH=hashlib.sha256(stock).hexdigest(),
                                STARTUP_PLAY_NEXT_OFFSET=5):
                display.mount_game_image(game, player, 1, True)
            (game/'data').mkdir()
            for name in ('guiscripts.bnk', 'guiscripts.bnk.dat'):
                (game/'data'/name).write_bytes(b'stock')
            with patch.object(display, 'patched_bank', return_value=(b'header', b'contents')):
                display.mount_banks(game, {'guiscripts': 125})
        else:
            from partydeck_managed_mods import activate, private_directory
            view = private_directory(player, 'test', game, set())
            (view/'new.dll').write_text(player.name)
            activate(view, game)
            if executable == 'Element TD 2.exe':
                from partydeck_element_td2_ui import fit_scene
                scene = game/'level1'
                scene.write_bytes(bytes(128))
                def adjust(data, width, height):
                    data[0] = 42
                    return {'HUD': 125}
                fit_scene(player, scene, 960, 1080, adjust)
    assert json.loads(umu.GAME_MOUNTS.read_text())['paths'] == ['.']
    alias, target = aliases(root, game)
    cwd = alias if direct else target
    assert (cwd/'xlive.dll').read_text() == '2014' and (cwd/executable).read_bytes() == stock
    assert not (cwd/'pdnet.dll').exists() and not (cwd/'new.dll').exists()
    # Exercise the relay, followed by bwrap, then read via both cwd and C:.
    dummy, relay = root/'check.py', root/'relay.py'
    child = root/'child.py'
    dummy.write_text(f"""import subprocess, sys
sys.path.insert(0, {str(Path(__file__).resolve().parent)!r})
from check_umu_mounts import runtime_command
raise SystemExit(subprocess.run([*runtime_command(), sys.executable, '-B', {str(child)!r}, *sys.argv[1:]]).returncode)
""")
    child.write_text(r"""import os, sys
from pathlib import Path
name, game, target = sys.argv[1:]
assert Path('.').samefile(game) and Path(target).samefile(game)
for base in (Path('.'), Path(target)):
    assert (base/'saves/hero.bin').read_text() == name
    if (base/'Fable3.exe').exists():
        assert (base/'xlive.dll').read_text() == 'coop'
        assert (base/'pdnet.dll').read_text() == name
        assert (base/'Fable3.exe').read_bytes() == b'stock\x90\x90'
        assert (base/'data/guiscripts.bnk').read_bytes() == b'header'
        assert (base/'data/guiscripts.bnk.dat').read_bytes() == b'contents'
        assert (base/'pdmovie.dat').read_text() == 'audio'
        assert str(base.absolute()/'pdmovie.dat') in os.environ['PRESSURE_VESSEL_FILESYSTEMS_RW'].split(':')
    else:
        assert (base/'new.dll').read_text() == name
        if (base/'Element TD 2.exe').exists():
            assert (base/'level1').read_bytes()[0] == 42
raise SystemExit(7)
""")
    relay.write_text(f"import sys, pathlib\nsys.path.insert(0, {sys.path[0]!r})\n"
                     f"import partydeck_umu\npartydeck_umu.GAME_MOUNTS = pathlib.Path({str(umu.GAME_MOUNTS)!r})\n"
                     + umu.launcher_relay(dummy, {str(root): str(root)}, player))
    initial = mounted_paths()
    result = subprocess.run([sys.executable, relay, player.name, game, target],
                            env=dict(os.environ, PROTONPATH=str(root)), cwd=cwd)
    assert result.returncode == 7
    assert mounted_paths() == initial
    assert (cwd/'xlive.dll').read_text() == '2014' and (target/executable).read_bytes() == stock
    assert (game/'saves/hero.bin').read_text() == player.name


def check_selective(root, player, exe, relative):
    game = root/'native/drive_c/game'
    game.mkdir(parents=True)
    (game/exe).touch()
    mod = game/relative
    mod.mkdir(parents=True)
    (mod/'user').touch()
    (game/'saves').mkdir()
    mount('-t', 'tmpfs', 'none', game/'saves')
    with umu.remember_game_mounts(game, player, exe):
        mount('-t', 'tmpfs', 'none', mod)
        (mod/'client.dll').write_text(player.name)
        (mod/'nested').touch()
        mount('--bind', mod/'client.dll', mod/'nested')
    _, target = aliases(root, game)
    os.chdir(target)
    assert not (target/relative/'client.dll').exists()
    other = player.parent/'j9'
    with patch.dict(os.environ, PARTYDECK_PRIVATE_PLAYER=str(other)):
        assert not umu.prepare_game_mounts(other)
    # A bad second target must roll back an already applied recursive bind.
    record = json.loads(umu.GAME_MOUNTS.read_text())
    bad = dict(record, paths=[relative, relative + '/missing'])
    umu.GAME_MOUNTS.write_text(json.dumps(bad))
    try:
        umu.prepare_game_mounts(player)
    except ValueError:
        assert (target/relative/'user').is_file()
    else:
        raise AssertionError('missing source mount accepted')
    umu.GAME_MOUNTS.write_text(json.dumps(record))
    applied = umu.prepare_game_mounts(player)
    assert applied == (target/relative,)
    assert (target/relative/'nested').samefile(mod/'client.dll')
    assert not (target/'saves').samefile(game/'saves')
    assert subprocess.check_output([*runtime_command(), 'cat', target/relative/'nested']) == player.name.encode()
    unmount_variant(applied)
    assert (target/relative/'user').is_file()


def check_bo3_pair(root, player):
    """A previous four-player install stays on disk but is absent on both Wine paths."""
    import partydeck_bo3 as bo3
    game = root/'native/drive_c/BO3'
    base = Path(__file__).resolve().parents[1]
    token = 'b' * 32
    join = bo3.join_directory(player, token)/'ui'
    join.mkdir(parents=True)
    (join/'__init__.lua').write_text('join')
    legacy = ['boiii/plugins/' + Path(bo3.PLUGIN).name.upper(),
              *(n for n in bo3.FILES if n not in (bo3.PLUGIN, bo3.MP_MENU))]
    visible = [bo3.MP_MENU, 'boiii/plugins/user.dll', 'boiii/ui_scripts/other/__init__.lua']
    for path in [bo3.CLIENT, *legacy, *visible]:
        (game/path).parent.mkdir(parents=True, exist_ok=True)
        (game/path).write_text(path)
    with patch.dict(os.environ, PARTYDECK_TWO_PC='1', PARTYDECK_BO3_GUEST='1',
                    PARTYDECK_BO3_NATIVE_PAIR='1', PARTYDECK_SESSION_TOKEN=token):
        bo3.session_options(base, player, game, bo3.CLIENT, dict(bo3.defaults(), view='fill'))
    _, target = aliases(root, game)
    os.chdir(target)
    assert all((target/p).read_text() == p for p in legacy)
    applied = umu.prepare_game_mounts(player)
    for path in (game, target):
        assert not any((path/p).exists() for p in legacy)
        assert all((path/p).read_text() == p for p in visible)
        for folder in ('partydeck_join', 'partydeck_offline', 'partydeck_display'):
            assert (path/'boiii/ui_scripts'/folder/'__init__.lua').stat().st_size
    script = target/'boiii/ui_scripts/partydeck_join/__init__.lua'
    assert subprocess.check_output([*runtime_command(), 'cat', script]) == b'join'
    unmount_variant(applied)
    assert all((target/p).read_text() == p for p in legacy)


def check_bo3_online(root, player):
    """Verify BOIII sees the temporary nickname, host and Ezz list in both Wine paths."""
    from unittest.mock import patch
    import partydeck_bo3 as bo3
    from partydeck_profiles import save_online_name

    base = root/'partydeck'
    template = base/'plugins/BO3/partydeck_online.lua'
    template.parent.mkdir(parents=True)
    template.write_text('return')
    game = root/'native/drive_c/BO3'
    relative = Path('boiii_players/properties.json')
    target = game/relative
    target.parent.mkdir(parents=True)
    (game/bo3.CLIENT).write_bytes(b'client')
    original = b'{"playerName":"Local","selectedVersion":"3.1.0"}'
    target.write_bytes(original)
    save_online_name(base, 'Léa 67')
    friends = Path('boiii_players/user/friends.json')
    (game/friends).parent.mkdir()
    initial = b'[{"steam_id":9999999999,"name":"Local"}]'
    (game/friends).write_bytes(initial)
    masters = Path('boiii_players/user/master_servers.txt')
    stock = b'master.ezz.lol:20810\nm.ezz.lol:20810\n'
    (game/masters).write_bytes(stock)
    opts = dict(bo3.defaults(), _online=('friend', 'pd:'+'e'*32))
    code = '18446744073709486079'
    import partydeck_bo3_online as online
    from contextlib import ExitStack
    with ExitStack() as cleanup, patch.dict(os.environ, {online.REQUEST:'test/friend/'+opts['_online'][1]}):
        with patch.object(online,'resolve_party', return_value=code), patch.object(online,'public_route',return_value=None):
            staged = online.prepare_guest(cleanup,'test')
        assert staged.stat().st_mode & 0o777 == 0o600
        # Reproduce the read-only handoff inside the seat's own /tmp.
        check = [sys.executable, '-c', 'from pathlib import Path; import sys; '
                 'assert Path(sys.argv[1]).read_bytes()==sys.stdin.buffer.read()', str(online.GUEST_FILE)]
        subprocess.run(['bwrap','--ro-bind','/','/','--tmpfs','/tmp','--ro-bind',str(staged),
                        str(online.GUEST_FILE),'--',*check],input=staged.read_bytes(),check=True)
        with patch.object(online,'GUEST_FILE',staged), patch.object(online.net,'request',side_effect=AssertionError), \
                patch.object(online.socket, 'gethostbyname', return_value='93.184.216.34'):
            bo3.session_options(base, player, game, bo3.CLIENT, opts)
    assert not staged.exists()
    _, alias = aliases(root, game)
    os.chdir(alias)
    assert (alias/relative).read_bytes() == original
    applied = umu.prepare_game_mounts(player)
    expected = dict(playerName='Lea 67', selectedVersion='3.1.0')
    for location in (target, alias/relative):
        assert json.loads(location.read_bytes()) == expected
    assert str(alias/relative) in os.environ['PRESSURE_VESSEL_FILESYSTEMS_RW'].split(':')
    assert json.loads(subprocess.check_output([*runtime_command(), 'cat', alias/relative])) == expected
    guests = json.loads(subprocess.check_output([*runtime_command(), 'cat', alias/friends]))
    assert guests == [{'steam_id':int(code),'name':'PartyDeck'}, *json.loads(initial)]
    assert code.encode() in (alias/'boiii/ui_scripts/partydeck_online/__init__.lua').read_bytes()
    assert str(alias/friends) in os.environ['PRESSURE_VESSEL_FILESYSTEMS_RW'].split(':')
    assert str(alias/masters) in os.environ['PRESSURE_VESSEL_FILESYSTEMS_RO'].split(':')
    assert subprocess.check_output([*runtime_command(), 'cat', alias/masters]) == b'93.184.216.34:20810\n'
    (alias/friends).write_bytes(b'[]')
    (alias/relative).write_bytes(b'{"playerName":"In game"}')
    unmount_variant(applied)
    assert (alias/masters).read_bytes() == stock
    subprocess.run(['umount', game/masters], check=True)
    assert (game/masters).read_bytes() == stock
    assert (alias/friends).read_bytes() == initial
    subprocess.run(['umount', game/friends], check=True)
    assert (game/friends).read_bytes() == initial
    assert (alias/relative).read_bytes() == original
    subprocess.run(['umount', target], check=True)
    assert target.read_bytes() == original
    print('BOIII Online nickname verified in native, Proton and Steam Runtime views, original preserved.')


def check_goty(root, player):
    game = root/'native/drive_c/game'
    binary = game/'Binaries/Win64'
    binary.mkdir(parents=True)
    plan = dict(kind=GOTY, player=str(player))
    files = (binary/'BorderlandsGOTY.exe', game/'DefaultEngine.ini')
    for path in files:
        path.write_text('stock')
        with goty_mounts(binary, plan), umu.staged_file('goty-portrait-', player) as private:
            private.write(b'profile')
            private.flush()
            mount('--bind', private.name, path)
    _, target = aliases(root, game)
    os.chdir(target/'Binaries/Win64')
    applied = umu.prepare_game_mounts(player)
    assert len(applied) == 2
    assert all((target/p.relative_to(game)).samefile(p) for p in files)
    assert subprocess.check_output([*runtime_command(), 'cat', 'BorderlandsGOTY.exe']) == b'profile'
    unmount_variant(applied)
    assert all((target/p.relative_to(game)).read_text() == 'stock' for p in files)


def check_dst(root, player):
    import partydeck_dst as dst
    game = root/'native/drive_c/DST'
    bundle = game/dst.BUNDLE
    bundle.parent.mkdir(parents=True)
    bundle.write_text('stock')
    (game/'bin64').mkdir()
    (game/'bin64/dontstarve_steam_x64.exe').touch()
    token = 'a' * 32
    ready = dst.readiness_dir(player, token)
    ready.mkdir()
    (ready/'ready.txt').write_text('session')
    with patch.dict(os.environ, PARTYDECK_SESSION_TOKEN=token), patch.object(
            dst, 'patch_bundle', side_effect=lambda src, dest, *args, **kwargs: dest.write_text('guest')):
        dst.prepare(player, game/'bin64', root/'native', dst.defaults())
    direct, target = aliases(root, game)
    os.chdir(direct/'bin64')
    applied = umu.prepare_game_mounts(player)
    assert subprocess.check_output([*runtime_command(), 'cat', target/dst.BUNDLE]) == b'guest'
    for path in (direct, target):
        assert (path/dst.BUNDLE).read_text() == 'guest'
        assert (path/'data/partydeck-dst/ready.txt').read_text() == 'session'
        assert str(path/'data/partydeck-dst') in os.environ['PRESSURE_VESSEL_FILESYSTEMS_RO'].split(':')
    unmount_variant(applied)
    assert (target/dst.BUNDLE).read_text() == 'stock'


def run():
    mount('--make-rprivate', '/')
    cases = [(check_game, 'Fable3.exe', False), (check_game, 'Fable3.exe', True),
             (check_game, 'DyingLightGame.exe', False), (check_game, 'Element TD 2.exe', False),
             (check_selective, 'Celeste.exe', 'Mods'), (check_selective, 'soh.exe', 'mods'),
             (check_selective, 'hollow_knight.exe', 'Managed/Mods/HKMultiplayer'), (check_dst,),
             (check_goty,), (check_selective, 'D2R.exe', 'd2rloader/plugins'),
             (check_selective, 'speed2.exe', 'scripts'), (check_selective, 'speed.exe', 'scripts'),
             (check_selective, 'boiii.exe', 'boiii/ui_scripts/partydeck_offline'), (check_bo3_pair,),
             (check_selective, 'azimuth.exe', 'mods'), (check_bo3_online,)]
    for index, (check, *args) in enumerate(cases):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            mount('-t', 'tmpfs', 'none', root)
            player = root/f'j{1 + index % 2}'
            player.mkdir()
            stage = player/'.proton-test'
            stage.mkdir()
            try:
                with patch.object(umu, 'GAME_MOUNTS', root/'mounts.json'), \
                        patch.dict(os.environ, PARTYDECK_PRIVATE_PLAYER=str(player),
                                   PARTYDECK_UMU_GAME_STAGE=str(stage),
                                   PRESSURE_VESSEL_FILESYSTEMS_RW='', PRESSURE_VESSEL_FILESYSTEMS_RO=''):
                    check(root, player, *args)
            finally:
                os.chdir('/')
                subprocess.run(['umount', '-l', root], check=True)
    print('UMU: private game roots, nested mounts, direct/C: paths, split identities and cleanup passed.')


if __name__ == '__main__':
    subprocess.run(['unshare', '-Urm', sys.executable, '-B', '-c',
                    'from check_umu_mounts import run; run()'], cwd=Path(__file__).resolve().parent, check=True)
