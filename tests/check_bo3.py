"""Simulated BOIII packaging and Batocera launch. No game files or network required."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

scripts = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(scripts))
import partydeck_bo3 as bo3
from partydeck_catalog import MATCHERS, recipe_for
from partydeck_profiles import defaults, read_profile, save_profile
from partydeck_couch import Model
from partydeck_i18n import set_language

set_language('fr')
raises = TestCase().assertRaises
for title in ('Call of Duty - Black Ops III [GE-Proton]', 'Black.Ops.3', 'BO3', 'BlackOpsIII',
              'Black Ops.III', 'CallOfDutyBlackOpsIII', 'BOIII'):
    for suffix in ('.wine', '.pc', '.wsquashfs'):
        rom = Path(title + suffix)
        assert recipe_for(rom).id == 'bo3'
        assert not MATCHERS['bo1'](rom) and not MATCHERS['bo2'](rom)
        data = defaults(rom)
        assert data['adapter'] == bo3.ADAPTER and not data['keyboard_player']
        assert 'bo1' not in data and 'bo2' not in data
for title in ('Black Ops II', 'Black Ops 1', 'Black Ops IIII', 'Black Ops 30', 'Rambo3'):
    assert not bo3.matches(Path(title + '.wine'))
for names in (None, {}, [1] * 4, ['Jack'], ['x\nx'] * 4, ['é' * 16] * 4, ['a;b'] * 4):
    with raises(ValueError):
        bo3.validate(dict(names=names))

archive = BytesIO()
with ZipFile(archive, 'w') as package:
    for name in bo3.FILES:
        package.writestr('Nexus/' + name, b'MZplugin' if name == bo3.PLUGIN else b'-- lua')
    package.writestr('../outside.exe', b'no')
    package.writestr('boiii/plugins/other.dll', b'no')
client = b'MZtest'
with TemporaryDirectory() as folder:
    base = Path(folder)
    from dataclasses import replace
    import partydeck_dependencies as deps
    payloads = {}
    fixtures = {}
    for filename, data in ((bo3.MOD, archive.getvalue()), (bo3.CLIENT, client)):
        original = deps.RESOURCES[filename]
        assert original.profile == bo3.ADAPTER and original.origin.endswith('/' + filename)
        payloads[original.origin] = data
        fixtures[filename] = replace(original, size=len(data), sha256=sha256(data).hexdigest())

    def request(url, timeout):
        return BytesIO(payloads[url])

    with patch.dict(deps.RESOURCES, fixtures):
        with patch.object(deps, 'urlopen', request):
            bo3.provision(base, 'github')
        with patch.object(deps, 'urlopen', side_effect=AssertionError('unexpected network')):
            bo3.provision(base, 'github')
            assert set(bo3.packages(base, 'github', fetch=False)) == {*bo3.CORE, bo3.CLIENT}
            cache = fixtures[bo3.MOD].path(base)
            cache.write_bytes(b'wrong')
            with raises(ValueError):
                bo3.packages(base, 'github', fetch=False)
            with raises(ValueError):
                bo3.provision(base, 'nexus')
            (base / 'bo3/mod.ZIP').write_bytes(archive.getvalue())
            bo3.provision(base, 'nexus')
            with ZipFile(base / 'bo3/mod.ZIP', 'w') as bad:
                bad.writestr(bo3.PLUGIN, b'MZ')
            with raises(ValueError):
                bo3.provision(base, 'nexus')

# Exercise all six native paths, including the actual hook subprocess, using
# temporary private directories in place of overlay mounts and a fake Wine.
source = """
play_wine() {
    WINE_CMD='BlackOps3.exe +set splitscreen_playerCount 2'
    WINE_DIR=drive_c/game
    if [[ -n "${WINE_LANG}" ]]; then
        (cd "${WINEPOINT}/${WINE_DIR}" && LC_ALL=${WINE_LANG} eval wine ${WINE_CMD})
    else
        (cd "${WINEPOINT}/${WINE_DIR}" && eval wine ${WINE_CMD})
    fi
}
"""
source += (source.replace('play_wine', 'play_squashfs') +
           source.replace('play_wine', 'play_pc').replace('WINEPOINT', 'GAMENAME').replace('drive_c/game', ''))
source += """
wine() { printf '%s\\n' "$PWD" "$@"; }
WINEPOINT=$1
GAMENAME=$1
"$2"
"""
with TemporaryDirectory() as folder:
    base = Path(folder) / 'Windows Party'
    seat = base / 'runtime/0123456789abcdef/j1'
    seat.mkdir(parents=True)
    windows = base / 'windows'
    windows.mkdir()
    rom = windows / "Black Ops III [Runner].wine"
    rom.mkdir()
    model = Model(base, windows=windows)
    model.select(rom)
    model.data['bo3']['names'] = ['Thomson', 'Léa', 'J3', 'J4']
    model.data['players'] = '4'
    model.data['bo3']['source'] = 'nexus'
    with patch('partydeck_couch.subprocess.run'):
        model.save()
    settings = read_profile(base, rom)['bo3']
    assert settings == {'source': 'nexus', 'names': ['Thomson', 'Léa', 'J3', 'J4']}
    (base / 'bo3').mkdir()
    for asset in fixtures.values():
        cached = asset.path(base)
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(payloads[asset.origin])
    (base / 'bo3/BO3 Local Splitscreen.zip').write_bytes(archive.getvalue())
    for f in scripts.glob('partydeck*.py'):
        shutil.copy(f, base)
    for f in scripts.glob('partydeck*.json'):
        shutil.copy(f, base)
    resources = base / 'partydeck-resources.json'
    manifest = json.loads(resources.read_text())
    for name, asset in fixtures.items():
        manifest[name].update(size=asset.size, sha256=asset.sha256)
    resources.write_text(json.dumps(manifest))
    native = base / 'wine'
    native.write_text(source)
    with patch('shutil.which', return_value=str(native)), patch('subprocess.run') as mount:
        bo3.install_hook(base, seat, rom)
        assert mount.call_args.args[0][:2] == ['mount', '--bind']
    assert native.read_text() == source
    token = 'a' * 32
    env = dict(os.environ, PARTYDECK_PRIVATE_PLAYER=str(seat),
               PARTYDECK_SESSION_PLAYERS='1', PARTYDECK_SESSION_TOKEN=token)
    pe = bytearray(256)
    pe[:2] = b'MZ'
    pe[60:64] = (96).to_bytes(4, 'little')
    pe[96:102] = b'PE\0\0\x64\x86'
    pe[184:188] = bo3.CHECKSUM.to_bytes(4, 'little')
    for mode in ('play_wine', 'play_pc', 'play_squashfs'):
        root = base / mode
        game = root if mode == 'play_pc' else root / 'drive_c/game'
        game.mkdir(parents=True)
        (game / 'BLACKOPS3.EXE').write_bytes(pe)
        (game / 'autorun.cmd').write_text('CMD=BlackOps3.exe')
        for language in ('C', ''):
            command = ['bash', str(seat/'batocera-wine-bo3'), str(root), mode]
            run = subprocess.run(command, env=dict(env, WINE_LANG=language), text=True, capture_output=True)
            assert run.returncode == 0, run.stderr
            assert run.stdout.splitlines() == [str(game), './boiii.exe', '-launch', '-noupdate',
                                               '-splitscreen_noupdate'], run.stdout
            assert (game / 'boiii.exe').read_bytes() == client
            assert (game / 'boiii_players/splitscreen_names.cfg').read_bytes() == (
                'splitscreen_names_v1\nThomson\nLéa\nJ3\nJ4\n'.encode())
            assert (game / 'autorun.cmd').read_text() == 'CMD=BlackOps3.exe'
            assert (game / 'BLACKOPS3.EXE').read_bytes() == pe
            assert not (game / 'boiii/plugins/other.dll').exists()
            assert not (root.parent / 'outside.exe').exists()
        with patch.dict(os.environ, env):
            bo3.prepare(base, seat, game, root, dict(source='game'))
            assert (game / 'boiii_players/splitscreen_names.cfg').read_bytes() == b'splitscreen_names_v1\n\n\n\n\n'
            with patch.dict(deps.RESOURCES, fixtures), patch('subprocess.run') as mount:
                bo3.prepare(base, seat, game, root, bo3.defaults())
                assert mount.call_count == 2
            with raises(ValueError):
                bo3.prepare(base, seat, root.parent, root, settings)
            (game / bo3.PLUGIN).unlink()
            (game / bo3.PLUGIN).symlink_to(base / 'outside')
            with raises(ValueError):
                bo3.prepare(base, seat, game, root, settings)
            assert not (base / 'outside').exists()
        assert subprocess.run(command, env=env, capture_output=True).returncode
        with raises(ValueError):
            bo3.check_error(seat, token)
        assert not (seat / f'bo3-{token}.error').exists()
print('BO3: catalog, names, cache, ZIP, mount boundaries and six Wine launch paths passed.')
