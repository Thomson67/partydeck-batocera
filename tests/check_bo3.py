"""Simulated BOIII packaging and Batocera launch. No game files or network required."""
from contextlib import ExitStack, nullcontext
from hashlib import sha256
from io import BytesIO
from itertools import chain, repeat
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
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

for previous in ('github', 'game', 'client', 'legacy', 'nexus'):
    selected = dict(names=['A', 'B', '', ''], language='english', offline=True)
    assert bo3.validate(dict(source=previous, **selected)) == dict(selected, orientation='keep', view='keep', native_download=True, lan_offline=True)
for split in (False, True):
    old = bo3.validate({'offline': split})
    assert bo3.offline_enabled(old, False) is split and bo3.offline_enabled(old, True)
    changed = bo3.validate(dict(old, lan_offline=False))
    assert bo3.offline_enabled(changed, False) is split and not bo3.offline_enabled(changed, True)
for invalid in ({'lan_offline': 1}, {'native_download': 1}, {'language': 'fr'}, {'language': []}, {'offline': 1}, {'offline': 'false'},
                {'orientation': 'auto'}, {'view': []}, {'view': 'fullscreen'}, {'orientation': 1}):
    with raises(ValueError):
        bo3.validate(invalid)

# ezz reads InstallPath from the 32-bit view, even on a 64-bit prefix.
with TemporaryDirectory() as folder:
    root = Path(folder)
    prefix = root / 'BO3 private'
    drive = prefix / 'drive_c'
    drive.mkdir(parents=True)
    steam = drive / bo3.STEAM_DIR / 'Steam.exe'
    home = root / 'steam'
    wine = str(root / 'system/wine-proton/bin/wine')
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
    def steam_pe(label, machine=b'\x64\x86'):
        return b'MZ' + bytes(58) + (96).to_bytes(4, 'little') + bytes(32) + b'PE\0\0' + machine + bytes(256) + label
    (compat / 'SteamService.exe').write_bytes(steam_pe(b'legacy'))
    with patch('subprocess.run', return_value=found):
        assert bo3.steam_registration(prefix, wine, [home]) == 'registered (legacycompat)'
        assert (steam.parent / 'steam.exe').read_bytes() == steam_pe(b'legacy')
    (steam.parent/'steam.exe').unlink()
    runner = root / 'custom/GE-Proton11-12-UMU'
    helper = runner/'files/lib64/wine/x86_64-windows/steam.exe'
    helper.parent.mkdir(parents=True)
    (runner/'proton').touch()
    helper.write_bytes(steam_pe(b'proton'))
    # A new v44 bottle must not depend on other native, system or UMU runners.
    custom = runner.parent / 'wine-proton-v44'
    foreign = runner.parent / 'GE-Proton10-34/lib/wine/x86_64-windows/steam.exe'
    builtin = root / 'system/wine-proton/lib64/wine/x86_64-windows/steam.exe'
    for path in (foreign, builtin):
        path.parent.mkdir(parents=True)
        path.write_bytes(steam_pe(b'unrelated'))
    chosen = str(custom/'bin/wine')
    custom.mkdir()
    with patch('subprocess.run', return_value=found) as run, patch.object(
            Path, 'glob', side_effect=AssertionError('unexpected runner scan')):
        assert bo3.steam_registration(prefix, chosen, [], base=root) == 'steam.exe missing'
        assert run.call_count == 1 and run.call_args.args[0][0] == chosen
        assert not (steam.parent/'steam.exe').exists()
    (custom/'lib64').symlink_to(runner/'files/lib64')
    with patch('subprocess.run', return_value=found):
        assert bo3.steam_registration(prefix, chosen, [], base=root) == 'steam.exe missing'
        assert bo3.steam_registration(prefix, wine, []) == 'registered (Proton)'
        assert (steam.parent/'steam.exe').read_bytes() == steam_pe(b'unrelated')
    (steam.parent/'steam.exe').unlink()
    local = root/'bo3/legacycompat/SteamService.exe'
    local.parent.mkdir(parents=True)
    with patch('subprocess.run', return_value=found):
        local.write_bytes(b'MZbad')
        assert bo3.steam_registration(prefix, chosen, [], base=root) == 'steam.exe missing'
        local.unlink()
        local.symlink_to(helper)
        assert bo3.steam_registration(prefix, chosen, [], base=root) == 'ValueError'
        assert not (steam.parent/'steam.exe').exists()
        local.unlink()
    local.write_bytes(steam_pe(b'local', b'\x4c\x01'))
    with patch('subprocess.run', side_effect=[missing, found]) as run:
        assert bo3.steam_registration(prefix, chosen, [], base=root) == 'registered by Wine (local legacycompat)'
        assert run.call_args.args[0][0] == chosen and '/reg:32' in run.call_args.args[0]
        assert (steam.parent/'steam.exe').read_bytes() == local.read_bytes()
    local.unlink()
    with patch('subprocess.run', return_value=found):
        assert bo3.steam_registration(prefix, chosen, [], base=root) == 'registered'
    (steam.parent/'steam.exe').unlink()

    # Native Wine-Proton v44 with no Steam install and unrelated GE builds nearby.
    player = root/'runtime/j1'
    cached_service = player/'bo3'/bo3.STEAM_MEMBER
    installed = steam.parent/'steam.exe'
    service = steam_pe(b'Valve', b'\x4c\x01')
    stream = BytesIO()
    with ZipFile(stream, 'w') as archive:
        archive.writestr(bo3.STEAM_MEMBER, service)
        archive.writestr('../outside.exe', b'never extract other files')
    package = stream.getvalue()
    lock = bo3.steam_manifest()
    assert lock['distribution'] == 'upstream-only' and lock['profile'] == bo3.ADAPTER
    assert list(lock['files']) == [bo3.STEAM_MEMBER]
    urls = lock['package']['urls']
    assert len(urls) == 2 and all(u.startswith('https://') and '.steamstatic.com/' in u for u in urls)
    bo3.steam_manifest.cache_clear()
    with patch.object(bo3, 'STEAM_MANIFEST_SHA256', '0'*64), raises(RuntimeError):
        bo3.steam_manifest()
    events, requests = [], []
    def fallback():
        return bo3.valve_component(player, lambda *args: events.append(args[:2]))
    def launch_steam():
        return bo3.steam_registration(prefix, chosen, [], base=root, fallback=fallback)
    def valve_call(args, **kw):
        if args[0] == chosen:
            assert args[1] == 'reg' and '/reg:32' in args and kw['env']['WINEPREFIX'] == str(prefix)
            return missing if args[2] == 'query' else found
        assert args[:2] == ['curl', '-q'] and args[args.index('--proto-redir')+1] == '=https'
        assert args[args.index('--max-filesize')+1] == str(len(package))
        requests.append(args[-1])
        target = Path(args[args.index('--output')+1])
        assert target.is_relative_to(player)
        target.write_bytes(b'X' * len(package) if len(requests) == 1 else package)
        return subprocess.CompletedProcess(args, 0)
    with patch.dict(lock['package'], size=len(package), sha256=sha256(package).hexdigest()), \
            patch.dict(lock['files'][bo3.STEAM_MEMBER], size=len(service), sha256=sha256(service).hexdigest()), \
            patch.object(bo3, 'steam_manifest', return_value=lock):
        with patch('subprocess.run', side_effect=valve_call):
            assert launch_steam() == 'registered by Wine (Valve)'
        assert requests == urls and events == [('steam_download', 1), ('steam_verify', 1),
                                               ('steam_download', 2), ('steam_verify', 2)]
        assert installed.read_bytes() == cached_service.read_bytes() == service
        assert not list(player.rglob('*.zip')) and not list(root.rglob('outside.exe'))
        assert not local.exists() and foreign.read_bytes() == steam_pe(b'unrelated')
        with patch('subprocess.run', return_value=found), \
                patch.object(bo3, 'curl_download', side_effect=AssertionError('unexpected network')):
            assert launch_steam() == 'registered'
            installed.unlink()
            assert launch_steam() == 'registered (Valve cache)'
        installed.unlink()
        cached_service.write_bytes(b'X' * len(service))
        with patch('subprocess.run', side_effect=valve_call), \
                patch.dict(lock['files'][bo3.STEAM_MEMBER], sha256='0'*64), raises(RuntimeError):
            launch_steam()
        assert not installed.exists() and cached_service.read_bytes() == b'X' * len(service)
        cached_service.unlink()
        with patch('subprocess.run', return_value=found), \
                patch.object(bo3, 'curl_download', side_effect=[subprocess.TimeoutExpired('curl', 125), missing]), \
                raises(RuntimeError) as error:
            launch_steam()
        assert 'TimeoutExpired, curl 1' in str(error.exception)
        assert not installed.exists() and not list(cached_service.parent.iterdir())
        cached_service.symlink_to(helper)
        with patch('subprocess.run', return_value=found):
            assert launch_steam() == 'ValueError'
        assert not installed.exists() and helper.read_bytes() == steam_pe(b'proton')

    component = custom / 'lib/wine/x86_64-windows/steam.exe'
    component.parent.mkdir(parents=True)
    component.write_bytes(steam_pe(b'native'))
    for executable in ('bin/wine', 'lib/wine/i386-unix/wine'):
        selected = str(custom / executable)
        with patch('subprocess.run', return_value=found) as run:
            assert bo3.steam_registration(prefix, selected, [], base=root) == 'registered (Proton)'
            assert run.call_args.args[0][0] == selected
            assert (steam.parent / 'steam.exe').read_bytes() == steam_pe(b'native')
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
            launch(settings)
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
        launch(bo3.defaults())
        # Keep each BO3/Ezz control independent, including manual offline play.
        assert bo3.DISPLAY_SCRIPT in (scripts/'install-windows-party.sh').read_text()
        target = game/'boiii/ui_scripts/partydeck_display'
        for orientation, split in [('keep', None), ('horizontal', 0), ('vertical', 1)]:
            for view, bars in [('keep', None), ('fill', 0), ('bars', 1)]:
                if split is bars is None:
                    continue
                mount.reset_mock()
                launch(bo3.validate(dict(orientation=orientation, view=view)))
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
    assert {a.filename for a in deps.CATALOG if a.profile == bo3.ADAPTER} == {bo3.CLIENT, deps.BO3_LAN.filename}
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
            for _ in range(2):
                bo3.prepare(base, seat, private, private, {})
                assert cached.read_bytes() == pe and not (seat/'logs/bo3-launch.txt').exists()
                assert tuple(attempts) == bo3.PATCH_URLS and exe.read_bytes() == old
        cached.unlink()
        supplied.write_bytes(pe[:-1] + b'x')
        with patch('subprocess.run') as mount:
            with raises(ValueError):
                bo3.prepare(base, seat, private, private, settings)
            mount.assert_not_called()
        supplied.write_bytes(pe)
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
            assert not (seat/'logs/bo3-launch.txt').exists()
        supplied.unlink()
        supplied.symlink_to(exe)
        with raises(ValueError):
            bo3.compatible_patch(base, seat, True)
        exe.write_bytes(pe)
        with patch('subprocess.run') as run:
            _, command = bo3.prepare(base, seat, private, private, dict(settings, native_download=True))
            assert command == './boiii.exe -launch -noupdate -splitscreen_noupdate'
            run.assert_not_called()
        # Both PCs run the local j1 seat. Only the LAN guest should use an
        # alias, even with manual offline selection or a stale environment.
        with patch.object(bo3, 'session_options'):
            for lan, guest in [('0', '0'), ('0', '1'), ('1', '0'), ('1', '1')]:
                with patch.dict(os.environ, PARTYDECK_TWO_PC=lan, PARTYDECK_BO3_GUEST=guest):
                    for lan_offline in (False, True):
                        _, launch = bo3.prepare(base, seat, private, private, dict(settings, lan_offline=lan_offline))
                        assert launch == (command + ' -alias' if lan == guest == '1' else command)
            # A native pair must leave both the old mod and the names of the
            # local four-player profile alone, including on the guest PC.
            legacy = private/bo3.PLUGIN
            legacy.write_bytes(b'old mod')
            prefs = private/'boiii_players/splitscreen_names.cfg'
            prefs.write_bytes(b'local names')
            for role in ('host', '1'):
                with patch.dict(os.environ, PARTYDECK_TWO_PC='1', PARTYDECK_BO3_GUEST=role,
                                PARTYDECK_BO3_NATIVE_PAIR='1'):
                    (private/bo3.MP_MENU).unlink()
                    _, launch = bo3.prepare(base, seat, private, private, settings)
                    assert launch == './boiii.exe -launch -noupdate' + (' -alias' if role == '1' else '')
                    assert (private/bo3.MP_MENU).read_bytes() == auto[bo3.MP_MENU]
                    assert legacy.read_bytes() == b'old mod' and prefs.read_bytes() == b'local names'
            with patch.dict(os.environ, PARTYDECK_TWO_PC='0', PARTYDECK_BO3_GUEST='host',
                            PARTYDECK_BO3_NATIVE_PAIR='1'):
                _, launch = bo3.prepare(base, seat, private, private, settings)
                assert launch == command and legacy.read_bytes() == auto[bo3.PLUGIN]
                assert 'Thomson' in prefs.read_text()
        # Also show the Steam transfer when the game already has the right EXE.
        prefix = seat/'bottle'
        (prefix/'drive_c').mkdir(parents=True)
        def fake_valve(player, update):
            assert player == seat
            update('steam_download', 1, seat/'steam.zip')
            update('steam_verify', 1)
            return 'Valve', service
        with patch.dict(os.environ, PARTYDECK_BO3_WINE=chosen, PARTYDECK_BO3_PREFIX=str(prefix), DISPLAY=':1'), \
                patch.object(bo3, 'steam_components', return_value=()), \
                patch('subprocess.run', return_value=found), patch('subprocess.Popen') as ui:
            with patch.object(bo3, 'valve_component', side_effect=RuntimeError('curl 28')), raises(RuntimeError):
                bo3.prepare(base, seat, private, private, settings)
            assert not (seat/'logs/bo3-launch.txt').exists()
            ui.return_value.poll.return_value = None
            with patch.object(bo3, 'valve_component', side_effect=fake_valve):
                bo3.prepare(base, seat, private, private, settings)
            assert not (seat/'logs/bo3-launch.txt').exists()
            assert [json.loads(c.args[0])[0] for c in ui.return_value.stdin.write.call_args_list] == [
                'steam_download', 'steam_verify', 'launch']
            with patch.object(bo3, 'valve_component', side_effect=AssertionError('unexpected download')):
                bo3.prepare(base, seat, private, private, settings)
            assert ui.call_count == 1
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
    assert hooked.count('partydeck_bo3_environment "${WINE:-}"') == 3
    wrapper = hooked[hooked.index('partydeck_bo3_environment()'):hooked.index('play_wine() {')]
    (base / 't7patchloader.dll').touch()
    (base / 'dsound.dll').touch()
    probe = wrapper + """
partydeck_bo3_environment "$1" "$PWD"
printf '%s\\n' "$PARTYDECK_BO3_WINE" "$PARTYDECK_BO3_PREFIX"
show_overrides() { printf '%s' "$WINEDLLOVERRIDES"; }
WINEDLLOVERRIDES='dxgi=n;dsound=n,b' partydeck_bo3_wine show_overrides
"""
    for runner, native_proton in (
            ('/usr/wine/wine-proton/bin/wine', True),
            ('/userdata/system/wine/custom/wine-proton-v44/bin/wine', True),
            ('/userdata/system/wine/custom/Vanilla-Proton-11.0-1/lib/wine/i386-unix/wine', True),
            ('/userdata/system/wine/custom/Wine-Proton-9.0-4-amd64/bin/wine64', True),
            ('/userdata/system/wine/custom/proton-11.0-1/lib64/wine/x86_64-unix/wine64', True),
            ('/usr/wine/wine-tkg/bin/wine', False),
            ('/userdata/system/wine/custom/GE-Proton11-16-UMU/bin/wine', False),
            ('/userdata/system/wine/custom/Vanilla-Proton-9.0-4-UMU/bin/wine', False),
            ('/wine-proton/other/bin/wine', False),
            ('', False)):
        result = subprocess.run(['bash', '-c', probe, 'bash', runner], cwd=base, capture_output=True,
                                text=True, check=True, env=dict(os.environ, PARTYDECK_BO3_WINE='stale'))
        expected = 'dxgi=n;dsound=n,b' + (';dsound=b' if native_proton else '')
        assert result.stdout.splitlines() == [runner if native_proton else '', str(base), expected], runner

