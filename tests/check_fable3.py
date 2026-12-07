"""Verify the Fable III profile and private mod staging without a copy of the game."""
import hashlib
from ipaddress import IPv4Address
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import partydeck_fable3 as fable3
from partydeck_catalog import recipe_for
from partydeck_profiles import defaults, private_lan_enabled, validate

with tempfile.TemporaryDirectory() as temporary:
    base = Path(temporary)
    rom = base / 'Fable III.wsquashfs'
    data = validate(defaults(rom), rom)
    assert data['players'] == '2' and data['adapter'] == fable3.ADAPTER
    assert private_lan_enabled(data, 2) and not private_lan_enabled(data, 1)
    assert recipe_for(rom).adapter == fable3.ADAPTER

    prefix = base / 'prefix'
    game = prefix / 'game'
    game.mkdir(parents=True)
    (game / 'FABLE3.EXE').write_bytes(b'patch 2 fixture')
    (game / 'FableLauncher.exe').touch()
    (game / 'XLIVE.DLL').write_bytes(b'original')
    (game / 'XLiveLessNess').mkdir()
    (game / 'XLiveLessNess' / 'friends.ini').write_bytes(b'solo friends')
    archive = base / 'mod.zip'
    with ZipFile(archive, 'w') as package:
        for index, name in enumerate(fable3.PAYLOAD):
            package.writestr(f'{fable3.RELEASE}/payload/{name}', f'payload {index}')

    player = base / 'j1'
    peer = IPv4Address('192.168.247.12')
    with patch.object(fable3.subprocess, 'run') as mount:
        try:
            fable3.prepare_game(game, prefix, rom, archive, player, peer)
        except ValueError as error:
            assert fable3.GAME_HASH in str(error)
        else:
            raise AssertionError('unsupported executable accepted')
        mount.assert_not_called()

    digest = hashlib.sha256((game / 'FABLE3.EXE').read_bytes()).hexdigest()
    with patch.object(fable3, 'GAME_HASH', digest), patch.object(fable3.subprocess, 'run'):
        try:
            fable3.prepare_game(game, prefix, rom, archive, player, peer)
        except ValueError:
            pass
        else:
            raise AssertionError('unverified archive accepted')
        assert not (player / fable3.ADAPTER).exists()

    with (patch.object(fable3, 'GAME_HASH', digest),
          patch.object(fable3, 'ARCHIVE_HASH', hashlib.sha256(archive.read_bytes()).hexdigest()),
          patch.object(fable3.subprocess, 'run') as mount):
        for index in (1, 2):
            player = base / f'j{index}'
            other = 3 - index
            peer = IPv4Address(f'192.168.247.{10 + other}')
            fable3.prepare_game(game, prefix, rom, archive, player, peer)
            upper = player / fable3.ADAPTER / 'upper'
            xlln = upper / 'XLiveLessNess'
            assert (upper / 'XLIVE.DLL').read_bytes() == b'payload 0'
            assert (xlln / 'modules/xlln-fable-3.dll').read_bytes() == b'payload 1'
            ini = xlln / 'xlln-config-1.ini'
            friends = xlln / 'friends.ini'
            assert f'xlive_username_p1 = PartyDeck J{index}' in ini.read_text()
            assert f'IP={peer}' in friends.read_text()
            assert f'Name=PartyDeck J{other}' in friends.read_text()
            mount.assert_called_with(
                ['mount', '-t', 'overlay', '-o',
                 f'lowerdir={game},upperdir={upper},workdir={upper.parent / "work"}',
                 'overlay', str(game)], check=True)
            ini.write_text('persisted profile')
            friends.write_text('persisted friends')
            fable3.prepare_game(game, prefix, rom, archive, player, peer)
            assert ini.read_text() == 'persisted profile'
            assert friends.read_text() == 'persisted friends'

    assert (game / 'XLIVE.DLL').read_bytes() == b'original'
    assert (game / 'XLiveLessNess' / 'friends.ini').read_bytes() == b'solo friends'
    assert not (game / 'XLiveLessNess' / 'xlln-config-1.ini').exists()

print('Fable III: catalogue, checksums, two private identities and preserved game files.')
