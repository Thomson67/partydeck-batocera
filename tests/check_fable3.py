"""Verify the Fable III profile and private mod staging without a copy of the game."""
import hashlib
from ipaddress import IPv4Address
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
import xml.etree.ElementTree as ET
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
            fable3.prepare_game(game, prefix, rom, archive, player, peer, 1920, 540)
        except ValueError as error:
            assert fable3.GAME_HASH in str(error)
        else:
            raise AssertionError('unsupported executable accepted')
        mount.assert_not_called()

    digest = hashlib.sha256((game / 'FABLE3.EXE').read_bytes()).hexdigest()
    with patch.object(fable3, 'GAME_HASH', digest), patch.object(fable3.subprocess, 'run'):
        try:
            fable3.prepare_game(game, prefix, rom, archive, player, peer, 1920, 540)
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
            fable3.prepare_game(game, prefix, rom, archive, player, peer, 1920, 540)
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
            fable3.prepare_game(game, prefix, rom, archive, player, peer, 1920, 540)
            assert ini.read_text() == 'persisted profile'
            assert friends.read_text() == 'persisted friends'
        users = prefix / 'drive_c/users'
        users.mkdir(parents=True)
        with tempfile.TemporaryDirectory(dir=users) as profile:
            roaming = Path(profile) / 'AppData/Roaming'
            roaming.mkdir(parents=True)
            with patch.object(fable3, 'write_bytes', side_effect=PermissionError('read-only video settings')) as write:
                fable3.prepare_game(game, prefix, rom, archive, player, peer, 1920, 540)
            assert write.call_args.args[0] == roaming / 'Lionhead Studios/Fable 3/VideoOptions.xml'

    video = Path('drive_c/users/steamuser/AppData/Roaming/Lionhead Studios/Fable 3/VideoOptions.xml')
    xml = ('<Settings><ScreenResolutionX type="int">800</ScreenResolutionX>'
           '<ScreenResolutionY type="int">600</ScreenResolutionY><VSync>True</VSync></Settings>')
    other_prefix = player / 'umu-private/compatdata/fable/pfx'
    for location in (prefix, other_prefix):
        (location / video).parent.mkdir(parents=True)
        (location / video).write_text(xml, encoding='utf-16')
    for width, height in ((1920, 540), (960, 1080), (1920, 1080)):
        assert fable3.apply_video_resolution(prefix, player, width, height) == 2
        for location in (prefix, other_prefix):
            assert (location / video).read_text(encoding='utf-16') == (
                xml.replace('800', str(width)).replace('600', str(height)))
    (prefix / video).write_text(xml.replace('ScreenResolutionY', 'Missing'))
    assert fable3.apply_video_resolution(prefix, player, 1280, 720) == 1
    assert (prefix / video).read_text() == xml.replace('ScreenResolutionY', 'Missing')

    # Observed on Batocera: a valid root user and Roaming directory, but the
    # game's per-user video file has never been generated in this prefix.
    fresh = base / 'clean-prefix'
    root_video = fresh / str(video).replace('/steamuser/', '/root/')
    roaming = root_video.parents[2]
    roaming.mkdir(parents=True)
    (fresh / 'drive_c/users/Public').mkdir()
    assert fable3.apply_video_resolution(fresh, base / 'j1', 1920, 540) == 1
    doc = ET.parse(root_video).getroot()
    assert doc.tag == 'VideoOptions' and doc.findtext('Version') == '3'
    assert doc.findtext('ScreenResolutionX') == '1920' and doc.findtext('ScreenResolutionY') == '540'
    assert doc.findtext('Calibrated') == 'True' and doc.findtext('TextureDetail') == '2'
    assert not list((fresh / 'drive_c/users/Public').iterdir())
    first = root_video.read_bytes()
    assert fable3.apply_video_resolution(fresh, base / 'j1', 960, 1080) == 1
    assert root_video.read_bytes() == first.replace(b'1920', b'960').replace(b'540', b'1080')

    # The prefix may link directly to the player's backing store. One bad
    # link (including another player's saves) must not cancel a valid target.
    linked = base / 'linked-prefix/drive_c/users'
    owned = base / 'party-saves/j1/windows'
    foreign = base / 'party-saves/j2/windows'
    for name, dest in (('root', owned), ('other', foreign)):
        dest.mkdir(parents=True)
        appdata = linked / name / 'AppData'
        appdata.mkdir(parents=True)
        (appdata / 'Roaming').symlink_to(dest, target_is_directory=True)
    linked_prefix = linked.parents[1]
    assert fable3.apply_video_resolution(linked_prefix, base / 'j1', 1920, 540, (owned,)) == 1
    assert (owned / 'Lionhead Studios/Fable 3/VideoOptions.xml').is_file()
    assert not list(foreign.iterdir())
    assert fable3.apply_video_resolution(linked_prefix, base / 'j1', 960, 1080) == 0

    assert (game / 'XLIVE.DLL').read_bytes() == b'original'
    assert (game / 'XLiveLessNess' / 'friends.ini').read_bytes() == b'solo friends'
    assert not (game / 'XLiveLessNess' / 'xlln-config-1.ini').exists()

print('Fable III: catalogue, checksums, two private identities and preserved game files.')
