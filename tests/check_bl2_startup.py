"""BL2 cache warmup and passive SDK startup timings, without Wine or a game."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_borderlands2 as bl2
from partydeck_bl2_session import trace_bl2_startup
from partydeck_profiles import defaults


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    player = root/'j1'
    prefix = player/'prefix'
    game = prefix/'drive_c/game'
    binary = game/'Binaries/Win32'
    binary.mkdir(parents=True)
    assert bl2.prefetch_dlc(game) == (0, 0)
    pack = game/'DLC/Aster'
    for relative in ('Compat/contver.bin', 'Compat/Config/WillowDlc.ini', 'Lic/contver.bin',
                     'Lic/Config/ConfigInstall/WillowDlc.ini', 'Lic/WillowDLC.ini', 'Compat/Content/Aster_Startup_SF.upk',
                     'Compat/Content/Other.upk', 'Lic/Licenses/other.bin'):
        path = pack/relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'1234')
    if os.name == 'posix':
        (game/'DLC/linked').symlink_to(pack, target_is_directory=True)
        (game/'DLC/extra').mkdir()
        (game/'DLC/extra/Compat').symlink_to(pack/'Compat', target_is_directory=True)
    assert bl2.prefetch_dlc(game) == (6, 24)
    assert bl2.prefetch_dlc(game, max_bytes=11) == (3, 11)
    assert bl2.prefetch_dlc(game, seconds=0) == (0, 0)

    rom = root/'Borderlands 2.wsquashfs'
    rom.touch()
    profile = defaults(rom)
    with patch('partydeck_profiles.profile_path', return_value=rom), \
            patch('partydeck_profiles.read_profile', return_value=profile), \
            patch('partydeck_anchor.instrument_native', return_value=''), \
            patch('shutil.which', return_value=str(rom)), patch.object(bl2.subprocess, 'run'), \
            patch.dict(os.environ, PARTYDECK_PLAYER_WIDTH='1920', PARTYDECK_PLAYER_HEIGHT='540',
                       PARTYDECK_SESSION_SPLIT='horizontal'):
        for total, local, role, seats in ((1, 1, 'host', (1,)), (2, 2, 'host', (1, 2)),
                                         (4, 2, 'guest', (3, 4)), (3, 1, 'guest', (3,))):
            profile.update(play_mode='lan' if total != local else 'split', lan_role=role)
            os.environ.update(PARTYDECK_SESSION_PLAYERS=str(total), PARTYDECK_SCREEN_PLAYERS=str(local))
            for seat in seats:
                slot = root/f'j{seat}'
                bl2.install_hook(root, rom, slot)
                plan = json.loads((slot/'borderlands2-launch.json').read_text())
                assert plan['prefetch_dlc'] == (total > 1 and seat == seats[0])
                assert plan['horizontal_pair'] == (local == 2)

    manifest = player/'borderlands2-launch.json'
    subprocess.run([sys.executable, '-B', bl2.__file__, manifest, binary, prefix, '--prefetch-dlc'],
                   env=dict(os.environ, PARTYDECK_PRIVATE_PLAYER=str(player)), check=True, timeout=10)
    assert 'files=6 bytes=24' in (player/'logs/bl2-dlc.log').read_text()
    assert not (prefix/'drive_c/users').exists()

    # A missing callback, a second menu visit and unavailable logs must not
    # interrupt the game or run a startup step on the player's behalf.
    clock = [0]
    callbacks = {}

    def register(target, stage, callback):
        if stage == 'DoSparkAuthentication':
            raise ValueError('unsupported event')
        callbacks[stage] = callback

    path = player/'logs/bl2-startup.log'
    trace_bl2_startup(path, register, viewport=lambda: (1920, 540), now=lambda: clock[0])
    for step, stage in enumerate(('DoDlcEnumeration', 'DoDlcEnumeration', 'DownloadPatcherFiles',
                                  'Frontend', 'CreateSession', 'Frontend'), 1):
        clock[0] = step
        assert callbacks[stage](None, None, None, None) is None
    assert path.read_text().splitlines() == ['+0ms SDK', '+1000ms DoDlcEnumeration',
                                             '+3000ms DownloadPatcherFiles', '+4000ms Frontend viewport=1920x540']
    trace_bl2_startup(root/'missing/log', register)
    assert callbacks['Frontend']() is None

print('BL2 startup cache and timing checks OK')
