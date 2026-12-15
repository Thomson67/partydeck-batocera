"""Game archives survive a missing upstream, a fresh cache and a damaged USB pack."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_dependencies as deps

with TemporaryDirectory() as tmp:
    root = Path(tmp)
    data = b'official mod'
    test_asset = replace(deps.FABLE, size=len(data), sha256=sha256(data).hexdigest())
    with patch.object(deps, 'CATALOG', (test_asset,)):
        with patch.object(deps, 'urlopen', side_effect=[BytesIO(b'corrupt'), OSError('mirror unavailable'), BytesIO(data)]) as get:
            assert deps.cached(root, test_asset, True) == data
            assert [call.args[0] for call in get.call_args_list] == list(test_asset.urls())
        source = root / 'pack.zip'
        with patch.object(deps, 'urlopen', side_effect=AssertionError('unexpected network')):
            deps.export_pack(root, source, ['fable3'])
            deps.import_pack(root / 'fresh', source)
            assert deps.cached(root / 'fresh', test_asset, True) == data
            for name, value in ((test_asset.filename, b'x' * len(data)), ('../other', b'unexpected')):
                bad = root / 'bad.zip'
                with ZipFile(source) as source_zip, ZipFile(bad, 'w') as dest:
                    for member in source_zip.namelist():
                        dest.writestr(member, value if member == name else source_zip.read(member))
                    if name not in source_zip.namelist():
                        dest.writestr(name, value)
                try:
                    deps.import_pack(root / 'clean', bad)
                except ValueError:
                    pass
                else:
                    raise AssertionError('bad pack imported')
                assert not (root / 'clean').exists()
            before = source.read_bytes()
            try:
                deps.export_pack(root, source, ['fable3'])
            except FileExistsError:
                pass
            else:
                raise AssertionError('existing pack replaced')
            assert source.read_bytes() == before

    # Both LAN profiles reuse the same validated DLL, including imports from
    # an offline pack when the single-file mirror cannot be reached.
    archive = deps.RESOURCES['emu-win-release-vs22.7z'].path(root)
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.touch()
    plugin = replace(deps.GOLDBERG_X64, size=len(data), sha256=sha256(data).hexdigest())
    with patch.object(deps, 'GOLDBERG_X64', plugin), patch.object(deps, 'package', return_value=archive), \
         patch.object(deps.shutil, 'which', return_value='7zz'), \
         patch.object(deps, 'urlopen', side_effect=AssertionError('unexpected network')):
        def extract(command, stdout, timeout, check):
            assert command == ['7zz', 'x', '-so', str(archive), 'release/regular/x64/steam_api64.dll']
            assert timeout and check
            stdout.write(payload)
        with patch.object(deps.subprocess, 'run', side_effect=extract) as call:
            payload = b'!' * len(data)
            try:
                deps.prepare_goldberg(root, 'Element TD 2')
            except ValueError:
                pass
            else:
                raise AssertionError('bad LAN plugin installed')
            assert not plugin.path(root).exists()
            payload = data
            for game in ('Element TD 2', 'Borderlands GOTY Enhanced'):
                assert deps.prepare_goldberg(root, game).read_bytes() == data
            assert call.call_count == 2

with TemporaryDirectory() as tmp:
    root = Path(tmp)
    data = b'official DualSense release'
    assert deps.SCEPAD_LEGACY not in deps.CATALOG
    assert all(a.profile != 'dying-light' for a in deps.CATALOG)
    mod = replace(deps.SCEPAD_LEGACY, size=len(data),
                  sha256=sha256(data).hexdigest())
    assert mod.urls() == (deps.MIRROR + '/DyingLightScePad-v4.0/DyingLightScePad-4.0.zip', mod.origin)
    with patch.object(deps, 'SCEPAD_LEGACY', mod), \
         patch.object(deps, 'urlopen', side_effect=[OSError('mirror down'), BytesIO(data)]) as get:
        source = root / 'dual.zip'
        # Reproduce an earlier export, then import it with the current catalog.
        with patch.object(deps, 'CATALOG', (mod,)):
            deps.export_pack(root, source, ['dying-light'])
        assert [call.args[0] for call in get.call_args_list] == list(mod.urls())
        with ZipFile(source) as pack:
            assert b'WujekFoliarz' in pack.read(deps.DUALSENSE_NOTICE)
            assert pack.read(mod.filename) == data
            for name, notice in [('legacy', None), ('tampered', b'wrong notice')]:
                with ZipFile(root / (name + '.zip'), 'w') as copy:
                    for part in ('manifest.json', mod.filename):
                        copy.writestr(part, pack.read(part))
                    if notice is not None:
                        copy.writestr(deps.DUALSENSE_NOTICE, notice)
        for name in ('dual', 'legacy'):
            deps.import_pack(root / name, root / (name + '.zip'))
            assert mod.path(root / name).read_bytes() == data
        try:
            deps.import_pack(root / 'invalid', root / 'tampered.zip')
        except ValueError:
            pass
        else:
            raise AssertionError('modified DualSense notice accepted')

print('Dependency cache, mirror fallback, shared LAN plugin and offline pack checks passed.')
