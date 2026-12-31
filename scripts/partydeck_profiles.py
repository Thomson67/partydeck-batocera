#!/usr/bin/env python3
"""Persistent Windows Party profiles and their optional graphical editor."""
from partydeck_i18n import EN, tr, choice_label
import partydeck_lan as lan
import partydeck_es as es
import hashlib
import fcntl
import copy
import html
import json
import os
import re
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from urllib.request import Request, urlopen
from urllib.error import URLError

from partydeck_bo2 import ADAPTER as BO2, BO1, defaults as bo2_defaults, matches_bo1, matches as matches_bo2, validate as validate_bo2
from partydeck_borderlands2 import BL2, GOTY, defaults as willow_defaults, matches as matches_bl2, matches_goty, validate as validate_willow
from partydeck_d2rloader import ADAPTER as D2R, defaults as d2r_defaults, matches as matches_d2r, validate as validate_d2r
from partydeck_dst import ADAPTER as DST, defaults as dst_defaults, matches as matches_dst, validate as validate_dst
from partydeck_story_coop import (ADAPTER as STORY_COOP, defaults as story_defaults,
                                 matches as matches_story_coop, validate as validate_story)
from partydeck_migrate import MEDIA_FIELDS, PARTY_ROMS
import partydeck_fable3 as fable3
import partydeck_dying_light as dying
import partydeck_bo3 as bo3
import partydeck_element_td2 as element
import partydeck_fh2 as fh2
import partydeck_nfsu2 as nfsu2

ROM_TYPES = {".wine", ".pc", ".wsquashfs"}
MARKER = "# Entrée gérée par PartyDeck Wine"
MENU_MARKER = "# Configuration gérée par Windows Party"
MENUS = {
    "Configurer Windows Party.sh": ("configurer", "configurator"),
    "PartyDeck Online.sh": ("online", "online"),
}
MENU_DESCRIPTIONS = {
    'configurator': 'Organisez vos parties entre amis depuis le canapé. Choisissez un jeu, attribuez les manettes et réglez le partage de l’écran. Windows Party mémorise vos réglages pour jouer sur le même PC, en réseau local ou en ligne selon le jeu.',
    'online': 'Parcourez les salons en ligne des jeux compatibles, consultez les places disponibles et ajoutez des serveurs à vos favoris. Rejoignez vos amis ou créez votre propre salon directement à la manette.',
}
MENU_CREDITS = {'developer': 'Thomson67', 'publisher': 'Thomson67'}


# Capability opt-in belongs to game profiles, never to the generic namespace
# implementation. Additional adapters can reuse PrivateLAN after validation.
PRIVATE_LAN_PROFILES = {fh2.ADAPTER: fh2.ADAPTER, 'nfsmw-lan': 'nfsmw', nfsu2.ADAPTER: nfsu2.PROFILE, BO2: 'bo2', BO1: 'bo1', D2R: D2R,
                        fable3.ADAPTER: fable3.ADAPTER, element.ADAPTER: element.ADAPTER,
                        dying.ADAPTER: dying.ADAPTER}


def private_lan_enabled(profile,count):
    if profile and fh2.online(profile):return False
    if not profile or count not in (2,3,4):return False
    section=PRIVATE_LAN_PROFILES.get(profile.get('adapter'))
    if section is None:return False
    return profile.get(section,{}).get('private_lan',True) is True


def profile_path(base, rom):
    digest = hashlib.sha256(os.fsencode(rom)).hexdigest()[:16]
    return base / "profiles" / f"{digest}.json"


def defaults(rom):
    data = dict(version=1, rom=str(rom), players="auto", split="horizontal",
                input="auto", configure_before_launch=False, keyboard_player=True, **lan.DEFAULTS)
    if matches_bl2(rom):
        data.update(adapter=BL2, **{BL2: willow_defaults()})
    elif matches_goty(rom):
        data.update(adapter=GOTY, **{GOTY: willow_defaults(GOTY)})
    from partydeck_sm64coopdx import matches as matches_sm64, defaults as sm64_defaults
    if matches_sm64(rom):
        data.update(adapter='sm64coopdx',sm64coopdx=sm64_defaults())
    from partydeck_l4d2 import matches as matches_l4d2, defaults as l4d2_defaults
    if matches_l4d2(rom):
        data.update(adapter='l4d2-goldberg',l4d2=l4d2_defaults())
    from partydeck_nfsmw import matches as matches_mw, defaults as mw_defaults
    if matches_mw(rom):
        data.update(adapter='nfsmw-lan',nfsmw=mw_defaults())
    if nfsu2.matches(rom):
        data.update(adapter=nfsu2.ADAPTER, **{nfsu2.PROFILE: nfsu2.defaults()})
    from partydeck_hkmultiplayer import matches as matches_multi, defaults as multi_defaults
    if matches_multi(rom):
        data.update(adapter="hollowknight-hkmultiplayer",hkmultiplayer=multi_defaults())
    from partydeck_celestenet import ADAPTER as celestenet, matches as matches_celeste, defaults as celeste_defaults
    if matches_celeste(rom):
        data.update(adapter=celestenet, celestenet=celeste_defaults())
    if matches_dst(rom):
        data.update(adapter=DST, dst=dst_defaults())
    if dying.matches(rom):
        data.update(adapter=dying.ADAPTER, **{dying.ADAPTER: dying.DEFAULTS.copy()})
    if fh2.matches(rom):
        data.update(adapter=fh2.ADAPTER, keyboard_player=False, fh2=fh2.defaults())
    if element.matches(rom):
        data.update(adapter=element.ADAPTER, keyboard_player=False, **{element.ADAPTER: element.defaults()})
    if bo3.matches(rom):
        data.update(adapter=bo3.ADAPTER, keyboard_player=False, bo3=bo3.defaults())
    elif matches_bo1(rom):
        data.update(adapter=BO1, bo1=bo2_defaults(rom, BO1))
    elif matches_bo2(rom):
        data.update(adapter=BO2, bo2=bo2_defaults(rom))
    if matches_d2r(rom):
        data.update(adapter=D2R, **{D2R: d2r_defaults()})
    if matches_story_coop(rom):
        data.update(adapter=STORY_COOP, **{STORY_COOP: story_defaults()})
    if fable3.matches(rom):
        data.update(adapter=fable3.ADAPTER, players='2', **{fable3.ADAPTER: fable3.DEFAULTS.copy()})
    return data


