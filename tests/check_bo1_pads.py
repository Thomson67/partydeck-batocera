"""Repair the saved BO1 Zombies arcade layout without resetting a player profile."""
from contextlib import redirect_stderr
from io import StringIO
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_bo2 as bo

# Two host players after only the first restored the controls in-game.
arcade = b'''bind BUTTON_A "+activate"
bind BUTTON_START "togglemenu"
bind BUTTON_BACK "+scores"
bind BUTTON_LTRIG "+frag"
bind BUTTON_RTRIG "+gostand"
seta gpad_buttonsConfig "buttons_zombietron"
'''
standard = b'''bind BUTTON_A "+gostand"
bind BUTTON_B "+stance"
bind BUTTON_X "+usereload"
bind BUTTON_Y "weapnext"
bind BUTTON_LSHLDR "+smoke"
bind BUTTON_RSHLDR "+frag"
bind BUTTON_START "togglemenu"
bind BUTTON_BACK "+scores"
bind BUTTON_LSTICK "+breath_sprint"
bind BUTTON_RSTICK "+melee"
bind BUTTON_LTRIG "+speed_throw"
bind BUTTON_RTRIG "+attack"
bind DPAD_UP "+actionslot 1"
bind DPAD_DOWN "+actionslot 2"
bind DPAD_LEFT "+actionslot 3"
bind DPAD_RIGHT "+actionslot 4"
seta gpad_buttonsConfig "buttons_default"
'''
prefix = b'\xef\xbb\xbf// R\xe9glages\nunbindall\nbind SPACE "+gostand"\n'
suffix = (b'seta gpad_enabled "1"\nseta gpad_sticksConfig "thumbstick_default"\n'
          b'bind2 BUTTON_A "+switchseat"\nseta sensitivity "3.25"\nseta cg_fov "86"\n')


def launch(player, mode='t5sp', remote=False):
    env = {'PARTYDECK_PRIVATE_PLAYER': str(player), 'PARTYDECK_SESSION_PLAYERS': '3',
           bo.T5_REMOTE_JOIN: '1' if remote else '0', bo.T5_FOV_OVERRIDE: '0'}
    with patch.dict(os.environ, env), redirect_stderr(StringIO()) as log:
        _, command = bo.prepare(player, mode, player/'drive_c/game', player, client)
    assert ('+connect ' + bo.HOST_ENDPOINT in command) == remote
    assert 'buttons_' not in command and 'bind ' not in command
    return log.getvalue()


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    client = root/'client'
    for path in (client/'bin'/bo.BOOTSTRAPPER, client/'games/t5sp.exe', client/'games/t5mp.exe'):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    for slot, filename, newline in (('j1', 'config.cfg', b'\n'), ('j2', 'config.cfg', b'\r\n'),
                                    ('j3', 'ConLZM.cfg', b'\n')):
        player = root/slot
        game = player/'drive_c/game'
        folder = game/'.partydeck-plutonium/storage/t5/players'
        folder.mkdir(parents=True)
        for binary in ('BlackOps.exe', 'BlackOpsMP.exe', 'binkw32.dll'):
            (game/binary).touch()
        config = folder/filename
        saved = folder/(filename + '.partydeck-zombietron.bak')
        mp = folder/'config_mp.cfg'
        mp.write_bytes(arcade)
        original = (prefix + arcade + suffix).replace(b'\n', newline)
        expected = (prefix + standard + suffix).replace(b'\n', newline)
        config.write_bytes(original)
        launch(player, 't5mp')
        assert config.read_bytes() == original and not saved.exists()
        if slot == 'j1':
            for other in (expected, original.replace(b'buttons_zombietron', b'buttons_custom'),
                          original.replace(b'+activate', b'+melee'), original + b'bind BUTTON_X "+activate"\n',
                          original + b'seta gpad_buttonsConfig "buttons_tactical"\n',
                          original + b'bind BUTTON_A "+activate"\n', b'// buttons_zombietron\n'):
                config.write_bytes(other)
                assert 'buttons_zombietron' not in launch(player)
                assert config.read_bytes() == other and not saved.exists()
            config.write_bytes(expected)
            continue
        remote = slot == 'j3'
        assert 'buttons_zombietron' in launch(player, remote=remote)
        assert saved.read_bytes() == original and config.read_bytes() == expected
        assert 'buttons_zombietron' not in launch(player, remote=remote)
        assert mp.read_bytes() == arcade and config.read_bytes() == expected
        # A subsequent arcade run gets repaired without overwriting the first backup.
        config.write_bytes(original + b'// new settings\n')
        launch(player, remote=remote)
        assert saved.read_bytes() == original and config.read_bytes() == expected + b'// new settings\n'
        saved.unlink()
        saved.symlink_to(mp)
        config.write_bytes(original)
        try:
            launch(player, remote=remote)
            raise AssertionError('redirected backup accepted')
        except ValueError:
            pass
        assert config.read_bytes() == original and mp.read_bytes() == arcade

print('BO1: saved arcade layout repaired, custom, keyboard, vehicle, MP and LAN controls preserved.')
