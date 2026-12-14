"""Private LAN startup with temporary Wine prefixes and simulated player mounts."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_element_td2 as et
import partydeck_umu as umu
from partydeck_l4d2 import value, valid_id

with tempfile.TemporaryDirectory(prefix='Element TD 2 ') as folder:
    root = Path(folder)
    prefix = root/'wine-proton'
    game = prefix/'drive_c'/'game'
    settings = game/'Element TD 2_Data'/'Plugins'/'x86_64'/'steam_settings'
    settings.mkdir(parents=True)
    (game/'Element TD 2.exe').touch()
    user = settings/'configs.user.ini'
    main = settings/'configs.main.ini'
    user.write_bytes(b'[user::general]\r\naccount_name=Same\r\naccount_steamid=76561198000000000\r\nlanguage=french\r\n')
    main.write_text('[main::connectivity]\ndisable_networking=1\nlisten_port=47584\n')
    (settings/'steam_appid.txt').write_text('1018830')
    source = {f.name: f.read_bytes() for f in settings.iterdir()}
    ids = set()
    for slot in range(1, 5):
        player = root/f'j{slot}'
        player.mkdir()
        peers = [f'192.168.247.{10+i}' for i in range(1, 5) if i != slot]
        files = et.lan_settings(player, settings, peers)
        assert files == et.lan_settings(player, settings, peers)
        text = files[user.name].decode()
        ident = value(text, 'user::general', 'account_steamid')
        assert valid_id(ident) and ident not in ids
        ids.add(ident)
        assert value(text, 'user::general', 'account_name') == f'PartyDeck J{slot}'
        assert 'language=french\r\n' in text
        assert 'disable_networking=0\nlisten_port=47584' in files[main.name].decode()
        assert files['custom_broadcasts.txt'].decode().splitlines() == peers
    assert '76561198000000000' in ids

    old = (b'WINE REGISTRY Version 2\n#arch=win64\n\n'
           b'[Software\\\\Element Studios\\\\Element TD 2] 123\n'
           b'"Region_h3293978493"=dword:00000001\n"Language"="fr"\n'
           b'[Software\\\\Other Game]\n"Region_h3293978493"=dword:00000001\n')
    other = root/'TKG-v41'/'user.reg'
    other.parent.mkdir()
    other.write_bytes(old)
    reg = prefix/'user.reg'
    reg.write_bytes(old)
    player = root/'j2'
    assert et.set_lan_region(player, prefix, '') == 'user.reg'
    assert reg.read_bytes() == old.replace(b'dword:00000001', b'dword:00000006', 1)
    assert other.read_bytes() == old
    reg.write_bytes(old)
    def import_settings(command, env, check, timeout):
        assert command[:3] == ['/wine', 'reg', 'import'] and command[4] == '/reg:64'
        assert env['WINEPREFIX'] == str(prefix) and check and timeout
        text = Path(command[3].removeprefix('//?/unix')).read_text(encoding='utf-16')
        assert r'[HKEY_CURRENT_USER\Software\Element Studios\Element TD 2]' in text
        assert '"Region_h3293978493"=dword:00000006' in text
    with patch.object(subprocess, 'run', side_effect=import_settings) as call:
        assert et.set_lan_region(player, prefix, '/wine') == 'Wine'
        call.assert_called_once()
    assert reg.read_bytes() == other.read_bytes() == old

    env = dict(PARTYDECK_PRIVATE_PLAYER=str(player), PARTYDECK_SESSION_PLAYERS='2',
               PARTYDECK_PRIVATE_LAN_IP='192.168.247.12', PARTYDECK_SESSION_SPLIT='horizontal',
               PARTYDECK_SCREEN_PLAYERS='2', **{et.PEERS: '192.168.247.11'})
    view = player/'settings'
    view.mkdir()
    with patch.dict(os.environ, env, clear=True), patch.object(umu, 'GAME_MOUNTS', root/'mounts'), \
         patch('partydeck_private_lan.verify_offline') as offline, \
         patch('partydeck_managed_mods.private_directory', return_value=view) as private, \
         patch('partydeck_managed_mods.activate') as activate, \
         patch('partydeck_element_td2_ui.fit_menus') as menus, \
         patch('partydeck_storage.mounted_paths', return_value=set()):
        et.prepare(player, game, prefix, '')
        offline.assert_called_once()
        activate.assert_called_once_with(view, settings)
        assert private.call_args.args[2] == settings
        assert (view/'custom_broadcasts.txt').read_text() == '192.168.247.11\n'
        assert (view/user.name).read_text().count('PartyDeck J2') == 1
        assert {f.name: f.read_bytes() for f in settings.iterdir()} == source
        menus.assert_not_called()
        for key in ('PARTYDECK_PRIVATE_LAN_IP', et.PEERS):
            with patch.dict(os.environ, {key: ''}):
                assert not et.private_lan()
                et.prepare(player, game, prefix, '')
        with patch.dict(os.environ, PARTYDECK_SESSION_PLAYERS='1'):
            et.prepare(player, game, prefix, '')
        with patch.dict(os.environ, PARTYDECK_SESSION_SPLIT='vertical'):
            offline.side_effect = RuntimeError('not isolated')
            et.prepare(player, game, prefix, '')
            menus.assert_called_once()
        activate.assert_called_once()
        with patch.dict(os.environ, PARTYDECK_PRIVATE_PLAYER=str(root/'j1')):
            try:
                et.prepare(player, game, prefix, '')
            except ValueError:
                pass
            else:
                raise AssertionError('other player accepted')
    assert other.read_bytes() == old
    assert et.lan_settings(player, game, peers) == {}
    redirect = root/'linked'
    redirect.symlink_to(settings)
    assert et.lan_settings(player, redirect, peers) == {}

    # Test the launcher's six entry points and quoting of paths containing spaces.
    native = root/'batocera-wine'
    line = ' (cd "${WINEPOINT}/${WINE_DIR}" && true)\n'
    native.write_text('#!/bin/bash\n' + ''.join(
        name + '() {\n' + line*2 + '}\n' for name in ('play_wine','play_pc','play_squashfs')))
    real_run = subprocess.run
    def run(command, check):
        if command[0] == 'bash':
            return real_run(command, check=check)
        assert command[:2] == ['mount', '--bind'] and command[-1] == str(native)
        rewritten = Path(command[2]).read_text()
        assert rewritten.count('partydeck_element_td2.py') == 6 and rewritten.count('"${WINE}"') == 6
    with patch.dict(os.environ, env, clear=True), patch.object(et.shutil, 'which', return_value=str(native)), \
         patch.object(subprocess, 'run', side_effect=run) as calls:
        et.install_hook(root, player)
        assert calls.call_count == 2
        del os.environ[et.PEERS]
        et.install_hook(root, player)
        assert calls.call_count == 2
        os.environ['PARTYDECK_SESSION_SPLIT'] = 'vertical'
        et.install_hook(root, player)
        assert calls.call_count == 4

print('Element TD 2: runner-local LAN preference, isolated identities, peers and launcher OK')
