"""Exercise GE host selection and a private copy without a game or root."""
import os
from pathlib import Path
import struct
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import partydeck_element_td2 as et
import partydeck_element_td2_host as host
import partydeck_umu as umu

# The bundled module is itself an x64 DLL with Winsock imports.
plugin = ROOT/'plugins/ElementTD2'
with patch.object(host, 'PLUGIN', plugin):
    fixture = host.bundled('td2lan.dll', host.MODULE_HASH)
    definitions = host.bundled('td2lan.def', host.EXPORT_HASH)
offset, count = host.winsock_import(fixture, definitions)
assert count == 4 and fixture[offset:offset+11] == b'ws2_32.dll\0'
for bad in (fixture[:256], fixture.replace(b'ws2_32.dll', b'other_.dll'),
            fixture.replace(b'WSAGetLastError', b'WSAzzzLastError')):
    try:
        host.winsock_import(bad, definitions)
    except (ValueError, struct.error):
        pass
    else:
        raise AssertionError('unexpected imports accepted')

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    player = root/'j1'
    prefix = root/'test prefix'
    game = prefix/'drive_c/game'
    game.mkdir(parents=True)
    (game/'Element TD 2.exe').touch()
    (game/'UnityPlayer.dll').touch()
    original = game/'GameAssembly.dll'
    original.write_bytes(fixture)
    player.mkdir()
    wine = '/userdata/system/wine/custom/GE-Proton-10-25/bin/wine'
    env = dict(PARTYDECK_PRIVATE_PLAYER=str(player), PARTYDECK_SESSION_PLAYERS='2',
               PARTYDECK_PRIVATE_LAN_IP='192.168.247.11', **{et.PEERS: '192.168.247.12'})
    view = player/'managed-mods/element-td2-host'
    view.mkdir(parents=True)
    settings = player/'settings'
    settings.mkdir()
    with (patch.dict(os.environ, env, clear=True), patch.object(host, 'PLUGIN', plugin),
          patch.object(umu, 'GAME_MOUNTS', root/'mounts'), patch('partydeck_storage.mounted_paths', return_value=set()),
          patch('partydeck_private_lan.verify_offline') as offline, patch.object(et, 'set_lan_region'),
          patch.object(et, 'lan_settings', return_value={'custom_broadcasts.txt': b'test'}),
          patch('partydeck_managed_mods.private_directory', return_value=settings),
          patch('partydeck_managed_mods.activate') as activate_settings, patch.object(et, 'mount_invites'),
          patch.object(host, 'private_directory', return_value=view) as stage,
          patch.object(host, 'activate') as activate):
        for other in ('/usr/wine/wine-proton/bin/wine', wine.replace('10-25', '10-25-UMU'),
                      wine.replace('10-25', '10-250'), wine.replace('10-25', '10-26')):
            et.prepare(player, game, prefix, other)
        with patch.dict(os.environ, PARTYDECK_SESSION_PLAYERS='1'):
            et.prepare(player, game, prefix, wine)
        with patch.dict(os.environ, PARTYDECK_PRIVATE_PLAYER=str(root/'j2'),
                        PARTYDECK_PRIVATE_LAN_IP='192.168.247.12', **{et.PEERS: '192.168.247.11'}):
            et.prepare(root/'j2', game, prefix, wine)
        offline.side_effect = RuntimeError('not isolated')
        et.prepare(player, game, prefix, wine)
        offline.side_effect = None
        local = game/'TD2LAN.DLL'
        local.write_bytes(b'local')
        et.prepare(player, game, prefix, wine)
        assert local.read_bytes() == b'local'
        local.unlink()
        with patch.object(host, 'MODULE_HASH', 'invalid'):
            et.prepare(player, game, prefix, wine)
        stage.assert_not_called()
        activate.assert_not_called()
        activate_settings.reset_mock()
        et.prepare(player, game, prefix, wine)
        stage.assert_called_once()
        activate.assert_called_once_with(view, game)
        activate_settings.assert_called_once_with(settings, game/et.LAN_PLUGIN/'steam_settings')
        assert (view/'td2lan.dll').read_bytes() == fixture
        assert (view/original.name).read_bytes() == fixture[:offset] + b'td2lan.dll' + fixture[offset+10:]
        assert original.read_bytes() == fixture and not (game/'td2lan.dll').exists()
print('Element TD 2: GE 10-25 LAN host, runner isolation and private assembly OK')
