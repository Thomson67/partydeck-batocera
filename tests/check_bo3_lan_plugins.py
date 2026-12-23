"""Verify BO3 LAN installation and offline repair without a game or network."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

repo = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo / 'scripts'))
import partydeck_bo3 as bo3
import partydeck_dependencies as deps

installer = (repo / 'scripts/install-windows-party.sh').read_text(encoding='utf-8')
assert installer.index('--stage-lan') < installer.index('mv -fT -- "$staging/$file"')
assert deps.BO3_LAN.urls()[0].startswith(deps.MIRROR + '/PartyDeck-BO3-LAN-v')
assert deps.BO3_LAN.urls()[1].startswith('https://raw.githubusercontent.com/Thomson67/partydeck-dependencies/')
files = {bo3.TRIO_PLUGIN: b'trio', bo3.NATIVE_PLUGIN: b'pair', bo3.LAN_NOTICE: b'n' * 6176}
assert all(Path(name).name in installer for name in files)


def archive(contents):
    buffer = BytesIO()
    with ZipFile(buffer, 'w') as package:
        for path, data in contents.items():
            package.writestr(Path(path).name, data)
        package.writestr('src/example.txt', b'not installed')
    return buffer.getvalue()


payload = archive(files)
asset = replace(deps.BO3_LAN, size=len(payload), sha256=sha256(payload).hexdigest())
with TemporaryDirectory() as tmp, patch.object(deps, 'BO3_LAN', asset), patch.multiple(
        bo3, FLEX_SIZE=4, FLEX_SHA256=sha256(b'trio').hexdigest(),
        NATIVE_SIZE=4, NATIVE_SHA256=sha256(b'pair').hexdigest(),
        LAN_NOTICE_SHA256=sha256(files[bo3.LAN_NOTICE]).hexdigest()):
    base = Path(tmp).resolve()
    staging = base / 'staging'
    with patch.object(deps, 'urlopen', side_effect=[BytesIO(b'corrupt'), BytesIO(payload)]) as get:
        bo3.install_lan_plugins(base, staging)
        assert tuple(call.args[0] for call in get.call_args_list) == asset.urls()
    assert not (base / bo3.TRIO_PLUGIN).exists()
    assert {p.relative_to(staging).as_posix() for p in staging.rglob('*') if p.is_file()} == set(files)
    for path, data in files.items():
        assert (staging / path).read_bytes() == data
        (base / path).parent.mkdir(exist_ok=True, parents=True)
        (staging / path).replace(base / path)

    with patch.object(deps, 'ensure', side_effect=AssertionError('already installed')):
        bo3.install_lan_plugins(base, staging)
    with patch.object(deps, 'urlopen', side_effect=AssertionError('unexpected network')):
        (base / bo3.NATIVE_PLUGIN).write_bytes(b'fake')
        (base / bo3.TRIO_PLUGIN).unlink()
        bo3.install_lan_plugins(base)
        assert bo3.trio_plugin(base) == b'trio' and bo3.native_plugin(base) == b'pair'

    # Even a valid outer archive must not install a single file if a member is wrong.
    (base / bo3.TRIO_PLUGIN).unlink()
    bad = base / 'altered.zip'
    for contents in ({**files, bo3.NATIVE_PLUGIN: b'evil'}, {bo3.TRIO_PLUGIN: b'trio'}):
        bad.write_bytes(archive(contents))
        with patch.object(deps, 'ensure', return_value=bad), TestCase().assertRaises(ValueError):
            bo3.install_lan_plugins(base)
        assert not (base / bo3.TRIO_PLUGIN).exists() and bo3.native_plugin(base) == b'pair'
    with patch.object(deps, 'ensure', side_effect=OSError('offline')), patch('sys.stderr', new=StringIO()) as log:
        bo3.install_lan_plugins(base)
        assert 'offline' in log.getvalue() and bo3.native_plugin(base) == b'pair'

    # The next relevant LAN session retries. Split, campaign and the solo guest skip this step.
    for host, local, total, retry in ((True, 3, 4, True), (True, 2, 4, True), (False, 2, 4, True),
                                      (False, 1, 4, False), (False, 3, 4, False), (True, 1, 2, False),
                                      (False, 1, 2, False), (True, 2, 3, False), (False, 0, 0, False)):
        link = SimpleNamespace(host=host, slots=range(local), total=total) if total else None
        with patch.object(bo3, 'packages'), patch.object(bo3, 'install_lan_plugins') as install:
            bo3.provision(base, link=link)
            assert install.call_count == int(retry)

    # Packs exported before the LAN modules still restore their verified BOIII client.
    client = replace(deps.RESOURCES[bo3.CLIENT], size=3, sha256=sha256(b'exe').hexdigest())
    with patch.object(deps, 'urlopen', return_value=BytesIO(b'exe')):
        deps.ensure(base, client)
    for legacy in (False, True):
        target = base / ('old' if legacy else 'new')
        pack = target.with_suffix('.zip')
        with patch.object(deps, 'CATALOG', (client,) if legacy else (client, asset)):
            deps.export_pack(base, pack, [bo3.ADAPTER])
        with patch.object(deps, 'CATALOG', (client, asset)):
            deps.import_pack(target, pack)
        assert client.path(target).read_bytes() == b'exe'
        assert asset.path(target).exists() == (not legacy)

print('BO3 LAN plugins — staged install, fallback, offline repair, sessions and portable packs OK')