def validate(data, rom, *, editing=False):
    if (not isinstance(data, dict) or data.get("version") != 1
            or data.get("rom") != str(rom)
            or data.get("players") not in ("auto", "1", "2", "3", "4")
            or data.get("split") not in ("horizontal", "vertical")
            or data.get("input") not in ("auto", "clavier-j1", "clavier-j2")
            or type(data.get("configure_before_launch")) is not bool):
        raise ValueError(tr('Profil Windows Party invalide pour {p0}', p0=rom))
    if type(data.get("keyboard_player", True)) is not bool:
        raise ValueError(tr("Option clavier comme joueur invalide."))
    # A previous test stored this option per game. It now belongs to storage.json.
    data.pop('keep_latest_runner', None)
    data.pop('gpu', None)  # Rendering now always follows desktop.json.
    lan.validate(data, editing=editing)
    if data.get('adapter') in ('soh-anchor', 'hollowknight-hkmp'):
        data['adapter'] = 'standard'
    adapter = data.get("adapter", "standard")
    if adapter not in ("standard", BL2, GOTY, "sm64coopdx", "l4d2-goldberg", "nfsmw-lan", nfsu2.ADAPTER, "hollowknight-hkmultiplayer", "celestenet", DST, BO1, BO2, bo3.ADAPTER, STORY_COOP, D2R, fable3.ADAPTER, dying.ADAPTER, element.ADAPTER, fh2.ADAPTER):
        raise ValueError(tr("Adaptateur Windows Party inconnu."))
    if adapter == fable3.ADAPTER:
        settings = data.setdefault(adapter, {})
        if not isinstance(settings, dict):
            raise ValueError(tr('Profil Windows Party invalide pour {p0}', p0=rom))
        for key, default in fable3.DEFAULTS.items():
            value = settings.setdefault(key, default)
            if type(value) is not type(default) or (key in fable3.CHOICES and value not in fable3.CHOICES[key]):
                raise ValueError(tr('Profil Windows Party invalide pour {p0}', p0=rom))
    if adapter in (BL2, GOTY):
        data[adapter] = validate_willow(data.get(adapter), adapter)
    if data.get('adapter') == 'sm64coopdx':
        from partydeck_sm64coopdx import validate as validate_sm64
        data['sm64coopdx'] = validate_sm64(data.get('sm64coopdx'))
    if data.get('adapter') == 'l4d2-goldberg':
        from partydeck_l4d2 import validate as validate_l4d2
        data['l4d2'] = validate_l4d2(data.get('l4d2'))
    if data.get('adapter') == 'nfsmw-lan':
        from partydeck_nfsmw import validate as validate_mw
        data['nfsmw']=validate_mw(data.get('nfsmw'))
    if data.get('adapter') == nfsu2.ADAPTER:
        data[nfsu2.PROFILE] = nfsu2.validate(data.get(nfsu2.PROFILE, nfsu2.defaults()))
    if data.get('adapter') == 'hollowknight-hkmultiplayer':
        from partydeck_hkmultiplayer import validate as validate_multi
        data['hkmultiplayer']=validate_multi(data.get('hkmultiplayer'))
    if data.get('adapter') == 'celestenet':
        from partydeck_celestenet import validate as validate_celeste
        data['celestenet'] = validate_celeste(data.get('celestenet'))
    if data.get('adapter') == DST:
        data['dst'] = validate_dst(data.get('dst'))
    if adapter == dying.ADAPTER:
        data[adapter] = dying.validate(data.get(adapter))
    if adapter == fh2.ADAPTER:
        data[adapter] = fh2.validate(data.get(adapter))
    if adapter == element.ADAPTER:
        data[adapter] = element.validate(data.get(adapter))
    if adapter == bo3.ADAPTER:
        data.update(keyboard_player=False, input='auto', bo3=bo3.validate(data.get('bo3')))
    if data.get('adapter') == BO1:
        data['bo1'] = validate_bo2(data.get('bo1', bo2_defaults(rom, BO1)), BO1)
    if data.get('adapter') == BO2:
        data['bo2'] = validate_bo2(data.get('bo2', bo2_defaults(rom)))
    if data.get('adapter') == D2R:
        data[D2R] = validate_d2r(data.get(D2R))
    if data.get('adapter') == STORY_COOP:
        data[STORY_COOP] = validate_story(data.get(STORY_COOP))
    lan.expand_roster(data)
    return data


