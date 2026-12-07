"""Verify the Fable III profile and private mod staging without a copy of the game."""
import hashlib
import os
from ipaddress import IPv4Address
from pathlib import Path
import sys
import struct
import tempfile
import zlib
from unittest.mock import patch
import xml.etree.ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import partydeck_fable3 as fable3
import partydeck_fable3_display as display
from partydeck_catalog import recipe_for
from partydeck_profiles import defaults, private_lan_enabled, validate

# Joining another world recreates Gameface screens. In portrait, the stock
# UI lifecycle must be preserved even when the player enlarges the HUD text.
with (patch.dict(os.environ, {fable3.SPLIT_WINDOW: '1', 'PARTYDECK_SESSION_SPLIT': 'vertical'}),
      patch.object(display.subprocess, 'run') as mount):
    display.mount_display(Path('/unused'), 0, 100)
    mount.assert_not_called()
# Only the base zoom number may change in a camera script. Preserve every
# instruction, the second compressed page and the original archive offsets.
with patch.object(display.subprocess, 'run') as mount:
    display.mount_display(Path('/unused'), 65, 100)
    mount.assert_not_called()
angle_prefix = b'camera constants\x03'
angle_suffix = b'\x04\x0c\x00\x00\x00TrackAmount\x00camera instructions'
first_page = angle_prefix + struct.pack('<f', 65) + angle_suffix
first_slot = zlib.compress(first_page).ljust(32768, b'\0')
second_page = b'camera frame update'
second_slot = zlib.compress(second_page)
camera_data = b'head' + first_slot + second_slot + b'tail'
index = struct.pack('>9I', 0, 1, 123, 4, len(first_page)+len(second_page),
                    len(first_slot)+len(second_slot), 2, len(first_page), len(second_page))
compressed_index = zlib.compress(index)
header = struct.pack('>IIBII', 17 + len(compressed_index), 4, 1, len(compressed_index), len(index)) + compressed_index
fingerprints = hashlib.sha256(header).hexdigest(), 8, hashlib.sha256(first_page).hexdigest()
with patch.dict(display.BANKS, gamescripts=fingerprints):
    for angle in display.FOV[1:]:
        h, data = display.patched_bank('gamescripts', header, camera_data, angle)
        assert h == header and len(data) == len(camera_data)
        assert data[:4] == b'head' and data[32772:] == camera_data[32772:]
        decoded = zlib.decompressobj().decompress(data[4:32772])
        assert decoded == angle_prefix + struct.pack('<f', angle) + angle_suffix
        if angle == 65:
            assert data == camera_data

fonts = b'TEXT\r\n1\r\nfont\r\n0\r\n20\r\n' * 105
contract = b'function self:onInitialize( )\r\n GUI:Initialize()\r\nend'
index = bytearray(struct.pack('>2I', 0, 3))
packed = b''
for key, contents in enumerate((fonts, contract, b'unrelated screen')):
    compressed = zlib.compress(contents)
    index.extend(struct.pack('>6I', key, len(packed), len(contents), len(compressed), 1, len(contents)))
    packed += compressed
page = zlib.compress(index)
header = struct.pack('>I5xII', 17 + len(page), len(page), len(index)) + page
with patch.dict(display.BANKS, guiscripts=(hashlib.sha256(header).hexdigest(), 8, hashlib.sha256(fonts).hexdigest())):
    new_header, new_data = display.patched_bank('guiscripts', header, packed, 125)
    new_index = zlib.decompressobj().decompress(new_header[17:])
    assert new_index[32:] == index[32:] and new_data[:len(packed)] == packed
    start, length, size = struct.unpack_from('>3I', new_index, 12)
    enlarged = zlib.decompressobj().decompress(new_data[start:start+size])
    assert len(enlarged) == length and enlarged == fonts.replace(b'20', b'25')

