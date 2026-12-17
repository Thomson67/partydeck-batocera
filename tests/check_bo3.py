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
from types import SimpleNamespace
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

# Test Wine selection in an isolated fake filesystem. No privileged mounts,
# downloads, real runner or changes to the host's mount namespace.
with TemporaryDirectory() as folder:
    root = Path(folder)
    host, alt = root/'builtin', root/'Wine Proton 44'
    base, bottles, saves = root/'base', root/'bottles', root/'saves'
    rom = root/'Black Ops III.wsquashfs'
    for lib in (host, alt):
        (lib/'bin').mkdir(parents=True)
        for binary in ('wine', 'wineserver'):
            path = lib/'bin'/binary
            path.write_text('#!/bin/sh\necho test-wine\n')
            path.chmod(0o755)
    for d in (bottles, saves, base/'runtime'):
        d.mkdir(parents=True)
        (d/'untouched').write_text('v43')
    mounted = {}
    def fake_mount(cmd, **kw):
        assert cmd[0] == 'mount' and kw['check']
        if cmd[1] == '--bind':
            mounted[Path(cmd[3])] = Path(cmd[2])
    def same_view(left, right):
        return mounted.get(left, left) == mounted.get(right, right)
    def ns_link(path, *args, **kw):
        if path == Path('/proc/self/ns/mnt'):
            return f'mnt:[{unshare.call_count}]'
        return original_readlink(path, *args, **kw)
    original_readlink = os.readlink
    with patch.object(bo3, 'SYSTEM_WINE', host), patch('partydeck_bottles.ROOT', bottles), \
            patch('partydeck_profiles.read_profile', return_value={'adapter': bo3.ADAPTER}), \
            patch('partydeck_profiles.selected_party_runner', return_value='wine-proton'), \
            patch('partydeck_storage.ensure_idle'), patch('os.unshare', create=True) as unshare, \
            patch('os.CLONE_NEWNS', 0x20000, create=True), patch('os.readlink', side_effect=ns_link), \
            patch('subprocess.run', side_effect=fake_mount) as mount, \
            patch('subprocess.check_output', return_value='test-wine\n'), \
            patch.object(Path, 'samefile', same_view), patch.dict(os.environ, PARTYDECK_BO3_TEST_WINE=''):
        bo3.runner_test(base, rom, saves)
        unshare.assert_not_called()
        os.environ[bo3.RUNNER_TEST] = str(alt)
        with raises(ValueError):
            bo3.runner_test(base, rom.with_suffix('.wine'), saves)
        with patch('os.readlink', return_value='mnt:[1]'), raises(RuntimeError):
            bo3.runner_test(base, rom, saves)
        mount.assert_not_called()
        os.environ[bo3.PREFIX_TEST] = '1'
        bo3.runner_test(base, rom, saves)
        assert mount.call_args_list[0].args[0] == ['mount', '--make-rprivate', '/']
        assert mount.call_args_list[2].args[0] == ['mount', '-o', 'remount,bind,ro', str(host)]
        assert mounted[host] == alt and bo3.PREFIX_TEST not in os.environ
        assert set(mounted) == {host, bottles, saves, base/'runtime'}
        with patch.dict(os.environ, PARTYDECK_BO3_WINE='/usr/wine/wine-tkg/bin/wine'), raises(RuntimeError):
            bo3.prepare_launch(base, root, root, {}, bo3.CHECKSUM, None)
        trial = mounted[bottles].parent
        assert trial.parent == base/'bo3/runner-tests'
        assert mounted[saves] == trial/'saves' and mounted[base/'runtime'] == trial/'runtime'
        mounted.clear()
        with patch.dict(os.environ, PARTYDECK_BO3_WINE=str(host/'bin/wine')), raises(RuntimeError):
            bo3.prepare_launch(base, root, root, {}, bo3.CHECKSUM, None)
        os.environ[bo3.RUNNER_TEST] = 'system'
        bo3.runner_test(base, rom, saves)
        assert host not in mounted and mounted[bottles].parent != trial
        assert all((d/'untouched').read_text() == 'v43' for d in (bottles, saves, base/'runtime'))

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

for previous in ('github', 'game', 'client', 'legacy', 'nexus'):
    selected = dict(names=['A', 'B', '', ''], language='english', offline=True)
    assert bo3.validate(dict(source=previous, **selected)) == dict(selected, orientation='keep', view='keep', native_download=True)