def stored_profile(base, rom):
    path = profile_path(base, rom)
    if path.is_symlink():
        raise ValueError(tr('Le profil est un lien symbolique : {p0}', p0=path))
    return validate(json.loads(path.read_text()), rom)


def session_overrides(rom, profile, global_code, *, editing=False):
    selected = es.overrides(rom, profile)
    # Prepare the hidden field for switching to LAN inside the editor. Do
    # not apply it to a Split launch or override explicit ES discovery.
    if global_code and (editing or selected.get('play_mode', profile['play_mode']) == 'lan'):
        selected.setdefault('lan_pairing', 'code')
    return selected


def read_profile(base, rom):
    """Resolve the same session for direct launches and each player's Wine hooks."""
    data = stored_profile(base, rom)
    code = lan.global_code(base)
    selected = session_overrides(rom, data, code)
    data.update(selected)
    invitation = fh2.online_invitation(data, profile_path(base, rom).stem)
    if data.get('adapter') == bo3.ADAPTER:
        from partydeck_bo3_online import request
        invitation = request(profile_path(base, rom).stem)
        if invitation:
            data.update(play_mode='online', players='1', input='auto')
    if not selected and not invitation:
        return data
    return validate(lan.with_global_code(data, code), rom)


def checked_online_name(text):
    """A blank preference follows the local game's P1 name."""
    name = text.strip()
    if name and not re.fullmatch(r'[\w .]{1,15}', name):
        raise ValueError(tr('Pseudo invalide. Utilisez 15 caractères maximum, lettres, chiffres, espaces, points ou tirets bas.'))
    return name


