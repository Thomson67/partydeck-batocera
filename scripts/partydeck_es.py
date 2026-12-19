"""One Windows Party session configuration shared with EmulationStation."""
import fcntl
import os
from pathlib import Path
import stat
import tempfile
import xml.etree.ElementTree as ET

from partydeck_catalog import COMMON, recipe_for
from partydeck_i18n import tr
import partydeck_lan as lan

CONFIG = Path('/userdata/system/batocera.conf')
SYSTEM = 'windows-party'
PREFIX = '.party_'
# ES reserves "auto" (or a missing key) for inheritance. "detect" explicitly
# requests PartyDeck's own automatic choice, even under a fixed system value.
OPTIONS = {
    'play_mode': ('Mode de jeu', ('split', 'lan')),
    'lan_role': ('Rôle de ce PC', ('host', 'guest')),
    'players': ('Joueurs en Split', ('auto', '1', '2', '3', '4')),
    'lan_players': ('Joueurs sur ce PC en LAN', ('auto', '1', '2', '3', '4')),
    'split': ('Partage de l’écran', ('horizontal', 'vertical')),
    'input': ('Attribution des contrôles', ('auto', 'clavier-j1', 'clavier-j2')),
    'keyboard_player': ('Clavier/souris utilisable comme joueur', (True, False)),
    'lan_start': ('Démarrage de l’hôte', ('together', 'early')),
    'lan_pairing': ('Association LAN', ('auto', 'code')),
    'lan_code': ('Code LAN commun', None),
    'lan_address': ('IPv4 de l’hôte (facultatif)', None),
    'configure_before_launch': ('Configurer avant chaque lancement', (False, True)),
    'adapter': ('Profil du jeu', ('standard', *(game.adapter for game in COMMON))),
}
GLOBAL = {'play_mode': 'Mode de jeu global', 'lan_role': 'Rôle LAN de ce PC'}


def encode(value):
    if type(value) is bool:
        return str(int(value))
    return 'detect' if value == 'auto' else value


def install(system):
    from partydeck_couch import label_value
    hints = {
        'play_mode': 'Auto reprend le choix du système, puis celui du profil PartyDeck.',
        'lan_role': 'Choisissez un PC hôte et un PC client.',
        'lan_start': 'Le démarrage immédiat s’applique aux jeux compatibles.',
        'adapter': 'Au niveau système, un profil spécifique s’applique uniquement aux jeux reconnus.',
    }
    for key, (title, choices) in OPTIONS.items():
        feature = ET.SubElement(system, 'feature', name=tr(title), value='party_' + key, group=tr('Session'))
        if key in hints:
            feature.set('description', tr(hints[key]))
        if choices is None:
            feature.set('preset', 'password' if key == 'lan_code' else 'input')
            continue
        for choice in choices:
            label = tr('Détection automatique') if choice == 'auto' else label_value(key, choice)
            ET.SubElement(feature, 'choice', name=label, value=encode(choice))


def prefix(rom=None):
    if rom is None:
        return SYSTEM + PREFIX
    from partydeck_profiles import party_entry_name
    name = party_entry_name(rom).replace('=', '').replace('#', '')
    if any(c in name for c in '\n\r\0'):
        raise ValueError(tr('Nom de jeu Windows Party invalide.'))
    return f'{SYSTEM}["{name}"]' + PREFIX


def read(rom=None):
    """Read both scopes together. Only the exact generated .sh name can match."""
    system, game = {}, {}
    scopes = {prefix(): system}
    if rom is not None:
        scopes[prefix(rom)] = game
    try:
        stream = CONFIG.open(encoding='utf-8', errors='replace')
    except FileNotFoundError:
        return system, game
    with stream:
        for line in stream:
            if not line.startswith(SYSTEM):
                continue
            name, sep, value = line.partition('=')
            if not sep:
                continue
            for scope, target in scopes.items():
                if not name.startswith(scope):
                    continue
                key = name[len(scope):].strip()
                value = value.strip()
                if key not in OPTIONS:
                    continue
                target.pop(key, None)
                if value in ('', 'auto'):
                    continue
                choices = OPTIONS[key][1]
                if choices is None:
                    target[key] = value.lower() if key == 'lan_code' else value
                else:
                    for choice in choices:
                        if encode(choice) == value:
                            target[key] = choice
                            break
    return system, game