with TemporaryDirectory() as folder:
    base = Path(folder)
    report = base / 'logs/bo3-last.txt'
    player = base / 'runtime/example/j1'
    startup = bo3.Startup()
    startup.deadline = 0
    with patch('subprocess.run', return_value=subprocess.CompletedProcess([], 0, 'BOIII')) as query:
        startup.poll(player/'state.json', lambda state: {'DISPLAY': ':2'})
        startup.poll(player/'state.json', lambda state: None)
        query.assert_called_once()
    assert not report.exists()
    # An error after the initial downloader window stays black on some Xorg
    # systems until the small dialog is raised. Do not approve it for the user.
    for titles, expected in [('Error', 3), ('Error\nError', 2), ('EZZ - karan', 2)]:
        watch = bo3.Startup()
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
            assert not report.exists()

# BOIII uses a single guest window even with four controllers. Exercise the
# real mount path and the readiness protocol without network or game files.
assert bo3.JOIN_SCRIPT in (scripts/'install-windows-party.sh').read_text()
def response(challenge, mapname=b'mp_hunted', running=b'1', clients=b'2', bots=b'0'):
    return (b'\xff\xff\xff\xffinfoResponse\n\\gamename\\T7\\challenge\\' + challenge
            + b'\\mapname\\' + mapname + b'\\sv_running\\' + running + b'\\gametype\\tdm'
            + b'\\clients\\' + clients + b'\\bots\\' + bots)


for name in (b'cp_mi_cairo', b'zm_zod', b'mp_hunted'):
    assert bo3.match_map(bo3.info_response(response(b'x', name), b'x'), 2) == name
for bad in (response(b'y'), response(b'x', running=b'0'), b'bad',
            response(b'x', b'core_frontend'), response(b'x', b''), response(b'x', b'zm_bad"'),
            response(b'x', clients=b'1'), response(b'x', bots=b'1'), response(b'x', clients=b'invalid'),
            response(b'x') + b'\\challenge\\x', response(b'x') + b'\\odd'):
    assert not bo3.match_map(bo3.info_response(bad, b'x'), 2)

for mode in (b'frontend', b'FRONTEND', b'core_frontend'):
    info = bo3.info_response(response(b'x', b'zm_temple').replace(b'tdm', mode), b'x')
    assert bo3.match_map(info, 2) is None

for invalid in (b'', b'0000', b'-1', b'0x123', b'abcZ', b'1' * 17):
    assert not bo3.primary_id({b'xuid': invalid})

# Physical A/B traces are bounded and menu-only. The guest uses LAN seat
# numbers independently of its local Wine window index.
with TemporaryDirectory() as folder, ExitStack() as cleanup, patch('builtins.print') as report:
    root = Path(folder)
    trace = bo3.PadTrace(3)
    record = trace.button(0)
    trace.route(0, Path('/unused'), True, cleanup)
    for phase in ('boot', 'loading', 'live'):
        trace.drain(phase)
        record(304, 1)
    trace.drain('menu')
    record(304, 1)
    record(304, 2)
    record(304, 0)
    record(30, 1)
    record(None, 0)
    record(None, 1)
    trace.drain('menu')
    messages = [c.args[0] for c in report.call_args_list]
    assert len(messages) == 5 and all('J4 slot=0' in msg for msg in messages)
    assert messages[1].endswith('A down') and messages[2].endswith('A up')
    assert messages[3].endswith('disconnected') and messages[4].endswith('reconnected')
    reader, writer = os.pipe2(os.O_NONBLOCK)
    cleanup.callback(os.close, writer)
    with patch.object(bo3.os, 'open', return_value=reader):
        trace.route(0, root/'event9', False, cleanup)
    os.write(writer, b''.join(trace.event.pack(0,0,*e) for e in [(3,305,1),(1,30,1),(1,305,1)]))
    trace.drain('partial')
    assert report.call_count == 7 and report.call_args.args[0].endswith('B down')
    for phase in ('group', 'zombies', 'multiplayer', 'local', 'partial'):
        trace.drain(phase)
        record(305, 0)
    trace.drain('live')
    assert report.call_count == 12 and report.call_args.args[0].endswith('B up')
    logs = root/'logs'
    logs.mkdir()
    (logs/'partydeck-20260101').write_text('PD-BO3 old\n')
    (logs/'partydeck-20260102').write_text('unrelated\n' + '\n'.join(messages) +
        '\nLobbyVM script execution error\nexample stack\n')
    (logs/'partydeck-20260103').write_text('another launch\n')
    report.reset_mock()
    bo3.show_trace(root)
    output = str(report.call_args_list)
    assert '20260102' in output and 'J4 slot=0' in output and 'example stack' in output
    assert 'unrelated' not in output and 'old' not in output and '20260103' not in output
    with (logs/'partydeck-20260102').open('a') as log:
        log.write('PD-BO3 phase=live\nPD-BO3 host zm used=3/3 pads=1110\n')
        for ms in range(120):
            log.write(f'PD-BO3 input +{ms}ms J2 slot=1 B down\n')
            if ms == 100:
                log.write('PD-BO3 input +100ms J1 slot=0 disconnected\n')
            log.write(f'PD-BO3 UI ms={ms} pad=2 port=2 B down mode=zm input=blocked\n')
        log.write('PD-BO3 reload empty LAN party\n')
    report.reset_mock()
    bo3.show_trace(root)
    lines = report.call_args.args
    assert len(lines) == 91 and lines[0].endswith('route=relay')
    assert 'PD-BO3 phase=live' in lines and 'PD-BO3 host zm used=3/3 pads=1110' in lines
    assert 'PD-BO3 input +100ms J1 slot=0 disconnected' in lines
    assert '+119ms' in lines[-3] and 'UI ms=119' in lines[-2] and 'reload empty' in lines[-1]
    with (logs/'partydeck-20260102').open('a') as log:
        log.write('========== CRASH DETECTED ==========\n  Exception: EXCEPTION_ACCESS_VIOLATION (0xC0000005)\n'
                  '  Module: BlackOps3.exe + 0x1234\n  Source: private path\n  Thread: 10 (Main)\n'
                  '  Details: Attempted to read from 0x0\n' + '\n'*10 + '  Module: unrelated\n')
    report.reset_mock()
    bo3.show_trace(root)
    lines = report.call_args.args
    assert len(lines) == 91 and 'CRASH DETECTED' in lines[-5] and '0xC0000005' in lines[-4]
    assert 'BlackOps3.exe' in lines[-3] and 'Main' in lines[-2] and 'Details:' in lines[-1]
    assert not any('private path' in line or 'unrelated' in line for line in lines)

