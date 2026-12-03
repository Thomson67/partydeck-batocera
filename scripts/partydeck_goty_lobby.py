"""Use the game's matchmaking with Goldberg inside the private GOTY LAN."""
import hashlib
import io
from ipaddress import IPv4Address
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request

from partydeck_bottles import regular_directory
from partydeck_i18n import tr


VERSION = 'release-2026_09_27'
ARCHIVE_URL = f'https://github.com/Detanup01/gbe_fork/releases/download/{VERSION}/emu-win-release-vs22.7z'
ARCHIVE_SHA256 = '300186c34f49a9ea75b33ce2af299267cc1dad0225cf45e81a229578d4e11c85'
EXTRACTOR_URL = 'https://github.com/ip7z/7zip/releases/download/25.01/7z2501-linux-x64.tar.xz'
EXTRACTOR_SHA256 = '4ca3b7c6f2f67866b92622818b58233dc70367be2f36b498eb0bdeaaa44b53f4'
DLL = 'steam_api64.dll'
DLL_SHA256 = '70d9826a402d3a78b0c07e9f7ea7c6832468a1113013f31ea570fccaa5445ea9'
PEERS = 'PARTYDECK_GOTY_MATCH_PEERS'


def library(base):
    return base / 'dependencies' / ('goty-goldberg-' + VERSION) / DLL


def download(url, digest, limit):
    with urllib.request.urlopen(url, timeout=45) as stream:
        contents = stream.read(limit + 1)
    if len(contents) > limit or hashlib.sha256(contents).hexdigest() != digest:
        raise ValueError(tr('Borderlands GOTY Enhanced : téléchargement invalide ({p0}).', p0=url))
    return contents


def prepare_library(base):
    target = library(base)
    regular_directory(target.parent)
    if target.is_file() and not target.is_symlink():
        with target.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() == DLL_SHA256:
                return
    print(tr('Borderlands GOTY Enhanced : préparation de Goldberg pour la partie rapide locale.'), flush=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix='.download-') as folder:
        work = Path(folder)
        archive = work / 'goldberg.7z'
        archive.write_bytes(download(ARCHIVE_URL, ARCHIVE_SHA256, 20 * 1024**2))
        extractor = shutil.which('7zz') or shutil.which('7z')
        if extractor is None:
            payload = download(EXTRACTOR_URL, EXTRACTOR_SHA256, 2 * 1024**2)
            executable = work / '7zz'
            with tarfile.open(fileobj=io.BytesIO(payload), mode='r:xz') as package:
                with package.extractfile('7zz') as stream:
                    executable.write_bytes(stream.read())
            executable.chmod(0o700)
            extractor = str(executable)
        staged = work / DLL
        with staged.open('wb') as stream:
            subprocess.run([extractor, 'x', '-so', str(archive), 'release/regular/x64/' + DLL],
                           stdout=stream, timeout=45, check=True)
        with staged.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != DLL_SHA256:
                raise ValueError(tr('Borderlands GOTY Enhanced : bibliothèque Goldberg invalide.'))
        staged.replace(target)


def prepare_view(binary, player, plan):
    from partydeck_borderlands2 import child, write_bytes
    from partydeck_l4d2 import ACCOUNT_MAX, STEAM64_BASE, player_id
    from partydeck_private_lan import verify_offline

    own = IPv4Address(os.environ.get('PARTYDECK_PRIVATE_LAN_IP', ''))
    peers = {IPv4Address(value) for value in os.environ.get(PEERS, '').split(',') if value}
    if (len(peers) != plan['count'] - 1 or own in peers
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
    data = {
        'steam_appid.txt': '729040\n',
        'configs.user.ini': f'[user::general]\naccount_name=PartyDeck J{number}\naccount_steamid={steam_id}\n',
        'configs.main.ini': '[main::connectivity]\ndisable_networking=0\noffline=0\n',
        'custom_broadcasts.txt': ''.join(f'{address}\n' for address in sorted(peers)),
    }
    for name, value in data.items():
        path = private / name
        if path.is_symlink():
            raise ValueError(tr('Borderlands GOTY Enhanced : vue Steam privée introuvable ou redirigée.'))
        write_bytes(path, value.encode())
    subprocess.run(['mount', '--bind', str(private), str(settings)], check=True)
    subprocess.run(['mount', '--bind', str(library(Path(plan['base']))), str(target)], check=True)
    print(tr('Borderlands GOTY Enhanced J{p0} : recherche de partie Goldberg sur le réseau privé.',
             p0=number), flush=True)