for invalid in ({'native_download': 1}, {'language': 'fr'}, {'language': []}, {'offline': 1}, {'offline': 'false'},
                {'orientation': 'auto'}, {'view': []}, {'view': 'fullscreen'}, {'orientation': 1}):
    with raises(ValueError):
        bo3.validate(invalid)

# A missing second binding must be distinguishable from a skipped gamepad.
with TemporaryDirectory() as folder:
    root = Path(folder)
    pads = []
    for event, vendor, product, name in [('event8', '054c', '0ce6', 'DualSense'),
                                         ('event15', '2dc8', '0001', '8BitDo')]:
        sysfs = root/'sys'/event
        (sysfs/'id').mkdir(parents=True)
        (sysfs/'id/vendor').write_text(vendor + '\n')
        (sysfs/'id/product').write_text(product + '\n')
        (sysfs/'name').write_text(name + '\n')
        pads.append(SimpleNamespace(node=root/event, sysfs=sysfs))
    summary = bo3.pad_selection(pads, [p.node for p in pads])
    assert '+ event8 054c:0ce6 DualSense' in summary and '+ event15 2dc8:0001 8BitDo' in summary
    (root/'event8').touch()
    (root/'js1').touch()
    (root/'event_invalid').touch()
    with patch.dict(os.environ, WINE_ENABLE_HIDRAW='0'):
        view = bo3.input_view(root)
        assert '[BO3 /dev/input] event8 js1\n' in view and 'WINE_ENABLE_HIDRAW=0' in view
    (root/'event15').touch()
    assert 'event15' in bo3.input_view(root)
    assert 'FileNotFoundError' in bo3.input_view(root/'missing')

# ezz reads InstallPath from the 32-bit view, even on a 64-bit prefix.
with TemporaryDirectory() as folder:
    root = Path(folder)
    prefix = root / 'BO3 private'
    drive = prefix / 'drive_c'
    drive.mkdir(parents=True)
    steam = drive / bo3.STEAM_DIR / 'Steam.exe'
    home = root / 'steam'
    wine = '/usr/wine/wine-proton/bin/wine'
    missing = subprocess.CompletedProcess([], 1, b'')
    found = subprocess.CompletedProcess([], 0, rb'    InstallPath    REG_SZ    C:\Program Files (x86)\Steam')
    with patch('subprocess.run', return_value=missing) as run:
        assert bo3.steam_registration(prefix, wine, [home]) == 'steam.exe missing'
        assert run.call_count == 1 and not steam.exists()
    steam.parent.mkdir(parents=True)
    steam.write_bytes(b'MZpersonal')
    with patch('subprocess.run', side_effect=[missing, found]) as run:
        assert bo3.steam_registration(prefix, wine, [home]) == 'registered by Wine'
        command = run.call_args.args[0]
        assert command[:4] == [wine, 'reg', 'add', bo3.STEAM_KEY]
        assert '/reg:32' in command and r'C:\Program Files (x86)\Steam' in command
        assert run.call_args.kwargs['env']['WINEPREFIX'] == str(prefix)
    for result, status in ((found, 'registered'),
                           (subprocess.CompletedProcess([], 0, found.stdout.decode().encode('utf-16-le')), 'registered'),
                           (subprocess.CompletedProcess([], 0, rb'InstallPath REG_SZ D:\Client'), 'custom InstallPath')):
        with patch('subprocess.run', return_value=result) as run:
            assert bo3.steam_registration(prefix, wine, [home]) == status
            assert run.call_count == 1
    assert steam.read_bytes() == b'MZpersonal'
    steam.unlink()
    compat = home / 'legacycompat'
    compat.mkdir(parents=True)
    (compat / 'SteamService.exe').write_bytes(b'MZlegacy')
    with patch('subprocess.run', return_value=found):
        assert bo3.steam_registration(prefix, wine, [home]) == 'registered (legacycompat)'
        assert (steam.parent / 'steam.exe').read_bytes() == b'MZlegacy'
    (steam.parent/'steam.exe').unlink()
    runner = root / 'custom/GE-Proton11-12-UMU'
    helper = runner/'files/lib64/wine/x86_64-windows/steam.exe'
    helper.parent.mkdir(parents=True)
    (runner/'proton').touch()
    helper.write_bytes(b'MZproton')
    with patch('subprocess.run', return_value=found):
        assert bo3.steam_registration(prefix, wine, [], runner.parent) == 'registered (Proton)'
        assert (steam.parent / 'steam.exe').read_bytes() == b'MZproton'
    (steam.parent/'steam.exe').unlink()
    steam.symlink_to(root / 'outside')
    with patch('subprocess.run', return_value=found):
        assert bo3.steam_registration(prefix, wine, [home]) == 'ValueError'
    assert not (root/'outside').exists()
    game = drive/'game'
    game.mkdir()
    api = game/'steam_api64.dll'
    original = game/'steam_api64_o.dll'
    api.write_bytes(b'A'*11429288)
    original.write_bytes(b'B'*235600)
    from contextlib import contextmanager
    @contextmanager
    def temporary_view(seat, path):
        assert path == api
        output = BytesIO()
        yield output
        assert output.getvalue() == original.read_bytes()
    assert bo3.solo_api(root, game) == 'unchanged'
    with patch('partydeck_umu.private_game_file', temporary_view), patch.object(
            bo3, 'API_PAIR', tuple(sha256(item.read_bytes()).hexdigest() for item in (api, original))):
        with patch.dict(os.environ, PARTYDECK_BO3_KEEP_GAME_API='1'), \
                patch('partydeck_umu.private_game_file') as bind:
            assert bo3.solo_api(root, game) == 'steam_api64.dll (game)'
            bind.assert_not_called()
        with patch.dict(os.environ, PARTYDECK_BO3_KEEP_GAME_API='0'):
            assert bo3.solo_api(root, game).startswith('steam_api64_o.dll')
        assert bo3.solo_api(root, game).startswith('steam_api64_o.dll')
    assert api.read_bytes() == b'A'*11429288