# A missing or late local reply must not delay or reset the host match.
assert bo3.MATCH_SCRIPT in (scripts/'install-windows-party.sh').read_text()
assert bo3.PARTY_SCRIPT in (scripts/'install-windows-party.sh').read_text()
with TemporaryDirectory() as folder, ExitStack() as cleanup:
    root = Path(folder)
    player, game = root/'j1', root/'game'
    player.mkdir()
    game.mkdir()
    token = 'f' * 32
    status = {}
    network = SimpleNamespace(link=SimpleNamespace(slots=range(2), publish=status.update))
    host = bo3.HostMatch(scripts.parent, player, token, network, cleanup)
    ui = bo3.join_directory(player, token)/'ui'
    assert status['bo3_phase'] == 'boot'
    host_script = (ui/'__init__.lua').read_text()
    assert 'partydeckRepair' in host_script and 'reloadLAN(controller)' in host_script
    assert '"GoBack"' not in host_script and 'Engine.LobbyVM_CallFunc =' not in host_script
    assert not any(action in host_script for action in ('connect ', 'pd_rejoin', 'lua_exec'))
    for phase in ('menu', 'zombies', 'multiplayer', 'local', 'loading', 'live', 'menu', 'partial', 'group', 'local', 'loading', 'live'):
        (ui/f'pd_phase_{phase}.lua').read_text()
        host.poll()
        assert status == {'bo3_phase': phase, 'bo3_loading_from': 'local' if phase == 'loading' else ''}
    # A guest joining after the host has started gets the current state too.
    status.clear()
    host.poll()
    assert status == {'bo3_phase': 'live', 'bo3_loading_from': ''}
    # Cached HKS modules need a new require name, including on filesystems
    # without hard links. Observe the actual inotify names on the host.
    with patch.object(Path, 'hardlink_to', side_effect=OSError()):
        for i in range(1, 8):
            for phase in ('menu', 'zombies', 'partial'):
                (ui/f'pd_phase_{phase}_{i}.lua').read_text()
                host.poll()
                assert status['bo3_phase'] == phase
    assert (ui/'pd_phase_partial_8.lua').exists()
    # One launcher poll or LAN packet may span several marker reads.
    for origin in ('zombies', 'multiplayer', 'group', 'partial'):
        for marker in ('menu', 'partial', origin, 'loading'):
            (ui/f'pd_phase_{marker}.lua').read_text()
        host.poll()
        assert status == {'bo3_phase': 'loading', 'bo3_loading_from': origin}
        (ui/'pd_phase_loading.lua').read_text()
        host.poll()
        assert status['bo3_loading_from'] == origin
        (ui/'pd_phase_live.lua').read_text()
        host.poll()
        assert status['bo3_loading_from'] == ''
    view = game/'boiii/ui_scripts/partydeck_match'
    with patch.dict(os.environ, PARTYDECK_TWO_PC='1', PARTYDECK_BO3_GUEST='host',
                    PARTYDECK_SESSION_TOKEN=token, PARTYDECK_PRIVATE_PLAYER=str(player)), \
            patch('partydeck_umu.GAME_MOUNTS', root/'mounts.json'), \
            patch('partydeck_storage.mounted_paths', side_effect=[set(), {view}]), \
            patch('subprocess.run') as mount:
        assert not bo3.lan_guest()
        bo3.session_options(scripts.parent, player, game, bo3.CLIENT, dict(bo3.defaults(), lan_offline=False))
        assert mount.call_args.args[0] == ['mount', '--bind', str(ui), str(view)]
    cleanup.close()
    assert not ui.exists()

for local_id, expected in [(b'00abc', 'la même identité LAN'), (b'DEF', 'Identités LAN distinctes')]:
    with TemporaryDirectory() as folder, ExitStack() as cleanup, patch('builtins.print') as report:
        probe = Mock()
        probe.getsockname.return_value = ('0.0.0.0', 39755)
        network = Mock(link=SimpleNamespace(offset=2, slots=range(2, 4), game_udp=None,
                                            remote={'bo3_phase': 'live'}))
        network.address.side_effect = lambda i: '192.168.247.' + str(11+i)
        network.open_probe.return_value = nullcontext(probe)
        join = bo3.GuestJoin(scripts.parent, Path(folder)/'j1', 'b'*32, network, cleanup)
        host, local = ('192.168.247.11', 27017), ('192.168.247.13', 27017)
        queue = []
        def answer(data, peer):
            challenge = data.split()[-1]
            if peer == host:
                queue.append((response(challenge, b'zm_zod') + b'\\xuid\\ABC', host))
            else:
                assert peer == local
                if now == 1:
                    raise OSError('guest not ready')
                assert now == 4
                packet = response(challenge, b'core_frontend') + b'\\xuid\\' + local_id
                queue.extend([(packet, host), (response(b'old') + b'\\xuid\\123', local),
                              (packet + b'\\xuid\\123', local), (packet, local), (packet, local)])
        probe.sendto.side_effect = answer
        def receive(size):
            if not queue:
                raise BlockingIOError
            return queue.pop(0)
        probe.recvfrom.side_effect = receive
        for now in range(1, 9):
            with patch('time.monotonic', return_value=now):
                join.poll()
                join.poll()
            assert join.offer == ('zm1' if now >= 3 else '')
        messages = [call.args[0] for call in report.call_args_list if not call.args[0].startswith('PD-BO3')]
        assert len(messages) == 2 and expected in messages[-1]
        assert all(value not in str(messages).upper() for value in ('ABC', 'DEF'))

