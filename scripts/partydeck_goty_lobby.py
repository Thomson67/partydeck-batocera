"""Configure per-player Steam identities inside the private GOTY LAN."""
import hashlib
from ipaddress import IPv4Address
import os
from pathlib import Path
import re
import subprocess

from partydeck_dependencies import GOLDBERG_X64
from partydeck_bottles import regular_directory
from partydeck_i18n import get_language, tr


DLL = GOLDBERG_X64.filename
PEERS = 'PARTYDECK_GOTY_MATCH_PEERS'
HOST = 'PARTYDECK_GOTY_HOST'
INTERFACE_VERSION = re.compile(
    rb'(?<![0-9A-Za-z_])(?:Steam[A-Z][A-Za-z]+|STEAM[A-Z]+_INTERFACE_(?:VERSION_?|V))[0-9]{3}(?![0-9A-Za-z_])')


def library(base):
    return GOLDBERG_X64.path(base)


def configured_language(binary, settings, requested):
    from partydeck_borderlands2 import GOTY_LANGUAGES, child, decode, original_language
    from partydeck_l4d2 import value

    if requested != 'keep':
        return requested
    modern = child(settings, 'configs.user.ini')
    legacy = child(binary, 'steam_emu.ini')
    if modern.is_file() and not modern.is_symlink():
        language = value(decode(modern.read_bytes())[0], 'user::general', 'language')
    else:
        language = None
    if not language and legacy.is_file() and not legacy.is_symlink():
        language = original_language(decode(legacy.read_bytes())[0])
    language = language.casefold() if language else None
    if language in GOTY_LANGUAGES and language != 'keep':
        return language
    return 'french' if get_language() == 'fr' else 'english'


def bind_original_language(binary, player, language):
    from partydeck_borderlands2 import child, decode, patch_ini, write_bytes

    target = child(binary, 'steam_emu.ini')
    if not target.is_file() or target.is_symlink():
        return
    text, encoding = decode(target.read_bytes())
    private = player / 'goty-steam-emu.ini'
    write_bytes(private, patch_ini(text, {'Settings': {'Language': language}}).encode(encoding))
    subprocess.run(['mount', '--bind', str(private), str(target)], check=True)


def interface_versions(binary, settings, original):
    from partydeck_borderlands2 import child

    for folder in (settings, binary):
        existing = child(folder, 'steam_interfaces.txt')
        if existing.is_file() and not existing.is_symlink() and existing.stat().st_size:
            return existing.read_bytes()
    versions = dict.fromkeys(INTERFACE_VERSION.findall(original.read_bytes()))
    if b'SteamClient017' in versions:
        versions = {version: None for version in versions
                    if version[:-3] != b'SteamClient' or version == b'SteamClient017'}
    return b''.join(version + b'\n' for version in versions)


def prepare_view(binary, player, plan):
    from partydeck_borderlands2 import child, write_bytes
    from partydeck_l4d2 import ACCOUNT_MAX, STEAM64_BASE, player_id
    from partydeck_private_lan import verify_offline

    own = IPv4Address(os.environ.get('PARTYDECK_PRIVATE_LAN_IP', ''))
    peers = {IPv4Address(value) for value in os.environ.get(PEERS, '').split(',') if value}
    host = IPv4Address(plan['host_address'])
    hosting = plan['index'] + 1 == plan['host_player']
    if (len(peers) != plan['count'] - 1 or own in peers
            or (hosting and host != own) or (not hosting and host not in peers)
            or any(not address.is_private or address.is_loopback for address in peers | {own})):
        raise ValueError(tr('Borderlands GOTY Enhanced : adresses du LAN privé invalides.'))
    verify_offline()
    target = child(binary, DLL)
    settings = child(binary, 'steam_settings')
    if not target.is_file() or target.is_symlink() or settings.is_symlink():
        raise ValueError(tr('Borderlands GOTY Enhanced : vue Steam privée introuvable ou redirigée.'))
    settings.mkdir(exist_ok=True)
    private = regular_directory(player / 'goty-steam-settings')
    digest = hashlib.sha256(os.fsencode(player.parent)).digest()
    seed = str(STEAM64_BASE + int.from_bytes(digest[:8], 'big') % ACCOUNT_MAX + 1)
    number = plan['index'] + 1
    steam_id = player_id(seed, plan['index'])
    name = plan['names'][plan['index']].strip() or f'PartyDeck J{number}'
    language = configured_language(binary, settings, plan['language'])
    data = {
        'steam_appid.txt': '729040\n',
        'configs.user.ini': (f'[user::general]\naccount_name={name}\n'
                             f'account_steamid={steam_id}\nlanguage={language}\n'),
        # Report Steam offline inside this isolated LAN. Keep local peer discovery enabled.
        'configs.main.ini': '[main::connectivity]\ndisable_networking=0\noffline=1\n',
        'custom_broadcasts.txt': ''.join(f'{address}\n' for address in sorted(peers)),
    }
    for name, value in data.items():
        path = private / name
        if path.is_symlink():
            raise ValueError(tr('Borderlands GOTY Enhanced : vue Steam privée introuvable ou redirigée.'))
        write_bytes(path, value.encode())
    interfaces = interface_versions(binary, settings, target)
    interface_path = private / 'steam_interfaces.txt'
    if interface_path.is_symlink():
        raise ValueError(tr('Borderlands GOTY Enhanced : vue Steam privée introuvable ou redirigée.'))
    if interfaces:
        write_bytes(interface_path, interfaces)
    else:
        interface_path.unlink(missing_ok=True)
    subprocess.run(['mount', '--bind', str(private), str(settings)], check=True)
    subprocess.run(['mount', '--bind', str(library(Path(plan['base']))), str(target)], check=True)
    print(tr('Borderlands GOTY Enhanced J{p0} : identité Goldberg prête pour le LAN privé.',
             p0=number), flush=True)
    print(tr('Borderlands GOTY Enhanced J{p0} : langue {p1}, interfaces Steam détectées {p2}.',
             p0=number, p1=language, p2=len(interfaces.splitlines())), flush=True)