# Private options are temporary, including when a later session uses the
# same game in online mode. Use the actual mounted-file bytes as the oracle.
with TemporaryDirectory() as folder:
    root = Path(folder)
    game, seat = root/'game', root/'j1'
    (game/'zone').mkdir(parents=True)
    source = game/'Localization.txt'
    initial = b'\xef\xbb\xbfEnglish\r\nWIN_ERROR\n"Keep this text"\r\n'
    source.write_bytes(initial)
    for suffix in ('core_common.ff', 'core_frontend.ff'):
        (game/'zone'/f'FR_{suffix}').write_bytes(b'ff')
    with patch.dict(os.environ, PARTYDECK_PRIVATE_PLAYER=str(seat)), \
            patch('partydeck_umu.GAME_MOUNTS', root/'mounts.json'), patch('subprocess.run') as mount:
        settings = bo3.validate(dict(language='french', offline=True))
        assert bo3.OFFLINE_SCRIPT in (scripts/'install-windows-party.sh').read_text()
        def launch(options):
            return bo3.session_options(scripts.parent, seat, game, bo3.CLIENT, options)
        views = {source, game/'boiii/ui_scripts/partydeck_offline'}
        with patch('partydeck_storage.mounted_paths', side_effect=[set(), views]):
            assert 'offline_ui=1' in launch(settings)
        assert mount.call_count == 2
        lang, script = (call.args[0] for call in mount.call_args_list)
        assert lang[:2] == ['mount', '--bind'] and lang[3] == str(source)
        assert Path(lang[2]).read_bytes() == initial.replace(b'English', b'french')
        assert source.read_bytes() == initial
        assert Path(script[2])/'__init__.lua' == scripts.parent/bo3.OFFLINE_SCRIPT
        assert Path(script[3]) == game/'boiii/ui_scripts/partydeck_offline'
        assert not any(Path(script[3]).iterdir())
        from partydeck_umu import prepare_game_mounts
        (game/bo3.CLIENT).write_bytes(b'MZ')
        with patch('partydeck_storage.mounted_paths', return_value=views), patch.object(Path, 'cwd', return_value=game):
            assert prepare_game_mounts(seat) == ()
            exported = os.environ['PRESSURE_VESSEL_FILESYSTEMS_RO'].split(':')
            assert all(str(path) in exported for path in views)
        mount.reset_mock()
        assert 'offline_ui=0' in launch(bo3.defaults())
        # Keep each BO3/Ezz control independent, including manual offline play.
        assert bo3.DISPLAY_SCRIPT in (scripts/'install-windows-party.sh').read_text()
        target = game/'boiii/ui_scripts/partydeck_display'
        for orientation, split in [('keep', None), ('horizontal', 0), ('vertical', 1)]:
            for view, bars in [('keep', None), ('fill', 0), ('bars', 1)]:
                if split is bars is None:
                    continue
                mount.reset_mock()
                details = launch(bo3.validate(dict(orientation=orientation, view=view)))
                assert f'orientation={orientation} · view={view}' in details
                assert mount.call_count == 1
                args = mount.call_args.args[0]
                assert args[:2] == ['mount', '--bind'] and Path(args[3]) == target
                header, template = (Path(args[2])/'__init__.lua').read_bytes().split(b'\n', 1)
                expected = []
                if split is not None:
                    expected.append(f'splitscreen_horizontal = {split}')
                if bars is not None:
                    expected.append(f'cg_splitscreen_letterbox = {bars}')
                assert header.decode() == 'local overrides = {' + ', '.join(expected) + '}'
                assert template == (scripts.parent/bo3.DISPLAY_SCRIPT).read_bytes()
                assert not any(target.iterdir())
        mount.reset_mock()
        with patch('partydeck_storage.mounted_paths', side_effect=[set(), views | {target}]):
            launch(dict(settings, orientation='vertical', view='fill'))
        assert {Path(call.args[0][3]) for call in mount.call_args_list} == views | {target}
        assert set(json.loads((root/'mounts.json').read_text())['paths']) == {
            str(path.relative_to(game)) for path in views | {target}}
        mount.reset_mock()
        launch(bo3.defaults())
        (target/'existing.lua').write_text('keep')
        with raises(ValueError):
            launch(bo3.validate(dict(view='bars')))
        assert (target/'existing.lua').read_text() == 'keep'
        mount.assert_not_called()
        source.write_bytes(b'Language = French\n')
        launch(bo3.validate(dict(language='french')))
        mount.assert_not_called()
        with raises(ValueError):
            launch(bo3.validate(dict(language='german')))
        source.write_bytes(b'!!!\n')
        with raises(ValueError):
            launch(settings)
        source.unlink()
        source.symlink_to(root/'other')
        with raises(ValueError):
            launch(settings)
        (Path(script[3])/'user.lua').write_text('keep')
        with raises(ValueError):
            launch(bo3.validate(dict(offline=True)))
        mount.assert_not_called()

