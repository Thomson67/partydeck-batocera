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

print('Dependency cache, mirror fallback and offline pack checks passed.')