def overrides(rom, profile):
    system, game = read(rom)
    # A specific system-wide recipe must never install one game's mods in
    # another. An explicit per-game association supports renamed archives.
    if system.get('adapter') not in (None, 'standard', profile.get('adapter')):
        recipe = recipe_for(rom)
        if not recipe or recipe.adapter != system['adapter']:
            del system['adapter']
    result = system | game
    adapter = result.get('adapter', profile.get('adapter', 'standard'))
    if adapter == 'black-ops-3':
        for key in ('input', 'keyboard_player', 'split'):
            result.pop(key, None)
    if adapter == 'fable3-coop' and result.get('players') in ('3', '4'):
        result['players'] = '2'
    network = result.get('play_mode', profile.get('play_mode')) == 'lan'
    if network:
        seats = result.get('lan_players', profile.get('lan_players', 'auto'))
        if seats != 'auto' and seats not in lan.local_counts(adapter):
            result['lan_players'] = lan.local_counts(adapter)[-1]
    # Free text can be invalid in ES. Do not block Split or automatic pairing
    # on an unused field. Active fields are validated before launching.
    for key, active in (('lan_code', result.get('lan_pairing', profile.get('lan_pairing')) == 'code'),
                        ('lan_address', result.get('lan_role', profile.get('lan_role')) == 'guest')):
        if key in result and not (network and active):
            try:
                lan.validate({key: result[key]})
            except ValueError:
                del result[key]
    return result


def write(changes, rom=None):
    """Update only modified keys, preserving comments, other games and file mode."""
    if not changes:
        return
    scope = prefix(rom)
    updates = {}
    for key, value in changes.items():
        if key not in OPTIONS or (rom is None and key not in GLOBAL):
            raise ValueError(tr('Réglages de session invalides.'))
        choices = OPTIONS[key][1]
        if value is not None and choices is not None and value not in choices:
            raise ValueError(tr('Réglages de session invalides.'))
        raw = encode(value) if value is not None else ''
        if not isinstance(raw, str) or any(c in raw for c in '\r\n\0'):
            raise ValueError(tr('Réglages de session invalides.'))
        updates[(scope + key).encode()] = raw.encode()
    if CONFIG.is_symlink():
        raise ValueError(tr('Le fichier est un lien symbolique : {p0}', p0=CONFIG))
    # Do not create a replacement Batocera configuration on other systems.
    if not CONFIG.exists():
        if rom is not None:
            return
        raise FileNotFoundError(str(CONFIG))
    with CONFIG.open('rb') as current:
        fcntl.flock(current, fcntl.LOCK_EX)
        info = os.fstat(current.fileno())
        old = current.read()
        lines = [line for line in old.splitlines(keepends=True)
                 if line.partition(b'=')[0].strip() not in updates]
        new = b''.join(lines)
        for key, raw in updates.items():
            if raw:
                if new and not new.endswith(b'\n'):
                    new += b'\n'
                new += key + b'=' + raw + b'\n'
        if new == old:
            return
        with tempfile.NamedTemporaryFile(dir=CONFIG.parent, prefix='.party-es-', delete=False) as out:
            staged = Path(out.name)
            try:
                out.write(new)
                out.flush()
                if os.geteuid() == 0:
                    os.fchown(out.fileno(), info.st_uid, info.st_gid)
                os.fchmod(out.fileno(), stat.S_IMODE(info.st_mode))
                os.fsync(out.fileno())
                if (CONFIG.is_symlink() or not os.path.samestat(info, CONFIG.stat())
                        or CONFIG.read_bytes() != old):
                    raise OSError(tr('Batocera a modifié les réglages. Réessayez.'))
                staged.replace(CONFIG)
            finally:
                staged.unlink(missing_ok=True)