client = b'MZtest'
with TemporaryDirectory() as folder:
    base = Path(folder)
    from dataclasses import replace
    import partydeck_dependencies as deps
    assert {a.filename for a in deps.CATALOG if a.profile == bo3.ADAPTER} == {bo3.CLIENT}
    original = deps.RESOURCES[bo3.CLIENT]
    assert original.origin.endswith('/v3.1.0/boiii.exe')
    assert original.urls() == (deps.MIRROR + '/ezz-boiii-v3.1.0/boiii.exe', original.origin)
    asset = replace(original, size=len(client), sha256=sha256(client).hexdigest())
    fixtures = {bo3.CLIENT: asset}
    bundled = base / bo3.BUNDLED
    bundled.parent.mkdir(parents=True)
    shutil.copyfile(scripts.parent / bo3.BUNDLED, bundled)
    assert bo3.BUNDLED in (scripts / 'install-windows-party.sh').read_text()
    assert 'LocalPlayer123' in (scripts.parent / bo3.BUNDLED).with_name('README.md').read_text()
    with patch.dict(deps.RESOURCES, fixtures):
        with patch.object(deps, 'urlopen', side_effect=[BytesIO(b'invalid'), BytesIO(client)]) as fetch:
            bo3.provision(base)
            assert tuple(c.args[0] for c in fetch.call_args_list) == asset.urls()
        with patch.object(deps, 'urlopen', side_effect=AssertionError('unexpected network')):
            bo3.provision(base)
            auto = bo3.packages(base, fetch=False)
            assert set(auto) == {*bo3.FILES, bo3.CLIENT}
            assert sha256(auto[bo3.PLUGIN]).hexdigest() == '630a22bfc0ffd13f444bb3cbf6f741768eae2e7f1b7c4c8bd67ef99a75a9041e'
            asset.path(base).write_bytes(b'wrong')
            with raises(ValueError):
                bo3.packages(base, fetch=False)
            bundled.write_bytes(b'wrong')
            with raises(ValueError):
                bo3.provision(base)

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
    assert settings == dict(bo3.defaults(), names=['Thomson', 'Léa', 'J3', 'J4'])
    with patch('partydeck_couch.subprocess.run'):
        model.data['bo3'].update(language='french', offline=True, orientation='vertical', view='fill', native_download=False)
        model.save()
        assert read_profile(base, rom)['bo3'] == dict(settings, language='french', offline=True, orientation='vertical',
                                                      view='fill', native_download=False)
        model.data['bo3'].update(settings)
        model.save()
    (base / bo3.BUNDLED).parent.mkdir(parents=True)
    shutil.copyfile(scripts.parent / bo3.BUNDLED, base / bo3.BUNDLED)
    (base / 'bo3').mkdir()
    for asset in fixtures.values():
        cached = asset.path(base)
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(client)
    (base / 'bo3/old.zip').write_bytes(b'ignored')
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
    # The game's 06517980 build needs the older one. Simulate the
    # transfer and the private bind without shipping or running either binary.
    private = base / 'patch-test'
    private.mkdir()
    exe = private/'BLACKOPS3.EXE'
    old = pe.copy()
    old[184:188] = (0x06517980).to_bytes(4, 'little')
    exe.write_bytes(old)
    supplied = base / bo3.PATCH_FILE
    cached = seat / bo3.PATCH_FILE
    attempts = []
    def transfer(args, **kw):
        assert args[0] == 'curl' and args[args.index('--proto')+1] == '=https'
        assert '--insecure' not in args and kw['timeout'] == 185
        attempts.append(args[-1])
        Path(args[args.index('--output')+1]).write_bytes(pe if len(attempts) == 2 else pe[:-1])
        return subprocess.CompletedProcess(args, 0)
    with patch.dict(os.environ, dict(env, DISPLAY='')), patch.dict(deps.RESOURCES, fixtures), \
            patch.object(bo3, 'PATCH_SHA256', sha256(pe).hexdigest()), patch.object(bo3, 'PATCH_SIZE', len(pe)), \
            patch('partydeck_umu.GAME_MOUNTS', base/'mounts.json'):
        with patch('subprocess.run', side_effect=transfer):
            assert bo3.compatible_patch(base, seat, False) == (None, 'ezz') and not attempts
            events = []
            def observe(stage, source=0, path=None):
                events.append((stage, source))
                if stage == 'download':
                    assert path.name == 'BlackOps3.exe' and not path.exists()
            assert bo3.compatible_patch(base, seat, True, observe) == (cached, 'curl')
            assert events == [('download', 1), ('verify', 1), ('download', 2), ('verify', 2)]
            assert tuple(attempts) == bo3.PATCH_URLS and cached.read_bytes() == pe
            events.clear()
            assert bo3.compatible_patch(base, seat, True, observe) == (cached, 'cache') and len(attempts) == 2
            assert events == [('cache', 0)]
            cached.write_bytes(pe[:-1] + b'x')
            with raises(ValueError):
                bo3.compatible_patch(base, seat, True)
            assert cached.read_bytes() == pe[:-1] + b'x' and list(cached.parent.iterdir()) == [cached]
        cached.unlink()
        attempts.clear()
        def startup_call(args, **kw):
            if args[0] == 'curl':
                return transfer(args, **kw)
            assert args[:2] == ['mount', '--bind'] and args[-1] == str(exe)
            assert Path(args[2]).read_bytes() == pe
            return subprocess.CompletedProcess(args, 0)
        with patch('subprocess.run', side_effect=startup_call):
            for expected in ('curl', 'cache'):
                bo3.prepare(base, seat, private, private, {})
                assert ('source=' + expected) in (seat/'logs/bo3-launch.txt').read_text()
                assert tuple(attempts) == bo3.PATCH_URLS and exe.read_bytes() == old
        cached.unlink()
        supplied.write_bytes(pe[:-1] + b'x')
        with patch('subprocess.run') as mount:
            with raises(ValueError):
                bo3.prepare(base, seat, private, private, settings)
            mount.assert_not_called()
        supplied.write_bytes(pe)
        # Existing Wine-Proton upper for a NAS archive. Only the test EXE
        # may be removed, even after an interrupted launch or a replacement.
        area = base / 'bottles/j1'
        archive = windows / 'Black Ops III.wsquashfs'
        upper = area/'prefixes/wine-proton'/(archive.name + '.wine')/'drive_c/game'
        upper.mkdir(parents=True)
        staged = upper/'BlackOps3.exe'
        with patch.dict(os.environ, PARTYDECK_BO3_PREFIX_EXE='1'):
            bo3.prefix_exe(base, area, archive, launch=True)
            assert staged.read_bytes() == pe and not staged.samefile(supplied)
            with patch('subprocess.run') as mount:
                bo3.prepare(base, seat, upper, upper, settings)
                assert 'source=prefix-test' in (seat/'logs/bo3-launch.txt').read_text()
                with raises(ValueError):
                    bo3.prepare(base, seat, private, private, settings)
                mount.assert_not_called()
            bo3.prefix_exe(base, area, archive, launch=False)
            assert not staged.exists() and supplied.read_bytes() == pe
            staged.write_bytes(old)
            with raises(FileExistsError):
                bo3.prefix_exe(base, area, archive, launch=True)
            assert staged.read_bytes() == old
            staged.unlink()
            staged.symlink_to(supplied)
            with raises(ValueError):
                bo3.prefix_exe(base, area, archive, launch=True)
            staged.unlink()
            supplied.write_bytes(pe[:-1] + b'x')
            with raises(ValueError):
                bo3.prefix_exe(base, area, archive, launch=True)
            assert not staged.exists()
            supplied.write_bytes(pe)
            bo3.prefix_exe(base, area, archive, launch=True)
            staged.unlink()
            staged.write_bytes(old)
            bo3.prefix_exe(base, area, archive, launch=False)
            assert staged.read_bytes() == old
            staged.unlink()
            bo3.prefix_exe(base, area, archive, launch=True)
        bo3.prefix_exe(base, area, archive, launch=True)
        assert not staged.exists() and supplied.read_bytes() == pe
        events.clear()
        assert bo3.compatible_patch(base, seat, True, observe) == (supplied, 'local')
        assert events == [('local', 0)]
        with patch('subprocess.run') as mount, \
                patch('partydeck_storage.mounted_paths', side_effect=lambda: {exe} if mount.called else set()):
            bo3.prepare(base, seat, private, private, settings)
            mount.assert_called_once()
            cmd = mount.call_args.args[0]
            assert cmd[:2] == ['mount', '--bind'] and cmd[-1] == str(exe)
            assert Path(cmd[2]).read_bytes() == pe and exe.read_bytes() == old
            assert json.loads((base/'mounts.json').read_text())['paths'] == [exe.name]
            trace = (seat/'logs/bo3-launch.txt').read_text()
            assert 'original=06517980 source=local' in trace and 'PE=06531394' in trace
        supplied.unlink()
        supplied.symlink_to(exe)
        with raises(ValueError):
            bo3.compatible_patch(base, seat, True)
        exe.write_bytes(pe)
        with patch('subprocess.run') as run:
            bo3.prepare(base, seat, private, private, dict(settings, native_download=True))
            with patch.dict(os.environ, PARTYDECK_BO3_NO_PLUGINS='1'):
                _, probe = bo3.prepare(base, seat, private, private, settings)
                assert probe.endswith(' -noplugins')
            assert '-noplugins' not in bo3.prepare(base, seat, private, private, settings)[1]
            run.assert_not_called()
        supplied.unlink()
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
        # Old profiles always launch the bundled mod. Replace stale private files only.
        with patch.dict(os.environ, env), patch.dict(deps.RESOURCES, fixtures):
            (game / bo3.PLUGIN).write_bytes(b'stale')
            with patch('subprocess.run') as mount:
                for old in ('game', 'legacy', 'client', 'nexus'):
                    _, launch = bo3.prepare(base, seat, game, root, dict(source=old))
                    assert launch == './boiii.exe -launch -noupdate -splitscreen_noupdate'
                    assert all((game / name).read_bytes() == auto[name] for name in bo3.FILES)
                mount.assert_not_called()
            assert (game / 'boiii_players/splitscreen_names.cfg').read_bytes() == b'splitscreen_names_v1\n\n\n\n\n'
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
    # Native Batocera evaluates ENV before Wine. Check the T7 override at
    # that boundary, including the second (no language) branch.
    realistic = source.replace('eval wine ${WINE_CMD}',
                               'eval "${WINE_ENV}" ${CMD_PREFIX} "${WINE}" ${VDESKTOP} ${WINE_CMD}')
    native.write_text(realistic)
    with patch('shutil.which', return_value=str(native)), patch('subprocess.run'):
        bo3.install_hook(base, seat, rom)
    hooked = (seat/'batocera-wine-bo3').read_text()
    assert hooked.count('partydeck_bo3_wine "${WINE}"') == 6
    wrapper = hooked[hooked.index('partydeck_bo3_wine()'):hooked.index('play_wine() {')]
    (base / 't7patchloader.dll').touch()
    (base / 'dsound.dll').touch()
    for runner, expected in [('wine-proton', 'dxgi=n;dsound=n,b;dsound=b'), ('wine-tkg', 'dxgi=n;dsound=n,b')]:
        probe = wrapper + """
show_overrides() { printf '%s' "$WINEDLLOVERRIDES"; }
WINEDLLOVERRIDES='dxgi=n;dsound=n,b' partydeck_bo3_wine show_overrides
"""
        result = subprocess.run(['bash', '-c', probe], cwd=base, capture_output=True, text=True, check=True,
                                env=dict(os.environ, PARTYDECK_BO3_WINE=f'/usr/wine/{runner}/bin/wine'))
        assert result.stdout == expected

