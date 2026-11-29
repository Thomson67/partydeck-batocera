"""Underground 2's LAN and Extra Options configuration in a private Wine view."""
from pathlib import Path
import re
import subprocess

from partydeck_borderlands2 import PRIVATE_BINDS, child, decode, patch_ini, write_bytes
from partydeck_i18n import tr
from partydeck_l4d2 import safe_path


ADAPTER = 'nfsu2-lan'
PROFILE = 'nfsu2'
LABEL = 'Underground 2 · LAN privé'
PORT = 9900
EXTRA_OPTIONS_INI = 'NFSU2ExtraOptionsSettings.ini'


def matches(rom):
    return bool(re.search(r'(?<![a-z0-9])(?:underground[\s_.-]*2|nfsu2)(?![a-z0-9])',
                          rom.stem.casefold()))


def defaults():
    return {'private_lan': True, 'unlock_content': False, 'music_j1_only': True, 'controller_enter': True}


def validate(settings):
    if not isinstance(settings, dict):
        raise ValueError(tr('Réglages Underground 2 invalides.'))
    options = {key: settings.get(key, default) for key, default in defaults().items()}
    if any(type(value) is not bool for value in options.values()):
        raise ValueError(tr('Réglages Underground 2 invalides.'))
    return options


def extra_options(settings, player):
    changes = {}
    if settings['unlock_content']:
        changes['Gameplay'] = {'UnlockAllThings': 1}
    if settings['music_j1_only'] and player in ('j2', 'j3', 'j4'):
        changes['Misc'] = {'EnableMusic': 0}
    return changes


def server_settings(text):
    # Underground 2's LAN server can choose its own address inside the
    # private network, including when its host joins from the same instance.
    # Remove active address overrides, while retaining the common LAN port.
    newline = '\r\n' if '\r\n' in text else '\n'
    overrides = re.compile(r'^[ \t]*(?:ADDR|PORT|TRUST_MATCH)[ \t]*=', re.IGNORECASE)
    original = ''.join(line for line in text.splitlines(keepends=True) if not overrides.match(line))
    return f'PORT={PORT}{newline}{original}'


def apply_config(directory, prefix, payload, private_binds=PRIVATE_BINDS):
    player = Path(payload['player']).resolve()
    allowed = tuple(path.resolve() for path in (prefix, player, *private_binds))
    directory = safe_path(directory, allowed)
    if not safe_path(child(directory, 'speed2.exe'), allowed).is_file():
        raise ValueError(tr('Underground 2 : speed2.exe absent du dossier du jeu.'))

    changes = payload.get('extra_options')
    if changes:
        scripts = safe_path(child(directory, 'scripts'), allowed)
        ini = safe_path(child(scripts, EXTRA_OPTIONS_INI), allowed)
        if ini.is_file():
            text, codec = decode(ini.read_bytes())
            private_ini = safe_path(player / EXTRA_OPTIONS_INI, (player,))
            write_bytes(private_ini, patch_ini(text, changes).encode(codec))
            subprocess.run(['mount', '--bind', str(private_ini), str(ini)], check=True)
        else:
            print(tr('Underground 2 {p0} : Extra Options introuvable ({p1}).',
                     p0=player.name.upper(), p1=EXTRA_OPTIONS_INI), flush=True)

    if not payload.get('host'):
        return
    cfg = safe_path(child(directory, 'server.cfg'), allowed)
    dll = safe_path(child(directory, 'server.dll'), allowed)
    if not cfg.is_file() or not dll.is_file():
        raise ValueError(tr('Underground 2 : server.cfg ou server.dll absent du dossier du jeu.'))

    text, codec = decode(cfg.read_bytes())
    private_cfg = safe_path(player / 'nfsu2-server.cfg', (player,))
    write_bytes(private_cfg, server_settings(text).encode(codec))
    # The bind lives only in the player's mount namespace. On exit the
    # original configuration is visible again, including in that prefix.
    subprocess.run(['mount', '--bind', str(private_cfg), str(cfg)], check=True)
    print(tr('Underground 2 {p0} : IP privée {p1}, serveur LAN en détection automatique sur le port {p2}.',
             p0=player.name.upper(), p1=payload['host'], p2=PORT), flush=True)