# Opening the party is restricted to the isolated two-PC host.
from partydeck_private_lan import PrivateLAN
with TemporaryDirectory() as folder, ExitStack() as cleanup:
    link = SimpleNamespace(host=True, slots=range(2), total=4, publish=Mock())
    network = PrivateLAN(4, link=link)
    with patch.object(network, 'prefix') as guard:
        host = bo3.HostMatch(scripts.parent, Path(folder)/'j1', 'e'*32, network, cleanup)
        guard.assert_called_once_with(0)
    ui = bo3.join_directory(Path(folder)/'j1','e'*32)/'ui'
    assert 'local lanSeats = 4' in (ui/'__init__.lua').read_text()

    assert not (ui.parent/'trio-host').exists()
    assert not list(ui.glob('pd_phase_pair*.lua'))
    assert not (ui.parent/'native-pair').exists()
    plugin_base = Path(folder)/'optional'
    native = plugin_base/bo3.NATIVE_PLUGIN
    native.parent.mkdir(parents=True)
    sample = b'x'*bo3.NATIVE_SIZE
    native.write_bytes(sample)
    assert bo3.native_plugin(plugin_base) is None
    with patch.object(bo3, 'NATIVE_SHA256', sha256(sample).hexdigest()):
        assert bo3.native_plugin(plugin_base) == sample
        native.write_bytes(sample[:-1])
        assert bo3.native_plugin(plugin_base) is None
    with patch.object(network, 'prefix'), patch.object(bo3, 'native_plugin', return_value=sample):
        bo3.HostMatch(scripts.parent, Path(folder)/'j1', '9'*32, network, cleanup)
        paired = bo3.join_directory(Path(folder)/'j1', '9'*32)
        assert (paired/'native-pair').is_file() and not (paired/'campaign-pair').exists()
        assert 'local pdNativePair = true' in (paired/'ui/__init__.lua').read_text()
    link.publish.assert_called_with(bo3_phase='boot', bo3_loading_from='')
    root = Path(folder)
    player = root/'j1'
    link.slots = range(3)
    with patch.object(network, 'prefix'):
        trio = bo3.HostMatch(scripts.parent, player, 'd'*32, network, cleanup)
    assert (bo3.join_directory(player, 'd'*32)/'trio-host').read_text() == '1\n'
    pair_ui = bo3.join_directory(player, 'd'*32)/'ui'
    assert not list(pair_ui.glob('pd_phase_pair*.lua'))
    assert 'local pdPairTrial = true' not in (pair_ui/'__init__.lua').read_text()
    link.publish.assert_called_with(bo3_phase='boot', bo3_loading_from='')
    with patch.object(network, 'prefix'):
        trio = bo3.HostMatch(scripts.parent, player, 'f'*32, network, cleanup, test_pair=True)
    pair_ui = bo3.join_directory(player, 'f'*32)/'ui'
    assert (pair_ui.parent/'trio-host').read_text() == 'pair\n'
    assert 'local pdPairTrial = true' in (pair_ui/'__init__.lua').read_text()
    def report(marker, phase, count, origin=''):
        (pair_ui/f'pd_phase_{marker}.lua').read_text()
        trio.poll()
        link.publish.assert_called_with(bo3_phase=phase, bo3_loading_from=origin, bo3_locals=count)
    report('partial', 'partial', 3)
    report('pairlive', 'partial', 3)
    report('pair', 'zombies', 2)
    report('pairlive', 'zombies', 2)
    report('loading', 'loading', 2, 'zombies')
    report('pairlive', 'live', 2)
    report('menu', 'menu', 3)
    report('partial', 'partial', 3)
    (pair_ui/'pd_phase_parked.lua').read_text()
    trio.poll()
    link.publish.assert_called_with(bo3_phase='partial', bo3_loading_from='', bo3_locals=2)
    report('pairmp', 'multiplayer', 2)
    report('loading', 'loading', 2, 'multiplayer')
    report('pairlive', 'live', 2)
    report('menu', 'menu', 3)
    report('multiplayer', 'multiplayer', 3)
    report('loading', 'loading', 3, 'multiplayer')
    report('pairlive', 'loading', 3, 'multiplayer')
    report('live', 'live', 3)
    report('menu', 'menu', 3)
    report('pairgroup', 'group', 2)
    report('loading', 'loading', 2, 'group')
    report('pairlive', 'live', 2)
    report('menu', 'menu', 3)
    report('zombies', 'zombies', 3)
    report('loading', 'loading', 3, 'zombies')
    report('pairlive', 'loading', 3, 'zombies')
    report('live', 'live', 3)
    with patch.object(network, 'prefix'):
        parked = bo3.HostMatch(scripts.parent, player, '7'*32, network, cleanup, test_park=True)
    directory = bo3.join_directory(player, '7'*32)
    assert (directory/'trio-host').read_text() == 'park\n'
    assert 'local pdParkTrial = true' in (directory/'ui'/'__init__.lua').read_text()
    # A stock installation stays fixed. Test the opt-in without shipping
    # the private DLL or depending on any Windows installation.
    sample = b'x'*450048
    experimental = root/bo3.TRIO_PLUGIN
    experimental.parent.mkdir(parents=True, exist_ok=True)
    assert bo3.trio_plugin(root) is None
    experimental.write_bytes(sample)
    assert bo3.trio_plugin(root) is None
    with patch.object(bo3, 'TRIO_SHA256', sha256(sample).hexdigest()):
        assert bo3.trio_plugin(root) == sample
        experimental.write_bytes(sample[:-1]+b'y')
        assert bo3.trio_plugin(root) is None
    flexible = b'z'*bo3.FLEX_SIZE
    experimental.write_bytes(flexible)
    assert bo3.trio_plugin(root) is None
    with patch.object(bo3, 'FLEX_SHA256', sha256(flexible).hexdigest()), patch.object(network, 'prefix'):
        assert bo3.trio_plugin(root) == flexible
        with patch.object(bo3, 'trio_plugin', return_value=flexible) as candidate:
            bo3.HostMatch(scripts.parent, player, 'c'*32, network, cleanup)
            directory = bo3.join_directory(player, 'c'*32)
            assert (directory/'trio-host').read_bytes() == b'lan23\n'
            assert not (directory/'campaign-pair').exists()
            assert 'local pdBothTrial = true' in (directory/'ui'/'__init__.lua').read_text()
            candidate.reset_mock()
            link.slots = range(2)
            native = bo3.HostMatch(scripts.parent, player, 'ad'*16, network, cleanup)
            candidate.assert_not_called()
            native_dir = bo3.join_directory(player, 'ad'*16)
            assert not native.pair_trial and not (native_dir/'trio-host').exists()
            assert not (native_dir/'campaign-pair').exists()
            assert 'local pdBothTrial = true' not in (native_dir/'ui'/'__init__.lua').read_text()
            link.slots = range(3)
        experimental.write_bytes(flexible[:-1]+b'y')
        assert bo3.trio_plugin(root) is None
    with patch.object(network, 'prefix'), patch.object(bo3, 'trio_plugin', return_value=sample):
        bo3.HostMatch(scripts.parent, player, '2'*32, network, cleanup)
        assert (bo3.join_directory(player, '2'*32)/'trio-host').read_bytes() == b'lan3\n'
        link.slots = range(2)
        native = bo3.HostMatch(scripts.parent, player, '3'*32, network, cleanup)
        assert not native.pair_trial and not (bo3.join_directory(player, '3'*32)/'trio-host').exists()
    link.slots, link.total = range(1), 2
    with patch.object(network, 'prefix'):
        story_host = bo3.HostMatch(scripts.parent, player, 'c1'*16, network, cleanup)
    story = bo3.join_directory(player, 'c1'*16)
    assert (story/'campaign-pair').read_bytes() == b'1\n'
    assert not (story/'trio-host').exists()
    assert not native.state.movie_markers
    # A small synthetic v15 bank has no game content. Names select entries
    # regardless of order. Wrong codecs, channels and ranges must fail closed.
    import struct
    source = story/'mock-game'
    source.mkdir()
    (source/'localization.txt').write_bytes(b'language = french\r\n')

    def intro_bank(lang, names, channels):
        path = source/f'zone/snd/{lang}/core_post_gfx.{lang}.sabs'
        path.parent.mkdir(parents=True, exist_ok=True)
        bank = bytearray(6144 + 128*len(names))
        struct.pack_into('<4s5I8xQQ', bank, 0, b'2UX#', 15, 36, 16, 64, len(names), len(bank), 4096)
        for i, name in enumerate(names):
            pos = 2048 + 64*i
            samples = 90 * 48000
            struct.pack_into('<II4xQ', bank, 4100 + 36*i, 42, samples, pos)
            struct.pack_into('>4s14xQ', bank, pos, b'fLaC',
                             (48000 << 44) | ((channels-1) << 41) | samples)
            struct.pack_into('128s', bank, 6144 + 128*i, name + b'.SN85.pc.snd')
        path.write_bytes(bank)
        return path

    center = rb'fr\load\cp\prologue\prologue_load_c_all'
    stereo = rb'bik\cp_prologue\prologue_load_'
    common = intro_bank('all', [stereo+b'sur', stereo+b'lr'], 2)
    voice = intro_bank('fr', [center], 1)
    assert bo3.prologue_tracks(source) == [(common, 2112, 42), (common, 2048, 42), (voice, 2048, 42)]
    intro_bank('fr', [center, center], 1)
    assert bo3.prologue_tracks(source) is None
    intro_bank('fr', [center], 2)
    assert bo3.prologue_tracks(source) is None
    intro_bank('fr', [center], 1)
    with voice.open('r+b') as f:
        f.seek(4112)
        f.write(struct.pack('<Q', 4095))
    assert bo3.prologue_tracks(source) is None
    intro_bank('fr', [center], 1)
    with voice.open('r+b') as f:
        f.seek(2048)
        f.write(b'junk')
    assert bo3.prologue_tracks(source) is None
    (source/'localization.txt').write_bytes(b'unknown\n')
    assert bo3.prologue_tracks(source) is None
    story_ui = story/'ui'
    for key in ('group', 'loading', 'movie_prologue'):
        (story_ui/f'pd_phase_{key}.lua').read_text()
    story_host.poll()
    link.publish.assert_called_with(bo3_phase='loading', bo3_loading_from='group', bo3_movie='prologue')
    (story_ui/'pd_phase_live.lua').read_text()
    story_host.poll()
    link.publish.assert_called_with(bo3_phase='live', bo3_loading_from='', bo3_movie='')
    # No playback outside a shared 1+1 load. A remote string must never
    # select a file. No retry if the player exits early or is unavailable.
    with patch.dict(os.environ, DISPLAY=':0'), patch.object(bo3.subprocess, 'Popen') as launch:
        film = bo3.CampaignMovie(story_ui, cleanup)
        video = Path('/game/video/cp_prologue_load_loadingmovie.mkv')
        film.source = Mock(return_value=video)
        launch.return_value.poll.return_value = None
        film.poll('loading', 'prologue', 'group', '', '', 1)
        film.poll('loading', 'prologue', 'loading', 'local', 'prologue', 1)
        film.poll('loading', 'prologue', 'loading', 'group', '../prologue', 1)
        film.poll('loading', None, 'loading', 'group', 'prologue', 1)
        film.poll('loading', '../x', 'loading', 'group', '../x', 1)
        film.source.assert_not_called()
        film.poll('loading', 'prologue', 'loading', 'group', 'prologue', 2)
        film.poll('loading', 'prologue', 'loading', 'group', 'prologue', 3)
        film.tracks = (10, 11, 12)
        with patch.object(bo3.subprocess, 'Popen', side_effect=OSError) as audio:
            film.poll('live', None, 'loading', 'group', 'prologue', 15)
            film.poll('live', None, 'loading', 'group', 'prologue', 15.5)
            audio.assert_called_once()
            assert audio.call_args.kwargs['pass_fds'] == (10, 11, 12)
            assert not film.tracks
        assert launch.call_count == 1
        args = launch.call_args.args[0]
        assert args[0] == 'mpv' and args[-2:] == ['--', str(video)]
        assert '--no-audio' in args and '--no-input-gamepad' in args
        launch.return_value.terminate.assert_not_called()
        film.poll('live', None, 'live', '', '', 16)
        launch.return_value.terminate.assert_called_once()
        film.poll('menu', None, 'group', '', '', 17)
        film.poll('loading', None, 'loading', 'group', 'prologue', 18)
        film.poll('loading', 'prologue', 'loading', 'group', 'prologue', 35)
        assert launch.call_count == 1
        film.poll('menu', None, 'group', '', '', 44)
        film.poll('loading', 'prologue', 'loading', 'group', 'prologue', 45)
        assert launch.call_count == 2
        launch.return_value.poll.return_value = 0
        film.poll('loading', 'prologue', 'loading', 'group', 'prologue', 46)
        film.poll('loading', 'prologue', 'loading', 'group', 'prologue', 47)
        assert launch.call_count == 2 and film.process is None
        # A skip after the guest's first snapshot stops both players.
        film.poll('group', None, 'group', '', '', 50)
        picture, sound = Mock(), Mock()
        picture.poll.return_value = sound.poll.return_value = None
        launch.side_effect = [picture, sound]
        with patch.object(film, 'prepare_sound') as prepare:
            film.poll('loading', 'prologue', 'loading', 'group', 'prologue', 51)
            prepare.assert_called_once_with(video)
        film.tracks = (10, 11, 12)
        film.poll('live', None, 'loading', 'group', 'prologue', 64)
        film.poll('live', None, 'loading', 'group', 'prologue', 65)
        assert film.process is picture and film.sound is sound
        assert '--no-video' in launch.call_args.args[0]
        film.poll('live', None, 'live', '', '', 66)
        picture.terminate.assert_called_once()
        sound.terminate.assert_called_once()
        assert film.sound is film.process is None and not film.tracks
    link.slots, link.total = range(3), 4
    cp_source = b"""LobbyVM.LobbySettings = function(params)
  local target = params.toTarget
  local isDevMap = params.isDevMap
  Engine.SetLobbyMode(target.lobbyType, target.lobbyMode)
  if dedicated then
    Engine.TEMPGameModeSetMode(Enum.eGameModes.MODE_GAME_MATCHMAKING_PLAYLIST)
  else
    Engine.TEMPGameModeSetMode(target.eGameModes)
  end
end
"""
    cp_view = bo3.campaign_lobby_view(cp_source)
    assert b'UI_CPLOBBYLANGAME' in cp_view and b'LOBBY_NETWORKMODE_LAN' in cp_view
    assert b'MODE_GAME_MATCHMAKING_MANUAL' in cp_view and b'MODE_GAME_MATCHMAKING_PLAYLIST' in cp_view
    assert b'pdBack' not in cp_view and b'target.eGameModes =' not in cp_view
    for bad in (b'', b'\0'+cp_source, cp_view, cp_source*2, cp_source.replace(b'SetLobbyMode', b'Other'),
                cp_source.replace(b'params.toTarget', b'other'), cp_source.replace(b'  if dedicated', b'end\n  if dedicated')):
        assert bo3.campaign_lobby_view(bad) is None
    assert bo3.LOBBY_SCRIPT in (scripts/'install-windows-party.sh').read_text()
    assert bo3.GUEST_LOBBY_SCRIPT in (scripts/'install-windows-party.sh').read_text()
    helper = (scripts.parent/bo3.GUEST_LOBBY_SCRIPT).read_bytes()
    hooks = (b'LobbyVM.LobbyClientLeftEvent = function(event) end\n'
             b'LobbyVM.OnComErrorCleanup = function(comErrorData) end\n')
    assert bo3.guest_lobby_view(cp_source, helper, story=True) == cp_view
    preamble = b'local pdGuestLeave\n'
    assert bo3.guest_lobby_view(hooks, helper, story=False) == preamble+hooks+b'\n'+helper
    assert bo3.guest_lobby_view(cp_source+hooks, helper, story=True) == preamble+cp_view+hooks+b'\n'+helper
    loss = (b'LobbyVM.LobbyHostLeftNoMigration = function(lobbyData)\n'
            b'  Lobby.ProcessQueue.AddToQueue("HostLeftNoMigrationGame", Lobby.Process.Recover(controller))\nend\n')
    assert b'pdGuestLeave(lobbyData) or Lobby.Process.Recover' in bo3.guest_lobby_view(hooks+loss, helper, story=False)
    assert bo3.guest_lobby_view(hooks+loss*2, helper, story=False).count(loss) == 2
    assert bo3.guest_lobby_view(cp_source+hooks, None, story=True) == cp_view+hooks
    for bad in (b'', b'\0'+hooks, hooks*2, hooks+helper, hooks.replace(b'LeftEvent', b'Other')):
        assert bo3.guest_lobby_view(bad, helper, story=False) is None
    fixture = b"""require("lua.Lobby.Process.LobbyProcessNavigate")
LobbyVM.OnMatchEnd = function(matchData)
  Lobby.Timer.OnMatchEnd(matchData)
end
LobbyVM.GoForward = function(params)
  local disbandParty = params.disbandParty
  local forwardFunc = Lobby.Process.GetForwardFunc(currentTarget, nextTarget)
  local forwardProcess = forwardFunc(controller, currentTarget, nextTarget)
  if forwardProcess ~= nil and disbandParty == true then return end
  Lobby.ProcessQueue.AddToQueue("forward", forwardProcess)
end
LobbyVM.GoBack = function(params)
    local backTarget, backProcessFunc = Lobby.Process.GetBackFunc(currentTarget)
    return backProcessFunc(controller, currentTarget, backTarget, withParty)
end
"""
    views = {}
    @contextmanager
    def capture_view(seat, path):
        assert seat == player
        buf = BytesIO()
        yield buf
        views[path] = buf.getvalue()
    game = root/'drive_c/game'
    users = root/'drive_c/users'
    app = users/'steamuser/AppData/Local/boiii/data/lua/Lobby/lobby.lua'
    local = game/'boiii/lua/lobby/lobby.lua'
    outside = root/'other/AppData/Local/boiii/data/lua/lobby/lobby.lua'
    for path in (app, local, outside):
        path.parent.mkdir(parents=True)
        path.write_bytes(fixture)
    (users/'alias').symlink_to(root/'other')
    opts = dict(orientation='keep',view='keep',language='keep',lan_offline=False)
    env = dict(PARTYDECK_TWO_PC='1',PARTYDECK_BO3_PREFIX=str(root),
               PARTYDECK_SESSION_TOKEN='d'*32,PARTYDECK_BO3_GUEST='host')
    with patch.dict(os.environ,env), patch('partydeck_umu.private_game_file',capture_view), \
            patch('partydeck_umu.remember_game_mounts',return_value=nullcontext()), patch.object(bo3,'mount_folder'):
        for role, token in [('1','d'),('host','e'),('host','d')]:
            os.environ.update(PARTYDECK_BO3_GUEST=role,PARTYDECK_SESSION_TOKEN=token*32)
            bo3.session_options(scripts.parent,player,game,'boiii.exe',opts)
            assert set(views)==({app,local} if (role,token)==('host','d') else set())
    assert views[app]==views[local] and b'pdBack(backProcessFunc,' in views[app]
    assert views[app].count(b'pdMatchEnd(matchData)') == 1
    assert views[app].count(b'pdForward(forwardProcess,') == 1
    assert views[app].index(b'local function pdForward') < views[app].index(b'LobbyVM.OnMatchEnd =')
    for changed in (b'OnMatchEnd', b'GoForward', b'GetForwardFunc', b'local forwardProcess', b'disbandParty'):
        older = bo3.lobby_return_view(fixture.replace(changed,b'other'), b'helper')
        assert b'pdBack(backProcessFunc,' in older and b'pdForward(' not in older and b'pdMatchEnd(' not in older
    assert app.read_bytes()==local.read_bytes()==outside.read_bytes()==fixture
    for bad in (b'',fixture*2,views[app],fixture.replace(b'GetBackFunc',b'Other'),b'\0'+fixture):
        assert bo3.lobby_return_view(bad,b'helper') is None
    for path in (app, local):
        path.write_bytes(cp_source)
    with patch.dict(os.environ, env), patch('partydeck_umu.private_game_file', capture_view), \
            patch('partydeck_umu.remember_game_mounts', return_value=nullcontext()), \
            patch.object(bo3, 'mount_folder'), patch.object(bo3, 'native_pair_view'):
        for role, token, native in [('host','c1'*16,'1'), ('1','c1'*16,'1'), ('host','c1'*16,'0'),
                                    ('host','3'*32,'1'), ('1','3'*32,'1')]:
            views.clear()
            os.environ.update(PARTYDECK_BO3_GUEST=role, PARTYDECK_SESSION_TOKEN=token,
                              PARTYDECK_BO3_NATIVE_PAIR=native)
            bo3.session_options(scripts.parent, player, game, 'boiii.exe', opts)
            wanted = {app: cp_view, local: cp_view} if token == 'c1'*16 and native == '1' else {}
            assert views == wanted
    assert app.read_bytes() == local.read_bytes() == cp_source and outside.read_bytes() == fixture

