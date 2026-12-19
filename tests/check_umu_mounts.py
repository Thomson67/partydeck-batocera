"""Linux integration test. Run with python3 tests/check_umu_mounts.py.

Exercise real unprivileged OverlayFS and bind mounts, never a user's prefix.
Use a fresh user and mount namespace even when invoked by a privileged test runner.
"""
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
    (game/executable).write_text('stock')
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
            staged = root/'staged'
            staged.write_text('private')
            mount('--bind', staged, game/executable)
            staged.unlink()
        else:
            from partydeck_managed_mods import activate, private_directory
            view = private_directory(player, 'test', game, set())
            (view/'new.dll').write_text(player.name)
            activate(view, game)
    assert json.loads(umu.GAME_MOUNTS.read_text())['paths'] == ['.']
    alias, target = aliases(root, game)
    cwd = alias if direct else target
    assert (cwd/'xlive.dll').read_text() == '2014' and (cwd/executable).read_text() == 'stock'
    assert not (cwd/'pdnet.dll').exists() and not (cwd/'new.dll').exists()
    # Execute the generated relay. Its child opens files relative to the
    # inherited cwd and using C:, including a file unlinked after staging.
    dummy, relay = root/'check.py', root/'relay.py'
    dummy.write_text("""import os, sys
from pathlib import Path
name, game, target = sys.argv[1:]
assert Path('.').samefile(game) and Path(target).samefile(game)
for base in (Path('.'), Path(target)):
    assert (base/'saves/hero.bin').read_text() == name
    if (base/'Fable3.exe').exists():
        assert (base/'xlive.dll').read_text() == 'coop'
        assert (base/'pdnet.dll').read_text() == name
        assert (base/'Fable3.exe').read_text() == 'private'
        assert (base/'pdmovie.dat').read_text() == 'audio'
        assert str(base.absolute()/'pdmovie.dat') in os.environ['PRESSURE_VESSEL_FILESYSTEMS_RW'].split(':')
    else:
        assert (base/'new.dll').read_text() == name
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
    assert (cwd/'xlive.dll').read_text() == '2014' and (target/executable).read_text() == 'stock'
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
    unmount_variant(applied)
    assert (target/relative/'user').is_file()


def check_goty(root, player):
    game = root/'native/drive_c/game'
    binary = game/'Binaries/Win64'
    binary.mkdir(parents=True)
    plan = dict(kind=GOTY, player=str(player))
    files = (binary/'BorderlandsGOTY.exe', game/'DefaultEngine.ini')
    for path in files:
        path.write_text('stock')
        private = root/path.name
        private.write_text('profile')
        with goty_mounts(binary, plan):
            mount('--bind', private, path)
    _, target = aliases(root, game)
    os.chdir(target/'Binaries/Win64')
    applied = umu.prepare_game_mounts(player)
    assert len(applied) == 2
    assert all((target/p.relative_to(game)).samefile(p) for p in files)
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
             (check_selective, 'boiii.exe', 'boiii/ui_scripts/partydeck_offline')]
    for index, (check, *args) in enumerate(cases):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            mount('-t', 'tmpfs', 'none', root)
            player = root/f'j{1 + index % 2}'
            player.mkdir()
            try:
                with patch.object(umu, 'GAME_MOUNTS', root/'mounts.json'), \
                        patch.dict(os.environ, PARTYDECK_PRIVATE_PLAYER=str(player)):
                    check(root, player, *args)
            finally:
                os.chdir('/')
                subprocess.run(['umount', '-l', root], check=True)
    print('UMU: private game roots, nested mounts, direct/C: paths, split identities and cleanup passed.')


if __name__ == '__main__':
    subprocess.run(['unshare', '-Urm', sys.executable, '-B', '-c',
                    'from check_umu_mounts import run; run()'], cwd=Path(__file__).resolve().parent, check=True)