with TemporaryDirectory() as folder:
    base = Path(folder)
    area = base / 'bottle'
    plugins = area / 'content/upper/drive_c/game/boiii_players/plugins.log'
    plugins.parent.mkdir(parents=True)
    plugins.write_text('Loaded: BO3 Local Splitscreen')
    dump = area / 'prefixes/GE/drive_c/users/root/AppData/Local/boiii/minidumps/ezz-crash-test.zip'
    dump.parent.mkdir(parents=True)
    with ZipFile(dump, 'w') as archive:
        archive.writestr('info.txt', 'Exception: 0xC0000005')
        archive.writestr('crash.dmp', b'private memory')
    linked = dump.with_name('ezz-crash-linked.zip')
    linked.symlink_to(dump)
    report = base / 'logs/bo3-last.txt'
    player = base / 'runtime/example/j1'
    startup = bo3.Startup(base, 0)
    assert 'start' in report.read_text()
    bo3.start_trace(player, bo3.CHECKSUM, './boiii.exe -launch')
    startup.deadline = 0
    with patch('subprocess.run', return_value=subprocess.CompletedProcess([], 0, 'BOIII')) as query:
        startup.poll(player/'state.json', lambda state: {'DISPLAY': ':2'})
        startup.poll(player/'state.json', lambda state: None)
        query.assert_called_once()
    assert 'PE=06531394' in report.read_text() and 'BOIII' in report.read_text()
    assert '[BO3 /dev/input]' in report.read_text()
    # An error after the initial downloader window stays black on some Xorg
    # systems until the small dialog is raised. Do not approve it for the user.
    for titles, expected in [('Error', 3), ('Error\nError', 2), ('EZZ - karan', 2)]:
        watch = bo3.Startup(base, 0)
        watch.deadline = 0
        screen = {'DISPLAY': ':1'}
        with patch('subprocess.run', side_effect=[
                subprocess.CompletedProcess([], 0, 'PartyDeck BO3\n'),
                subprocess.CompletedProcess([], 0, titles + '\n'),
                subprocess.CompletedProcess([], 0)]) as query, \
                patch('time.monotonic', side_effect=[30, 31, 36]):
            for _ in range(4):
                watch.poll(player/'state.json', lambda state: screen)
            assert query.call_count == expected
            if expected == 3:
                cmd = query.call_args
                assert cmd.kwargs['env'] == screen
                assert cmd.args[0] == ['xdotool', 'search', '--onlyvisible', '--name', '^Error$',
                                      'windowraise', '%1', 'windowfocus', '%1']
                assert '[Xwayland]\nError' in report.read_text()
    startup.report(player, area)
    text = report.read_text()
    assert '0xC0000005' in text and 'Loaded: BO3' in text and 'private memory' not in text
    assert not (base / 'crash.dmp').exists()
    bo3.Startup(base, max(dump.stat().st_mtime_ns, plugins.stat().st_mtime_ns)+1).report(None, area)
    text = report.read_text()
    assert bo3.MOD_LABEL in text and 'Exception' not in text and 'Loaded:' not in text
    dump.write_bytes(b'incomplete')
    bo3.Startup(base, 0).report(None, area)
    assert 'BadZipFile' in report.read_text()

print('BO3: catalog, names, cache, ZIP, mount boundaries and six Wine launch paths passed.')