lobby = {b'mapname': b'core_frontend', b'lobby': b'party', b'gametype': b'zclassic',
         b'playmode': b'0', b'sv_running': b'0'}
for mode, tag in [(b'0', b'zm'), (b'1', b'mp'), (b'2', b'cp')]:
    assert bo3.lobby_mode(lobby | {b'playmode': mode}) == tag
for key, value in [(b'playmode', b'3'), (b'lobby', b''), (b'lobby', b'game'), (b'dedicated', b'1'),
                   (b'gametype', b''), (b'mapname', b'zm_zod'), (b'playmode', b'0;quit')]:
    assert not bo3.lobby_mode(lobby | {key:value})

# Keep local menu preparation separate from joining a map in all layouts.
# Joining a party and loading a map have independent budgets and command IDs.
with TemporaryDirectory() as folder, ExitStack() as cleanup:
    probe = Mock()
    probe.getsockname.return_value = ('0.0.0.0', 39755)
    link = SimpleNamespace(offset=2, slots=range(2, 4), remote={}, game_udp=None)
    network = SimpleNamespace(link=link, address=lambda i: '192.168.247.' + str(11+i),
                              open_probe=lambda i: nullcontext(probe))
    guest = bo3.GuestJoin(scripts.parent, Path(folder)/'j1', 'c'*32, network, cleanup)
    ui = guest.directory/'ui'
    with patch.object(bo3, 'native_plugin', return_value=b'fixture'):
        paired = bo3.GuestJoin(scripts.parent, Path(folder)/'j1', '8'*32, network, cleanup)
        assert (paired.directory/'native-pair').is_file()
        assert 'local pdNativePair = true' in (paired.directory/'ui/__init__.lua').read_text()
        paired.publish(b'zm', loading=True)
        assert paired.active_keys == ('zm',)
        paired.publish(b'')
        paired.generation = 1
        for mode in (b'zm', b'mp'):
            paired.publish(mode)
            assert not paired.active_keys and not paired.ready['resume'].exists()
            paired.publish(mode, loading=True)
            assert paired.active_keys == (mode.decode(), 'resume')
            paired.publish(b'')
    script = (ui/'__init__.lua').read_text()
    assert '"GoForward"' in script
    assert '"StartPartyLobby"' not in script
    assert script.count('"NetworkModeChanged"') == 1 and 'reloadLAN(controller)' in script
    manual = script.split('function state.manual(menu)', 1)[1].split('local function buttonTitle', 1)[0]
    assert script.count('"GoBack"') == 1
    assert '"GoBack"' in manual and 'splitGuest()' in manual
    now = 0
    def step(phase, *, fields=b'\\lobby\\party\\playmode\\0', name=b'core_frontend',
             clients=None, running=b'1', elapsed=1, gametype=b'zclassic', bots=b'0'):
        global now
        now += elapsed
        link.remote['bo3_phase'] = phase
        def respond(data, addr):
            count = str(link.offset).encode() if clients is None else clients
            reply = response(data.split()[-1], name, running=running, clients=count, bots=bots).replace(b'tdm', gametype) + fields
            probe.recvfrom.side_effect = chain([(reply, addr)], repeat(BlockingIOError))
        probe.sendto.side_effect = respond
        with patch('time.monotonic', return_value=now):
            guest.poll()
            guest.poll()
        return guest.offer
    assert not step('local')  # guest not ready
    (ui/'pd_phase_menu.lua').read_text()
    # Never connect two pairs while BOIII still advertises core_frontend.
    # A stable Zombies menu only prepares a local lobby, even if P1 opens it.
    assert not step('party', fields=b'\\lobby\\party\\playmode\\3')
    assert not any(step(phase) for phase in ('party', 'menu', 'local', 'partial', 'group'))
    assert not step('zombies', fields=b'\\lobby\\party\\playmode\\1')
    assert step('zombies', fields=b'\\lobby\\\\playmode\\0') == 'zm-prepare'
    assert guest.active_keys == ('resume',) and guest.watch is None
    assert guest.ready['resume'].read_text() == guest.signal('resume', 1, prepare='zm')
    assert not guest.ready['zm'].exists()
    assert guest.files['zm'].read_text() == guest.signal('zm', 0)
    assert all(step('zombies') == 'zm-prepare' for _ in range(65))
    assert not guest.attempts and not guest.lobby_sent
    assert not step('loading') and not any(p.exists() for p in guest.ready.values())
    assert not any(step('loading', name=b'zm_zod') for _ in range(4))
    assert not any(step(None, name=b'zm_zod') for _ in range(4))
    assert not any(step('live') for _ in range(4))
    assert [step('live', name=b'zm_zod') for _ in range(3)] == ['', '', 'zm1']
    assert guest.ready['zm'].read_text() == guest.signal('zm', 2)
    assert not step('live', name=b'zm_zod') and guest.attempts == 1
    (ui/'pd_phase_loading.lua').read_text()
    assert not any(step('live', name=b'zm_zod') for _ in range(8))
    (ui/'pd_phase_live.lua').read_text()
    assert not step('live', name=b'zm_zod')
    (ui/'pd_phase_menu.lua').read_text()
    assert not step('local') and not guest.current
    # The next game can reuse the same map. A duo still at mode selection
    # receives the live invitation too, even if local preparation was missed.
    assert step('zombies') == 'zm-prepare'
    assert guest.ready['resume'].read_text() == guest.signal('resume', 3, prepare='zm')
    assert not step('loading') and not any(p.exists() for p in guest.ready.values())
    assert [step('live', name=b'zm_zod') for _ in range(3)] == ['', '', 'zm2']
    assert guest.files['resume'].read_text() == guest.signal('resume', 4)
    assert not step('live', name=b'zm_zod') and guest.attempts == 1
    assert not step('party') and not guest.current
    assert not step('loading') and not guest.ready['resume'].exists()

    # No stale 2+2 invitation while waiting for the next UDP answer.
    assert [step('live', name=b'zm_castle') for _ in range(3)] == ['', '', 'zm3']
    link.remote.clear()
    with patch('time.monotonic', return_value=now + 0.1):
        guest.poll()
    assert not guest.offer and not any(p.exists() for p in guest.ready.values())
    assert not step('local', fields=b'\\lobby\\party\\playmode\\1')
    assert not guest.active_keys

    # Match the observed 2+2 sequence. J1 has two local players in
    # Zombies, then exposes a real game lobby before the first snapshot.
    guest = bo3.GuestJoin(scripts.parent, Path(folder)/'j1', '1'*32, network, cleanup)
    ui = guest.directory/'ui'
    (ui/'pd_phase_menu.lua').read_text()
    game = b'\\lobby\\game\\playmode\\0\\dedicated\\0'
    def loading(name=b'zm_stalingrad', fields=game, **kw):
        return step('loading', fields=fields, name=name, **kw)
    assert not any(loading() for _ in range(3))  # no confirmed local duo
    assert step('zombies') == 'zm-prepare'
    for invalid in [dict(name=b'core_frontend'), dict(name=b'mp_hunted'), dict(name=b'zm_bad"'),
                    dict(running=b'0'), dict(clients=b'4'), dict(clients=b'?'),
                    dict(gametype=b'frontend'), dict(gametype=b'core_frontend'), dict(gametype=b''),
                    dict(fields=game.replace(b'game', b'party')), dict(fields=b''),
                    dict(fields=game.replace(b'playmode\\0', b'playmode\\1')),
                    dict(fields=game.replace(b'dedicated\\0', b'dedicated\\1'))]:
        assert not loading()
        assert not loading(**invalid) and not loading(**invalid)
    assert not loading(b'zm_zod')
    assert not loading(gametype=b'zcustom')
    assert not loading(clients=b'0')
    assert loading(clients=b'1', elapsed=0.5) == 'zm-loading'
    assert guest.active_keys == ('zm',) and not guest.current
    assert not guest.ready['resume'].exists()
    assert guest.files['resume'].read_text() == guest.signal('resume', 0)
    # Changing map or returning to the UI cancels an unread command.
    assert not loading(b'zm_zod') and not guest.ready['zm'].exists()
    assert loading(b'zm_zod') == 'zm-loading'
    assert not loading(b'core_frontend') and not guest.ready['zm'].exists()
    assert not loading() and loading() == 'zm-loading'
    assert guest.ready['zm'].read_text() == guest.signal('zm', guest.command_id)
    assert not loading() and guest.early_attempt and not guest.lobby_sent
    assert not any(loading() for _ in range(12))
    (ui/'pd_phase_loading.lua').read_text()
    assert not loading()
    assert not any(step('live', name=b'zm_stalingrad') for _ in range(5))
    assert guest.generation == 1 and guest.attempts == 1
    (ui/'pd_phase_live.lua').read_text()
    assert not step('live', name=b'zm_stalingrad')
    # An intact four-person lobby transitions to the next map on its own.
    (ui/'pd_phase_menu.lua').read_text()
    assert not step('group') and not guest.current
    assert not any(loading() for _ in range(5))
    (ui/'pd_phase_loading.lua').read_text()
    assert not any(step('live', name=b'zm_stalingrad') for _ in range(4))
    assert guest.generation == 2 and guest.attempts == 0
    # One fallback if the early attempt was consumed but never loaded.
    (ui/'pd_phase_menu.lua').read_text()
    assert step('zombies') == 'zm-prepare'
    assert not loading() and loading() == 'zm-loading'
    guest.files['zm'].read_text()
    assert not loading()
    assert not any(step('live', name=b'zm_stalingrad') for _ in range(5))
    assert step('live', name=b'zm_stalingrad') == 'zm3'
    assert guest.active_keys == ('zm', 'resume')
    guest.ready['resume'].read_text()
    assert not any(step('live', name=b'zm_stalingrad') for _ in range(10))
    assert guest.attempts == 2
    # An unread loading offer doesn't consume a live attempt. The guest
    # may still be at mode selection when the map finishes loading.
    assert step('zombies') == 'zm-prepare'
    assert not loading() and loading() == 'zm-loading'
    assert [step('live', name=b'zm_stalingrad') for _ in range(3)] == ['', '', 'zm4']
    assert guest.attempts == 0 and guest.ready['resume'].exists()
    assert not step('group') and not guest.offer
    assert step('zombies') == 'zm-prepare'
    assert not loading() and loading() == 'zm-loading'
    (ui/'pd_phase_loading.lua').read_text()
    assert not loading() and not guest.ready['zm'].exists()

    # 3+1: the guest missed J1's recovered trio between partial and loading.
    link.offset, link.slots = 3, range(3, 4)
    guest = bo3.GuestJoin(scripts.parent, Path(folder)/'j1', 'e'*32, network, cleanup)
    ui = guest.directory/'ui'
    (ui/'pd_phase_menu.lua').read_text()
    assert step('zombies') == 'zm-prepare'
    assert not step('partial')
    for invalid in ('group', 'partial', 'local', 'zombies!', ['zombies'], 'multiplayer'):
        link.remote['bo3_loading_from'] = invalid
        assert not loading() and not loading()
    link.remote['bo3_loading_from'] = 'zombies'
    assert not loading(gametype=b'frontend') and not loading(b'core_frontend')
    assert not loading(b'zm_temple')
    assert not any(loading(b'zm_temple', elapsed=0.5) for _ in range(8))
    assert not guest.early_attempt and not guest.ready['zm'].exists()
    assert not step('live', name=b'zm_temple', clients=b'2', elapsed=0.05)
    assert not step('live', name=b'zm_temple', elapsed=0.16)
    assert not step('live', name=b'zm_temple', elapsed=0.16)
    assert step('live', name=b'zm_temple', elapsed=0.16) == 'zm1'
    guest.files['zm'].read_text()
    (ui/'pd_phase_loading.lua').read_text()
    assert not any(step('live', name=b'zm_temple') for _ in range(8))
    assert guest.attempts == 1 and not guest.early_attempt

    # 3+1 on Shangri-La advertises GAME with zero clients for ~3.5 s.
    # A confirmed origin and uninterrupted replies are both required.
    (ui/'pd_phase_menu.lua').read_text()
    assert step('zombies') == 'zm-prepare'
    def trio_load(**kw):
        return loading(**({'name': b'zm_temple', 'clients': b'0', 'elapsed': 0.25} | kw))
    for origin in ('menu', '', 'partial', 'group'):
        link.remote['bo3_loading_from'] = origin
        assert not any(trio_load(elapsed=1) for _ in range(4))
    assert step('zombies') == 'zm-prepare'
    link.remote['bo3_loading_from'] = 'zombies'
    for invalid in [dict(clients=b'1'), dict(clients=b'2'), dict(clients=b'3'),
                    dict(name=b'zm_zod'), dict(gametype=b'zcustom'), dict(running=b'0'),
                    dict(fields=game.replace(b'game', b'party')), dict(elapsed=2)]:
        assert not any(trio_load() for _ in range(7))
        assert not trio_load(**invalid)
    assert not any(trio_load() for _ in range(7))
    assert trio_load() == 'zm-loading'
    assert guest.active_keys == ('zm',)
    assert not step('partial') and not guest.ready['zm'].exists()
    assert not guest.early_attempt
    assert step('zombies') == 'zm-prepare'
    assert not any(trio_load() for _ in range(8))
    assert trio_load() == 'zm-loading'
    guest.files['zm'].read_text()
    assert not any(trio_load() for _ in range(8))
    assert guest.early_attempt and not guest.current
    assert not any(step('live', name=b'zm_temple', elapsed=0.16) for _ in range(3))
    assert guest.attempts == 1 and not guest.early_attempt
    assert not any(step('live', name=b'zm_temple') for _ in range(3))
    assert step('live', name=b'zm_temple') == 'zm2'
    guest.ready['resume'].read_text()
    assert not any(step('live', name=b'zm_temple') for _ in range(10))
    assert guest.attempts == 2
    # Replay the same map. One early command is sufficient when J4
    # starts loading before J1's first live snapshot.
    assert step('zombies') == 'zm-prepare'
    assert not any(trio_load() for _ in range(8))
    assert trio_load() == 'zm-loading'
    guest.ready['zm'].read_text()
    (ui/'pd_phase_loading.lua').read_text()
    assert not trio_load() and guest.early_attempt
    assert not any(step('live', name=b'zm_temple', clients=b'4') for _ in range(4))
    (ui/'pd_phase_live.lua').read_text()
    assert not any(step('live', name=b'zm_temple', clients=b'4') for _ in range(8))
    assert guest.generation == 3 and guest.attempts == 1 and not guest.early_attempt
    # The host can play with two and then three local clients while
    # J4 keeps the same LAN address. Exercise the live fallback too.
    (ui/'pd_phase_menu.lua').read_text()
    link.remote['bo3_locals'] = 2
    step('zombies')
    assert guest.expected == 3 and guest.host_seats == 2
    for count in (3, 2, 3):
        link.remote['bo3_locals'] = count
        step('multiplayer')
        assert guest.expected == count+1 and guest.host_seats == count
        assert guest.local_endpoint[0] == network.address(3)
    assert 'local pdPairTrial = true' in (ui/'__init__.lua').read_text()
    guest = bo3.GuestJoin(scripts.parent, Path(folder)/'j1', '6'*32, network, cleanup, test_pair=True)
    ui = guest.directory/'ui'
    assert 'local pdPairTrial = true' in (ui/'__init__.lua').read_text()
    (ui/'pd_phase_menu.lua').read_text()
    for value in (True, '2', 2.0, 0, 1, 4, None):
        link.remote['bo3_locals'] = value
        step('zombies')
        assert guest.expected == 4
    link.remote['bo3_locals'] = 2
    assert step('zombies') == 'zm-prepare'
    # Eight replies at 250 ms span 1.75 s. The ninth reaches 2 s.
    assert not any(trio_load() for _ in range(8))
    assert trio_load() == 'zm-loading'
    assert not step('menu')
    for count in (2, 3):
        link.remote['bo3_locals'] = count
        assert step('zombies') == 'zm-prepare'
        assert guest.expected == count+1 and guest.host_seats == count
        assert guest.local_endpoint[0] == network.address(3)
        assert not trio_load()
        def late(clients):
            return step('live', name=b'zm_temple', clients=str(clients).encode(), elapsed=0.16)
        assert not any(late(count-1) for _ in range(4))
        assert not late(count) and not late(count) and late(count).startswith('zm')
        assert not step('menu')
    link.remote['bo3_locals'] = 2
    step('partial')
    assert 'finishPair' not in (ui/'pd_detach.lua').read_text()
    (ui/'pd_phase_live.lua').read_text()
    step('live', name=b'zm_temple', clients=b'3')
    (ui/'pd_phase_menu.lua').read_text()
    step('partial')
    assert 'finishPair' in (ui/'pd_detach.lua').read_text()
    step('menu')
    assert 'finishPair' not in (ui/'pd_detach.lua').read_text()
    link.remote['bo3_locals'] = 3
    assert step('zombies') == 'zm-prepare'
    assert not any(trio_load() for _ in range(8)) and trio_load() == 'zm-loading'
    assert guest.active_keys == ('zm',)
    assert not late(3) and not late(3) and late(3).startswith('zm')
    assert guest.active_keys == ('zm', 'resume')
    (ui/'pd_phase_loading.lua').read_text()
    trio_load()
    assert not guest.pair_played
    (ui/'pd_phase_menu.lua').read_text()
    step('menu')
    del link.remote['bo3_locals']
    del link.remote['bo3_loading_from']

    # Cover both PC roles, including a modded PC beside a native PC.
    for prefix, phase, code in [('zm', 'zombies', b'0'), ('mp', 'multiplayer', b'1')]:
        for first in range(1, 5):
            for second in range(1, 5):
                if prefix == 'zm' and first + second > 4:
                    continue
                link.offset, link.slots = first, range(first, first + second)
                token = f'{100 + int(code)*20 + first*4 + second:032x}'
                guest = bo3.GuestJoin(scripts.parent, Path(folder)/'j1', token, network, cleanup)
                ui = guest.directory/'ui'
                (ui/'pd_phase_menu.lua').read_text()
                fields = b'\\lobby\\party\\playmode\\' + code
                game_fields = fields.replace(b'party', b'game')
                name = (prefix + '_test').encode()
                kind = b'tdm' if prefix == 'mp' else b'zclassic'
                def during(**kw):
                    return loading(name, game_fields, **({'gametype': kind} | kw))
                for other in ('menu', 'local', 'boot', 'unavailable', None, 'group', 'partial'):
                    assert not step(other, fields=fields)
                assert step(phase, fields=fields) == prefix + '-prepare'
                assert guest.watch is None and not guest.lobby_sent
                for key in guest.active_keys:
                    assert guest.ready[key].read_text() == guest.signal(key, 1, prepare=prefix)
                assert ('prepare' in guest.active_keys) == (second >= 3)
                other_mode = 'mp' if prefix == 'zm' else 'zm'
                assert (other_mode in guest.active_keys) == ((first, second) == (3, 1))
                assert not guest.ready[prefix].exists()
                assert not step('partial') and not any(during() for _ in range(3))
                assert step(phase, fields=fields) == prefix + '-prepare'
                for invalid in [dict(gametype=b'frontend'), dict(clients=b'1', bots=b'2'),
                                dict(clients=str(first + 1).encode()), dict(bots=b'?')]:
                    assert not during(**invalid) and not during(**invalid)
                assert not during(clients=b'0')
                trio = (first, second) == (3, 1)
                if trio and prefix == 'mp':
                    assert not any(during(clients=b'10', bots=b'7') for _ in range(5))
                    assert not guest.offer and not guest.attempts and not guest.early_attempt
                    assert [step('live', name=name, gametype=kind, clients=b'10', bots=b'7')
                            for _ in range(3)] == ['', '', 'mp1']
                elif trio:
                    assert not during() and not during()
                    assert not guest.offer and not guest.attempts
                    assert not step('menu')
                    assert step(phase, fields=fields) == 'zm-prepare'
                    assert not during()
                    assert [step('live', name=name, gametype=kind, elapsed=0.16)
                            for _ in range(3)] == ['', '', 'zm1']
                elif prefix == 'mp':
                    assert during(clients=str(first+3).encode(), bots=b'3') == 'mp-loading'
                else:
                    assert during() == 'zm-loading'
                extra = ('prepare',) if second >= 3 else ()
                assert guest.active_keys == ((prefix, 'resume') if trio else (prefix,) + extra)
                if extra:
                    assert guest.ready['prepare'].read_text() == guest.signal('prepare', guest.command_id, prepare=prefix)
                    assert during() == prefix+'-loading' and not guest.early_attempt
                guest.files[prefix].read_text()
                if not trio:
                    assert not during() and not any(during() for _ in range(6))
                (ui/'pd_phase_loading.lua').read_text()
                assert not any(step('live', name=name, gametype=kind) for _ in range(4))
                assert guest.current == name and guest.attempts == 1
                (ui/'pd_phase_menu.lua').read_text()
                assert not step('group') and not guest.current
                assert not any(during() for _ in range(4))
                assert [step('live', name=name, gametype=kind) for _ in range(3)] == ['', '', prefix+'2']
                assert guest.active_keys == (prefix, 'resume') + extra
                if extra:
                    guest.files['prepare'].read_text()
                    assert step('live', name=name, gametype=kind) == prefix+'2' and guest.attempts == 0
                assert not step('menu')
    # Prepare the 1+1 guest locally. Only an advertised party can invite
    # from CP, and reading the selector key cannot count as a join.
    link.offset, link.slots = 1, range(1, 2)
    guest = bo3.GuestJoin(scripts.parent, Path(folder)/'j1', 'd'*32, network, cleanup)
    ui = guest.directory/'ui'
    (ui/'pd_phase_menu.lua').read_text()
    fields = b'\\lobby\\party\\playmode\\2'
    assert (guest.directory/'campaign-pair').read_bytes() == b'1\n'
    assert not guest.native_duo
    guest.generation = 1
    for mode in (b'zm', b'mp'):
        guest.publish(mode)
        assert not guest.active_keys
        guest.publish(mode, loading=True)
        assert guest.active_keys == (mode.decode(), 'resume')
        guest.publish(b'')
    guest.generation = 0
    for closed in (b'\\lobby\\\\playmode\\2', b'\\lobby\\game\\playmode\\2'):
        assert step('local', fields=closed, gametype=b'coop') == 'cp-prepare'
        assert guest.active_keys == ('resume',) and guest.watch is None
    assert not step('local', fields=b'\\lobby\\party\\playmode\\1')
    assert not step('local', fields=fields+b'\\dedicated\\1')
    assert step('local', fields=fields, gametype=b'') == 'cp-prepare'
    # Withdraw an unread invitation when the host leaves or starts early.
    for phase in ('menu', 'loading'):
        assert step('local', fields=fields, gametype=b'coop') == 'cp-lobby'
        assert not step(phase, fields=fields)
        assert not guest.lobby_sent and not guest.early_attempt and guest.watch is None
        for key in ('resume', 'cp'):
            assert not guest.ready[key].exists()
            assert guest.files[key].read_text() == guest.signal(key, 0)
    assert all(step('local', fields=fields, gametype=b'coop') == 'cp-lobby' for _ in range(5))
    assert guest.files['resume'].read_text() == guest.signal('resume', guest.command_id, prepare='cp')
    assert not guest.lobby_sent and guest.active_keys == ('resume', 'cp')
    assert step('local', fields=fields, gametype=b'coop') == 'cp-lobby'
    assert guest.ready['cp'].read_text() == guest.signal('cp', guest.command_id)
    assert not step('local', fields=fields, gametype=b'coop') and guest.lobby_sent
    assert not any(step('local', fields=fields, gametype=b'coop') for _ in range(5))
    assert not guest.attempts and not step('group', fields=fields, clients=b'2')
    assert not any(step('loading', fields=fields, name=b'cp_mi_eth_prologue',
                        gametype=b'coop') for _ in range(4))
    assert not guest.attempts and not guest.early_attempt
    assert [step('live', fields=fields, name=b'cp_mi_eth_prologue', gametype=b'coop')
            for _ in range(3)] == ['', '', 'cp1']
    assert guest.active_keys == ('cp',)
    assert guest.files['resume'].read_text() == guest.signal('resume', 0)
    assert not guest.ready['resume'].exists()
    assert step('live', fields=fields, name=b'cp_mi_eth_prologue', gametype=b'coop') == 'cp1'
    assert not guest.attempts and guest.files['cp'].read_text() == guest.signal('cp', guest.command_id)
    assert not step('menu')
    # Other campaign configurations retain the existing pre-match invitation.
    link.offset, link.slots = 2, range(2, 4)
    guest = bo3.GuestJoin(scripts.parent, Path(folder)/'cp-pair', '4'*32, network, cleanup)
    ui = guest.directory/'ui'
    (ui/'pd_phase_menu.lua').read_text()
    assert not (guest.directory/'campaign-pair').exists()
    assert guest.movie is None and not guest.state.movie_markers
    assert step('local', fields=fields) == 'cp-lobby'
    assert guest.files['resume'].read_text() == guest.signal('resume', guest.command_id)
    assert not step('local', fields=fields) and guest.lobby_sent
    assert [step('live', name=b'cp_test') for _ in range(3)][-1] == 'cp1'
    assert not step('menu')


