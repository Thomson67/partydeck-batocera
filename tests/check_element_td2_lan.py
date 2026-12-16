"""Private LAN startup with temporary Wine prefixes and simulated player mounts."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import os
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_element_td2 as et
import partydeck_dependencies as deps
import partydeck_umu as umu
from partydeck_l4d2 import ACCOUNT_MAX, STEAM64_BASE, value, valid_id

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
    (settings/'auto_send_invite.txt').write_bytes(b'')
    (settings/'auto_accept_invite.txt').write_bytes(b'outside session\n')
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

    # Each player may host. Never write empty (= unrestricted) invitation files,
    # never invite our own seat, and do not keep extra seats from a larger session.
    for seed in ('76561198000000000', 'invalid', str(STEAM64_BASE + ACCOUNT_MAX)):
        user.write_bytes(source[user.name].replace(b'76561198000000000', seed.encode()))
        for count in (4, 3, 2):
            views = [et.lan_settings(root/f'j{slot}', settings,
                                     [f'192.168.247.{10+i}' for i in range(1, count+1) if i != slot])
                     for slot in range(1, count+1)]
            players = [value(v[user.name].decode(), 'user::general', 'account_steamid') for v in views]
            assert len(set(players)) == count and all(map(valid_id, players))
            for ident, files in zip(players, views):
                for name in ('auto_send_invite.txt', 'auto_accept_invite.txt'):
                    assert files[name].decode().splitlines() == [p for p in players if p != ident]
    user.write_bytes(source[user.name])
    for slot, others in ((1, []), (3, ['192.168.247.11'])):
        try:
            et.lan_settings(root/f'j{slot}', settings, others)
        except ValueError:
            pass
        else:
            raise AssertionError('unsafe invitation list')

    # The parent downloads one verified build. The private hook may only read
    # the cache. Simulate an older local plugin and the archive layout on Batocera.
    dll = settings.parent/'steam_api64.dll'
    original = b'old local plugin\0auto_accept_invite.txt'
    dll.write_bytes(original)
    updated = original + b'\0auto_send_invite.txt'
    plugin = replace(deps.GOLDBERG_X64, size=len(updated), sha256=sha256(updated).hexdigest())
    with patch.object(deps, 'GOLDBERG_X64', plugin), patch.object(et, '__file__', str(root/'adapter.py')), \
         patch.object(deps, 'urlopen', return_value=BytesIO(updated)) as download, \
         patch.object(subprocess, 'run') as mount:
        et.prepare_invites(root, root/'j1')
        download.assert_not_called()
        with patch('partydeck_mod_inventory.listing',
                   return_value=[str(f.relative_to(prefix)) for f in settings.iterdir()]):
            et.prepare_invites(root, root/'Element TD 2.wsquashfs')
        et.prepare_invites(root, prefix)
        download.assert_called_once()
        cached = plugin.path(root)
        assert cached.read_bytes() == updated
        assert et.mount_invites(settings) == 'PartyDeck'
        mount.assert_called_once_with(['mount', '--bind', str(cached), str(dll)], check=True)
        assert dll.read_bytes() == original
        mount.reset_mock()
        cached.write_bytes(b'!' * len(updated))
        assert et.mount_invites(settings) == 'unavailable'
        download.assert_called_once()
        cached.write_bytes(updated)
        dll.write_bytes(updated)
        assert et.mount_invites(settings) == 'bundled'
        dll.write_bytes(b'unknown library')
        assert et.mount_invites(settings) == 'unrecognized'
        dll.unlink()
        dll.symlink_to(cached)
        assert et.mount_invites(settings) == 'unrecognized'
        dll.unlink()
        dll.write_bytes(original)
        (settings/'steam_appid.txt').write_text('other')
        assert et.mount_invites(settings) == 'unrecognized'
        (settings/'steam_appid.txt').write_text('1018830')
        mount.assert_not_called()
        mount.side_effect = OSError('bind failed')
        assert et.mount_invites(settings) == 'unavailable'
        assert dll.read_bytes() == original
        cached.unlink()
        download.side_effect = OSError('offline')
        et.prepare_invites(root, prefix)
        assert not cached.exists() and dll.read_bytes() == original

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

    # Unity's mixer preferences from Element TD 2 1.9.5. Exercise the launch
    # hook independently of private LAN, UI scaling and controller prompts.
    full = b'hex(4):00,00,00,00,00,00,f0,3f'
    half = b'hex(4):00,00,00,00,00,00,e0,3f'
    silent = b'hex(4):00,00,00,00,00,00,00,00'
    music = b'"VolMusic_h3092830289"='
    audio = old.replace(b'"Language"', b'"VolMaster_h3301740940"=' + full + b'\n'
                        b'"VolSFX_h3157973533"=' + full + b'\n"VolUI_h225846892"=' + full
                        + b'\n"SoundChannel_h3662134629"=dword:00000010\n"Language"')
    audio += music + full + b'\n'  # same value name in an unrelated section
    backup = prefix/'.partydeck-element-td2-music'

    def volume(value):
        return audio.replace(b'"Region_', music + value + b'\n"Region_', 1)

    def launch_music(slot, flag, count=4, wine=''):
        seat = root/f'j{slot}'
        environment = {'PARTYDECK_PRIVATE_PLAYER': str(seat), 'PARTYDECK_SESSION_PLAYERS': str(count),
                       et.MUTE_MUSIC: flag}
        with patch.dict(os.environ, environment, clear=True), patch.object(umu, 'GAME_MOUNTS', root/'mounts'), \
             patch('partydeck_storage.mounted_paths', return_value=set()):
            et.prepare(seat, game, prefix, wine)

    reg.write_bytes(volume(half))
    launch_music(1, '1')
    launch_music(2, '1', count=1)
    launch_music(2, '0')
    assert reg.read_bytes() == volume(half) and not backup.exists()
    for slot in (2, 3, 4):
        for original in (volume(half), audio):
            reg.write_bytes(original)
            for _ in range(2):
                launch_music(slot, '1', count=slot)
                assert reg.read_bytes() == volume(silent)
            launch_music(slot, '0', count=slot)
            assert reg.read_bytes() == original and not backup.exists()
    for original in (volume(silent), volume(b'dword:12345678'), volume(b'hex(4):aa,bb')):
        reg.write_bytes(original)
        launch_music(2, '1')
        launch_music(2, '0')
        assert reg.read_bytes() == original and not backup.exists()

    # A user change after the automatic mute wins on opt-out.
    reg.write_bytes(volume(half))
    launch_music(2, '1')
    reg.write_bytes(volume(full))
    launch_music(2, '0')
    assert reg.read_bytes() == volume(full) and not backup.exists()
    backup.symlink_to(other)
    launch_music(2, '1')
    assert reg.read_bytes() == volume(full) and other.read_bytes() == old
    backup.unlink()

    # Use a live import for the selected runner, preserving the eight bytes
    # and deleting just the volume override if no preference existed before.
    with patch('partydeck_display.import_wine_registry') as request:
        for original, restore in ((audio, b'-'), (volume(half), half)):
            reg.write_bytes(original)
            for flag, target in (('1', silent), ('0', restore)):
                launch_music(2, flag, wine='/wine')
                request.assert_called_once_with('/wine', prefix, player, [
                    'Windows Registry Editor Version 5.00',
                    r'[HKEY_CURRENT_USER\Software\Element Studios\Element TD 2]' + '\r\n'
                    + (music + target).decode()], 64)
                request.reset_mock()
                if flag == '1':
                    reg.write_bytes(volume(silent))  # next launch reads Wine's persisted setting
            assert not backup.exists()
    reg.write_bytes(old)

    env = dict(PARTYDECK_PRIVATE_PLAYER=str(player), PARTYDECK_SESSION_PLAYERS='2',
               PARTYDECK_PRIVATE_LAN_IP='192.168.247.12', PARTYDECK_SESSION_SPLIT='horizontal',
               PARTYDECK_SCREEN_PLAYERS='2', **{et.PEERS: '192.168.247.11'})
    view = player/'settings'
    view.mkdir()
    with patch.dict(os.environ, env, clear=True), patch.object(umu, 'GAME_MOUNTS', root/'mounts'), \
         patch('partydeck_private_lan.verify_offline') as offline, \
         patch('partydeck_managed_mods.private_directory', return_value=view) as private, \
         patch('partydeck_managed_mods.activate') as activate, \
         patch.object(et, 'mount_invites', return_value='PartyDeck') as invites, \
         patch('partydeck_element_td2_ui.fit_interface') as menus, \
         patch('partydeck_storage.mounted_paths', return_value=set()):
        et.prepare(player, game, prefix, '')
        offline.assert_called_once()
        activate.assert_called_once_with(view, settings)
        invites.assert_called_once_with(settings)
        assert (view/'auto_send_invite.txt').read_text() == (view/'auto_accept_invite.txt').read_text() == '76561198000000000\n'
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
        with patch.dict(os.environ, {'PARTYDECK_SESSION_SPLIT': 'vertical', et.HORIZONTAL_HUD: '150'}):
            offline.side_effect = RuntimeError('not isolated')
            et.prepare(player, game, prefix, '')
            menus.assert_called_once()
            assert menus.call_args.kwargs == {'vertical': True, 'icons': False, 'horizontal_scale': 100}
        with patch.dict(os.environ, {et.PAD_HUD: '1', et.PEERS: ''}):
            et.prepare(player, game, prefix, '')
            assert menus.call_args.kwargs == {'vertical': False, 'icons': True, 'horizontal_scale': 100}
        with patch.dict(os.environ, {et.HORIZONTAL_HUD: '150', et.PEERS: ''}):
            et.prepare(player, game, prefix, '')
            assert menus.call_args.kwargs == {'vertical': False, 'icons': False, 'horizontal_scale': 150}
            menus.reset_mock()
            for count in ('1', '3', '4'):
                with patch.dict(os.environ, PARTYDECK_SCREEN_PLAYERS=count):
                    et.prepare(player, game, prefix, '')
            for value in ('100', '9999', 'bad'):
                with patch.dict(os.environ, {et.HORIZONTAL_HUD: value}):
                    et.prepare(player, game, prefix, '')
            menus.assert_not_called()
        activate.assert_called_once()
        invites.assert_called_once()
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
        # J2 must re-enter its own mounted game directory on LAN launches only.
        if et.private_lan():
            assert rewritten.count('td2lan=n,b') == 6
            assert rewritten.count(str(player/'managed-mods/element-td2-host/td2lan.dll')) == 6
            assert rewritten.count('-ef "$PWD/td2lan.dll"') == 6
        else:
            assert 'td2lan' not in rewritten
    with patch.dict(os.environ, env, clear=True), patch.object(et.shutil, 'which', return_value=str(native)), \
         patch.object(subprocess, 'run', side_effect=run) as calls:
        et.install_hook(root, player)
        assert calls.call_count == 2
        del os.environ[et.PEERS]
        et.install_hook(root, player)
        assert calls.call_count == 2
        with patch.dict(os.environ, {et.PAD_HUD: '1'}):
            et.install_hook(root, player)
            assert calls.call_count == 4
        with patch.dict(os.environ, {et.HORIZONTAL_HUD: '150'}):
            et.install_hook(root, player)
            assert calls.call_count == 6
        os.environ['PARTYDECK_SESSION_SPLIT'] = 'vertical'
        et.install_hook(root, player)
        assert calls.call_count == 8
        os.environ['PARTYDECK_SESSION_SPLIT'] = 'horizontal'
        for flag in ('1', '0'):
            with patch.dict(os.environ, {et.MUTE_MUSIC: flag}):
                et.install_hook(root, player)
        assert calls.call_count == 12

print('Element TD 2: private LAN, reciprocal invitations, guest music and launcher OK')
