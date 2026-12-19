"""Private mod selection, archive recognition and update channels."""
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_managed_mods as mods
from partydeck_dependency_updates import inspect
from partydeck_mod_inventory import identify, SIGNATURES

with TemporaryDirectory() as tmp:
    root = Path(tmp)
    renamed = root / 'my-server-mod.zip'
    with ZipFile(renamed, 'w') as archive:
        archive.writestr('CelesteNet.Client.dll', b'client')
    assert mods.celeste_client(renamed)
    with ZipFile(renamed, 'w') as archive:
        archive.writestr('MyMod.dll', b'other')
    assert not mods.celeste_client(renamed)
    with patch.dict(os.environ, {}), patch.object(mods, 'ensure'):
        from partydeck_d2rloader import ultrawide_package, ULTRAWIDE_140
        mods.prepare(root, 'd2rloader', d2r_wide=True)
        assert os.environ[mods.ENV] == mods.D2R_WIDE_RUNTIME
        assert ultrawide_package() == ULTRAWIDE_140
        mods.prepare(root, 'd2rloader')
        assert os.environ[mods.ENV] == mods.D2R_RUNTIME
        with patch.object(mods, 'ensure', side_effect=OSError('missing loader')):
            for wide in (False, True):
                try:
                    mods.prepare(root, 'd2rloader', d2r_wide=wide, required=True)
                    raise AssertionError('Two-PC sessions must not fall back to a different local loader')
                except OSError:
                    assert mods.ENV not in os.environ
            mods.prepare(root, 'd2rloader')
            assert mods.ENV not in os.environ
        mods.prepare(root, 'celestenet')
        assert os.environ[mods.ENV] == mods.CELESTE
        os.environ['PARTYDECK_PRIVATE_PLAYER'] = str(root)
        try:
            mods.verified(root, mods.CELESTE)
        except ValueError:
            pass
        else:
            raise AssertionError('Allowed outside multiplayer mount namespace')
        mods.prepare(root, None)
        assert mods.ENV not in os.environ
    paths = ['drive_c/windows/system32/version.dll', 'drive_c/game/DINPUT8.dll']
    assert identify(paths, SIGNATURES['nfsu2']) == {'proxy ASI possible': paths[1:]}

rows = [dict(tag_name='v2', draft=False, prerelease=True, assets=[{'name': 'mod.zip'}], html_url='v2'),
        dict(tag_name='v1', draft=False, prerelease=True, assets=[{'name': 'mod.zip'}], html_url='v1')]
with patch('partydeck_dependency_updates.metadata', return_value=rows):
    assert inspect((('vendor/mod', 'v1'), 'mod.zip'))[2] == 'v2'
    rows[-1]['prerelease'] = False
    assert inspect((('vendor/mod', 'v1'), 'mod.zip'))[2] == 'v1'
print('Private client selection, inventory and release channels verified.')