for seats in range(1, 5):
    with TemporaryDirectory() as folder, ExitStack() as cleanup:
        root = Path(folder)
        player, game = root/'j1', root/'game'
        player.mkdir()
        game.mkdir()
        (game/bo3.CLIENT).write_bytes(b'MZ')
        token = 'a' * 32
        probe = Mock()
        network = Mock(link=SimpleNamespace(offset=2, slots=range(2, 2+seats), check=Mock(), game_udp=None))
        network.address.side_effect = lambda i: '192.168.247.' + str(11+i)
        network.open_probe.return_value = nullcontext(probe)
        watch = bo3.Startup()
        watch.captured = True
        probe.getsockname.return_value = ('0.0.0.0', 39755)
        join = watch.join = bo3.GuestJoin(scripts.parent, player, token, network, cleanup)
        # Both games can launch before the first host reply.
        probe.sendto.assert_not_called()
        network.open_probe.assert_called_once_with(2)
        probe.setblocking.assert_called_once_with(False)
        ui = join.directory/'ui'/'__init__.lua'
        def phase(key):
            (ui.parent/f'pd_phase_{key}.lua').read_text()
        def idle(key):
            return not join.ready[key].exists() and join.files[key].read_text() == join.signal(key, 0)
        assert all(idle(key) for key in join.files)
        full = str(seats + 2).encode()
        assert network.link.game_udp is None
        clock = [0]
        host = ('192.168.247.11', 27017)
        def tick(name=b'zm_castle', *, clients=b'2', running=b'1', guest_map=b'zm_castle'):
            replies = []
            def answer(data, address):
                assert data.startswith(b'\xff\xff\xff\xffgetInfo ')
                challenge = data.split()[-1]
                if address != host:
                    assert address == ('192.168.247.13', 27017)
                    replies.extend([(response(b'old', name), address), (response(challenge, name), host)])
                    if guest_map:
                        replies.append((response(challenge, guest_map, running=b'0'), address))
                    return
                replies.extend([(response(challenge), ('192.168.247.12', 27017)), (response(b'old'), host)])
                if name:
                    replies.append((response(challenge, name, clients=clients, running=running), host))
            def receive(size):
                if not replies:
                    raise BlockingIOError
                return replies.pop(0)
            probe.recvfrom.side_effect = receive
            probe.sendto.side_effect = answer
            clock[0] += 1
            with patch('time.monotonic', return_value=clock[0]), patch('time.sleep', side_effect=AssertionError):
                watch.poll(None, None)
                watch.poll(None, None)
            assert sum(call.args[1] == host for call in probe.sendto.call_args_list) == clock[0]
            return join.offer
        network.link.remote = {'bo3_phase': 'loading'}
        phase('menu')
        assert not any(tick() for _ in range(6))
        assert join.generation == 0
        network.link.remote = {'bo3_phase': 'live'}
        assert not tick(b'core_frontend')
        assert not tick(clients=b'1')
        assert not tick(b'zm_zod') and not tick(b'zm_zod')
        assert not tick() and not tick(None)
        assert not tick() and not tick() and tick() == 'zm1'
        script = ui.read_text()
        assert f'"192.168.247.11:27017", {seats}, "REJOINDRE J1"' in script
        assert "ready_exit" not in script and "pd_rejoin" in script
        assert join.active_keys == (('zm', 'resume', 'prepare') if seats >= 3 else ('zm', 'resume'))
        assert not join.ready['mp'].exists()
        assert not any(term in script for term in ('FileIO', 'io.open', 'os.getenv', 'unsafe-lua', 'exec gamesettings/', 'package.loaded'))
        view = game/'boiii/ui_scripts/partydeck_join'
        assert 'Engine.Exec(controller, "connect " .. host)' in script
        with patch.dict(os.environ, PARTYDECK_PRIVATE_PLAYER=str(player), PARTYDECK_SESSION_TOKEN=token,
                        PARTYDECK_TWO_PC='1', PARTYDECK_BO3_GUEST='1'), \
                patch('partydeck_umu.GAME_MOUNTS', root/'mounts.json'), patch('subprocess.run') as mount:
            offline = game/'boiii/ui_scripts/partydeck_offline'
            with patch.dict(os.environ, PARTYDECK_TWO_PC='0'):
                bo3.session_options(scripts.parent, player, game, bo3.CLIENT, bo3.defaults())
            mount.assert_not_called()
            for guest, auto, views in [('0', True, [offline]), ('0', False, []),
                                       ('1', False, [view]), ('1', True, [offline, view])]:
                mount.reset_mock()
                with patch.dict(os.environ, PARTYDECK_BO3_GUEST=guest), \
                        patch('partydeck_storage.mounted_paths', side_effect=[set(), set(views)]):
                    options = bo3.defaults() if auto else dict(bo3.defaults(), lan_offline=False)
                    bo3.session_options(scripts.parent, player, game, bo3.CLIENT, options)
                assert [Path(call.args[0][-1]) for call in mount.call_args_list] == views
            assert mount.call_args.args[0] == ['mount', '--bind', str(join.directory/'ui'), str(view)]
            with patch('partydeck_storage.mounted_paths', return_value={offline, view}), patch.object(Path, 'cwd', return_value=game):
                assert prepare_game_mounts(player) == ()
                assert str(view) in os.environ['PRESSURE_VESSEL_FILESYSTEMS_RO'].split(':')
                assert str(view) not in os.environ.get('PRESSURE_VESSEL_FILESYSTEMS_RW', '').split(':')
        def frame(port, outgoing, ihl=5):
            import socket
            import struct
            packet = bytearray(22 + ihl * 4)
            packet[12:14] = b'\x08\x00'
            packet[14], packet[23] = 0x40 + ihl, 17
            ips = [network.address(2), host[0]]
            ports = [port, host[1]]
            if not outgoing:
                ips.reverse()
                ports.reverse()
            packet[26:34] = b''.join(map(socket.inet_aton, ips))
            packet[-8:-4] = struct.pack('!HH', *ports)
            return bytes(packet)
        observer = network.link.game_udp
        for outgoing in (True, False):
            observer.observe(frame(39755, outgoing, 6), outgoing)
        assert not observer.sent and not observer.replied
        assert tick() == 'zm1'
        observer.observe(frame(27017, False), False)
        assert observer.replied and tick() == 'zm1'
        observer.observe(frame(27017, True), True)
        assert observer.sent and tick() == 'zm1' and join.attempts == 0
        # A packet plus a host listing extra players used to disable joining
        # permanently, even with both guests stuck in the frontend.
        for guest_map in (b'core_frontend', b'zm_zod', None):
            assert tick(clients=full, guest_map=guest_map) == 'zm1'
            assert not join.joined and not join.attempts
        # Exercise the actual generated UI and signal, not just a mock
        # interpreting the old cfg as an automatic successful connection.
        lua = shutil.which('lua') or shutil.which('texlua')
        def run_lobby(target, cached):
            test = root/'guest.lua'
            test.write_text('''
local tick, deferred
local count = 0
package.path = "./?.lua"
if arg[3] == "cached" then require = function() return true end end
Engine = {
    GetCurrentMap = function() return "core_frontend" end,
    GetLobbyNetworkMode = function() return 1 end,
    GetPrimaryController = function() return 0 end,
    GetUsedControllerCount = function() return tonumber(arg[1]) end,
    Exec = function(controller, command)
        assert(controller == 0)
        if command == "connect 192.168.247.11:27017" then
            count = count + 1
        else
            local path = assert(command:match("^lua_exec boiii/ui_scripts/partydeck_join/(ready_%a+%.lua)$"))
            deferred = assert(loadfile(path))
        end
    end
}
LobbyData = {GetLobbyNav = function() return tonumber(arg[2]) end,
    UITargets = {UI_ZMLOBBYLANGAME = 1, UI_MODESELECT = 2}}
LUI = {roots = {UIRootFull = {addElement = function(_, t) tick = t end}},
       UITimer = {newElementTimer = function(_, _, callback) return callback end}}
dofile("__init__.lua")
for i = 1, 16 do
    tick()
    if deferred then deferred(); deferred = nil end
end
assert(count == 1, "expected one direct connect")
''')
            subprocess.run([lua, str(test), str(seats), str(target), 'cached' if cached else 'normal'],
                           cwd=ui.parent, timeout=5, check=True)
        if lua and seats in (1, 2):
            run_lobby(seats, False)
        else:
            assert join.files['resume'].read_text() == join.signal('resume', 1)
        observer.observe(frame(27017, True), True)
        assert not tick() and network.link.game_udp is None and join.attempts == 1
        assert idle('zm') and idle('resume')
        assert not any(tick() for _ in range(29))
        assert tick() == 'zm1' and join.attempts == 1
        assert join.ready['zm'].read_text() == join.signal('zm', 2)
        assert not tick() and join.attempts == 2
        assert not any(tick() for _ in range(32))
        phase('loading')
        assert not tick(clients=full) and not join.joined and not join.partial
        phase('live')
        if seats > 1:
            assert not tick(clients=b'3') and join.partial == 3 and not join.joined
            assert not tick(clients=b'3') and not join.joined
        assert not tick(clients=full, guest_map=b'core_frontend') and not join.joined
        assert not tick(clients=full) and join.joined
        # A dropped query or a briefly incomplete roster cannot rejoin a
        # guest who intentionally left this match, even after reloading the UI.
        assert not tick(None) and not tick(clients=b'1')
        assert not any(tick() for _ in range(35)) and join.generation == 1
        assert not (ui.parent/"ready_exit.lua").exists()
        # A voluntary guest departure does not loop. A new press of
        # Join P1 can rearm this very match, even after both tries.
        phase('menu')
        assert not any(tick() for _ in range(6))
        (ui.parent/'pd_rejoin.lua').read_text()
        assert [tick() for _ in range(3)] == ['', '', 'zm1']
        assert join.attempts == 0 and not join.joined and join.generation == 1
        assert join.ready['resume'].read_text() == join.signal('resume', 3)
        assert not tick()
        phase('live')
        assert not tick(clients=full) and join.joined
        (ui.parent/'pd_rejoin.lua').read_text()
        assert not tick() and join.joined
        # An explicit host return to the menu re-arms even the exact same map.
        phase('menu')
        network.link.remote['bo3_phase'] = 'group'
        assert not tick(b'core_frontend')
        network.link.remote['bo3_phase'] = 'local'
        assert not tick(b'core_frontend')
        assert not join.offer
        assert not tick(b'core_frontend')
        assert not join.lobby_sent and join.attempts == 1
        network.link.remote['bo3_phase'] = 'live'
        assert not tick() and not tick() and tick() == 'zm2'
        assert network.link.game_udp is not observer
        assert idle('mp') and idle('cp')
        assert tick() == 'zm2'
        # Guests who landed on mode selection share a single pending attempt
        # with the Zombies lobby. Neither may send a duplicate connect.
        if lua and seats == 2:
            run_lobby(2, True)
        else:
            assert join.files['resume'].read_text() == join.signal('resume', 4)
        assert not tick() and idle('zm')
        assert idle('resume')
        assert not any(tick() for _ in range(5))
        assert tick() == 'zm2'
        assert join.ready['zm'].read_text() == join.signal('zm', 5)
        network.link.game_udp.observe(frame(27017, True), True)
        assert not tick() and network.link.game_udp is None and join.attempts == 2
        phase('live')
        assert not tick(clients=full) and join.joined
        phase('menu')
        network.link.remote['bo3_phase'] = 'local'
        assert not tick(running=b'0')
        assert not join.offer
        network.link.remote['bo3_phase'] = 'live'
        assert not tick() and not tick() and tick() == 'zm3'
        assert join.attempts == 0 and not join.joined
        # A missing read must not consume the offer. Drop a delayed local
        # success from a previous host report, even when replaying the map.
        assert tick(clients=full, guest_map=None) == 'zm3'
        stale = join.guest_probe[0]
        assert all(tick() == 'zm3' for _ in range(12))
        join.check_guest(response(stale, b'zm_castle'))
        assert not join.joined and join.attempts == 0
        phase('live')
        assert not tick(clients=full) and join.joined
        assert not join.offer
        assert not any(tick() for _ in range(35))
        phase('menu')
        assert [tick(b'mp_hunted') for _ in range(3)] == ['', '', 'mp4']
        # Temporarily withdraw a stale offer without creating a new match.
        assert tick(None) == 'mp4' and not tick(None)
        assert [tick(b'mp_hunted') for _ in range(3)] == ['', '', 'mp4']
        assert ui.read_text() == script
        assert idle('zm')
        probe.sendto.side_effect = OSError("closed")
        with patch("time.monotonic", return_value=clock[0] + 1):
            watch.poll(None, None)
        assert not join.offer and network.link.game_udp is None and join.probe is None
        assert idle('resume')
        cleanup.close()
        assert not join.directory.exists()
        network.open_probe.side_effect = RuntimeError('unavailable')
        with ExitStack() as fallback:
            manual = bo3.GuestJoin(scripts.parent, player, token, network, fallback)
            manual.poll()
            assert manual.probe is None and not manual.offer and ui.read_text() == script

        # A failed watch must never expose an unbounded connect command.
        network.open_probe.side_effect = None
        probe.reset_mock()
        clock[0] = 0
        with ExitStack() as fallback, patch.object(bo3, 'watch_command', side_effect=OSError('unavailable')):
            join = watch.join = bo3.GuestJoin(scripts.parent, player, token, network, fallback)
            assert not tick() and not tick() and not tick()
            assert join.probe is None and network.link.game_udp is None
            assert all(idle(key) for key in join.files)

print('BO3: catalog, names, cache, ZIP, mounts, LAN guest joining and six Wine launch paths passed.')