def online_name(base):
    path = Path(base) / 'online-name'
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 64:
            return ''
        return checked_online_name(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return ''


def save_online_name(base, text):
    name = checked_online_name(text)
    atomic_write(Path(base) / 'online-name', name, mode=0o600)
    return name


def atomic_write(path, text, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError(tr('Le fichier est un lien symbolique : {p0}', p0=path))
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=".partydeck-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
            temporary.chmod(mode)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def save_profile(base, rom, data):
    validate(data, rom)
    atomic_write(profile_path(base, rom), json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def prepare_profile(base, rom, count, split, input_mode):
    path = profile_path(base, rom)
    data = stored_profile(base, rom) if path.exists() or path.is_symlink() else defaults(rom)
    data.update(players=count, split=split, input=input_mode)
    save_profile(base, rom, data)
    return data


def managed_entry(base, rom, roms):
    entry = roms/party_entry_name(rom)
    if entry.is_symlink():
        raise ValueError(tr('Le lanceur est un lien utilisateur ; retrait refusé.'))
    if entry.exists():
        lines = entry.read_text().splitlines()
        command = shlex.split(lines[2]) if len(lines) == 3 else []
        expected = ['exec',str(base/'windows-party'),'profil',str(rom)]
        legacy = len(command)==7 and command[:4] == ['exec',str(base/'windows-party'),'party',str(rom)]
        if len(lines)!=3 or lines[1]!=MARKER or (command!=expected and not legacy):
            raise ValueError(tr('Le lanceur a été personnalisé ; retrait automatique refusé.'))
    return entry


def relink_profile(base, old, rom, roms=None):
    from partydeck_catalog import is_rom
    from partydeck_storage import maintenance_lock, ensure_idle

    if old.exists() or not is_rom(rom) or any(char in str(rom.resolve()) for char in ',:\\\n\r'):
        raise ValueError(tr('Choisissez un remplacement valide pour le jeu introuvable.'))
    roms = PARTY_ROMS if roms is None else roms
    with maintenance_lock(base):
        ensure_idle(base)
        old_entry = managed_entry(base, old, roms)
        entry = managed_entry(base, rom, roms)
        old_profile = profile_path(base, old)
        profile = profile_path(base, rom)
        data = stored_profile(base, old) if old_profile.exists() or old_profile.is_symlink() else defaults(old)
        if profile.exists() or profile.is_symlink():
            stored_profile(base, rom)
        data['rom'] = str(rom)
        validate(data, rom)
        previous = {path: path.read_text() if path.exists() else None
                    for path in (profile, entry, old_entry)}
        try:
            save_profile(base, rom, data)
            atomic_write(entry, f'#!/bin/bash\n{MARKER}\nexec ' +
                         shlex.join([str(base/'windows-party'), 'profil', str(rom)]) + '\n', 0o755)
            old_entry.unlink(missing_ok=True)
            old_profile.unlink(missing_ok=True)
        except OSError:
            for path, before in previous.items():
                if before is None:
                    path.unlink(missing_ok=True)
                else:
                    atomic_write(path, before, 0o755 if path.suffix == '.sh' else 0o600)
            raise
    inherit_scrapes([(rom, entry)], roms)


def remove_profile(base, rom, roms=None):
    """Remove only our generated launcher and its settings; never ROM/save data."""
    roms = PARTY_ROMS if roms is None else roms
    with (base/'session.lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(tr('Attendez la fin de la session ou de l’installation avant de retirer ce jeu.')) from None
        path = profile_path(base,rom)
        if path.exists() or path.is_symlink():
            stored_profile(base,rom)
        entry = managed_entry(base, rom, roms)
        previous = entry.read_text() if entry.exists() else None
        entry.unlink(missing_ok=True)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            if previous is not None:
                atomic_write(entry,previous,0o755)
            raise


# Metadata is shared by reference; local play history and user flags stay local.
SCRAPE_FIELDS = MEDIA_FIELDS | {'name','desc','rating','releasedate','developer',
    'publisher','genre','genres','family','players','lang','region','arcadesystemname'}


def absolute_path(value, folder):
    return Path(os.path.abspath(folder/Path(value).expanduser()))


def source_scrape(rom, cache):
    """Match exact paths first, then a unique symlink alias; never guess titles."""
    rom=Path(os.path.abspath(rom))
    windows=Path('/userdata/roms/windows')
    for folder in rom.parents:
        path=folder/'gamelist.xml'
        try:
            info = path.stat()
            signature = (info.st_ino, info.st_size, info.st_mtime_ns)
        except FileNotFoundError:
            signature = None
        if path not in cache or cache[path][0] != signature:
            entries = {}
            if signature is not None and path.is_file():
                root=ET.parse(path).getroot()
                if root.tag!='gameList':raise ValueError(str(path))
                for game in root.findall('game'):
                    value = game.findtext('path')
                    if value:
                        entries.setdefault(absolute_path(value, folder), []).append(game)
            cache[path] = (signature, entries, None)
        _, entries, aliases = cache[path]
        matches = entries.get(rom, ())
        if not matches and entries:
            if aliases is None:
                aliases = {}
                for target, games in entries.items():
                    try:
                        resolved = target.resolve()
                    except (OSError, RuntimeError):
                        continue
                    aliases.setdefault(resolved, []).extend(games)
                cache[path] = (signature, entries, aliases)
            matches = aliases.get(rom.resolve(), ())
        if len(matches)==1:return folder,matches[0]
        if len(matches)>1:return None
        if folder==windows:break
    return None


def launcher_media(base, stem):
    """Keep the 3D thumbnail and flat box art independent of game scraper settings."""
    assets = base / 'assets'
    folder = assets / 'launchers'
    return {
        'thumbnail': folder / f'{stem}-box3d.png',
        'boxart': folder / f'{stem}-box2d.jpg',
        'image': folder / f'{stem}-image.png',
        'fanart': folder / f'{stem}-fanart.jpg',
        'marquee': assets / 'windows-party.png' if stem == 'configurator' else folder / 'online-marquee.png',
    }


def add_launcher_metadata(root, entry, media):
    """Fill missing fields, preserving custom scrapes and local ES state."""
    folder = entry.parent
    matches = [game for game in root.findall('game') if game.findtext('path')
               and absolute_path(game.findtext('path'), folder) == entry.absolute()]
    if len(matches) > 1:
        return None
    game = matches[0] if matches else ET.SubElement(root, 'game')
    if not matches:
        ET.SubElement(game, 'path').text = './' + entry.name
    update = ET.Element('game')
    ET.SubElement(update, 'path').text = game.findtext('path')
    boxes = {media['thumbnail'], media['boxart']}
    description = MENU_DESCRIPTIONS[MENUS[entry.name][1]]
    fields = {**media, 'desc': tr(description), **MENU_CREDITS}
    for field, target in fields.items():
        existing = game.find(field)
        value = (existing.text or '').strip() if existing is not None else ''
        if value == str(target):
            continue
        if value and field in ('thumbnail', 'boxart'):
            # Migrate the old reversed pair, never a custom cover.
            current = absolute_path(value, folder)
            if current == target or current not in boxes:
                continue
        elif value and (field != 'desc' or value not in (description, EN[description])):
            # Only the bundled description follows language changes.
            continue
        if existing is None:
            existing = ET.SubElement(game, field)
        existing.text = str(target)
        ET.SubElement(update, field).text = existing.text
    if len(update) == 1:
        return None
    if not game.findtext('name'):
        name = game.find('name')
        if name is None:
            name = ET.SubElement(game, 'name')
        name.text = entry.stem
    ET.SubElement(update, 'name').text = game.findtext('name')
    return update


def sync_scrapes(pairs, roms, menus=()):
    """Update only generated entries, atomically, including live ES when available."""
    pairs=list(pairs)
    if not pairs and not menus:return 0
    roms.mkdir(parents=True,exist_ok=True)
    path=roms/'gamelist.xml'
    if path.is_symlink():raise ValueError(str(path))
    with (roms/'.partydeck-metadata.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        before=path.read_bytes() if path.exists() else None
        root=ET.fromstring(before) if before is not None else ET.Element('gameList')
        if root.tag!='gameList':raise ValueError(str(path))
        cache={};changed=[]
        for original,entry in pairs:
            if entry.parent.absolute()!=roms.absolute() or entry.is_symlink():continue
            found=source_scrape(original,cache)
            if found is None:continue
            folder,source=found
            matches=[g for g in root.findall('game')
                     if g.findtext('path') and absolute_path(g.findtext('path'),roms)==entry.absolute()]
            if len(matches)>1:continue
            game=matches[0] if matches else ET.Element('game')
            previous=ET.tostring(game)
            if not matches:
                ET.SubElement(game,'path').text='./'+entry.name
                root.append(game)
            # Keep Party flags, counts, last played, per-entry emulator settings,
            # and any unknown/custom metadata. Never copy the Windows ROM path.
            for field in SCRAPE_FIELDS:
                value=source.find(field)
                if value is None or not value.text or not value.text.strip():continue
                value=copy.deepcopy(value)
                if field in MEDIA_FIELDS:
                    text=value.text.strip()
                    if not (text.startswith(':') or '://' in text):
                        value.text=str(absolute_path(text,folder))
                for old in list(game.findall(field)):game.remove(old)
                game.append(value)
            # Ignore child ordering when checking for an actual metadata change.
            def contents(node):
                children=copy.deepcopy(list(node))
                for child in children:
                    for part in child.iter():part.tail=None
                return sorted(ET.tostring(child) for child in children)
            if contents(ET.fromstring(previous))!=contents(game):changed.append(game)
        for entry, media in menus:
            update = add_launcher_metadata(root, entry, media)
            if update is not None:
                changed.append(update)
        if not changed:return 0
        backup=roms/'gamelist.xml.partydeck-before'
        if before is not None and not backup.exists():
            if backup.is_symlink():raise ValueError(str(backup))
            atomic_write(backup,before.decode('utf-8'))
        partial=ET.Element('gameList')
        for game in changed:
            node=copy.deepcopy(game)
            # ES merges known fields. Omit volatile local state so its current
            # in-memory counts/favorites win over an older on-disk snapshot.
            for field in ('playcount','lastplayed','gametime','favorite','hidden',
                          'kidgame','completed','emulator','core','ratio'):
                for old in list(node.findall(field)):node.remove(old)
            partial.append(node)
        # ES's native import updates its in-memory metadata and saves it, avoiding
        # stale metadata being written back at exit. No reload during gameplay.
        if roms.absolute()==PARTY_ROMS:
            request=Request('http://127.0.0.1:1234/addgames/windows-party',
                data=ET.tostring(partial,encoding='utf-8'),
                headers={'Content-Type':'application/xml'},method='POST')
            try:
                with urlopen(request,timeout=2) as response:
                    live=response.status in (200,201)
                if live:return len(changed)
            except (OSError,URLError):pass
        ET.indent(root,space='  ')
        atomic_write(path,ET.tostring(root,encoding='unicode')+'\n',0o644)
        return len(changed)


def inherit_scrapes(pairs, roms, menus=()):
    """Missing/bad source metadata must never block adding or launching a game."""
    try:
        count=sync_scrapes(pairs,roms,menus)
        if count:print(tr('Scraps Windows repris pour {p0} jeu(x), sans copier les médias.',p0=count),flush=True)
        return count
    except (OSError,ValueError,ET.ParseError) as error:
        print(tr('Reprise des scraps différée : {p0}',p0=error),file=sys.stderr)
        return 0


def sync_library_scrapes(base, roms=PARTY_ROMS):
    pairs=[]
    menus=[]
    for entry in sorted(roms.glob('*.sh')):
        if entry.is_symlink():continue
        lines=entry.read_text().splitlines()
        if len(lines)!=3 or lines[1] not in (MARKER, MENU_MARKER):continue
        try:command=shlex.split(lines[2])
        except ValueError:continue
        if lines[1] == MENU_MARKER:
            if entry.name in MENUS:
                action, stem = MENUS[entry.name]
                if command == ['exec',str(base/'windows-party'),action]:
                    media = launcher_media(base, stem)
                    if all(asset.is_file() for asset in media.values()):
                        menus.append((entry, media))
            continue
        if len(command)==4 and command[:3]==['exec',str(base/'windows-party'),'profil']:
            pairs.append((Path(command[3]),entry))
    return inherit_scrapes(pairs,roms,menus)


ES_RUNNER_MARKER = 'Options ES gérées par Windows Party'


def install_runner_editor(config_dir):
    """Add native Wine settings, scoped to the sh/windows-party system."""
    path=config_dir/'es_features_windows-party.cfg'
    if path.is_symlink() or (path.exists() and ES_RUNNER_MARKER not in path.read_text()):
        raise ValueError(tr('Configuration ES Windows Party personnalisée ; fichier conservé : {p0}',p0=path))
    root=ET.Element('features');root.append(ET.Comment(' '+ES_RUNNER_MARKER+' '))
    emulator=ET.SubElement(root,'emulator',name='sh')
    systems=ET.SubElement(emulator,'systems')
    system=ET.SubElement(systems,'system',name='windows-party')
    ET.SubElement(system,'feature',name=tr('RUNNER WINE'),value='wine-runner',preset='runners',
        description=tr('Runner propre à Windows Party. Auto : utiliser le runner du jeu Windows d’origine.'))
    feature=ET.SubElement(system,'feature',name=tr('ACTIVER HIDRAW'),value='enable_hidraw',
        description=tr('Accès HID brut de la manette attribuée au joueur. Auto : reprendre le réglage du jeu Windows d’origine.'))
    ET.SubElement(feature,'choice',name=tr('Désactivé'),value='0')
    ET.SubElement(feature,'choice',name=tr('Activé'),value='1')
    feature=ET.SubElement(system,'feature',name='MangoHud',value='mangohud',
        description=tr('Afficher MangoHud dans chaque instance. Auto : conserver le réglage Windows/toolbox.'))
    ET.SubElement(feature,'choice',name=tr('Désactivé'),value='0')
    ET.SubElement(feature,'choice',name=tr('Activé'),value='1')
    feature=ET.SubElement(system,'feature',name=tr('Profil MangoHud'),value='mangohud_profile',
        description=tr('Standard par défaut lorsque MangoHud est activé dans Windows Party.'))
    for value,label in (('default','Standard'),('minimal','Minimal'),('detailed','Détaillé')):
        ET.SubElement(feature,'choice',name=tr(label),value=value)
    es.install(system)
    ET.indent(root,space='  ')
    atomic_write(path,ET.tostring(root,encoding='unicode')+'\n',0o644)
    return path


def party_entry_name(rom):
    digest=hashlib.sha256(os.fsencode(rom)).hexdigest()[:10]
    return f'{rom.stem[:90]} [{digest}].sh'


def selected_party_runner(rom):
    binary=shutil.which('batocera-settings-get')
    if binary is None:return None
    # Match FileData::getConfigurationName(), including its filename cleanup.
    name=party_entry_name(rom).replace('=','').replace('#','')
    for key in (f'windows-party["{name}"].wine-runner','windows-party.wine-runner'):
        result=subprocess.run([binary,key],capture_output=True,text=True,check=False)
        if result.returncode!=0 or not isinstance(result.stdout,str):continue
        value=result.stdout.strip()
        if not value or value=='auto':continue
        if len(value)>512 or any(c in value for c in '\r\n\0'):
            raise ValueError(tr('Runner Windows Party invalide.'))
        return value
    return None


def selected_party_hidraw(rom):
    return selected_party_switch(rom,'enable_hidraw')


def selected_party_switch(rom,key):
    if key not in ('enable_hidraw','mangohud'):raise ValueError('Unsupported Windows Party switch')
    binary=shutil.which('batocera-settings-get')
    if binary is None:return None
    name=party_entry_name(rom).replace('=','').replace('#','')
    for setting in (f'windows-party["{name}"].{key}',f'windows-party.{key}'):
        result=subprocess.run([binary,setting],capture_output=True,text=True,check=False)
        if result.returncode!=0 or not isinstance(result.stdout,str):continue
        value=result.stdout.strip()
        if not value or value=='auto':continue
        if value not in ('0','1'):
            raise ValueError(tr('Réglage Windows Party invalide : {p0}',p0=key))
        return value
    return None


def instrument_runner(source, runner, hidraw=None):
    pattern=re.compile(r'(?m)^get_setting\(\) \{[ \t]*$')
    if len(pattern.findall(source))!=1:
        raise RuntimeError(tr('Lanceur Wine non reconnu ; sélection du runner Windows Party refusée.'))
    override='\n'
    if runner is not None:
        override+='    if [[ "${1:-}" == wine-runner || "${1:-}" == core ]]; then\n'
        override+="        printf '%s\\n' "+shlex.quote(runner)+'; return 0\n    fi\n'
    if hidraw is not None:
        # An empty setting explicitly restores Batocera's runner-dependent default.
        if hidraw not in ('','0','1'):raise ValueError(tr('Réglage HIDRAW Windows Party invalide.'))
        override+='    if [[ "${1:-}" == enable_hidraw ]]; then\n'
        override+="        printf '%s\\n' "+shlex.quote(hidraw)+'; return 0\n    fi\n'
    return pattern.sub(lambda m:m[0]+override,source)


def track_squashfs_runner(source):
    """Report the actual archive upper only after the launch and native wait succeed."""
    block = re.compile(r'(?ms)(^play_squashfs\(\) \{\s*\n.*?)(^[ \t]*waitWineServer 0[ \t]*\n)(^\})')
    launch = '    if [[ -n "${WINE_LANG}" ]]; then\n'

    def replace(match):
        start = match[1].replace(launch,
            '    if [[ "${WINE_VERSION}" != *-UMU && -n "${PARTYDECK_EXIT_STATE:-}" ]]; then\n'
            '        printf "%s\\n" "$WINESERVER" "$WINEPOINT" "${LD_LIBRARY_PATH:-}" > "${PARTYDECK_EXIT_STATE%.json}.native"\n'
            '    fi\n' + launch, 1)
        return start + (
            '    local partydeck_launch_status=$?\n'
            '    waitWineServer 0 || return $?\n'
            '    if [[ "$partydeck_launch_status" == 0 && -n "${PARTYDECK_EXIT_STATE:-}" ]]; then\n'
            '        printf "%s\\n" "$SAVEPOINT" > "${PARTYDECK_EXIT_STATE%.json}.runner"\n'
            '    fi\n'
            '    return 0\n'
        ) + match[3]
    return block.subn(replace, source)


def install_party_runner_hook(rom, player, *, track_runner=False, mono_cache=None, forced_runner=None):
    runner=forced_runner or selected_party_runner(rom)
    hidraw=selected_party_hidraw(rom)
    if runner is None and hidraw is None and not track_runner and mono_cache is None:return
    binary=shutil.which('batocera-wine')
    if binary is None:raise RuntimeError(tr('batocera-wine introuvable.'))
    binary=Path(binary).resolve()
    replacement=player/'batocera-wine-party-runner'
    source = binary.read_text()
    original_source = source
    if runner is not None or hidraw is not None:
        source = instrument_runner(source,runner,hidraw)
    if track_runner:
        tracked, count = track_squashfs_runner(source)
        if count != 1:
            print('Windows Party: native runner tracking unavailable.', flush=True)
        else:
            source = tracked
    if mono_cache is not None:
        from partydeck_mono import instrument_boot
        boot = instrument_boot(source, mono_cache)
        if boot == source:
            print('Windows Party: Wine boot hook for Mono unavailable.', flush=True)
        source = boot
    if source == original_source:
        return
    atomic_write(replacement,source,0o755)
    subprocess.run(['bash','-n',str(replacement)],check=True)
    subprocess.run(['mount','--bind',str(replacement),str(binary)],check=True)
    if runner is not None:print(tr('Windows Party : runner dédié {p0}.',p0=runner),flush=True)
    if hidraw is not None:print(tr('Windows Party : HIDRAW={p0}.',p0=hidraw),flush=True)


def yad(arguments):
    binary = shutil.which("yad")
    if binary is None:
        raise RuntimeError(tr("Yad est requis pour l'éditeur graphique. Les profils JSON restent modifiables dans le dossier profiles."))
    return subprocess.run([binary, "--title=Windows Party", "--center", "--on-top",
                           *arguments], text=True, stdout=subprocess.PIPE)


def edit_profile(base, rom):
    if os.environ.get("PARTYDECK_UI") == "legacy":
        return edit_profile_legacy(base, rom)
    from partydeck_couch import configure as couch_configure
    return couch_configure(base, rom, single=True)


def edit_profile_legacy(base, rom):
    if shutil.which("batocera-mouse"):
        subprocess.run(["batocera-mouse", "show"], check=False)
    path = profile_path(base, rom)
    stored = stored_profile(base, rom) if path.exists() or path.is_symlink() else defaults(rom)
    data = stored | es.overrides(rom, stored)
    def choices(key, values):
        return "!".join(choice_label(key,v) for v in [data[key], *(v for v in values if v != data[key])])
    result = yad(["--form", "--width=620", "--separator=\x1f",
                  "--text=" + html.escape(rom.name),
                  tr("--field=Joueurs:CB"), choices("players", ["auto", "1", "2", "3", "4"]),
                  tr("--field=Disposition:CB"), choices("split", ["horizontal", "vertical"]),
                  tr("--field=Entrées:CB"), choices("input", ["auto", "clavier-j1", "clavier-j2"]),
                  tr("--field=Afficher ces réglages avant chaque lancement:CHK"),
                  str(data["configure_before_launch"]).upper(),
                  tr("--button=Annuler:1"), tr("--button=Enregistrer:0")])
    if result.returncode in {1, 252}:
        return False
    if result.returncode != 0:
        raise RuntimeError(tr("Impossible d'ouvrir l'éditeur Yad (code {p0}).", p0=result.returncode))
    fields = result.stdout.rstrip("\n").split("\x1f")
    if len(fields) == 5 and not fields[-1]:
        fields.pop()
    if len(fields) != 4 or fields[3].upper() not in {"TRUE", "FALSE"}:
        raise ValueError(tr("Réponse de l'éditeur Windows Party invalide."))
    for index,(key,raw) in enumerate((('players',['auto','1','2','3','4']),('split',['horizontal','vertical']),
                                      ('input',['auto','clavier-j1','clavier-j2']))):
        fields[index] = {choice_label(key,v):v for v in raw}.get(fields[index],fields[index])
    edited = dict(players=fields[0], split=fields[1], input=fields[2],
                  configure_before_launch=fields[3].upper() == "TRUE")
    changes = {key: value for key, value in edited.items() if value != data[key]}
    previous = path.read_text() if path.exists() else None
    save_profile(base, rom, stored | changes)
    try:
        es.write(changes, rom)
    except (OSError, ValueError):
        if previous is None:
            path.unlink(missing_ok=True)
        else:
            atomic_write(path, previous)
        raise
    return True


def launch_profile(base, rom):
    from partydeck_catalog import is_rom

    if not is_rom(rom):
        from partydeck_couch import configure as couch_configure
        replacement = couch_configure(base, rom, single=True)
        if not isinstance(replacement, Path):
            return 0
        rom = replacement
    path = profile_path(base, rom)
    missing = not path.exists()
    data = defaults(rom) if missing else read_profile(base, rom)
    # The ES game entry opens the game's own tab. Online launches 'party'
    # directly after a choice so this routing cannot reopen the directory.
    if data.get('play_mode') == 'online':
        from partydeck_online import launch
        return launch(base, rom=rom)
    if missing or data["configure_before_launch"]:
        if not edit_profile(base, rom):
            return 0
        data = read_profile(base, rom)
        if data.get('adapter') == bo3.ADAPTER and data.get('play_mode') == 'online':
            from partydeck_online import launch
            return launch(base, rom=rom)
    command = [str(base / "windows-party"), "party", str(rom),
               data["players"], data["split"], data["input"]]
    os.execv(command[0], command)


def install_menu(base, roms=PARTY_ROMS):
    # Upgrade only the exact command format produced by the previous installer.
    # JSON data already edited by the user takes priority on reinstall.
    for entry in sorted(roms.glob("*.sh")):
        if entry.is_symlink():
            continue
        lines = entry.read_text().splitlines()
        if len(lines) != 3 or lines[1] != MARKER or not lines[2].startswith("exec "):
            continue
        command = shlex.split(lines[2])
        if len(command) != 7 or command[:3] != ["exec", str(base / "windows-party"), "party"]:
            continue
        rom = Path(command[3])
        path = profile_path(base, rom)
        if not path.exists() and not path.is_symlink():
            prepare_profile(base, rom, *command[4:])
        else:
            stored_profile(base, rom)
        atomic_write(entry, f"#!/bin/bash\n{MARKER}\nexec " +
                     shlex.join([str(base / "windows-party"), "profil", str(rom)]) + "\n", 0o755)
    for name, (mode, _) in MENUS.items():
        menu = roms / name
        if menu.is_symlink() or (menu.exists() and MENU_MARKER not in menu.read_text().splitlines()[:2]):
            raise ValueError(tr('Une entrée utilisateur existe déjà : {p0}', p0=menu))
        atomic_write(menu, f"#!/bin/bash\n{MENU_MARKER}\nexec " +
                     shlex.join([str(base / "windows-party"), mode]) + "\n", 0o755)
    sync_library_scrapes(base,roms)


def choose_rom():
    kind = yad([tr("--text=Choisissez le format du jeu Windows."),
                tr("--button=Annuler:1"), tr("--button=Dossier .wine ou .pc:2"),
                tr("--button=Archive .wsquashfs:0")])
    if kind.returncode in {1, 252}:
        return None
    if kind.returncode not in {0, 2}:
        raise RuntimeError(tr("Le sélecteur de format n'a pas pu s'ouvrir."))
    options = ["--file-selection", "--filename=/userdata/roms/windows/"]
    if kind.returncode == 2:
        options.append("--directory")
    else:
        options.append(tr("--file-filter=Jeux Wine | *.wsquashfs *.WSQUASHFS"))
    result = yad(options)
    if result.returncode in {1, 252}:
        return None
    if result.returncode:
        raise RuntimeError(tr("Le sélecteur de jeu n'a pas pu s'ouvrir."))
    rom = Path(result.stdout.rstrip("\n")).absolute()
    if (rom.suffix.lower() not in ROM_TYPES or not rom.exists()
            or (rom.suffix.lower() == ".wsquashfs") != rom.is_file()):
        raise ValueError(tr("Choisissez une archive .wsquashfs ou un dossier .wine ou .pc."))
    return rom


def configure(base, rom=None):
    if os.environ.get("PARTYDECK_UI") != "legacy":
        from partydeck_couch import configure as couch_configure
        couch_configure(base, rom)
        return 0
    sync_library_scrapes(base)
    return configure_legacy(base, rom)


def configure_legacy(base, rom=None):
    if shutil.which("batocera-mouse"):
        subprocess.run(["batocera-mouse", "show"], check=False)
    while True:
        if rom is None:
            rows = []
            for path in sorted((base / "profiles").glob("*.json")):
                data = json.loads(path.read_text())
                source = Path(data["rom"])
                validate(data, source)
                rows.extend([str(source), source.stem])
            result = yad(["--list", "--width=760", "--height=440", "--separator=\x1f",
                          "--column=ROM", tr("--column=Jeu"), "--hide-column=1", "--print-column=1",
                          tr("--button=Fermer:1"), tr("--button=Ajouter un jeu:2"), tr("--button=Configurer:0"),
                          *rows])
            if result.returncode in {1, 252}:
                return 0
            if result.returncode == 2:
                selected = choose_rom()
            elif result.returncode == 0:
                value = result.stdout.rstrip("\n").removesuffix("\x1f")
                selected = Path(value) if value else None
            else:
                raise RuntimeError(tr("Le gestionnaire Windows Party n'a pas pu s'ouvrir."))
        else:
            selected = rom
        if selected is not None and edit_profile(base, selected):
            data = stored_profile(base, selected)
            subprocess.run([str(base / "windows-party"), "ajouter", str(selected),
                            data["players"], data["split"], data["input"]], check=True)
        if rom is not None:
            return 0


def main():
    mode, folder, *arguments = sys.argv[1:]
    base = Path(folder)
    if mode == "installer":
        install_menu(base)
        return 0
    if mode == "online":
        from partydeck_online import launch
        return launch(base)
    if mode in ("configurer", "profil"):
        from partydeck_theme import refresh_theme
        refresh_theme(base)
    rom = Path(arguments[0]).absolute() if arguments else None
    if mode == "configurer":
        return configure(base, rom)
    if mode == "profil" and rom is not None:
        return launch_profile(base, rom)
    raise ValueError(tr("Commande de profil Windows Party invalide."))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Windows Party : {error}", file=sys.stderr)
        if sys.argv[1:2] in (['profil'], ['online']):
            from partydeck_launch_error import show_launch_error
            show_launch_error(str(error))
        elif shutil.which("yad") and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            yad(["--error", "--text=" + html.escape(str(error))])
        raise SystemExit(1)