with tempfile.TemporaryDirectory() as temporary:
    base = Path(temporary)
    rom = base / 'Fable III.wsquashfs'
    data = validate(defaults(rom), rom)
    assert data['players'] == '2' and data['adapter'] == fable3.ADAPTER
    assert private_lan_enabled(data, 2) and not private_lan_enabled(data, 1)
    assert recipe_for(rom).adapter == fable3.ADAPTER
    del data[fable3.ADAPTER]
    assert validate(data, rom)[fable3.ADAPTER]['vsync'] is False
    assert data[fable3.ADAPTER]['auto_join'] is True
    data[fable3.ADAPTER]['auto_join'] = False
    assert validate(data, rom)[fable3.ADAPTER]['auto_join'] is False
    assert data[fable3.ADAPTER]['fov'] == 0 and data[fable3.ADAPTER]['text_scale'] == 100
    data[fable3.ADAPTER].update(fov=80, text_scale=125)
    assert validate(data, rom)[fable3.ADAPTER]['text_scale'] == 125
    for bad in (True, '80', 180):
        data[fable3.ADAPTER]['fov'] = bad
        try:
            validate(data, rom)
        except ValueError:
            pass
        else:
            raise AssertionError('unsupported camera angle accepted')
    data[fable3.ADAPTER]['fov'] = 80
    data[fable3.ADAPTER]['vsync'] = True
    assert validate(data, rom)[fable3.ADAPTER]['vsync'] is True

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
            with patch.dict(os.environ, {fable3.AUTOJOIN: player.name}):
                with patch.object(fable3, '__file__', str(ROOT / 'partydeck_fable3.py')):
                    fable3.prepare_game(game, prefix, rom, archive, player, peer, 1920, 540)
            module = xlln / 'modules' / fable3.JOIN_MODULE
            assert module.read_bytes() == (ROOT / 'plugins' / fable3.JOIN_MODULE).read_bytes()
            ini.write_text('persisted profile')
            friends.write_text('persisted friends')
            fable3.prepare_game(game, prefix, rom, archive, player, peer, 1920, 540)
            assert not module.exists()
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
                xml.replace('800', str(width)).replace('600', str(height)).replace('True', 'False'))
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
    assert doc.findtext('VSync') == 'False'
    assert fable3.apply_video_resolution(fresh, base / 'j1', 1920, 540, vsync=True) == 1
    assert ET.parse(root_video).getroot().findtext('VSync') == 'True'
    first = root_video.read_bytes()
    assert fable3.apply_video_resolution(fresh, base / 'j1', 960, 1080) == 1
    assert root_video.read_bytes() == first.replace(b'1920', b'960').replace(b'540', b'1080').replace(b'>True</VSync>', b'>False</VSync>')

    # Keep the original preference and other menu edits across layout switches.
    for previous in ('True', '0', None):
        contents = first.decode().replace('>True</Fullscreen>', f'>{previous}</Fullscreen>')
        if previous is None:
            contents = contents.replace('<Fullscreen type="bool">None</Fullscreen>', '')
        root_video.write_text(contents, encoding='utf-16')
        with patch.dict(os.environ, {fable3.SPLIT_WINDOW: '1'}):
            for width, height in ((960, 1080), (1920, 540)):
                fable3.apply_video_resolution(fresh, player, width, height)
                doc = ET.parse(root_video).getroot()
                assert doc.findtext('Fullscreen') in ('False', '0')
                assert (doc.findtext('ScreenResolutionX'), doc.findtext('ScreenResolutionY')) == (str(width), str(height))
                changed = root_video.read_text(encoding='utf-16').replace('>2</WaterDetail>', '>1</WaterDetail>')
                root_video.write_text(changed, encoding='utf-16')
        fable3.apply_video_resolution(fresh, player, 1920, 1080)
        doc = ET.parse(root_video).getroot()
        assert doc.findtext('Fullscreen') == previous and doc.findtext('WaterDetail') == '1'
        assert not root_video.with_name('.partydeck-fullscreen').exists()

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

    for index, profile_id in enumerate(('9000083D5CB15', '900001ADC9AAF'), start=1):
        slot = base / f'j{index}'
        saves = base / 'windows-party/Fable III' / slot.name / 'windows'
        source = saves / 'Fable 3' / profile_id
        source.mkdir(parents=True)
        hero = 'hero1autosave_mainsave.bin'
        (source / hero).write_bytes(b'original hero')
        bottle = base / 'bottles' / slot.name
        active = bottle / 'wine-proton'
        target = active / 'drive_c/users/steamuser/Saved Games/Lionhead Studios/Fable 3' / profile_id
        target.mkdir(parents=True)
        (target / hero).write_bytes(b'new hero')
        cfg = slot / 'xlln-config-1.ini'
        cfg.write_bytes(fable3.config(fable3.NAMES[slot.name]))
        with patch.object(fable3.subprocess, 'run') as mount:
            fable3.bind_saved_hero(active, slot, bottle, saves, cfg)
            mount.assert_any_call(['mount', '--bind', str(source), str(target)], check=True)
            assert all(call.args[0][2] == str(source) for call in mount.call_args_list)
        assert (source / hero).read_bytes() == b'original hero'
        assert (target / hero).read_bytes() == b'new hero'

    # Observed in the two XLLN title blobs: only bytes 32..35 in the
    # 112-byte profile are the music slider. Other settings change on exit.
    xlln = base / 'private-xlln'
    prefs = xlln / 'profile/title/4D53090A/PartyDeck J2'
    prefs.mkdir(parents=True)
    cfg = xlln / 'xlln-config-1.ini'
    cfg.write_bytes(fable3.config('PartyDeck J2'))
    settings = prefs / '63E83FFF.dat'
    original = bytes(range(32)) + struct.pack('<f', .975) + bytes(range(76))
    settings.write_bytes(original)
    fable3.configure_guest_music(base / 'j1', xlln, cfg, True)
    assert settings.read_bytes() == original
    for _ in range(2):
        fable3.configure_guest_music(base / 'j2', xlln, cfg, True)
        assert settings.read_bytes() == original[:32] + bytes(4) + original[36:]
    settings.write_bytes(settings.read_bytes()[:-1] + b'x')
    fable3.configure_guest_music(base / 'j2', xlln, cfg, False)
    assert settings.read_bytes() == original[:-1] + b'x'
    assert not (prefs / '.partydeck-music-volume').exists()
    fable3.configure_guest_music(base / 'j2', xlln, cfg, True)
    user_choice = original[:32] + struct.pack('<f', .4) + original[36:]
    settings.write_bytes(user_choice)
    fable3.configure_guest_music(base / 'j2', xlln, cfg, False)
    assert settings.read_bytes() == user_choice
    settings.write_bytes(b'unknown profile')
    fable3.configure_guest_music(base / 'j2', xlln, cfg, True)
    assert settings.read_bytes() == b'unknown profile'
    settings.unlink()
    fable3.configure_guest_music(base / 'j2', xlln, cfg, True)
    assert not settings.exists()
    prefixes = base / 'marker-bottle' / 'prefixes'
    relative = 'Fable III.wsquashfs.wine/drive_c/users/steamuser/AppData/Roaming/Lionhead Studios/Fable 3'
    markers = []
    for runner in ('wine-proton', 'other-runner', 'nonempty', 'linked'):
        marker = prefixes / runner / relative / 'abnormal_shutdown.tmp'
        marker.parent.mkdir(parents=True)
        markers.append(marker)
    markers[0].touch()
    markers[1].touch()
    os.utime(markers[1], (1, 1))
    markers[2].write_bytes(b'other contents')
    markers[3].symlink_to(markers[2])
    fable3.clear_requested_exit_markers(prefixes.parent, player, 2_000_000_000)
    assert not markers[0].exists() and all(p.exists() for p in markers[1:])

    # HK+Start can end the launcher before it reaches its final cleanup.
    # A previous run's empty marker must also be cleared from the mounted view.
    active = base / 'mounted-prefix'
    active.symlink_to(prefix, target_is_directory=True)
    mounted_marker = (active / video).with_name('abnormal_shutdown.tmp')
    mounted_marker.touch()
    os.utime(mounted_marker, (1, 1))
    other_player = base / 'unrelated-player'
    outside = other_player / 'Lionhead Studios/Fable 3/abnormal_shutdown.tmp'
    outside.parent.mkdir(parents=True)
    outside.touch()
    redirect = active / 'drive_c/users/redirect/AppData/Roaming'
    redirect.parent.mkdir(parents=True)
    redirect.symlink_to(other_player, target_is_directory=True)
    for _ in range(2):
        fable3.clear_shutdown_markers(prefixes, player, active_prefix=active)
    assert not markers[1].exists() and not mounted_marker.exists()
    assert markers[2].read_bytes() == b'other contents' and markers[3].is_symlink()
    assert outside.exists()

    assert (game / 'XLIVE.DLL').read_bytes() == b'original'
    assert (game / 'XLiveLessNess' / 'friends.ini').read_bytes() == b'solo friends'
    assert not (game / 'XLiveLessNess' / 'xlln-config-1.ini').exists()

print('Fable III: catalogue, checksums, two private identities and preserved game files.')
