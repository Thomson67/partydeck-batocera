"""Windows Party's controller-first configurator. Original Pygame implementation."""
from partydeck_i18n import tr, detect_language, set_language, get_language
from collections import OrderedDict
import copy
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import time
import tarfile
import zipfile
import xml.etree.ElementTree as ET

from partydeck_profiles import (defaults, stored_profile, save_profile, profile_path, session_overrides,
                               validate, remove_profile, relink_profile, atomic_write,
                               source_scrape, absolute_path, sync_library_scrapes, online_name, save_online_name)
from partydeck_anchor import VOLUME_FIELDS
from partydeck_catalog import COMMON, CommonGame, catalog_rows, is_rom, recipe_for, set_unlinked
from partydeck_borderlands2 import (BL2, BL2_HORIZONTAL_CHOICES, BL2_LANGUAGES, BL2_PORTRAIT_CHOICES, BL2_SPLIT_MODES, GOTY, GOTY_FOV, GOTY_WEAPON_OFFSETS, GOTY_HUD_SCALES, GOTY_LANGUAGES,
                                   TITLES as WILLOW_TITLES,
                                   defaults as willow_defaults, PRESETS, PRESET_LABELS)
from partydeck_bo2 import (ADAPTER as BO2, BO1, PROFILE_KEYS as BLACK_OPS_PROFILES, TITLES as BLACK_OPS_TITLES,
                           MODES as BO2_MODES, SELECTABLE_MODES, HORIZONTAL_RENDER, LANGUAGES as BO2_LANGUAGES,
                           T5_BOT_COUNTS, T5_TEAM_BOT_COUNTS, ZOMBIE_BOT_COUNTS, T5_FOV_CHOICES, T6_FOV_CHOICES, defaults as bo2_defaults)
from partydeck_d2rloader import (ADAPTER as D2R, LABEL as D2R_LABEL, DISPLAY_CHOICES as D2R_DISPLAY,
                                HUD_PROFILES as D2R_HUD_PROFILES, HUD_PRESETS as D2R_HUD_PRESETS, HUD_VALUES as D2R_HUD,
                                LANGUAGES as D2R_LANGUAGES, LANGUAGE_FIELDS as D2R_LANGUAGE_FIELDS,
                                TEXT_SCALES as D2R_TEXT_SCALES, ZOOM_STEPS as D2R_ZOOM_STEPS,
                                defaults as d2r_defaults, restore_display_defaults)
from partydeck_soh_hud import SCALES as STORY_HUD_SCALES, PRESETS as STORY_HUD_PRESETS, RECOMMENDED as STORY_HUD_SIZES
from partydeck_story_coop import (ADAPTER as STORY_COOP, CONSUMABLES as STORY_CONSUMABLES,
                                 LABEL as STORY_LABEL, SHARING_CHOICES as STORY_SHARING_CHOICES, MENU_SCALES,
                                 TIME_MODES as STORY_TIME_MODES,
                                 defaults as story_defaults,
                                 skin_choices as story_skin_choices)
from partydeck_story_skins import CATALOGUE as STORY_SKINS
from partydeck_soh_camera import CAMERA_AXES as STORY_CAMERA_AXES, DISTANCE_MODES, MAX_DISTANCE, MIN_DISTANCE
from partydeck_celestenet import (defaults as celeste_defaults, matches as matches_celeste, skin_choices,
                                  LANGUAGES as CELESTE_LANGUAGES)
from partydeck_nfsmw import (LANGUAGES as MW_LANGUAGES, PRESETS as MW_PRESETS,
                             ANTI_ALIASING as MW_AA, SESSIONS as MW_SESSIONS, defaults as mw_defaults)
import partydeck_fable3 as fable3
import partydeck_nfsu2 as nfsu2
from partydeck_hkmultiplayer import defaults as multi_defaults, HOST_CHOICES
from partydeck_l4d2 import (defaults as l4d2_defaults, matches as matches_l4d2,
                            FOV_AUTO as L4D2_FOV_AUTO, FOV_DEFAULTS as L4D2_FOV_DEFAULTS,
                            HUD_SCALES as L4D2_HUD_SCALES, FOV_CHOICES as L4D2_FOV, LANGUAGES as L4D2_LANGUAGES, CAMPAIGNS, DIFFICULTIES,
                            ARENAS, ARENA_MODES, MUTATIONS, SESSION_MODES, mode_maps,
                            launch_options as l4d2_launch_options)
from partydeck_sm64coopdx import (defaults as sm64_defaults, LANGUAGES as SM64_LANGUAGES,
                                  CHARACTERS as SM64_CHARACTERS, LANGUAGE_LABELS, DRAW_LABELS, BASE_VOLUMES as SM64_VOLUMES,
                                  VOLUME_FIELDS as SM64_VOLUME_FIELDS)
from partydeck_backup import Layout, default_dir, export_archive, restore_archive
from partydeck_storage import (settings as storage_settings, save_settings as save_storage_settings,
                               snapshot as storage_snapshot, clean as clean_storage, clean_game,
                               reset_l4d2_config, prepare_launch, human)

from partydeck_display import (settings as desktop_settings, save_settings as save_desktop_settings,
                               discover_gpus, gpu_choices, gpu_label,
                               discover_outputs, output_choices, output_label, PLAYER_OUTPUT_KEYS)
import partydeck_dying_light as dying
import partydeck_bo3 as bo3
import partydeck_lan as lan
import partydeck_es as es
import partydeck_element_td2 as element
import partydeck_fh2 as fh2
import partydeck_fh2_online as fh2_online
from partydeck_fh2_playit import Pairing, paired as playit_paired
from partydeck_element_td2_guide import Guide as ElementGuide
from partydeck_game_guide import GameGuide, mw_mode_label
from partydeck_dst import (ADAPTER as DST, LANGUAGES as DST_LANGUAGES, HUD_SIZES as DST_HUD_SIZES,
                           TEXT_SIZES as DST_TEXT_SIZES, CAMERA_DISTANCES as DST_CAMERA_DISTANCES,
                           defaults as dst_defaults)

TABS = ['Session', 'Réseau', 'Joueurs', 'Image & son', 'Gameplay']
BO1_TABS = ('Session', 'Options', 'Affichage', 'Bots')
D2R_RESTORE_DISPLAY = 'restore_d2r_display'
KEY_LABELS = {'ok':'Entrée', 'back':'Échap', 'guide':'F1', 'save':'F2', 'search':'F3', 'nickname':'F4',
              'add':'Inser', 'launch':'F5', 'online_guide':'F6', 'voice':'F7', 'filters':'F8', 'tabs':'PgUp/PgDn'}
STORAGE_OPTIONS = (
    ('auto_clean', 'Entretien automatique'),
    ('cache_mib', 'Caches cumulés (Mio)'),
    ('logs_mib', 'Journaux cumulés (Mio)'),
    ('reserve_mib', 'Espace libre avant lancement (Mio)'),
    ('diagnostic', 'Diagnostic Proton détaillé'),
    ('keep_latest_runner', 'Supprimer les bottles des anciens runners'),
)
STORAGE_ACTIONS = (('clean', 'NETTOYER'), ('purge', 'VIDER LES CACHES'), ('scan', 'ACTUALISER'))
STORAGE_GAME_ROW = len(STORAGE_OPTIONS) + len(STORAGE_ACTIONS)
DISPLAY_MENU = 'Écrans des joueurs'
DISPLAY_ROWS = ('Écran des jeux', *PLAYER_OUTPUT_KEYS, 'ACTUALISER LES ÉCRANS')
AUTO_UPDATE = 'Mise à jour automatique de PartyDeck'
GLOBAL_CODE = 'Code LAN global'
ONLINE_NAME = 'Pseudo en ligne'
VOICE_TITLE = 'PartyDeck Voice'
SESSION_ROWS = {title: key for key, title in es.GLOBAL.items()}
# Keep connection details and the adapter in the local game profile.
SESSION_OPTIONS = es.OPTIONS | {
    'lan_code': ('Code LAN commun', None),
    'lan_address': ('IPv4 de l’hôte (facultatif)', None),
    'adapter': ('Profil du jeu', ('standard', *(game.adapter for game in COMMON))),
}
DESKTOP_TITLES = (DISPLAY_MENU, 'GPU par défaut', ONLINE_NAME, VOICE_TITLE, *SESSION_ROWS, GLOBAL_CODE, AUTO_UPDATE, 'METTRE À JOUR PARTYDECK',
                  'METTRE À JOUR LE RUNTIME', 'Sauvegardes PartyDeck', 'DÉSINSTALLER WINDOWS PARTY')


def runtime_version(base):
    try:
        return (Path(base) / 'runtime-version').read_text(encoding='ascii').strip()
    except (OSError, UnicodeError):
        return ''


def update_installation(base, *, integration=False):
    def installed_version():
        if not integration:
            return runtime_version(base)
        try:
            return (base / 'install-source').read_text(encoding='ascii').splitlines()[1]
        except (OSError, UnicodeError, IndexError):
            return ''

    before = installed_version()
    logs = base / 'logs'
    logs.mkdir(parents=True, exist_ok=True)
    command = 'mettre-a-jour-batocera' if integration else 'mettre-a-jour'
    with tempfile.NamedTemporaryFile(prefix='update-', suffix='.log', dir=logs, delete=False) as log:
        status = subprocess.run([str(base / 'windows-party'), command],
                                stdout=log, stderr=subprocess.STDOUT).returncode
    if status:
        raise RuntimeError(tr('Mise à jour interrompue. Journal {p0}', p0=log.name))
    return installed_version() != before


def control_label(action, mode):
    if mode == 'keyboard':
        return tr(KEY_LABELS[action])
    if action == 'guide':
        return 'R3'
    if action == 'nickname':
        return 'L3'
    if action == 'filters':
        return control_label('search', mode)
    if action == 'online_guide':
        return 'R2' if mode == 'ps' else 'RT'
    if action == 'voice':
        return 'L2' if mode == 'ps' else 'LT'
    if action == 'tabs':
        return 'L1/R1' if mode == 'ps' else 'LB/RB'
    if action == 'launch':
        return 'OPTIONS' if mode == 'ps' else 'START'
    if action == 'add':
        return 'SHARE' if mode == 'ps' else 'SELECT'
    return ({'ok':tr('Croix'), 'back':tr('Cercle'), 'save':tr('Carré'), 'search':tr('Triangle')} if mode == 'ps'
            else {'ok':'A', 'back':'B', 'save':'X', 'search':'Y'})[action]


def context_hints(context, mode, has_tabs=True):
    if context == 'fh2-rooms':
        return [('ok', tr('Choisir')), ('save', tr('Favori')), ('search', tr('Actualiser')),
                ('add', tr('Ajouter')), ('launch', tr('Lancer')), ('back', tr('Retour'))]
    if context == 'fh2-publish':
        return [('ok', tr('Confirmer')), ('back', tr('Annuler'))]
    if context == 'fh2-wait':
        return [('back', tr('Annuler'))]
    if context == 'fh2-linked':
        return [('ok', tr('Fermer')), ('back', tr('Retour'))]
    if context in ('fh2-pair', 'fh2-relink'):
        return [('ok', tr('Réassocier ce PC') if context == 'fh2-relink' else tr('Afficher le QR code')),
                ('back', tr('Retour'))]
    if context in ('uninstall-running', 'update-running'):return []
    if context == 'update-done':return [('ok', tr('Relancer PartyDeck')), ('back', tr('Fermer'))]
    if context == 'uninstall-done':return [('ok',tr('Fermer'))]
    if context == 'uninstall':return [('ok',tr('Confirmer')),('back',tr('Annuler'))]
    if context == 'remove':
        return [('ok',tr('Confirmer')), ('back',tr('Annuler'))]
    if context == 'storage-error':
        return [('back',tr('Fermer'))]
    if context in ('desktop','add','catalog','game-cleanup'):
        return [('ok',tr('Choisir')), ('back',tr('Retour'))]
    if context == 'storage':
        return [('ok',tr('Choisir')), ('back',tr('Retour')), ('tabs',tr('Jeux par taille'))]
    if context == 'confirm':
        return [('ok',tr('Enregistrer')), ('search',tr('Abandonner')), ('back',tr('Annuler'))]
    if context == 'missing':
        return [('ok',tr('Choisir le jeu')), ('back',tr('Annuler'))]
    if context == 'relink':
        return [('ok',tr('Choisir le jeu')), ('search',tr('Retirer le jeu')), ('back',tr('Annuler'))]
    if context in ('keyboard', 'password', 'room-name'):
        if mode == 'keyboard':
            return [('ok', tr('Valider')), ('back', tr('Annuler'))]
        confirm = 'save' if context == 'keyboard' else 'launch'
        return [('ok', tr('Saisir')), (confirm, tr('Valider')), ('back', tr('Annuler'))]
    if context == 'browser':
        return [('ok',tr('Choisir')), ('back',tr('Annuler')), ('tabs',tr('Parcourir') if mode=='keyboard' else tr('Pages · maintenir'))]
    return [('ok',tr('Choisir')), ('back',tr('Retour')), ('save',tr('Enregistrer')), ('search',tr('Rechercher')),
            *([('tabs',tr('Onglets'))] if has_tabs else []), ('launch',tr('Lancer')), ('add',tr('Ajouter'))]
KEYS = [list('azertyuiop'), list('qsdfghjklm'), list('wxcvbn0123'),
        list('456789 .-_'), list('@:/\\!?éèàç'), list('[]()#&+=$%'),
        list("'\";<>^~{}|"), ['Maj', 'Espace', 'Effacer', 'Vider', 'Valider']]
EN_KEYS = [list('qwertyuiop'), list('asdfghjkl'), list('zxcvbnm012'),
           list('3456789 .-_'), *KEYS[4:]]


def tab_title(adapter, index):
    """Use one set of tab names for the profile editor and its guide."""
    if adapter in WILLOW_TITLES and index == 1:
        return tr('Image')
    names = {
        'sm64coopdx': ('Session', 'Graphismes', 'Gameplay', 'Options', 'Son'),
        'hollowknight-hkmultiplayer': ('Session', 'Réseau', 'Coop', 'Image & contrôles'),
        D2R: ('Session', 'Réseau et langue', 'Affichage', 'HUD', 'Graphismes'),
        nfsu2.ADAPTER: ('Session', 'Réseau', 'Options'),
        'nfsmw-lan': ('Session', 'Courses LAN', 'Together', 'Options', 'Graphismes'),
        dying.ADAPTER: ('Session', 'Options', 'Affichage'),
        fh2.ADAPTER: ('Session', 'Options', 'Joueurs', 'Graphismes'),
        element.ADAPTER: ('Session', 'Options'),
        fable3.ADAPTER: {0: 'Session', 1: 'Options', 3: 'Image & son'},
        BO1: BO1_TABS,
        BO2: ('Session', 'Options'),
        bo3.ADAPTER: ('Session', 'Options'),
        'celestenet': ('Session', 'Options', 'Joueurs'),
        'l4d2-goldberg': ('Session', 'Joueurs', 'Options'),
    }
    return tr(names.get(adapter, TABS)[index])


def fh2_ai_fields(options, *, online=False):
    """Same modes and order on the couch and in the room creator."""
    prefix = 'online_' if online else ''
    def row(key, label, values):
        return ('fh2.' + prefix + key, label, list(values))
    rows = [row('rivals', tr('Serveur · Niveau des IA') if online else tr('Niveau des IA'), fh2.RIVALS)]
    if options.get(prefix + 'rivals', 'off') != 'off':
        rows.extend([row('ai_free', tr('IA · Courses en balade libre'), (True, False)),
                     row('ai_trip', tr('IA · Courses Road Trip'), (True, False)),
                     row('ai_king', tr('IA · Roi'), (True, False))])
        if options.get(prefix + 'ai_king', True):
            rows.append(row('king_count', tr('Nombre d’IA · Roi'), fh2.ARENA_COUNTS))
        rows.append(row('ai_infected', tr('IA · Infecté'), (True, False)))
        if options.get(prefix + 'ai_infected', True):
            rows.append(row('infected_count', tr('Nombre d’IA · Infecté'), fh2.ARENA_COUNTS))
        rows.append(row('grid_mode', tr('Position de départ'), fh2.GRID_MODES))
    return rows


def fields(tab, adapter='standard', celeste_skins=(), story_skins=(), *, session=None):
    network = (session or {}).get('play_mode') == 'lan'
    roster = range(lan.capacity(adapter) if network else 4)
    if tab == 0:
        session = session or {}
        keys = ['play_mode']
        if network:
            keys.extend(('lan_role', 'lan_pairing'))
            if session.get('lan_pairing') == 'code':
                keys.append('lan_code')
            if session.get('lan_role') == 'guest':
                keys.append('lan_address')
            elif adapter in lan.OPEN_HOSTS:
                keys.append('lan_start')
            if adapter != fable3.ADAPTER:
                keys.append('lan_players')
        else:
            keys.append('players')
        keys.extend(('split', 'input', 'keyboard_player', 'configure_before_launch', 'adapter'))
        options = []
        for key in keys:
            title, values = SESSION_OPTIONS[key]
            if key == 'play_mode' and adapter not in lan.ONLINE_ADAPTERS and session.get(key) != 'online':
                values = tuple(mode for mode in values if mode != 'online')
            if adapter in lan.ONLINE_ADAPTERS and session.get('play_mode') == 'online' and key in ('players', 'split'):
                continue
            if key == 'players':
                title = 'Joueurs'
                if adapter == fable3.ADAPTER:
                    values = ('auto', '1', '2')
            elif key == 'lan_players':
                title, values = 'Joueurs sur ce PC', ('auto', *lan.local_counts(adapter))
            options.append((key, tr(title), list(values) if values else None))
        if network and (session.get('lan_players') in ('1', '3', '4') or adapter == fable3.ADAPTER):
            options = [row for row in options if row[0] != 'split']
        if adapter == bo3.ADAPTER:
            return [row for row in options if row[0] not in ('split', 'input', 'keyboard_player')]
        return options
    if adapter == bo3.ADAPTER:
        if (session or {}).get('play_mode') == 'online':
            return [('bo3.language', tr('Langue du jeu'), list(bo3.LANGUAGES)),
                    ('bo3.native_download', tr('Télécharger l’EXE via PartyDeck'), [False, True])] if tab == 1 else []
        return [('bo3.language', tr('Langue du jeu'), list(bo3.LANGUAGES)),
                ('bo3.lan_offline' if network else 'bo3.offline', tr('Démarrer hors ligne'), [False, True]),
                ('bo3.orientation', tr('Orientation à deux'), list(bo3.ORIENTATIONS)),
                ('bo3.view', tr('Affichage à deux'), list(bo3.VIEWS)),
                ('bo3.native_download', tr('Télécharger l’EXE via PartyDeck'), [False, True]),
                *[(f'bo3.names.{i}', tr('J{p0} · {p1}', p0=i+1, p1=tr('Nom')), None)
                  for i in range(4)]] if tab == 1 else []
    if adapter == dying.ADAPTER:
        if tab == 1:
            return [(f'{adapter}.private_lan', tr('LAN privé local (sans Internet)'), [True, False]),
                    (f'{adapter}.host_player', tr('Joueur hôte'), [1, 2, 3, 4]),
                    (f'{adapter}.auto_join', tr('Rejoindre automatiquement l’hôte'), [False, True]),
                    (f'{adapter}.language', tr('Langue du jeu'), list(dying.LANGUAGES))]
        return [(f'{adapter}.horizontal_mode', tr('Préréglage du partage horizontal'), list(dying.DISPLAY_MODES)),
                (f'{adapter}.horizontal_fov', tr('Champ de vision en partage horizontal'), list(dying.FOV_CHOICES['horizontal_fov'])),
                (f'{adapter}.horizontal_hud_scale', tr('Taille du HUD (horizontal)'), list(dying.hud.HUD_SCALES)),
                (f'{adapter}.horizontal_text_scale', tr('Texte des missions (horizontal)'), list(dying.hud.TEXT_SCALES)),
                (f'{adapter}.horizontal_prompt_scale', tr('Textes et boutons (horizontal)'), list(dying.hud.TEXT_SCALES)),
                (f'{adapter}.vertical_mode', tr('Préréglage du partage vertical'), list(dying.DISPLAY_MODES)),
                (f'{adapter}.vertical_fov', tr('Champ de vision en partage vertical'), list(dying.FOV_CHOICES['vertical_fov'])),
                (f'{adapter}.vertical_hud_scale', tr('Taille du HUD (vertical)'), list(dying.hud.HUD_SCALES)),
                (f'{adapter}.vertical_text_scale', tr('Texte des missions (vertical)'), list(dying.hud.TEXT_SCALES)),
                (f'{adapter}.vertical_prompt_scale', tr('Textes et boutons (vertical)'), list(dying.hud.TEXT_SCALES))] if tab == 2 else []
    if adapter == fh2.ADAPTER:
        data = session or {}
        online = data.get('play_mode') == 'online'
        host = fh2.host_seats(data)
        if tab == 3:
            return [('fh2.graphics', tr('Préréglage graphique'), list(fh2.VIDEO['graphics'])),
                    ('fh2.render_resolution', tr('Résolution de rendu'), list(fh2.RENDER_RESOLUTIONS)),
                    ('fh2.frame_rate', tr('Limite de FPS'), list(fh2.VIDEO['frame_rate'])),
                    ('fh2.vsync', tr('VSync'), list(fh2.VIDEO['vsync'])),
                    ('fh2.antialiasing', tr('Anticrénelage'), list(fh2.VIDEO['antialiasing'])),
                    *([('fh2.online_amd', tr('Protection AMD en ligne · v48'), [True, False])] if online else []),
                    ('fh2.vertical_fov', tr('Champ de vision (FOV) · vertical'), list(fh2.VERTICAL_FOV)),
                    ('fh2.vertical_distance', tr('Distance caméra · vertical'), list(fh2.VERTICAL_DISTANCE)),
                    ('fh2.vertical_height', tr('Hauteur caméra · vertical'), list(fh2.VERTICAL_HEIGHT))]
        if tab == 2:
            rows = []
            if len(host) > 1:
                rows.append(('fh2.host_player', tr('Joueur hôte'), host))
            if online:
                rows.append(('online_name', tr(ONLINE_NAME), None))
            else:
                seats = roster if network else range(len(host))
                rows.extend((f'fh2.names.{i}', tr('J{p0} · {p1}', p0=i+1, p1=tr('Nom')), None) for i in seats)
            if online or (host and (network or len(host) > 1)):
                rows.extend(fh2_ai_fields(data.get('fh2', {}), online=online))
            return rows
        rows = [('fh2.skip_launcher', tr('Lancer FH2 sans le menu Azimuth'), [True, False])]
        if online:
            rows.extend([('fh2.browser', tr('Serveurs Horizon Connect'), None),
                         ('fh2.server', tr('Serveur Horizon Connect (facultatif)'), None),
                         ('fh2.playit', tr('Associer playit.gg'), None),
                         ('fh2.online_auto_host', tr('Hébergement automatique'), [True, False]),
                         ('fh2.publish', tr('Visibilité du salon'), None),
                         ('fh2.online_activity', tr('Activité à héberger'), list(fh2.ONLINE_ACTIVITIES)),
                         ('fh2.host_rules', tr('Options du serveur'), None),
                         ('fh2.host', tr('Héberger une partie'), None),
                         ('fh2.password', tr('Mot de passe du salon'), None),
                         ('fh2.room_name', tr('Nom du salon'), None),
                         ('fh2.join_activity', tr('Activité à rejoindre'), list(fh2.JOIN_ACTIVITIES)),
                         ('fh2.directory', tr('Annuaire communautaire'), None)])
        else:
            rows.append(('fh2.music_j1_only', tr('Musique uniquement pour J1'), [True, False]))
            if host:
                rows.append(('fh2.host_mode', tr('Partie au démarrage'), list(fh2.HOST_MODES)))
            rows.append(('fh2.auto_join', tr('Rejoindre l’hôte automatiquement'), [True, False]))
            if not network:
                rows.append(('fh2.traffic', tr('Circulation partagée'), [False, 'road']))
        return rows
    if adapter == element.ADAPTER:
        return [(f'{adapter}.cursor_speed', tr('Vitesse du curseur · stick gauche'), list(element.SPEEDS)),
                (f'{adapter}.right_cursor_speed', tr('Vitesse du curseur · stick droit'), list(element.RIGHT_SPEEDS)),
                (f'{adapter}.controller_icons', tr('Icônes manette dans le HUD'), [True, False]),
                (f'{adapter}.horizontal_hud_scale', tr('Taille du HUD (horizontal)'), list(element.HORIZONTAL_HUD_SCALES)),
                (f'{adapter}.music_j1_only', tr('Musique uniquement pour J1'), [True, False]),
                (f'{adapter}.private_lan', tr('LAN privé local (sans Internet)'), [True, False])] if tab == 1 else []
    if adapter == fable3.ADAPTER:
        if tab == 1:
            return [(f'{adapter}.language', tr('Langue du jeu'), list(fable3.LANGUAGES)),
                    (f'{adapter}.skip_intro', tr('Passer les logos au démarrage'), [False, True]),
                    (f'{adapter}.host_player', tr('Joueur hôte'), list(fable3.CHOICES['host_player'])),
                    (f'{adapter}.auto_join', tr('Rejoindre automatiquement l’hôte'), [True, False])]
        return [(f'{adapter}.vsync', tr('VSync'), [False, True]),
                (f'{adapter}.music_j1_only', tr('Musique uniquement pour J1'), [False, True]),
                (f'{adapter}.nearby_voice', tr('Atténuer les voix en double chez l’invité'), [False, True]),
                (f'{adapter}.fov', tr('Champ de vision'), list(fable3.DISPLAY_OPTIONS['fov'])),
                (f'{adapter}.text_scale', tr('Taille des textes de l’interface'), list(fable3.DISPLAY_OPTIONS['text_scale'])),
                (f'{adapter}.portrait_menu_scale', tr('Taille des menus et du HUD (vertical)'),
                 list(fable3.DISPLAY_OPTIONS['portrait_menu_scale']))] if tab == 3 else []
    if adapter == D2R:
        if tab == 1:
            return [(f'{D2R}.automatic', tr('Hébergement et jonction LAN automatiques'), [True, False]),
                    (f'{D2R}.music_j1_only', tr('Musique uniquement pour J1'), [True, False]),
                    (f'{D2R}.text_locale', tr('Langue des textes'), list(D2R_LANGUAGES)),
                    (f'{D2R}.audio_locale', tr('Langue des voix'), list(D2R_LANGUAGES))]
        if tab == 4:
            return [(f'{D2R}.{key}', tr(label), list(D2R_DISPLAY[key])) for key, label in (
                ('graphics_preset', 'Préréglage graphique'), ('resolution_scale', 'Échelle de résolution'),
                ('anti_aliasing', 'Anticrénelage'), ('dynamic_resolution', 'Résolution dynamique'), ('vsync', 'VSync'),
            )]
        screen = D2R
        if session and session.get('split') == 'horizontal':
            count = session.get('lan_players' if network else 'players', 'auto')
            if count in ('auto', '2'):
                screen += '.horizontal'
        if tab == 3:
            labels = ('Barre du bas', 'Potions de la ceinture', 'Touches d’action',
                      'Remonter la barre du bas', 'Panneaux manette', 'Libellés des menus',
                      'Options et compétences')
            return [(f'{D2R}.hud_mode', tr('Préréglage du HUD'), list(D2R_HUD_PROFILES)),
                    (f'{screen}.large_font', tr('Grandes polices'), list(D2R_DISPLAY['large_font'])),
                    (f'{screen}.chat_font', tr('Taille de la police du chat'), list(D2R_DISPLAY['chat_font'])),
                    (f'{D2R}.ultrawide_hud', tr('Disposition du HUD Ultrawide'), list(D2R_DISPLAY['ultrawide_hud'])),
                    (f'{D2R}.text_scale', tr('Taille des textes D2RMM'), [0, *D2R_TEXT_SCALES]),
                    *[(f'{D2R}.{key}', tr(label), list(values))
                      for (key, values), label in zip(D2R_HUD.items(), labels)]]
        return [(f'{screen}.legacy_resolution', tr('Résolution classique'), list(D2R_DISPLAY['legacy_resolution'])),
                (f'{screen}.fine_zoom', tr('Zoom fin · maintenir L3 + R3 pour basculer'), list(D2R_ZOOM_STEPS)),
                (f'{screen}.automap', tr('Placement de la carte'), list(D2R_DISPLAY['automap'])),
                (D2R_RESTORE_DISPLAY, tr('Rétablir l’affichage d’origine'), None)] if tab == 2 else []
    if adapter == DST:
        if tab == 1:
            return [('dst.resume_last_world', tr('Relancer automatiquement le dernier monde'), [False, True])]
        return [('dst.language', tr('Langue du jeu'), list(DST_LANGUAGES)),
                ('dst.fullscreen', tr('Plein écran'), [True, False]),
                ('dst.vertical_camera_distance', tr('Distance de la caméra en partage vertical'), list(DST_CAMERA_DISTANCES)),
                ('dst.hud_scale', tr('Taille de l’interface en jeu'), list(DST_HUD_SIZES)),
                ('dst.text_scale', tr('Taille des textes des menus'), list(DST_TEXT_SIZES)),
                ('dst.music_j1_only', tr('Musique uniquement pour J1'), [False, True])] if tab == 3 else []
    if adapter in BLACK_OPS_PROFILES:
        section = BLACK_OPS_PROFILES[adapter]
        horizontal = (f'{section}.horizontal_render', tr('Rendu en partage horizontal'), list(HORIZONTAL_RENDER))
        if adapter == BO1 and tab == 2:
            return [horizontal,
                    ('bo1.horizontal_fov', tr('Champ de vision en partage horizontal'), list(T5_FOV_CHOICES)),
                    ('bo1.vertical_native', tr('Résolution native en vertical'), [False, True]),
                    ('bo1.vertical_fov', tr('Champ de vision en partage vertical'), list(T5_FOV_CHOICES))]
        if adapter == BO1 and tab == 3:
            return [('bo1.private_bots', tr('Bots en chacun-pour-soi'), list(T5_BOT_COUNTS)),
                    ('bo1.team_total_bots', tr('Total de bots en équipe · Équilibrage auto'), list(T5_BOT_COUNTS)),
                    ('bo1.allies_bots', tr('Bots alliés · Modes en équipe'), list(T5_TEAM_BOT_COUNTS)),
                    ('bo1.axis_bots', tr('Bots de l’Axe · Modes en équipe'), list(T5_TEAM_BOT_COUNTS)),
                    ('bo1.zombie_bots', tr('Bots alliés · Zombies'), list(ZOMBIE_BOT_COUNTS))]
        if tab != 1:
            return []
        lobby_label = (tr('Ouvrir le salon privé au démarrage') if adapter == BO1
                       else tr('Ouvrir Parties personnalisées au démarrage'))
        rows = [(f'{section}.open_custom_lobby', lobby_label, [False, True]),
                (f'{section}.automatic_join', tr('Rejoindre automatiquement la partie de J1'), [True, False]),
                (f'{section}.language', tr('Langue du jeu'), list(BO2_LANGUAGES))]
        if adapter == BO2:
            rows.extend((horizontal,
                         ('bo2.horizontal_fov', tr('Champ de vision en partage horizontal'), list(T6_FOV_CHOICES)),
                         ('bo2.vertical_fov', tr('Champ de vision en partage vertical'), list(T6_FOV_CHOICES)),
                         ('bo2.zombie_bots', tr('Bots alliés · Zombies'), list(ZOMBIE_BOT_COUNTS))))
        return rows
    if adapter == STORY_COOP:
        if tab == 1:
            return [(f'{adapter}.automatic', tr('Créer et rejoindre le groupe automatiquement'), [True, False]),
                    (f'{adapter}.room', tr('Code de campagne (facultatif)'), None),
                    (f'{adapter}.port', tr('Port du serveur local'), None),
                    (f'{adapter}.config', tr('Chemin du JSON SoH'), None),
                    (f'{adapter}.locations', tr('Positions visibles'), [True, False]),
                    (f'{adapter}.teleport', tr('Téléportation'), [True, False]),
                    (f'{adapter}.time_mode', tr('Cycle jour/nuit'), list(STORY_TIME_MODES)),
                    (f'{adapter}.sync', tr('Objets et progression partagés'), [True, False]),
                    *[(f'{adapter}.consumables.{key}', tr(label), list(STORY_SHARING_CHOICES))
                      for key, label in STORY_CONSUMABLES.items()]]
        if tab == 2:
            return [(f'{adapter}.{key}.{index}', tr('J{p0} · {p1}', p0=index + 1, p1=tr(label)), choices)
                    for index in roster
                    for key, label, choices in [('names', 'Nom', None),
                                                ('skins', 'Skin', ['', *dict.fromkeys((*STORY_SKINS, *story_skins))])]]
        if tab == 4:
            return [(f'{adapter}.freecam', tr('Caméra libre au stick droit'), [True, False]),
                    (f'{adapter}.camera_distance_mode', tr('Distance de la caméra libre'), list(DISTANCE_MODES)),
                    (f'{adapter}.camera_distance', tr('Distance fixe de la caméra libre'),
                     list(range(MIN_DISTANCE, MAX_DISTANCE + 1, 5))),
                    *[(f'{adapter}.camera_axes.{key}', tr(label), list(STORY_SHARING_CHOICES))
                      for key, (_, _, label) in STORY_CAMERA_AXES.items()],
                    (f'{adapter}.remove_black_bars', tr('Supprimer les bandes noires en cinématique et en visée'),
                     list(STORY_SHARING_CHOICES))]
        return soh_graphics_fields(adapter)
    if adapter == 'celestenet':
        if tab == 2:
            rows = [(f'celestenet.names.{index}', tr('J{p0} · {p1}', p0=index + 1, p1=tr('Nom')), None)
                    for index in roster]
            if celeste_skins:
                rows.extend((f'celestenet.skins.{index}', tr('J{p0} · {p1}', p0=index + 1, p1=tr('Skin')),
                             ['', 'Original', *celeste_skins]) for index in roster)
            return rows
        return [('celestenet.language', tr('Langue du jeu'), list(CELESTE_LANGUAGES)),
                ('celestenet.skip_setup', tr('Ignorer les mises à jour des mods au démarrage'), [True, False]),
                ('celestenet.automatic', tr('Connexion automatique'), [False, True]),
                ('celestenet.music_j1_only', tr('Musique uniquement pour J1'), [False, True])]
    if adapter == 'hollowknight-hkmultiplayer':
        if tab == 1:
            return [('hkmultiplayer.automatic',tr('Héberger et rejoindre automatiquement'),[True,False]),
                    ('hkmultiplayer.port',tr('Port du serveur HKMultiplayer'),None),
                    *[(f'hkmultiplayer.names.{i}',tr('J{p0} · {p1}',p0=i+1,p1=tr('Nom')),None) for i in range(4)]]
        if tab == 2:
            return [('hkmultiplayer.world',tr('Monde coop à ouvrir'),['latest','named']),
                    ('hkmultiplayer.world_name',tr('Nom du monde coop'),None),
                    ('hkmultiplayer.host.revive',tr('Réanimer les coéquipiers'),[1,0]),
                    ('hkmultiplayer.host.reviveSeconds',tr('Durée de réanimation (secondes)'),[1,2,3,5]),
                    ('hkmultiplayer.host.reviveSoul',tr('Âme nécessaire pour réanimer'),[0,33,66,99]),
                    ('hkmultiplayer.host.sharedMap',tr('Carte explorée partagée'),[1,0]),
                    ('hkmultiplayer.host.stagTogether',tr('Voyager ensemble en scarabée'),[1,0])]
        return [('hkmultiplayer.fix_controllers',tr('Désactiver l’entrée native · conserver HIDRAW'),[True,False]),
                ('hkmultiplayer.ultrawide',tr('Adapter la caméra à chaque écran'),[True,False]),
                ('hkmultiplayer.host.showNames',tr('Afficher les noms des joueurs'),[1,0]),
                ('hkmultiplayer.host.showPartnerHealth',tr('Afficher la vie des coéquipiers'),[1,0]),
                ('hkmultiplayer.host.bossHealth',tr('Multiplicateur de PV des boss'),list(HOST_CHOICES['bossHealth'])),
                ('hkmultiplayer.host.enemyHealth',tr('Multiplicateur de PV des ennemis'),list(HOST_CHOICES['enemyHealth']))]
    if adapter == nfsu2.ADAPTER and tab == 1:
        return [(f'{nfsu2.PROFILE}.private_lan', tr('LAN privé local (sans Internet)'), [True, False]),
                (f'{nfsu2.PROFILE}.auto_lan', tr('Héberger sur J1 et rejoindre automatiquement'), [True, False]),
                (f'{nfsu2.PROFILE}.controller_enter', tr('LB + RB / L1 + R1 : nom du joueur et validation'), [True, False]),
                (f'{nfsu2.PROFILE}.all_race_types', tr('Afficher tous les types de courses'), [True, False]),
                (f'{nfsu2.PROFILE}.lobby_refresh', tr('Rafraîchir automatiquement la liste des salons'), [True, False]),
                (f'{nfsu2.PROFILE}.auto_join_server', tr('Rejoindre automatiquement le serveur LAN'), [True, False]),
                (f'{nfsu2.PROFILE}.auto_join_race', tr('Rejoindre le salon avec la voiture choisie'), [True, False])]
    if adapter == nfsu2.ADAPTER and tab == 2:
        return [(f'{nfsu2.PROFILE}.unlock_content', tr('Débloquer tous les contenus'), [True, False]),
                (f'{nfsu2.PROFILE}.music_j1_only', tr('Musique uniquement pour J1'), [True, False]),
                ('nfsu2.horizontal_fov', tr('Champ de vision en partage horizontal'), list(nfsu2.FOV_CHOICES)),
                ('nfsu2.vertical_fov', tr('Champ de vision en partage vertical'), list(nfsu2.FOV_CHOICES))]
    if adapter == 'nfsmw-lan' and tab == 1:
        return [('nfsmw.auto_lan', tr('Hébergement sur J1 et connexion auto de tous'), [True, False]),
                ('nfsmw.throttle', tr('Fréquence du serveur LAN'), [1,6,10,30,60])]
    if adapter == 'nfsmw-lan' and tab == 2:
        return [('nfsmw.together_skip_prologue', tr('Passer le prologue (Extra Options)'), ['keep', 'on', 'off']),
                ('nfsmw.together_peer_stream', tr('Charger le monde autour du partenaire'), ['keep', 'on', 'off'])]
    if adapter == 'nfsmw-lan' and tab == 4:
        return [('nfsmw.preset', tr('Préréglage graphique'), list(MW_PRESETS)),
                ('nfsmw.anti_aliasing', tr('Anticrénelage'), list(MW_AA)),
                ('nfsmw.vsync', tr('VSync'), ['keep', 'on', 'off']),
                ('nfsmw.visual_treatment', tr('Traitement visuel'), ['off', 'on', 'keep'])]
    if adapter == 'nfsmw-lan' and tab == 3:
        return [('nfsmw.language', tr('Langue du jeu'), list(MW_LANGUAGES)),
                ('nfsmw.unlock_content', tr('Débloquer tous les contenus'), [True, False]),
                ('nfsmw.music_j1_only', tr('Musique uniquement pour J1'), [True, False]),
                ('nfsmw.controller_enter', tr('LB + RB / L1 + R1 : nom du joueur et validation'), [True, False]),
                ('nfsmw.multiplayer', tr('Mode multijoueur'), ['ask', *MW_SESSIONS])]
    if adapter == 'l4d2-goldberg':
        if tab==2:
            return [('l4d2.language',tr('Langue du jeu'),list(L4D2_LANGUAGES)),
                    ('l4d2.gamepad',tr('Activer la manette en jeu'),[True,False]),
                    ('l4d2.fullscreen_fov',tr('Champ de vision en plein écran'),list(L4D2_FOV)),
                    ('l4d2.horizontal_fov',tr('Champ de vision en partage horizontal'),list(L4D2_FOV)),
                    ('l4d2.vertical_fov',tr('Champ de vision en partage vertical'),list(L4D2_FOV)),
                    ('l4d2.hud_scale',tr('Taille du HUD en jeu'),list(L4D2_HUD_SCALES)),
                    ('l4d2.automatic',tr('Héberger et rejoindre automatiquement'),[True,False]),
                    *([('l4d2.lan_wait_map',tr('Démarrage des invités LAN'),[False,True])]
                      if network and session.get('l4d2',{}).get('automatic',True) else []),
                    ('l4d2.host_player',tr('Joueur hôte'),[1,2,3,4]),
                    ('l4d2.port',tr('Port de la partie'),None)]
        return [(f'l4d2.names.{i}',tr('J{p0} · {p1}',p0=i+1,p1=tr('Nom')),None) for i in roster]
    if adapter == 'sm64coopdx':
        if tab == 1:
            return [('sm64coopdx.vsync',tr('VSync'),[False,True]),
                    ('sm64coopdx.msaa',tr('Anti-aliasing MSAA'),[0,2,4,8,16]),
                    ('sm64coopdx.texture_filtering',tr('Filtre des textures'),[0,1,2]),
                    ('sm64coopdx.coop_draw_distance',tr('Distance d’affichage'),list(range(7)))]
        if tab == 2:
            return [('sm64coopdx.free_camera',tr('Caméra libre'),[False,True]),
                    ('sm64coopdx.sensitivity_x',tr('Sensibilité caméra · axe X'),list(range(1,101))),
                    ('sm64coopdx.sensitivity_y',tr('Sensibilité caméra · axe Y'),list(range(1,101))),
                    ('sm64coopdx.invert_x',tr('Inverser la caméra · axe X'),[False,True]),
                    ('sm64coopdx.invert_y',tr('Inverser la caméra · axe Y'),[False,True])]
        if tab == 3:
            return [('sm64coopdx.language',tr('Langue du jeu'),list(SM64_LANGUAGES)),
                    *[(f'sm64coopdx.names.{i}',tr('J{p0} · {p1}',p0=i+1,p1=tr('Nom')),None) for i in roster],
                    *[(f'sm64coopdx.characters.{i}',tr('J{p0} · {p1}',p0=i+1,p1=tr('Personnage')),
                       ['auto', *SM64_CHARACTERS]) for i in roster],
                    ('sm64coopdx.automatic',tr('Héberger et rejoindre automatiquement'),[True,False]),
                    ('sm64coopdx.host_player',tr('Joueur hôte'),[1,2,3,4]),
                    ('sm64coopdx.port',tr('Port de la partie'),None),
                    ('sm64coopdx.save_slot',tr('Sauvegarde de l’hôte'),[1,2,3,4])]
        return [('sm64coopdx.music_j1_only',tr('Musique uniquement pour J1'),[True,False]),
                *[(f'sm64coopdx.volumes.{key}',tr(label)+' (%)',None) for key,label in SM64_VOLUME_FIELDS]]
    if adapter in WILLOW_TITLES:
        if tab == 2:
            names = [(f'{adapter}.names.{i}',tr('J{p0} · {p1}',p0=i+1,p1=tr('Nom')),None) for i in range(4)]
            if adapter == GOTY:
                rows = [(f'{GOTY}.language', tr('Langue du jeu'), list(GOTY_LANGUAGES)), *names]
                if (session or {}).get('play_mode') == 'lan':
                    return rows
                return [(f'{GOTY}.private_matchmaking', tr('Connexion automatique en LAN privé'), [False, True]),
                        (f'{GOTY}.host_player', tr('Joueur hôte'), [1, 2, 3, 4]), *rows]
            return [*names, (f'{BL2}.game_language', tr('Langue du jeu'), list(BL2_LANGUAGES)),
                    (f'{adapter}.automatic',tr('Connexion automatique à l’hôte (SDK privé)'),[True,False]),
                    (f'{adapter}.host_player',tr('Joueur hôte'),[1,2,3,4]),
                    (f'{adapter}.port',tr('Port de la partie'),None)]
        if adapter == GOTY:
            return [(f'{GOTY}.preset',tr('Préréglage graphique'),list(PRESETS)),
                    (f'{GOTY}.fov',tr('Champ de vision'),list(GOTY_FOV)),
                    (f'{GOTY}.weapon_fov_offset',tr('Champ de vision de l’arme'),list(GOTY_WEAPON_OFFSETS)),
                    (f'{GOTY}.hud_scale',tr('Taille du HUD en jeu'),list(GOTY_HUD_SCALES)),
                    (f'{GOTY}.vsync',tr('VSync'),['keep','on','off'])]
        return [('borderlands2.preset',tr('Préréglage graphique'),list(PRESETS)),
                ('borderlands2.vsync',tr('VSync'),['keep','on','off']),
                ('borderlands2.physx',tr('Qualité PhysX'),['keep','0','1','2']),
                ('borderlands2.horizontal_mode', tr('Préréglage du partage horizontal'), list(BL2_SPLIT_MODES)),
                ('borderlands2.horizontal_fov', tr('Champ de vision du décor (horizontal)'), list(BL2_HORIZONTAL_CHOICES['horizontal_fov'])),
                ('borderlands2.horizontal_hud_scale', tr('Taille du HUD (horizontal)'), list(BL2_HORIZONTAL_CHOICES['horizontal_hud_scale'])),
                ('borderlands2.horizontal_hud_spread', tr('Écartement du HUD (ultrawide)'), list(BL2_HORIZONTAL_CHOICES['horizontal_hud_spread'])),
                ('borderlands2.horizontal_menu_scale', tr('Taille des menus (horizontal)'), list(BL2_HORIZONTAL_CHOICES['horizontal_menu_scale'])),
                ('borderlands2.portrait_mode', tr('Préréglage du partage vertical'), list(BL2_SPLIT_MODES)),
                ('borderlands2.world_fov', tr('Champ de vision du décor (vertical)'), list(BL2_PORTRAIT_CHOICES['world_fov'])),
                ('borderlands2.hud_scale', tr('Taille du HUD (vertical)'), list(BL2_PORTRAIT_CHOICES['hud_scale'])),
                ('borderlands2.echo_scale', tr('Taille des menus ECHO (vertical)'), list(BL2_PORTRAIT_CHOICES['echo_scale'])),
                ('borderlands2.weapon_size', tr('Taille de l’arme (vertical)'), list(BL2_PORTRAIT_CHOICES['weapon_size'])),
                ('borderlands2.weapon_fov_offset', tr('FOV de l’arme (vertical)'), list(BL2_PORTRAIT_CHOICES['weapon_fov_offset'])),
                ('borderlands2.weapon_left', tr('Arme vers la gauche (vertical)'), list(BL2_PORTRAIT_CHOICES['weapon_left'])),
                ('borderlands2.weapon_down', tr('Arme vers le bas (vertical)'), list(BL2_PORTRAIT_CHOICES['weapon_down']))]
    return []


def camera_distance_step(value, action, held_for):
    increment = 5
    for seconds, amount in ((0.8, 10), (1.5, 25), (2.5, 50)):
        if held_for >= seconds:
            increment = amount
    if action == 'left':
        return max(MIN_DISTANCE, ((value + 4) // 5) * 5 - increment)
    return min(MAX_DISTANCE, (value // 5) * 5 + increment)


def soh_graphics_fields(prefix):
    graphics = f'{prefix}.graphics'
    return [(f'{graphics}.internal_resolution', tr('Résolution interne'), [.5, .75, 1., 1.25, 1.5, 1.75, 2.]),
            (f'{graphics}.msaa', tr('Anti-aliasing MSAA'), list(range(1, 9))),
            (f'{graphics}.vsync', tr('VSync'), [False, True]),
            (f'{graphics}.texture_filter', tr('Filtre des textures'), [0, 1, 2]),
            (f'{prefix}.vertical_hud_mode', tr('Interface en partage vertical'), list(STORY_HUD_PRESETS)),
            (f'{prefix}.pause_scale', tr('Taille du menu pause en partage vertical'), list(MENU_SCALES)),
            (f'{prefix}.button_scale', tr('Taille des boutons en partage vertical'), list(STORY_HUD_SCALES)),
            (f'{prefix}.map_scale', tr('Taille de la mini-carte en partage vertical'), list(STORY_HUD_SCALES)),
            (f'{graphics}.music_j1_only', tr('Musique uniquement pour J1'), [False, True]),
            *[(f'{graphics}.volumes.{key}', tr(label) + ' (%)', None) for key, label in VOLUME_FIELDS]]


def get(data, key):
    node = data
    for part in key.split('.'):
        try:
            node = node[int(part)] if isinstance(node, list) else node[part]
        except (KeyError, IndexError):
            return ''
    return node


def put(data, key, value):
    parts = key.split('.')
    node = data
    for part in parts[:-1]:
        node = node[int(part)] if isinstance(node, list) else node.setdefault(part, {})
    if isinstance(node, list):
        node[int(parts[-1])] = value
    elif '.volumes.' in key and value == '':
        node.pop(parts[-1], None)
    else:
        node[parts[-1]] = value


def label_value(key, value):
    if key.startswith('fh2.online_') and key[4:] in fh2.ONLINE_RULES:
        key = 'fh2.' + key[len('fh2.online_'):]
    if key == 'fh2.host_rules':
        return tr('Courses et IA')
    if key == 'fh2.room_name':
        return value or tr('Automatique')
    if key=='fh2.vertical_fov':
        if value=='stock':return tr('Original FH2')
        return tr('Par défaut') if value==0 else f'{value:+d}°'
    if key in ('fh2.vertical_distance', 'fh2.vertical_height'):
        if value == 'auto':
            return tr('Automatique')
        if value == 0:
            return tr('Par défaut') if key == 'fh2.vertical_height' else tr('Original FH2')
        return f'{value:+d} cm'
    if key in ('fh2.king_count', 'fh2.infected_count'):
        return str(value)
    if key.startswith(f'{D2R}.horizontal.'):
        key = f'{D2R}.' + key.rsplit('.', 1)[1]
    section, _, setting = key.partition('.')
    if section == dying.ADAPTER and setting in dying.HUD_CHOICES:
        return f'{value} %' if value else tr('Réglage du jeu')
    if section == dying.ADAPTER and setting in dying.FOV_CHOICES:
        return tr('Réglage du jeu') if value == dying.KEEP_FOV else f'{value:+d}°'
    if section == dying.ADAPTER and setting in ('horizontal_mode', 'vertical_mode'):
        return tr(dying.DISPLAY_MODES[value])
    if key == 'dying-light.language':
        return tr(dying.LANGUAGES[value])
    if section == element.ADAPTER and setting in ('cursor_speed', 'right_cursor_speed', 'horizontal_hud_scale'):
        return f'{value} %' if value else tr('Désactivé')
    if section == BL2 and setting in ('horizontal_mode', 'portrait_mode'):
        return tr(BL2_SPLIT_MODES[value])
    if section == D2R and setting in D2R_DISPLAY:
        return tr(D2R_DISPLAY[setting][value])
    if section == D2R and setting in D2R_LANGUAGE_FIELDS:
        return tr(D2R_LANGUAGES[value])
    if key == f'{D2R}.fine_zoom':
        return tr('Réglage du jeu') if not value else tr('{p0} cran(s) de molette', p0=value)
    if key == f'{D2R}.text_scale':
        return tr('Auto · selon le partage') if not value else tr('{p0} % du mod', p0=value)
    if key == f'{D2R}.hud_mode':
        return tr({'auto': 'Automatique', 'custom': 'Personnalisé', 'original': 'Réglages du mod',
                   'stock': 'Interface d’origine', 'small': 'Petit', 'medium': 'Moyen',
                   'large': 'Grand', 'extra_large': 'Très grand'}[value])
    if section == D2R and setting in D2R_HUD:
        if setting == 'hudBottomGap':
            return f'{value} px'
        if type(value) is int:
            return f'{value} %'
        return tr({'original': 'D’origine', 'adjusted': 'Ajustés', 'compact': 'Compacts', 'wide': 'Large'}[value])
    if key == 'play_mode':
        if value == 'online':return tr('En ligne · 1 joueur')
        return tr('Split') if value == 'split' else tr('LAN')
    if key == 'lan_role':
        return tr('Héberger la partie') if value == 'host' else tr('Rejoindre la partie')
    if key == 'lan_start':
        return tr('Attendre l’invité') if value == 'together' else tr('Démarrer sans attendre')
    if key == 'lan_pairing':
        return tr('Automatique') if value == 'auto' else tr('Code manuel')
    if key == 'fh2.browser':
        return tr('Parcourir')
    if key == 'fh2.playit':
        return tr('Connexion par QR code')
    if key == 'fh2.host':
        return tr('Lancer FH2 en hôte')
    if key == 'fh2.directory' and not value:
        return 'PartyDeck · ' + tr('Automatique')
    if key == 'fh2.publish':
        return tr('Public') if value else tr('Non répertorié')
    if key == 'fh2.server' and not value:
        return tr('Choisir dans le jeu')
    if key == 'fh2.traffic':
        return tr('Sur la route') if value else tr('Désactivé')
    if key == 'fh2.grid_mode':
        return {'random': tr('Aléatoire'), 'last': tr('En fond de grille')}[value]
    if key == 'fh2.rivals':
        return {'off': tr('Désactivé'), 'novice': tr('Débutant'), 'easy': tr('Facile'),
                'average': tr('Moyen'), 'above_average': tr('Au-dessus de la moyenne'),
                'highly_skilled': tr('Très doué'), 'expert': tr('Expert'), 'pro': tr('Pro'),
                'unbeatable': tr('Imbattable')}[value]
    if key == 'fh2.join_activity' and value == 'auto':
        return tr('Automatique')
    if key in ('fh2.host_mode', 'fh2.online_activity', 'fh2.join_activity'):
        return {'choose': tr('Choisir à la manette'), 'freeroam': tr('Balade libre'),
                'roadtrip': tr('Road Trip'), 'manual': tr('Manuel')}[value]
    if key == 'fh2.render_resolution':
        if value == 'auto':
            return tr('Automatique')
        return tr('Réglage d’Azimuth') if value == 'keep' else f'{value}p'
    if section == fh2.ADAPTER and setting in fh2.VIDEO:
        if value == 'keep':
            return tr('Réglage d’Azimuth')
        if setting == 'frame_rate':
            return f'{value} FPS'
        return {'low': tr('Bas'), 'default': tr('Par défaut'), 'high': tr('Élevé'),
                'ultra': tr('Ultra'), 'custom': tr('Personnalisé'), 'off': tr('Désactivé'),
                'on': tr('Activé'), 'msaax2': tr('MSAA 2×'), 'msaax4': tr('MSAA 4×')}[value]
    if key in ('lan_code', 'lan_address') and not value:
        return tr('Détection automatique') if key == 'lan_address' else tr('Saisir le code de l’hôte')
    if key in ('players','lan_players','input') and value == 'auto':
        return tr('Automatique')
    if key == 'lan_players' and value != '1':
        return tr('{p0} · Split + LAN', p0=value)
    if key == 'split':
        return tr('Horizontal') if value == 'horizontal' else tr('Vertical')
    if key == 'input' and value in ('clavier-j1','clavier-j2'):
        return tr('Clavier/souris · J1') if value == 'clavier-j1' else tr('Clavier/souris · J2')
    if key == 'l4d2.lan_wait_map':
        return tr('Attendre la carte') if value else tr('En même temps que J1')
    if type(value) is bool:
        return tr('Activé') if value else tr('Désactivé')
    if key in ('bo1.horizontal_render', 'bo2.horizontal_render'):
        return tr(HORIZONTAL_RENDER[value])
    if key == 'bo1.team_total_bots' and value == 0:
        return tr('Par équipe (manuel)')
    if key == 'borderlands2.horizontal_hud_scale' and not value:
        return tr('Réglage du jeu')
    if key == 'borderlands2.horizontal_hud_spread' and not value:
        return tr('D’origine')
    if key in ('borderlands2.horizontal_hud_scale', 'borderlands2.horizontal_hud_spread', 'borderlands2.horizontal_menu_scale',
               'borderlands2.hud_scale', 'borderlands2.echo_scale', 'borderlands2.weapon_size'):
        return f'{value} %'
    if key == 'borderlands2.weapon_fov_offset':
        return f'+{value}°' if value else tr('D’origine')
    if key in ('borderlands2.weapon_left', 'borderlands2.weapon_down'):
        return str(value) if value else tr('D’origine')
    if key in (f'{GOTY}.fov', f'{GOTY}.weapon_fov_offset'):
        if value == -1:
            return tr('Réglage du jeu')
        if key == f'{GOTY}.fov':
            return f'{value}°' if value else tr('Auto (75° horizontal / 100° vertical)')
        return f'+{value}°' if value else tr('Automatique (+20 % en vertical)')
    if key == 'l4d2.hud_scale':
        return f'{value} %'
    if key == f'{GOTY}.hud_scale':
        return f'{value} %' if value else tr('Automatique (125 % en portrait)')
    if key == 'fable3-coop.language':
        return tr(fable3.LANGUAGES[value])
    if key == 'fable3-coop.text_scale' and value == 0:
        return tr('Automatique (125 % en écran partagé)')
    if key == 'fable3-coop.fov' and value == -1:
        return tr('Auto (50° horizontal / 80° vertical)')
    if section == 'l4d2' and setting in L4D2_FOV_DEFAULTS:
        if value == L4D2_FOV_AUTO:
            return tr('Auto ({p0}°)', p0=L4D2_FOV_DEFAULTS[setting])
        return f'{value}°' if value else tr('Réglage du jeu')
    if key in ('fable3-coop.host_player', 'dying-light.host_player', 'fh2.host_player'):
        return tr('J{p0}', p0=value)
    if key in ('fable3-coop.text_scale', 'fable3-coop.portrait_menu_scale'):
        return f'{value} %'
    if key in ('nfsu2.horizontal_fov', 'nfsu2.vertical_fov', 'fable3-coop.fov', 'bo1.horizontal_fov', 'bo1.vertical_fov',
               'bo2.horizontal_fov', 'bo2.vertical_fov', 'borderlands2.world_fov', 'borderlands2.horizontal_fov'):
        return f'{value}°' if value else tr('Réglage du jeu')
    if key in ('bo1.language', 'bo2.language'):
        return tr(BO2_LANGUAGES[value])
    if key == 'bo3.orientation':
        return tr(bo3.ORIENTATIONS[value])
    if key == 'bo3.view':
        return tr(bo3.VIEWS[value])
    if key == 'bo3.language':
        return tr(bo3.LANGUAGES[value])
    if key.startswith('bo3.names.') and not value:
        return tr('Par défaut')
    if key == 'adapter':
        if value == bo3.ADAPTER:
            return tr(bo3.LABEL)
        if value == dying.ADAPTER:
            return dying.LABEL
        if value == fh2.ADAPTER:
            return tr(fh2.LABEL)
        if value == element.ADAPTER:
            return element.LABEL
        if value == fable3.ADAPTER:
            return tr(fable3.LABEL)
        if value == D2R:
            return D2R_LABEL
        if value == STORY_COOP:
            return tr(STORY_LABEL)
        if value == nfsu2.ADAPTER:
            return tr(nfsu2.LABEL)
        if value in BLACK_OPS_TITLES:
            return BLACK_OPS_TITLES[value]
        if value == 'dont-starve-together':
            return "Don't Starve Together · LAN"
        if value == 'celestenet':
            return 'Celeste / CelesteNet'
        return {'standard': 'Standard', **WILLOW_TITLES, 'sm64coopdx':'SM64CoopDX', 'l4d2-goldberg':'Left 4 Dead 2 / Goldberg','nfsmw-lan':tr('NFS Most Wanted 2005 · LAN + Together'),'hollowknight-hkmultiplayer':'Hollow Knight / HKMultiplayer'}.get(value, value)
    if key == 'nfsmw.multiplayer':
        return mw_mode_label(value)
    if key in ('nfsmw.together_skip_prologue', 'nfsmw.together_peer_stream'):
        return tr({'keep': 'Réglage du mod', 'on': 'Activé', 'off': 'Désactivé'}[value])
    if key == 'nfsmw.language':
        return tr(MW_LANGUAGES[value][0])
    if key == 'nfsmw.anti_aliasing':
        if value in ('keep', 'off', 'smaa'):
            return tr({'keep': 'Conserver', 'off': 'Désactivé', 'smaa': 'SMAA (mod)'}[value])
        return tr('MSAA (jeu) · niveau {p0}', p0=MW_AA[value])
    if key == 'l4d2.campaign':
        title=tr(CAMPAIGNS[value])
        return title if value=='menu' else f'{value[1:value.index("m")]} · {title}'
    if key == 'hkmultiplayer.world':
        return tr('Dernier monde joué' if value=='latest' else 'Monde portant ce nom')
    if key.startswith('hkmultiplayer.host.') and key.split('.')[-1] in ('revive','sharedMap','stagTogether','showNames','showPartnerHealth'):
        return tr('Activé' if value else 'Désactivé')
    if key.startswith('celestenet.skins.'):
        return {'': tr('Conserver'), 'Original': tr('Madeline standard')}.get(value, value)
    if key.startswith(f'{STORY_COOP}.skins.'):
        if not value or value == 'link':
            return tr('Link standard' if value else 'Mods du jeu')
        reference = value.split('|', 1)[0]
        return STORY_SKINS.get(reference, (reference, None))[0]
    if (key == f'{STORY_COOP}.remove_black_bars'
            or key.startswith((f'{STORY_COOP}.consumables.', f'{STORY_COOP}.camera_axes.'))):
        return tr(STORY_SHARING_CHOICES[value])
    if key == f'{STORY_COOP}.vertical_hud_mode':
        return tr(STORY_HUD_PRESETS[value])
    if key in (f'{STORY_COOP}.button_scale', f'{STORY_COOP}.map_scale'):
        return f'{value} %'
    if key == f'{STORY_COOP}.pause_scale':
        return tr('Automatique') if value == 0 else f'{value} %'
    if key == f'{STORY_COOP}.camera_distance_mode':
        return tr(DISTANCE_MODES[value])
    if key == f'{STORY_COOP}.time_mode':
        return tr(STORY_TIME_MODES[value])
    if key == f'{STORY_COOP}.room' and not value:
        return tr('Conserver')
    if key == 'celestenet.language':
        return tr(CELESTE_LANGUAGES[value])
    if key == 'dst.language':
        return tr(DST_LANGUAGES[value])
    if key in ('dst.hud_scale', 'dst.text_scale', 'dst.vertical_camera_distance'):
        return f'{value} %'
    if key == 'l4d2.language':
        return tr(L4D2_LANGUAGES[value])
    if key.startswith('sm64coopdx.characters.') and value == 'auto':
        return tr('Automatique')
    if key == 'sm64coopdx.language':
        return tr(LANGUAGE_LABELS[value])
    if key == 'sm64coopdx.msaa':
        return tr('Désactivé') if value==0 else f'{value}×'
    if key == 'sm64coopdx.texture_filtering':
        return [tr('Au plus proche'),tr('Linéaire'),tr('Trois points N64')][value]
    if key == 'sm64coopdx.coop_draw_distance':
        return tr(DRAW_LABELS[value])
    if key in (f'{BL2}.preset', f'{GOTY}.preset', 'nfsmw.preset'):
        return tr(PRESET_LABELS[value])
    if key == f'{BL2}.game_language':
        return tr(BL2_LANGUAGES[value])
    if key == f'{GOTY}.language':
        return tr(GOTY_LANGUAGES[value])
    if key in (f'{BL2}.vsync',f'{GOTY}.vsync', 'nfsmw.vsync', 'nfsmw.visual_treatment'):
        return {'keep':tr('Conserver'), 'on':tr('Activé'), 'off':tr('Désactivé')}[value]
    if key == 'borderlands2.physx':
        return {'keep':tr('Conserver'), '0':tr('Bas'),'1':tr('Moyen'),'2':tr('Élevé')}[value]
    if key.startswith('borderlands2.names.') and value == '':
        return tr('Conserver')
    if key.startswith(f'{GOTY}.names.') and value == '':
        return tr('Par défaut')
    if key.endswith('texture_filter'):
        return [tr('Trois points N64'), tr('Linéaire'), tr('Aucun')][value]
    return str(value) if value != '' else tr('JSON commun')


def fill_profile_options(data, rom):
    """Initialize game-specific choices when associating a different adapter."""
    data.setdefault('adapter', 'standard')
    data.setdefault('keyboard_player', True)
    for kind in WILLOW_TITLES:
        data.setdefault(kind, willow_defaults(kind))
    data.setdefault('sm64coopdx', sm64_defaults())
    data.setdefault('l4d2',l4d2_defaults())
    mw = data.setdefault('nfsmw', {})
    for key, value in mw_defaults().items():
        mw.setdefault(key, value)
    data.setdefault(nfsu2.PROFILE, nfsu2.defaults())
    data.setdefault('hkmultiplayer',multi_defaults())
    data.setdefault('celestenet',celeste_defaults())
    fable = data.setdefault(fable3.ADAPTER, {})
    for key, value in fable3.DEFAULTS.items():
        fable.setdefault(key, value)
    data.setdefault('dst', dst_defaults())
    dying_settings = data.setdefault(dying.ADAPTER, {})
    for key, value in dying.DEFAULTS.items():
        dying_settings.setdefault(key, value)
    fh2_settings = data.setdefault(fh2.ADAPTER, {})
    for key, value in fh2.defaults().items():
        fh2_settings.setdefault(key, value)
    data.setdefault(element.ADAPTER, element.defaults())
    data.setdefault('bo1', bo2_defaults(rom, BO1))
    data.setdefault('bo2', bo2_defaults(rom))
    data.setdefault('bo3', bo3.defaults())
    data.setdefault(D2R, d2r_defaults())
    data.setdefault(STORY_COOP, story_defaults())


class Model:
    def __init__(self, base, rom=None, windows=Path('/userdata/roms/windows')):
        self.base, self.rom = Path(base), rom
        self.global_code = lan.global_code(self.base)
        self.windows = windows
        self.selected = rom
        self.common_for_rom = {}
        self.data = None
        self.saved = None
        self.rows = []
        self.filter = ''
        self.celeste_skins = []
        self.story_skins = []
        self.reload()
        if rom is not None:
            self.select(Path(rom))

    def reload(self):
        self.rows = []
        self.common_for_rom = {}
        linked_sources = set()
        for path in sorted((self.base / 'profiles').glob('*.json')):
            data = json.loads(path.read_text())
            rom = Path(data['rom'])
            validate(data, rom)
            source = rom.resolve()
            if source in linked_sources:
                continue
            linked_sources.add(source)
            recipe = recipe_for(rom,data.get('adapter')) or recipe_for(rom)
            if recipe and data.get('adapter') == recipe.adapter:
                self.common_for_rom[rom] = recipe
            self.rows.append(rom)
        self.library_entries = sorted(self.rows, key=lambda rom: rom.stem.casefold())
        self.filter_rows(self.filter)

    def filter_rows(self, text):
        self.filter = text
        query = text.casefold()
        self.rows = [rom for rom in self.library_entries if query in rom.stem.casefold()]

    def catalog_rows(self):
        return catalog_rows(self.windows)

    def select(self, rom, common=None):
        self.selected = rom
        self.celeste_skins = []
        self.story_skins = []
        if isinstance(rom, CommonGame):
            self.rom, self.data, self.saved = None, None, None
            return
        self.rom = rom
        recipe = common or self.common_for_rom.get(rom)
        detached = self.base/'detached-profiles'/f'{recipe.id}.json' if recipe else None
        if profile_path(self.base,rom).exists():
            self.data = stored_profile(self.base,rom)
        elif detached is not None and detached.exists():
            self.data = json.loads(detached.read_text())
            self.data['rom'] = str(rom)
            validate(self.data,rom)
        else:
            self.data = defaults(rom)
        fill_profile_options(self.data, rom)
        if recipe:
            self.data['adapter'] = recipe.adapter
            if recipe.adapter not in lan.ONLINE_ADAPTERS and self.data['play_mode'] == 'online':
                self.data['play_mode'] = 'split'
            self.common_for_rom[rom] = recipe
        self.local_session = {key: self.data[key] for key in es.OPTIONS}
        self.data.update(session_overrides(rom, self.data, self.global_code, editing=True))
        validate(self.data, rom, editing=True)
        if self.data['adapter'] == 'celestenet' or matches_celeste(rom):
            self.celeste_skins = skin_choices(self.base, rom)
        if self.data['adapter'] == STORY_COOP:
            self.story_skins = story_skin_choices(self.base, rom)
        self.saved = copy.deepcopy(self.data)

    def refresh_session(self):
        # The user can reach Settings with a game still being edited.
        if self.data is None:
            return
        local = self.local_session | {'adapter': self.data['adapter']}
        selected = local | session_overrides(self.rom, local, self.global_code, editing=True)
        for key in (*es.GLOBAL, 'lan_players', 'lan_pairing'):
            if self.data[key] == self.saved[key]:
                self.data[key] = selected[key]
            self.saved[key] = selected[key]
        for data in (self.data, self.saved):
            lan.expand_roster(data)

    def dirty(self):
        # Defaults displayed by the UI do not by themselves count as an edit.
        return self.saved != self.data

    def save(self):
        # Compare before validation applies adapter requirements such as
        # BO3's gamepad-only inputs. Only user edits should become ES keys.
        changes = {key: self.data[key] for key in es.OPTIONS if self.data[key] != self.saved[key]}
        # A global Online choice can be incompatible. Keep unrelated edits
        # possible without saving it as a new default for this title.
        validate(self.data, self.rom, editing='play_mode' not in changes)
        if self.data['play_mode'] == 'lan':
            lan.validate(lan.with_global_code(self.data, self.global_code), launching=True)
        old = profile_path(self.base, self.rom)
        previous = old.read_bytes() if old.exists() else None
        stored = copy.deepcopy(self.data)
        # Launching also runs save(). Never turn inherited ES settings into
        # permanent per-game overrides just because the user launched a game.
        stored.update(self.local_session | changes)
        if stored['adapter'] not in lan.ONLINE_ADAPTERS and stored['play_mode'] == 'online':
            stored['play_mode'] = self.data['play_mode']
        for recipe in COMMON:
            if recipe.adapter != stored['adapter']:
                stored.pop(recipe.id, None)
        save_profile(self.base, self.rom, stored)
        try:
            subprocess.run([str(self.base / 'windows-party'), 'ajouter', str(self.rom),
                            stored['players'], stored['split'], stored['input']], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            es.write(changes, self.rom)
        except (OSError, ValueError, subprocess.CalledProcessError):
            from partydeck_profiles import atomic_write
            if previous is None:
                old.unlink(missing_ok=True)
            else:
                atomic_write(old, previous.decode())
            raise
        self.local_session = {key: stored[key] for key in es.OPTIONS}
        self.saved = copy.deepcopy(self.data)
        self.reload()
        recipe = recipe_for(self.rom,self.data.get('adapter'))
        if recipe:
            set_unlinked(self.base,recipe,False)

    def remove(self, roms=None):
        rom = self.rom
        recipe = recipe_for(rom,self.data.get('adapter'))
        changes = []
        if recipe:
            validate(self.data,rom,editing=True)
            for path in (self.base/'catalog.json',self.base/'detached-profiles'/f'{recipe.id}.json'):
                if path.is_symlink():
                    raise ValueError(tr('Métadonnées de catalogue liées à un autre emplacement ; dissociation refusée.'))
                changes.append((path,path.read_bytes() if path.exists() else None))
            stored = copy.deepcopy(self.data)
            stored.update({key: value for key, value in self.local_session.items()
                           if self.data[key] == self.saved[key]})
            stored.pop('rom')
            atomic_write(changes[1][0],json.dumps(stored,ensure_ascii=False,indent=2)+'\n')
            set_unlinked(self.base,recipe,True)
        elif recipe_for(rom):
            # A manually configured standard game can still match a catalogue
            # name. Removing it must not immediately re-add it by detection.
            path = self.base/'catalog.json'
            changes.append((path,path.read_bytes() if path.exists() else None))
            set_unlinked(self.base,recipe_for(rom),True)
        try:
            remove_profile(self.base,rom,roms)
        except Exception:
            for path,before in changes:
                path.unlink(missing_ok=True) if before is None else atomic_write(path,before.decode())
            raise
        self.rom = self.selected = self.data = self.saved = None
        self.filter = ''
        self.reload()
        if self.rows:
            self.select(next((p for p in self.rows if recipe and isinstance(p,CommonGame) and p.id==recipe.id),self.rows[0]))


class Pads:
    """SDL standardized mappings, with ES mappings for unrecognized devices."""
    def __init__(self, pg):
        self.pg, self.devices = pg, []
        self.online_shortcuts = False
        self.previous = set()
        self.raw = []
        self.family = 'xbox'
        self.timers = {}
        self.pressed_at = {}
        try:
            from pygame._sdl2 import controller
            self.controllers = controller
            controller.init()
            # LAN reopens SDL for pairing, link verification and startup.
            # Close game controllers before pygame tears down their joysticks.
            pg.register_quit(controller.quit)
        except ImportError:
            self.controllers = None
        self.refresh()

    def refresh(self):
        self.devices = []
        self.raw = []
        cfg = Path('/userdata/system/configs/emulationstation/es_input.cfg')
        try:
            configs = ET.parse(cfg).findall('inputConfig') if cfg.exists() else []
        except ET.ParseError:
            configs = []
        for i in range(self.pg.joystick.get_count()):
            stick = self.pg.joystick.Joystick(i)
            stick.init()
            profile = next((c for c in configs if c.get('deviceGUID', '').lower() == stick.get_guid().lower()), None)
            mapping = {n.get('name'): n.attrib for n in profile} if profile is not None else {}
            self.raw.append((stick, mapping))
            # Pygame 2.6.1 can segfault on Controller.name after an SDL restart.
            # Read the joystick name once while opening the device.
            name = stick.get_name().lower()
            family = 'ps' if any(n in name for n in ('dualsense', 'dualshock', 'playstation', 'sony', 'ps4', 'ps5')) else 'xbox'
            if i == 0 and not self.previous:
                self.family = family
            if self.controllers and self.controllers.is_controller(i):
                self.devices.append(('sdl', self.controllers.Controller(i), mapping, family))
            else:
                self.devices.append(('es', stick, mapping, family))
        self.previous.clear()

    @staticmethod
    def binding(pad, mapping):
        if not mapping:
            return False
        idx, value = int(mapping['id']), int(mapping['value'])
        if mapping['type'] == 'button':
            return bool(pad.get_button(idx))
        if mapping['type'] == 'axis':
            return pad.get_axis(idx)*value > .5
        if mapping['type'] == 'hat':
            x, y = pad.get_hat(idx)
            return {1:y>0, 2:x>0, 4:y<0, 8:x<0}.get(value, False)
        return False

    def poll(self, repeat_pages=False):
        held = set()
        for kind, pad, mapping, family in self.devices:
            try:
                was_held = held.copy()
                if kind == 'sdl':
                    if not pad.attached():
                        continue
                    if not (mapping.get('hotkey') or mapping.get('hotkeyenable')) and pad.get_button(5) and pad.get_button(6):
                        held.add('quit')
                    for action, button in [('ok', 0), ('back', 1), ('save', 2), ('search', 3), ('add', 4), ('launch', 6),
                                           ('guide', self.pg.CONTROLLER_BUTTON_RIGHTSTICK),
                                           ('prev', 9), ('next', 10), ('up', 11), ('down', 12), ('left', 13), ('right', 14)]:
                        if pad.get_button(button):
                            held.add(action)
                    if self.online_shortcuts:
                        if pad.get_button(self.pg.CONTROLLER_BUTTON_LEFTSTICK):
                            held.add('nickname')
                        if pad.get_axis(self.pg.CONTROLLER_AXIS_TRIGGERRIGHT) > 16000:
                            held.add('online_guide')
                        if pad.get_axis(self.pg.CONTROLLER_AXIS_TRIGGERLEFT) > 16000:
                            held.add('voice')
                    for axis, neg, pos in [(0, 'left', 'right'), (1, 'up', 'down')]:
                        value = pad.get_axis(axis)
                        if abs(value) > 16000:
                            held.add(neg if value < 0 else pos)
                else:
                    for action, name in [('ok', 'b'), ('back', 'a'), ('save', 'y'), ('search', 'x'),
                                         ('add', 'select'), ('launch', 'start'), ('prev', 'pageup'), ('next', 'pagedown'),
                                         ('guide', 'r3'),
                                         *([('nickname', 'l3'), ('online_guide', 'r2'), ('voice','l2')] if self.online_shortcuts else []),
                                         *[(a, a) for a in ('up', 'down', 'left', 'right')]]:
                        m = mapping.get(name)
                        if not m:
                            continue
                        idx, value = int(m['id']), int(m['value'])
                        if m['type'] == 'button':
                            active = pad.get_button(idx)
                        elif m['type'] == 'axis':
                            active = pad.get_axis(idx) * value > .5
                        elif m['type'] == 'hat':
                            x, y = pad.get_hat(idx)
                            active = {1: y > 0, 2: x > 0, 4: y < 0, 8: x < 0}.get(value, False)
                        else:
                            active = False
                        if active:
                            held.add(action)
                if held != was_held:
                    self.family = family
            except (self.pg.error, IndexError):
                continue
        for pad, mapping in self.raw:
            try:
                if self.binding(pad, mapping.get('hotkey') or mapping.get('hotkeyenable')) and self.binding(pad, mapping.get('start')):
                    held.add('quit')
            except (self.pg.error, IndexError, ValueError):
                continue
        if 'quit' in held:
            held = {'quit'}  # HK+Start must never launch a game or open the add menu.
        now = time.monotonic()
        actions = []
        for action in held:
            if action not in self.previous:
                actions.append(action)
                self.timers[action] = now + .35
                self.pressed_at[action] = now
            elif (action in ('up','down','left','right') or (repeat_pages and action in ('prev','next'))) and now >= self.timers.get(action,now):
                actions.append(action)
                self.timers[action] = now + .12
        self.previous = held
        return actions


def choose_session_screen(draw, settings, count, fallback, warning):
    """Collect session choices before starting any Wine instances."""
    try:
        import pygame as pg
    except ImportError:
        print(warning, flush=True)
        return fallback
    try:
        pg.display.init()
        pg.font.init()
        pg.joystick.init()
        screen=pg.display.set_mode((0,0),pg.FULLSCREEN)
    except pg.error:
        pg.quit()
        print(warning, flush=True)
        return fallback

    try:
        return draw(pg, screen, settings, count)
    finally:
        pg.quit()


def l4d2_modes(count):
    compatible = lambda mode: count <= lan.capacity('l4d2-goldberg', mode)
    modes = tuple(mode for mode in SESSION_MODES if mode == 'mutation' or compatible(mode))
    mutations = tuple(mode for mode in MUTATIONS if compatible(mode))
    return (('menu', *modes) if count <= 4 else modes), mutations


def choose_l4d2_session(settings, count):
    if count > 4 and (settings['campaign'] == 'menu' or settings['campaign_mode'] != 'versus'):
        settings = settings | dict(campaign='c1m1_hotel', campaign_mode='versus')
    return choose_session_screen(l4d2_session_screen, settings, count, l4d2_launch_options(settings),
                                 tr('Interface de partie Left 4 Dead 2 indisponible ; réglages du profil utilisés.'))


def choose_bo2_mode(settings, count, adapter=BO2):
    modes = tuple(mode for mode in SELECTABLE_MODES[adapter] if count <= lan.capacity(adapter, mode))
    mode = settings['mode'] if settings['mode'] in modes else modes[0]
    title = BLACK_OPS_TITLES[adapter]
    labels = {key: (tr('Zombies · 5–8 joueurs · cartes compatibles uniquement')
                    if key == 'plutonium-zm' and count > 4 else tr(BO2_MODES[key])) for key in modes}
    return choose_session_screen(mode_session_screen, dict(mode=mode, title=title, labels=labels), count, mode,
                                 tr('Sélecteur {p0} indisponible. Mode du profil utilisé.', p0=title))


def choose_nfsmw_mode(settings, count):
    choice = settings['multiplayer']
    if choice != 'ask':
        return choice
    if count > lan.capacity('nfsmw-lan', 'lan'):
        return 'together'
    labels = {'lan': tr('Courses LAN · 2 à 4 joueurs'), 'together': tr('Campagne Together · 2 à 8 joueurs')}
    screen = dict(mode='lan', title='NFS Most Wanted (2005)', labels=labels,
                  subtitle=tr('Choisissez le mode pour tous les joueurs. Relancez le jeu pour en changer.'))
    return choose_session_screen(mode_session_screen, screen, count, 'lan',
                                 tr('Sélecteur Most Wanted indisponible. Démarrage en courses LAN.'))


def draw_session_frame(pg, canvas, title, subtitle, text, orange, white, muted):
    canvas.fill((15,22,32))
    pg.draw.rect(canvas,(27,39,53),(36,26,1008,608),border_radius=26)
    pg.draw.rect(canvas,orange,(76,70,42,5),border_radius=2)
    text(title,52,white,76,88)
    text(subtitle,23,muted,77,158)


def mode_session_screen(pg, screen, settings, count):
    title = settings['title']
    pg.display.set_caption(f'{title} · Windows Party')
    pg.mouse.set_visible(False)
    canvas = pg.Surface((1080, 660))
    area = canvas.get_rect().fit(screen.get_rect())
    area.center = screen.get_rect().center
    clock = pg.time.Clock()
    pads = Pads(pg)
    pg.event.pump()
    pg.event.clear(pg.KEYDOWN)
    pads.poll()
    family = pads.family if pads.devices else 'keyboard'
    fonts = {size: pg.font.SysFont('DejaVu Sans', size, bold=size >= 28) for size in (20, 23, 28, 52)}
    orange, white, muted = (255, 177, 97), (239, 243, 246), (179, 194, 206)
    modes = tuple(settings['labels'])
    row = modes.index(settings['mode'])
    keymap = {pg.K_UP: 'up', pg.K_DOWN: 'down', pg.K_RETURN: 'ok', pg.K_ESCAPE: 'back', pg.K_F5: 'launch'}
    subtitle = settings.get('subtitle') or tr('Choisir le mode de jeu')

    def text(value, size, color, x, y, right=False):
        image = fonts[size].render(value, True, color)
        canvas.blit(image, (x - image.get_width() if right else x, y))

    while True:
        actions = []
        for event in pg.event.get():
            if event.type == pg.QUIT:
                return None
            if event.type in (pg.JOYDEVICEADDED, pg.JOYDEVICEREMOVED):
                pads.refresh()
            if event.type == pg.KEYDOWN and event.key in keymap:
                family = 'keyboard'
                actions.append(keymap[event.key])
        pad_actions = pads.poll()
        if pad_actions:
            family = pads.family
            actions.extend(pad_actions)
        for action in actions:
            if action in ('back', 'quit'):
                return None
            if action in ('ok', 'launch'):
                return modes[row]
            if action in ('up', 'down'):
                row = (row + (-1 if action == 'up' else 1)) % len(modes)

        draw_session_frame(pg, canvas, title, subtitle, text, orange, white, muted)
        for index, mode in enumerate(modes):
            y = 215 + index * 92
            rect = (76, y, 928, 71)
            pg.draw.rect(canvas, (56, 68, 83) if index == row else (34, 46, 60), rect, border_radius=12)
            if index == row:
                pg.draw.rect(canvas, orange, rect, width=2, border_radius=12)
            label = settings['labels'][mode]
            text(label, 28, orange if index == row else white, 102, y + 18)
        text(tr('{p0}  Lancer', p0=control_label('ok', family)), 20, muted, 78, 571)
        text(tr('{p0}  Retour', p0=control_label('back', family)), 20, muted, 1000, 571, right=True)
        screen.fill((15, 22, 32))
        screen.blit(pg.transform.smoothscale(canvas, area.size), area)
        pg.display.flip()
        clock.tick(30)


def l4d2_session_screen(pg, screen, settings, count):
    pg.display.set_caption('Left 4 Dead 2 · Windows Party')
    pg.mouse.set_visible(False)
    canvas=pg.Surface((1080,660))
    clock=pg.time.Clock()
    pads=Pads(pg)
    pg.event.pump()
    pads.poll()  # Ignore buttons still held from the EmulationStation launch.
    family=pads.family if pads.devices else 'keyboard'
    fonts={size:pg.font.SysFont('DejaVu Sans',size,bold=size>=28) for size in (20,23,28,52)}
    orange=(255,177,97)
    white=(239,243,246)
    muted=(179,194,206)
    area=canvas.get_rect().fit(screen.get_rect())
    area.center=screen.get_rect().center

    def text(value, size, color, x, y, right=False):
        image=fonts[size].render(value,True,color)
        canvas.blit(image,(x-image.get_width() if right else x,y))

    modes, mutations = l4d2_modes(count)
    selected=dict(mode=settings['campaign_mode'] if settings['campaign']!='menu' else 'menu',
                  campaign=settings['campaign'] if settings['campaign']!='menu' else 'c1m1_hotel',
                  arena=None,mutation=mutations[0],difficulty='normal')
    if selected['mode'] not in modes:
        selected['mode'] = 'versus'
    keymap={pg.K_UP:'up',pg.K_DOWN:'down',pg.K_LEFT:'left',pg.K_RIGHT:'right',
            pg.K_RETURN:'ok',pg.K_ESCAPE:'back',pg.K_F5:'launch'}
    row=0
    while True:
        mode=selected['mode']
        source_mode=selected['mutation'] if mode=='mutation' else mode
        choices=[('mode',tr('Mode de jeu'),modes)]
        if mode=='mutation':
            choices.append(('mutation',tr('Mutation'),mutations))
        if mode!='menu':
            maps=mode_maps(source_mode)
            map_key='arena' if source_mode in ARENA_MODES else 'campaign'
            if selected[map_key] not in maps:
                selected[map_key]=maps[0]
            choices.append((map_key,tr('Campagne' if map_key=='campaign' else 'Carte'),maps))
        else:
            map_key=None
        if mode in ('coop','realism'):
            choices.append(('difficulty',tr('Difficulté'),tuple(DIFFICULTIES)))
        row=min(row,len(choices))
        actions=[]
        for event in pg.event.get():
            if event.type==pg.QUIT:
                return None
            if event.type in (pg.JOYDEVICEADDED,pg.JOYDEVICEREMOVED):
                pads.refresh()
            if event.type==pg.KEYDOWN and event.key in keymap:
                family='keyboard'
                actions.append(keymap[event.key])
        pad_actions=pads.poll()
        if pad_actions:
            family=pads.family
            actions.extend(pad_actions)
        for action in actions:
            if action in ('back','quit'):
                return None
            if action=='launch' or (action=='ok' and row==len(choices)):
                return l4d2_launch_options(dict(campaign=selected[map_key] if map_key else 'menu',
                                                 campaign_mode='coop' if mode=='menu' else source_mode,
                                                 difficulty=selected['difficulty'] if mode in ('coop','realism') else None))
            if action in ('up','down'):
                row=(row+(-1 if action=='up' else 1))%(len(choices)+1)
            elif row<len(choices) and action in ('left','right','ok'):
                key,_,values=choices[row]
                selected[key]=values[(values.index(selected[key])+(-1 if action=='left' else 1))%len(values)]
                break  # Rebuild the rows when the mode or map changes.

        subtitle = tr('Partie locale · {p0} joueurs · hôte J{p1}', p0=count, p1=settings['host_player'])
        draw_session_frame(pg, canvas, 'Left 4 Dead 2', subtitle, text, orange, white, muted)
        for i,(key,title,_) in enumerate(choices):
            value=selected[key]
            if key=='mode':
                label=tr(CAMPAIGNS['menu'] if value=='menu' else SESSION_MODES[value])
            elif key=='campaign':
                label=label_value('l4d2.campaign',value)
            elif key=='arena':
                campaign,arena=ARENAS[value]
                label=f'{tr(CAMPAIGNS[campaign])} · {tr(arena)}'
            elif key=='mutation':
                label=tr(MUTATIONS[value])
            else:
                label=tr(DIFFICULTIES[value])
            y=215+i*76
            pg.draw.rect(canvas,(56,68,83) if i==row else (34,46,60),(76,y,928,61),border_radius=12)
            if i==row:
                pg.draw.rect(canvas,orange,(76,y,928,61),width=2,border_radius=12)
            text(title,23,white,102,y+16)
            text('‹  '+label+'  ›',23,orange if i==row else muted,977,y+16,right=True)
        if mode=='menu':
            text(tr('Choisissez le mode et le serveur dans le salon du jeu.'),20,muted,102,301)
        pg.draw.rect(canvas,orange if row==len(choices) else (56,68,83),(76,469,928,68),border_radius=12)
        text(tr('Lancer la partie locale'),28,(23,30,38) if row==len(choices) else white,102,486)
        text(tr('{p0}  Lancer',p0=control_label('launch',family)),20,muted,78,571)
        text(tr('{p0}  Retour',p0=control_label('back',family)),20,muted,1000,571,right=True)
        screen.fill((15,22,32))
        screen.blit(pg.transform.smoothscale(canvas,area.size),area)
        pg.display.flip()
        clock.tick(30)


def fit_image(pg, image, target):
    scale = min(target[0] / image.get_width(), target[1] / image.get_height())
    size = tuple(max(1, round(length * scale)) for length in image.get_size())
    if size == image.get_size():
        return image
    if image.get_bitsize() not in (24, 32):
        converted = pg.Surface(image.get_size(), pg.SRCALPHA, 32)
        converted.blit(image, (0, 0))
        image = converted
    return pg.transform.smoothscale(image, size)


class App:
    room_ticket = None
    hosting_ticket = None
    hosting_rom = None
    fh2_host_requested = False
    fh2_rooms = fh2_link = None
    fh2_confirm = False

    def __init__(self, base, rom=None, windowed=False):
        set_language(detect_language())
        self.keys = KEYS if get_language() == 'fr' else EN_KEYS
        import pygame as pg
        self.pg = pg
        pg.display.init()
        pg.font.init()
        pg.joystick.init()
        self.screen = pg.display.set_mode((1280, 800) if windowed else (0, 0), 0 if windowed else pg.FULLSCREEN)
        pg.display.set_caption(tr('Windows Party · Configurateur'))
        pg.mouse.set_visible(False)
        self.panels = {}
        self.resize_layout(self.screen.get_size())
        self.fonts = {s: pg.font.SysFont('DejaVu Sans', s) for s in (16, 18, 20, 22, 24, 28, 36)}
        self.render_text = lru_cache(maxsize=512)(self.render_label)
        self.clock = pg.time.Clock()
        self.model = Model(base, rom)
        self.online_name = online_name(base)
        import partydeck_voice as voice
        self.voice_config = voice.read(base)
        self.voice_panel = None
        self.template_volumes = dict(Master=40, MainMusic=100, SubMusic=100, Fanfare=100, SFX=100)
        template = Path(base) / 'templates/soh-common.json'
        if template.is_file():
            try:
                volumes = json.loads(template.read_text()).get('CVars', {}).get('gSettings', {}).get('Volume', {})
                self.template_volumes.update({key: value for key, value in volumes.items()
                                              if key in self.template_volumes and type(value) is int and 0 <= value <= 100})
            except (OSError, ValueError, AttributeError):
                pass
        self.sm64_template_volumes = dict(SM64_VOLUMES)
        try:
            for line in (Path(base)/'templates/sm64coopdx-common.txt').read_text().splitlines():
                parts = line.split()
                if len(parts)==2 and parts[0] in SM64_VOLUMES and parts[1].isdigit() and 0 <= int(parts[1]) <= 127:
                    self.sm64_template_volumes[parts[0]] = round(int(parts[1])*100/127)
        except OSError:
            pass
        self.pads = Pads(pg)
        self.input_mode = self.pads.family if self.pads.devices else 'keyboard'
        self.library = 0
        self.tab, self.row, self.pane = 0, 0, 'settings' if rom else 'library'
        self.running, self.accepted = True, False
        self.launch_requested = False
        self.single = False
        self.keyboard = None
        self.modal = None
        self.guide = None
        self.notice, self.notice_until = '', 0
        self.browser = None
        self.browser_rows = []
        self.browser_directories = set()
        self.pending = None
        self.missing = self.model.rom if rom is not None and not is_rom(self.model.rom) else None
        self.removal = None
        self.pending_common = None
        self.add_menu = None
        self.add_mode = None
        self.catalog_picker = None
        self.catalog_index = 0
        self.catalog_future = None
        self.library_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='party-library')
        self.uninstall_state = None
        self.uninstall_choice = 0
        self.uninstall_future = None
        self.uninstall_result = None
        self.desktop_open = False
        self.display_menu_open = False
        self.desktop_row = 0
        self.desktop_config = None
        self.desktop_outputs = []
        self.gpus = discover_gpus()
        self.desktop_runtime = ''
        self.update_future = None
        self.update_ready = self.restart_requested = False
        self.backup_rows = None
        self.backup_confirm = False
        self.storage_open = False
        self.storage_row = self.storage_page = 0
        self.storage_result = None
        self.storage_future = self.storage_pool = None
        self.storage_task = None
        self.game_cleanup = None
        self.launch_pending = False
        self.launch_error = None
        self.storage_config = None
        self.artwork_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='party-artwork')
        self.artwork_cache = OrderedDict()
        self.scrape_cache = {}
        self.artwork_request = None
        self.logo = None
        logo = Path(base) / 'assets/windows-party.png'
        if logo.exists():
            try:
                self.logo = fit_image(pg, pg.image.load(str(logo)).convert_alpha(), (260, 76))
            except (OSError, pg.error):
                pass
        if rom is None and self.model.rows:
            self.model.select(self.model.rows[0])
        if self.model.rom in self.model.rows:
            self.library = self.model.rows.index(self.model.rom)

    def toast(self, text):
        self.notice, self.notice_until = text, time.monotonic() + 5

    def available_tabs(self):
        if self.model.data and self.model.data.get('adapter') == fh2.ADAPTER:return (0,1,2,3)
        if self.model.data and self.model.data.get('adapter') == dying.ADAPTER:return (0,1,2)
        if self.model.data and self.model.data.get('adapter') == element.ADAPTER:return (0,1)
        if self.model.data and self.model.data.get('adapter') == fable3.ADAPTER:return (0,1,3)
        if self.model.data and self.model.data.get('adapter') == DST:return (0,1,3)
        if self.model.data and self.model.data.get('adapter') == 'celestenet':return (0,1,2)
        if self.model.data and self.model.data.get('adapter') == 'hollowknight-hkmultiplayer':return (0,1,2,3)
        if self.model.data and self.model.data.get('adapter') == BO1:
            return tuple(range(len(BO1_TABS)))
        if self.model.data and self.model.data.get('adapter') == D2R:return (0,1,2,4,3)
        if self.model.data and self.model.data.get('adapter') == nfsu2.ADAPTER:
            return (0,1,2)
        if self.model.data and self.model.data.get('adapter') == 'nfsmw-lan':return (0,1,2,4,3)
        if self.model.data and self.model.data.get('adapter') in (BO2, bo3.ADAPTER):return (0,1)
        if self.model.data and self.model.data.get('adapter') == 'l4d2-goldberg':
            return (0,1,2)
        if self.model.data and self.model.data.get('adapter') == 'sm64coopdx':
            return (0,1,2,3,4)
        if self.model.data and self.model.data.get('adapter') in WILLOW_TITLES:
            return (0,1,2)
        if self.model.data and self.model.data.get('adapter') == STORY_COOP:
            return (0,1,2,4,3)
        return (0,)

    def current_fields(self):
        rows=fields(self.tab,self.model.data.get('adapter','standard') if self.model.data else 'standard',
                    self.model.celeste_skins, self.model.story_skins,
                    session=self.model.data)
        network = (self.model.data or {}).get('play_mode') == 'lan'
        if network:
            rows = [r for r in rows if r[0] == 'fh2.host_player' or not r[0].endswith(('.host_player', '.private_lan'))]
            if self.model.data.get('adapter') == fable3.ADAPTER:
                rows = [r for r in rows if not r[0].endswith('.nearby_voice')]
        if self.model.data and self.model.data.get('adapter') == dying.ADAPTER:
            settings = self.model.data[dying.ADAPTER]
            if self.tab == 1 and not network:
                players = self.model.data.get('players', 'auto')
                if not settings['private_lan'] or players == '1':
                    rows = [r for r in rows if r[0] not in ('dying-light.host_player', 'dying-light.auto_join')]
                elif players in ('2', '3'):
                    rows = [(k, label, values[:int(players)] if k == 'dying-light.host_player' else values)
                            for k, label, values in rows]
            elif self.tab == 2:
                def visible(key):
                    split, _, field = key.partition('.')[2].partition('_')
                    if field == 'mode':
                        return True
                    return settings[f'{split}_mode'] == 'custom' and (
                        field in ('fov', 'hud_scale') or settings[f'{split}_hud_scale'] != 0)
                rows = [row for row in rows if visible(row[0])]
        if self.tab == 1 and self.model.data and self.model.data.get('adapter') == BL2:
            if self.model.data[BL2]['horizontal_mode'] != 'custom':
                rows = [row for row in rows if row[0].partition('.')[2] not in BL2_HORIZONTAL_CHOICES]
            if self.model.data[BL2]['portrait_mode'] != 'custom':
                rows = [row for row in rows if row[0].partition('.')[2] not in BL2_PORTRAIT_CHOICES]
        if self.model.data and self.model.data.get('adapter') == STORY_COOP:
            story = self.model.data[STORY_COOP]
            if story['vertical_hud_mode'] != 'custom':
                rows = [row for row in rows if row[0].partition('.')[2] not in STORY_HUD_SIZES]
            if not story['sync']:
                rows = [row for row in rows if not row[0].startswith(f'{STORY_COOP}.consumables.')]
            if story['camera_distance_mode'] != 'fixed':
                rows = [row for row in rows if row[0] != f'{STORY_COOP}.camera_distance']
        if self.tab == 3 and self.model.data and self.model.data.get('adapter') == BO1:
            if self.model.data['bo1']['team_total_bots']:
                rows = [row for row in rows if row[0] not in ('bo1.allies_bots', 'bo1.axis_bots')]
        if self.tab == 3 and self.model.data and self.model.data.get('adapter') == D2R:
            profile = self.model.data
            mode = profile[D2R]['hud_mode']
            visible = {'hud_mode', 'large_font', 'chat_font'}
            if profile['split'] == 'horizontal' and profile['lan_players' if network else 'players'] in ('auto', '2'):
                visible.add('ultrawide_hud')
            if mode in ('custom', 'original'):
                visible.add('text_scale')
            if mode == 'custom':
                visible.update(D2R_HUD)
            rows = [row for row in rows if row[0].rsplit('.', 1)[-1] in visible]
        return rows

    def resize_layout(self, size):
        self.layout_target = tuple(size)
        width, height = size
        if width / height >= 1440 / 900:
            logical_width, logical_height = round(900 * width / height), 900
        else:
            logical_width, logical_height = 1440, round(1440 * height / width)
        self.presented_frame = (self.screen if self.screen.get_bitsize() in (24, 32)
                                else self.pg.Surface(size, depth=32))
        self.canvas = self.pg.Surface((logical_width, logical_height)).convert(self.presented_frame)
        self.background = self.pg.Surface(self.canvas.get_size()).convert(self.presented_frame)
        self.panels.clear()
        for y in range(logical_height):
            row = round(y * 900 / logical_height)
            self.pg.draw.line(self.background, (10+row//130,14+row//140,25+row//70),
                              (0,y),(logical_width,y))
        for x in range(-900,logical_width+160,80):
            self.pg.draw.line(self.background,(20,27,43),(x,logical_height),(x+650,0))
        self.pg.draw.polygon(self.background,(22,45,61),[(0,0),(450,0),(290,7),(0,7)])
        self.pg.draw.polygon(self.background,(60,30,82),
            [(logical_width,logical_height),(logical_width-440,logical_height),
             (logical_width-280,logical_height-8),(logical_width,logical_height-8)])

    def layout_x(self, x):
        extra = self.canvas.get_width()-1440
        library_extra = min(260,round(extra*.65))
        if x <= 24:
            return round(x)
        if x <= 364:
            return round(24+(x-24)*(340+library_extra)/340)
        if x <= 386:
            return round(x+library_extra)
        if x <= 1416:
            return round(386+library_extra+(x-386)*(1030+extra-library_extra)/1030)
        return round(x+extra)

    def layout_point(self, x, y):
        return self.layout_x(x),round(y*self.canvas.get_height()/900)

    def layout_rect(self, rect):
        x,y,w,h = rect
        left,top = self.layout_point(x,y)
        right,bottom = self.layout_point(x+w,y+h)
        return left,top,right-left,bottom-top

    def load_artwork(self, rom, sizes):
        try:
            found = source_scrape(rom, self.scrape_cache)
        except (OSError, RuntimeError, ValueError, ET.ParseError):
            found = None

        def metadata(tags):
            if found:
                folder, game = found
                for tag in tags:
                    value = game.findtext(tag)
                    if value:
                        yield absolute_path(value, folder)

        def conventional(subdirs, suffixes, extensions):
            folders = dict.fromkeys((rom.parent, found[0])) if found else (rom.parent,)
            for folder in folders:
                for subdir in subdirs:
                    for suffix in suffixes(subdir):
                        for extension in extensions:
                            yield folder / subdir / (rom.stem + suffix + extension)

        def image(candidates, size):
            for path in dict.fromkeys(candidates):
                try:
                    if path.is_file():
                        return fit_image(self.pg, self.pg.image.load(str(path)), size)
                except (OSError, ValueError, self.pg.error):
                    continue
            return None

        logo = image((*metadata(('marquee', 'wheel', 'clearlogo', 'logo')),
                      *conventional(('media/marquee', 'media/wheel', 'media/wheels', 'media/clearlogo',
                                     'media/logos', 'images'),
                                    lambda folder: ('-marquee', '-wheel', '-clearlogo', '-logo')
                                    + (() if folder == 'images' else ('',)), ('.png', '.webp'))), sizes[0])
        cover = image((*metadata(('boxart', 'box2d')),
                       *conventional(('media/box2d', 'media/boxart', 'images', 'media/images'),
                                     lambda _: ('-boxart', '-box2d', ''), ('.png',)),
                       *metadata(('image', 'thumbnail'))), sizes[1 if logo is not None else 2])
        return cover, logo

    def poll_artwork(self):
        if self.artwork_request is None:
            return False
        key, future = self.artwork_request
        if not future.done():
            return False
        self.artwork_request = None
        self.artwork_cache[key] = future.result()
        self.artwork_cache.move_to_end(key)
        if len(self.artwork_cache) > 48:
            self.artwork_cache.popitem(last=False)
        return True

    def artwork(self):
        rom = self.model.rom
        areas = tuple(self.pg.Rect(self.layout_rect(rect)) for rect in
                      ((194, 38, 156, 194), (38, 30, 144, 210), (38, 30, 312, 210)))
        sizes = tuple(area.size for area in areas)
        key = (rom, sizes)
        if self.artwork_request is not None and self.artwork_request[0] != key:
            self.artwork_request[1].cancel()
            self.artwork_request = None
        if rom is not None and key not in self.artwork_cache and self.artwork_request is None:
            self.artwork_request = key, self.artwork_pool.submit(self.load_artwork, rom, sizes)
        cover, logo = self.artwork_cache.get(key, (None, None))
        if key in self.artwork_cache:
            self.artwork_cache.move_to_end(key)
        return cover, logo, areas

    def draw_cover(self):
        self.box((24, 22, 340, 226), (12, 19, 31))
        cover, logo, areas = self.artwork()
        rom = self.model.rom
        for surface, area in ((logo, areas[0]), (cover, areas[1 if logo is not None else 2])):
            if surface is not None:
                self.canvas.blit(surface, surface.get_rect(center=area.center))
        if cover is None:
            if rom is None:
                label = tr('Sélectionnez un jeu')
            elif self.artwork_request is not None:
                return
            else:
                label = tr('Jaquette indisponible')
            if logo is None:
                self.text(label, 60, 125, 16, (142, 160, 184), 270)
            else:
                for index, line in enumerate(textwrap.wrap(label, width=17)):
                    self.text(line, 38, 112 + index * 22, 16, (142, 160, 184), 144)

    def library_title(self, value, x, y, width):
        # Smaller type plus two lines keeps long game names readable without
        # stretching glyphs or borrowing space from the settings pane.
        font = self.fonts[16]
        available = self.layout_x(x+width)-self.layout_x(x)
        value = str(value)
        if font.size(value)[0] <= available:
            self.text(value,x,y+3,16,width=width)
            return
        cut = len(value)
        while cut > 1 and font.size(value[:cut])[0] > available:
            cut -= 1
        space = value.rfind(' ',0,cut+1)
        if space > cut//2:
            cut = space
        self.text(value[:cut].rstrip(),x,y-2,16,width=width)
        self.text(value[cut:].lstrip(),x,y+18,16,width=width)

    def text(self, value, x, y, size=24, color=(228, 234, 247), width=1000):
        width = self.layout_x(x+width)-self.layout_x(x)
        x, y = self.layout_point(x, y)
        self.canvas.blit(self.render_text(str(value), size, color, width), (x, y))

    def render_label(self, value, size, color, width):
        font = self.fonts[size]
        while value and font.size(value)[0] > width:
            value = value[:-2] + '…' if len(value) > 2 else ''
        return font.render(value, True, color)

    def box(self, rect, color, border=None):
        rect = self.layout_rect(rect)
        x, y, w, h = rect
        key = (w, h, color)
        if key not in self.panels:
            panel = self.pg.Surface((w,h), self.pg.SRCALPHA)
            for row in range(h):
                t = row / max(1, h-1)
                shine = 1.22 - .4*t + .16*math.exp(-((t-.16)/.07)**2)
                shade = tuple(min(255, int(v*shine)) for v in color)
                self.pg.draw.line(panel, shade, (0,row), (w,row))
            mask = self.pg.Surface((w,h), self.pg.SRCALPHA)
            self.pg.draw.rect(mask, (255,255,255), (0,0,w,h), border_radius=12)
            panel.blit(mask, (0,0), special_flags=self.pg.BLEND_RGBA_MULT)
            self.pg.draw.rect(panel, (83,98,124,90), (0,0,w,h), 1, border_radius=12)
            self.pg.draw.line(panel, (123,142,172,90), (14,1), (w-15,1))
            self.panels[key] = panel
        self.canvas.blit(self.panels[key], (x,y))
        if border:
            self.pg.draw.rect(self.canvas, border, rect, 2, border_radius=12)

    def hint(self, action, label, x, y, width=220):
        draw = self.pg.draw
        ps = self.input_mode == 'ps'
        colors = {'ok':(95,216,164), 'back':(255,121,126), 'save':(111,177,255), 'search':(242,208,109)}
        color = colors.get(action, (167,187,219))
        center = self.layout_point(x+16,y+16)
        if self.input_mode == 'keyboard':
            badge = control_label(action, 'keyboard')
            badge_width = self.fonts[16].size(badge)[0]+18
            self.box((x-3,y,badge_width,32), (38,47,65), (107,128,157))
            self.text(badge, x+5, y+5, 16, color, badge_width-10)
        elif action in colors:
            draw.circle(self.canvas, (15,22,35), center, 17)
            draw.circle(self.canvas, color, center, 16, 2)
            if ps:
                if action == 'ok':
                    draw.line(self.canvas, color, self.layout_point(x+10,y+10), self.layout_point(x+22,y+22), 3)
                    draw.line(self.canvas, color, self.layout_point(x+22,y+10), self.layout_point(x+10,y+22), 3)
                elif action == 'back':
                    draw.circle(self.canvas, color, center, 8, 2)
                elif action == 'save':
                    draw.rect(self.canvas, color, self.layout_rect((x+8,y+8,16,16)), 2)
                else:
                    draw.polygon(self.canvas, color, [self.layout_point(x+16,y+6),self.layout_point(x+25,y+23),self.layout_point(x+7,y+23)], 2)
            else:
                self.text({'ok':'A','back':'B','save':'X','search':'Y'}[action], x+9, y+3, 20, color, 25)
        else:
            badge = control_label(action, self.input_mode)
            badge_width = 64 if action == 'tabs' else 90 if ps else 72
            self.box((x-3,y,badge_width,32), (38,47,65), (107,128,157))
            self.text(badge, x+2, y+5, 16, color, badge_width-8)
        label_offset = 45 if action in colors and self.input_mode != 'keyboard' else badge_width+8
        self.text(label, x+label_offset, y+3, 20, width=max(0,width-label_offset))

    def help_context(self):
        if not self.keyboard:
            if self.fh2_rooms:
                return 'fh2-rooms'
            if self.fh2_confirm:
                return 'fh2-publish'
            if self.fh2_link:
                return {'waiting': 'fh2-wait', 'paired': 'fh2-relink', 'linked': 'fh2-linked'}.get(
                    self.fh2_link.state, 'fh2-pair')
        if self.guide is not None:
            return 'guide'
        if self.uninstall_state:return ('uninstall-running' if self.uninstall_state=='running' else 'uninstall-done' if self.uninstall_state=='done' else 'uninstall')
        if self.update_future is not None:return 'update-running'
        if self.update_ready:return 'update-done'
        if self.game_cleanup is not None:
            return 'game-cleanup'
        return ('remove' if self.removal else 'storage-error' if self.launch_error else 'confirm' if self.modal else
                'relink' if isinstance(self.missing, Path) else 'missing' if self.missing is not None else
                'keyboard' if self.keyboard else 'add' if self.add_menu is not None else 'catalog' if self.catalog_picker is not None else 'browser' if self.browser is not None else
                'desktop' if self.desktop_open else 'storage' if self.storage_open else 'main')

    def has_guide(self):
        return bool(self.model.data) or isinstance(self.model.selected, CommonGame)

    def footer_rect(self, index):
        step = 245 if self.has_guide() else 327
        return (416 + index * step, 750, step - 13, 36)

    def open_guide(self):
        if not self.has_guide():
            return
        data = self.model.data or {'adapter': self.model.selected.adapter}
        self.guide = GameGuide(self.pg, data, tab_title)

    def open_controls(self):
        try:
            self.guide = ElementGuide(self.pg, self.model.base)
        except (OSError, self.pg.error):
            self.guide.error = tr('Guide de la manette indisponible.')

    def guide_click(self, position):
        if self.voice_panel is not None:
            return
        if isinstance(self.guide, GameGuide):
            action = self.guide.click(self.screen, position)
            if action:
                self.action(action)
        elif self.guide is not None:
            if self.guide.click(self.screen, position):
                self.action('back')
        elif self.has_guide() and self.help_context() == 'main' and not self.launch_pending:
            point = tuple(v * logical // actual for v, logical, actual in
                          zip(position, self.canvas.get_size(), self.screen.get_size()))
            if self.pg.Rect(self.layout_rect(self.footer_rect(3))).collidepoint(point):
                self.action('guide')

    def open_desktop(self):
        try:
            self.desktop_config=desktop_settings(self.model.base)
            self.desktop_session = es.read()[0]
            self.desktop_outputs=discover_outputs()
            self.gpus = discover_gpus()
            self.desktop_runtime=runtime_version(self.model.base)
            self.display_menu_open=False
            self.desktop_open=True
            self.desktop_row=0
        except (OSError,ValueError) as error:self.toast(str(error))

    def edit_online_name(self):
        def remember(text):
            self.online_name = save_online_name(self.model.base, text)
            self.toast(tr('Pseudo en ligne enregistré.') if self.online_name else tr('Nom de J1 rétabli en ligne.'))
        self.edit(tr('Pseudo en ligne · 15 caractères maximum · Vide pour utiliser le nom de J1'),
                  self.online_name, remember)

    def open_voice(self):
        from partydeck_voice_panel import Panel
        self.voice_panel = Panel(self)

    def set_global_code(self, text):
        self.model.global_code = lan.save_global_code(self.model.base, text)
        self.model.refresh_session()
        self.row = 0

    def desktop_action(self,action):
        if self.backup_rows is not None:
            self.backup_action(action)
            return
        rows = DISPLAY_ROWS if self.display_menu_open else DESKTOP_TITLES
        if action=='back':
            if self.display_menu_open:
                self.display_menu_open = False
                self.desktop_row = DESKTOP_TITLES.index(DISPLAY_MENU)
            else:
                self.desktop_open=False
        elif action in ('up','down'):
            self.desktop_row=(self.desktop_row+(1 if action=='down' else -1))%len(rows)
        elif action in ('ok','left','right'):
            row = rows[self.desktop_row]
            if row == 'Sauvegardes PartyDeck':
                if action == 'ok':
                    self.switch(self.open_backups)
                return
            if row == DISPLAY_MENU:
                if action == 'ok':
                    self.display_menu_open = True
                    self.desktop_row = 0
                return
            if row == 'DÉSINSTALLER WINDOWS PARTY':
                if action=='ok':self.request_uninstall()
                return
            if row in ('METTRE À JOUR PARTYDECK', 'METTRE À JOUR LE RUNTIME'):
                if action == 'ok':
                    integration = row == 'METTRE À JOUR PARTYDECK'
                    self.switch(lambda: self.start_update(integration=integration))
                return
            if row == 'ACTUALISER LES ÉCRANS':
                self.desktop_outputs=discover_outputs()
                self.gpus = discover_gpus()
                return
            if row == VOICE_TITLE:
                if action == 'ok':
                    self.open_voice()
                return
            if row == ONLINE_NAME:
                if action == 'ok':
                    self.edit_online_name()
                return
            if row == GLOBAL_CODE:
                if action == 'ok':
                    self.edit(tr('Code LAN global · 10 à 24 lettres ou chiffres'), self.model.global_code,
                              self.set_global_code)
                return
            if row in SESSION_ROWS:
                key = SESSION_ROWS[row]
                choices = (None, *es.OPTIONS[key][1])
                index = choices.index(self.desktop_session.get(key))
                value = choices[(index + (-1 if action == 'left' else 1)) % len(choices)]
                try:
                    es.write({key: value})
                    self.desktop_session = es.read()[0]
                    self.model.refresh_session()
                    self.row = 0
                except (OSError, ValueError) as error:
                    self.toast(str(error))
                return
            if row == AUTO_UPDATE:
                key, values = 'auto_update', [False, True]
            elif row == 'GPU par défaut':
                key, values = 'gpu', gpu_choices(self.gpus, self.desktop_config['gpu'])
            else:
                key = row if row in PLAYER_OUTPUT_KEYS else 'output'
                values = output_choices(self.desktop_outputs,self.desktop_config[key])
            value=values[(values.index(self.desktop_config[key])+(-1 if action=='left' else 1))%len(values)]
            candidate=dict(self.desktop_config,**{key:value})
            try:
                save_desktop_settings(self.model.base,candidate)
                self.desktop_config=candidate
            except (OSError,ValueError) as error:self.toast(str(error))

    def open_backups(self):
        try:
            self.backup_rows = [None, *sorted(default_dir(Layout()).glob('*.zip'), reverse=True)]
        except OSError as error:
            self.toast(str(error))
            return
        self.backup_confirm = False
        self.desktop_row = 0

    def backup_action(self, action):
        if self.storage_future is not None:
            return
        if action == 'back':
            if self.backup_confirm:
                self.backup_confirm = False
            else:
                self.backup_rows = None
                self.desktop_row = DESKTOP_TITLES.index('Sauvegardes PartyDeck')
        elif action in ('up', 'down') and not self.backup_confirm:
            self.desktop_row = (self.desktop_row + (1 if action == 'down' else -1)) % len(self.backup_rows)
        elif action == 'ok':
            archive = self.backup_rows[self.desktop_row]
            if archive and not self.backup_confirm:
                self.backup_confirm = True
                return
            layout = Layout()
            if archive is None:
                archive = default_dir(layout) / time.strftime('PartyDeck-%Y%m%d-%H%M%S.zip')
                task, operation = 'backup-export', export_archive
            else:
                task, operation = 'backup-import', restore_archive
            if self.storage_pool is None:
                self.storage_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='party-backup')
            self.backup_confirm = False
            self.storage_task = task
            self.storage_future = self.storage_pool.submit(operation, layout, archive)

    def draw_backups(self):
        self.text(tr('Sauvegardes PartyDeck'),416,161,28,width=960)
        self.text(str(default_dir(Layout())),418,215,20,width=950)
        if self.storage_future is not None:
            self.text(tr('Opération en cours…'),418,300,24,width=950)
            return
        if self.backup_confirm:
            self.text(self.backup_rows[self.desktop_row].name,418,290,22,width=950)
            self.text(tr('Restaurer cette archive et redémarrer le configurateur ?'),418,350,22,width=950)
            self.text(tr('Les anciens dossiers seront conservés. Validez ou revenez en arrière.'),418,410,18,width=950)
            return
        first = max(0, self.desktop_row - 5)
        for index, archive in enumerate(self.backup_rows[first:first+6], first):
            y = 270 + (index-first)*65
            self.box((410,y-8,986,58),(38,64,86) if self.desktop_row == index else (25,33,50))
            self.text(archive.name if archive else tr('Créer une sauvegarde complète'),430,y,22,width=925)
        self.text(tr('Pour restaurer, choisissez votre archive ZIP dans la liste.'),418,728,18,width=950)

    def draw_desktop(self):
        if self.backup_rows is not None:
            self.draw_backups()
            return
        rows = DISPLAY_ROWS if self.display_menu_open else DESKTOP_TITLES
        heading = tr(DISPLAY_MENU) if self.display_menu_open else tr('PARAMÈTRES WINDOWS PARTY')
        self.text(heading,416,161,28,width=960)
        self.text(tr('Réglages globaux · enregistrés automatiquement'),418,215,20,width=950)
        first = max(0, self.desktop_row - 5)
        for index,title in enumerate(rows[first:first+6], first):
            y=270+(index-first)*71
            focused=self.desktop_row==index
            self.box((410,y-8,986,65),(38,64,86) if focused else (25,33,50),(90,210,229) if focused else None)
            player_output = title in PLAYER_OUTPUT_KEYS
            label = tr('Écran de J{n}', n=PLAYER_OUTPUT_KEYS.index(title)+1) if player_output else tr(title)
            self.text(label,430,y,24,width=925)
            if title == DISPLAY_MENU:
                self.text('›',1350,y,24)
            if title in SESSION_ROWS:
                key = SESSION_ROWS[title]
                selected = self.desktop_session.get(key)
                value = label_value(key, selected) if selected else tr('Par jeu')
                if key == 'play_mode' and selected == 'online':
                    value = tr('Online')
                self.text('‹ '+value+' ›',445,y+32,20,(144,223,234),910)
            if title == ONLINE_NAME:
                self.text(self.online_name or tr('Nom de J1'),445,y+32,20,(144,223,234),910)
            if title == VOICE_TITLE:
                from partydeck_voice_panel import label
                self.text(tr('En ligne · {online}     LAN · {lan}',online=label(self.voice_config['online']),
                             lan=label(self.voice_config['lan'])),445,y+32,20,(144,223,234),910)
                self.text('›',1350,y,24)
            if title == GLOBAL_CODE:
                value = tr('Défini · Afficher ou modifier') if self.model.global_code else tr('Par jeu')
                self.text(value,445,y+32,20,(144,223,234),910)
            if title == AUTO_UPDATE:
                value = label_value('auto_update', self.desktop_config['auto_update'])
                self.text('‹ '+value+' ›',445,y+32,20,(144,223,234),910)
            if player_output:
                name = self.desktop_config[title]
                value = tr('Écran des jeux') if name == 'auto' else output_label(self.desktop_outputs, name)
                self.text('‹ '+value+' ›',445,y+32,20,(144,223,234),910)
            elif title in ('Écran des jeux', 'GPU par défaut'):
                value=(output_label(self.desktop_outputs,self.desktop_config['output']) if title == 'Écran des jeux'
                       else gpu_label(self.gpus, self.desktop_config['gpu']))
                self.text('‹ '+value+' ›',445,y+32,20,(144,223,234),910)
            if title == 'METTRE À JOUR LE RUNTIME':
                value = tr('Release officielle · {p0}', p0=self.desktop_runtime or tr('version intégrée'))
                self.text(value,445,y+29,20,(144,223,234),910)
        if self.display_menu_open:
            self.text(tr('Écran indisponible : repli sur un écran actif, choix conservé.'),418,710,16,width=950)
            self.text(tr('Reconnexion : placement des jeux réajusté automatiquement.'),418,735,16,width=950)
        elif rows[self.desktop_row] == VOICE_TITLE:
            self.text(tr('Choisissez votre micro et votre sortie vocale. Activez le vocal séparément en ligne et en LAN.'),418,710,16,width=950)
        elif rows[self.desktop_row] == ONLINE_NAME:
            self.text(tr('Sur ce PC, pour héberger ou rejoindre. Laissez vide pour utiliser le nom de J1.'),418,710,16,width=950)
        elif rows[self.desktop_row] == GLOBAL_CODE:
            self.text(tr('Saisissez le même code sur les deux PC. Videz le champ pour rétablir les codes par jeu.'),418,710,16,width=950)
            self.text(tr('Le code active l’association manuelle sauf si ES impose la détection automatique.'),418,735,16,width=950)
        elif rows[self.desktop_row] in SESSION_ROWS:
            self.text(tr('Partagé avec EmulationStation. Le choix du jeu est prioritaire.'),418,710,16,width=950)
            hint = (tr('Online ouvre les salons du jeu. Choisissez Split ou LAN pour les jeux incompatibles.')
                    if self.desktop_session.get('play_mode') == 'online' else tr('Par jeu rétablit les réglages des profils.'))
            self.text(hint,418,735,16,width=950)
        else:
            self.text(tr('Le GPU choisi s’applique à tous les jeux. Automatique privilégie le GPU dédié.'),418,760,16,width=950)

    def start_update(self, *, integration=False):
        if self.storage_future is not None:
            self.toast(tr('Attendez la fin de l’analyse ou du nettoyage.'))
            return
        if self.storage_pool is None:
            self.storage_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='party-update')
        self.update_future = self.storage_pool.submit(update_installation, self.model.base, integration=integration)

    def poll_update(self):
        if self.update_future is None or not self.update_future.done():
            return
        future, self.update_future = self.update_future, None
        try:
            self.update_ready = future.result()
            if not self.update_ready:
                self.toast(tr('PartyDeck est déjà à jour.'))
        except (OSError, RuntimeError) as error:
            self.toast(str(error))

    def request_uninstall(self):
        if self.storage_future is not None:
            self.toast(tr('Attendez la fin de l’analyse ou du nettoyage.'))
            return
        try:
            from partydeck_uninstall import preview
            preview(self.model.base)
            self.uninstall_state='confirm'
            self.uninstall_choice=0
        except (OSError,ValueError,RuntimeError,ET.ParseError) as error:self.toast(str(error))

    def uninstall_action(self,action):
        if self.uninstall_state=='running':return
        if self.uninstall_state in ('done','error'):
            if action in ('ok','back'):
                if self.uninstall_state=='done':
                    self.launch_requested=self.accepted=False
                    self.running=False
                else:self.uninstall_state=None
            return
        if action=='back':self.uninstall_state=None
        elif action in ('left','right','up','down'):self.uninstall_choice=1-self.uninstall_choice
        elif action=='ok':
            if self.uninstall_choice==0:
                self.uninstall_state=None
                return
            from partydeck_uninstall import execute
            if self.storage_pool is None:
                self.storage_pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='party-uninstall')
            self.uninstall_state='running'
            self.uninstall_future=self.storage_pool.submit(execute)

    def poll_uninstall(self):
        if self.uninstall_future is None or not self.uninstall_future.done():return
        future,self.uninstall_future=self.uninstall_future,None
        try:
            self.uninstall_result=future.result()
            self.uninstall_state='done'
        except Exception as error:
            self.uninstall_result=str(error)
            self.uninstall_state='error'

    def draw_uninstall(self):
        self.box((180,230,1080,495),(27,36,54),(244,164,128))
        titles={'confirm':'DÉSINSTALLER WINDOWS PARTY ?','running':'DÉSINSTALLATION EN COURS…',
                'done':'DÉSINSTALLATION TERMINÉE','error':'DÉSINSTALLATION INTERROMPUE'}
        self.text(tr(titles[self.uninstall_state]),210,255,28,width=1015)
        if self.uninstall_state=='confirm':
            lines=('Supprime l’application, les caches, les profils et les raccourcis.',
                   'Retire le système Windows Party d’EmulationStation.',
                   'Conserve les sauvegardes et les préfixes contenant la progression.',
                   'Les jeux Windows d’origine et les outils partagés restent intacts.')
            for i,line in enumerate(lines):self.text(tr(line),210,320+i*52,20,width=1015)
            for i,label in enumerate(('ANNULER','DÉSINSTALLER')):
                self.box((220+i*495,590,470,65),(55,90,112) if self.uninstall_choice==i else (33,44,62),
                         (244,164,128) if self.uninstall_choice==i else None)
                self.text(tr(label),245+i*495,610,24,width=425)
        elif self.uninstall_state=='running':
            self.text(tr('Mise à l’abri des sauvegardes et nettoyage…'),210,350,24,width=1015)
            self.text(tr('Ne fermez pas le configurateur pendant cette opération.'),210,410,20,width=1015)
            dot=int(time.monotonic()*3)%8
            self.box((220+dot*115,540,90,12),(111,222,236))
        elif self.uninstall_state=='done':
            self.text(tr('Sauvegardes et progression conservées.'),210,340,24,width=1015)
            self.text(tr('Redémarrez EmulationStation pour actualiser les systèmes.'),210,405,20,width=1015)
            if self.uninstall_result.get('leftovers'):
                self.text(tr('Des fichiers personnels restent dans le dossier Windows Party.'),210,465,16,width=1015)
            self.text(tr('Valider pour fermer le configurateur.'),210,590,24,width=1015)
        else:
            for i,line in enumerate(textwrap.wrap(str(self.uninstall_result),width=85)[:7]):
                self.text(line,210,330+i*35,20,width=1015)
            self.text(tr('Les données mises à l’abri restent dans les sauvegardes.'),210,610,16,width=1015)

    def storage_job(self, task='scan', *, rom=None, include_saves=False):
        if self.storage_future is not None:
            self.toast(tr('Analyse / nettoyage en cours…'))
            return
        if self.storage_pool is None:
            self.storage_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='party-storage')
        self.storage_task = task
        if task == 'launch':
            self.storage_future = self.storage_pool.submit(prepare_launch, self.model.base)
        elif task == 'scan':
            self.storage_future = self.storage_pool.submit(storage_snapshot, self.model.base)
        elif task == 'game':
            self.storage_future = self.storage_pool.submit(clean_game, self.model.base, rom, include_saves=include_saves)
        elif task == 'l4d2-config':
            self.storage_future = self.storage_pool.submit(reset_l4d2_config, self.model.base, rom)
        else:
            self.storage_future = self.storage_pool.submit(clean_storage, self.model.base, task == 'purge')

    def poll_storage(self):
        if self.storage_future is None or not self.storage_future.done():
            return
        future, task = self.storage_future, self.storage_task
        self.storage_future = None
        try:
            result = future.result()
            if task == 'launch':
                if self.launch_pending:
                    self.accepted = True
                    self.launch_requested = not self.single
                    self.running = False
                self.launch_pending = False
            elif task == 'backup-export':
                self.open_backups()
                self.toast(tr('Archive créée : {p0}', p0=result.name))
            elif task == 'backup-import':
                self.restart_requested = True
                self.running = False
            elif task == 'scan':
                self.storage_result = result
                games = len(result['games'])
                self.storage_row = min(self.storage_row, STORAGE_GAME_ROW + games - 1)
                self.storage_page = min(self.storage_page, max(0, (games - 1) // 3))
            elif task == 'game':
                self.toast(tr('Nettoyage du jeu terminé.') if result else tr('Aucune donnée à nettoyer pour ce jeu.'))
            elif task == 'l4d2-config':
                self.toast(tr('Fichiers config.cfg mis de côté · {p0}',p0=result) if result else
                           tr('Aucun config.cfg privé trouvé pour ce jeu.'))
            else:
                self.toast(tr('{p0} libérés · {p1} erreurs · sauvegardes conservées', p0=human(result['freed']), p1=len(result['errors'])))
                self.storage_job()
        except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, EOFError, KeyError, tarfile.TarError) as error:
            self.launch_pending = False
            if task == 'launch':
                self.launch_error = str(error)
            else:
                self.toast(str(error))
        finally:
            if task == 'game':
                self.storage_row = STORAGE_GAME_ROW - 1
                self.storage_job()

    def open_storage(self):
        try:
            self.storage_config = storage_settings(self.model.base)
        except (OSError, ValueError) as error:
            self.toast(str(error))
            return
        self.storage_open, self.storage_row, self.storage_page = True, 0, 0
        self.storage_job()

    def storage_action(self, action):
        games = self.storage_result['games'] if self.storage_result else []
        if action == 'back':
            self.storage_open = False
            return
        if action in ('prev', 'next'):
            pages = max(1, (len(games) + 2) // 3)
            self.storage_page = (self.storage_page + (1 if action == 'next' else -1)) % pages
            if self.storage_row >= STORAGE_GAME_ROW:
                self.storage_row = STORAGE_GAME_ROW + self.storage_page * 3
        elif action in ('up', 'down'):
            self.storage_row = (self.storage_row + (1 if action == 'down' else -1)) % (STORAGE_GAME_ROW + len(games))
            if self.storage_row >= STORAGE_GAME_ROW:
                self.storage_page = (self.storage_row - STORAGE_GAME_ROW) // 3
        elif action in ('left', 'right', 'ok'):
            if self.storage_row >= STORAGE_GAME_ROW:
                if action == 'ok':
                    if self.storage_future is not None:
                        self.toast(tr('Analyse / nettoyage en cours…'))
                    else:
                        game = games[self.storage_row - STORAGE_GAME_ROW]
                        self.game_cleanup = dict(game=game, choice=0, confirming=False)
                return
            if self.storage_row >= len(STORAGE_OPTIONS):
                if action == 'ok':
                    self.storage_job(STORAGE_ACTIONS[self.storage_row - len(STORAGE_OPTIONS)][0])
                return
            key = STORAGE_OPTIONS[self.storage_row][0]
            value = self.storage_config[key]
            def apply(value):
                candidate = dict(self.storage_config, **{key: value})
                save_storage_settings(self.model.base, candidate)
                self.storage_config = candidate
            try:
                if type(value) is bool:
                    apply(not value)
                elif action == 'ok':
                    def entered(text):
                        apply(int(text))
                    self.edit(tr('Valeur en Mio (0 = ') + (tr('seuil désactivé') if key == 'reserve_mib' else tr('aucune rétention')) + ')', value, entered)
                else:
                    step = {'cache_mib':256, 'logs_mib':32, 'reserve_mib':512}[key]
                    apply(max(0, min(1048576, value + (-step if action == 'left' else step))))
            except (OSError, ValueError) as error:
                self.toast(str(error))

    def draw_storage(self):
        self.text(tr('STOCKAGE WINDOWS PARTY'), 416, 161, 28, width=960)
        result = self.storage_result
        if result:
            self.text(tr('Occupé : ') + human(result['total']) + tr(' · hors jeux Windows d’origine'), 418, 204, 20, width=960)
            self.text(' · '.join(human(d['free']) + tr(' libres sur ') + d['path'] for d in result['disks']),
                      418, 237, 16, (159,213,227), 955)
            c = result['categories']
            self.text(tr('Sauvegardes {p0} · Bottles {p1} · Runtime {p2}', p0=human(c['persistent']), p1=human(c.get('bottles',0)), p2=human(c['runtime'])),
                      418, 266, 16, width=955)
            self.text(tr('Caches {p0} · Journaux {p1} · Installation {p2}', p0=human(c['cache']), p1=human(c['logs']), p2=human(c['installation'])), 418, 290, 16, width=955)
        else:
            self.text(tr('Analyse du disque en cours…'), 418, 221, 20, width=955)
        for index, (key, title) in enumerate(STORAGE_OPTIONS):
            y = 322+index*34
            focused = self.storage_row == index
            self.box((410,y-5,986,31), (38,64,86) if focused else (25,33,50), (90,210,229) if focused else None)
            self.text(tr(title),430,y,20,width=690)
            value = self.storage_config[key]
            self.text('‹ ' + ((tr('Activé') if value else tr('Désactivé')) if type(value) is bool else str(value)) + ' ›',
                      1130,y,20,(144,223,234),240)
        for index, (_, title) in enumerate(STORAGE_ACTIONS):
            focused = self.storage_row == index+len(STORAGE_OPTIONS)
            self.box((416+index*327,533,314,40),(35,75,92), (134,236,238) if focused else None)
            self.text(tr(title),430+index*327,543,16,width=290)
        if self.storage_row < len(STORAGE_OPTIONS) and STORAGE_OPTIONS[self.storage_row][0] == 'keep_latest_runner':
            self.text(tr('Jeux .wsquashfs · les sauvegardes internes aux anciennes bottles sont supprimées.'),418,588,16,width=960)
        else:
            self.text(tr('Le nettoyage des caches conserve les sauvegardes, préfixes et réglages.'),418,588,16,width=960)
        if self.storage_future is not None:
            self.text(tr('Analyse en cours…') if self.storage_task == 'scan' else tr('Nettoyage en cours…'),418,614,16,(141,220,234),950)
        else:
            self.text(tr('JEUX PAR TAILLE · choisissez un jeu pour nettoyer ses données'),418,614,16,width=950)
        if result:
            for index, game in enumerate(result['games'][self.storage_page*3:self.storage_page*3+3]):
                y = 648+index*45
                if self.storage_row == STORAGE_GAME_ROW + self.storage_page*3 + index:
                    self.box((410,y-3,986,44),(38,64,86),(90,210,229))
                self.text(game['name'],430,y,20,width=730)
                self.text(human(game['total']),1200,y,20,width=180)
                self.text(tr('Sauvegardes {p0} · Bottles {p1} · Travail {p2} · Caches/logs {p3}', p0=human(game['persistent']), p1=human(game.get('bottles',0)), p2=human(game['runtime']), p3=human(game['cache']+game['logs'])),
                          430,y+25,16,(148,169,191),945)

    def game_cleanup_action(self, action):
        dialog = self.game_cleanup
        if action == 'back':
            self.game_cleanup = None
        elif action in ('up','down','left','right'):
            total = 2 if dialog['confirming'] else len(self.game_cleanup_choices())
            dialog['choice'] = (dialog['choice'] + (-1 if action in ('up','left') else 1)) % total
        elif action == 'ok':
            if not dialog['confirming']:
                dialog.update(confirming=True, operation=dialog['choice'], choice=0)
            else:
                self.game_cleanup = None
                if dialog['choice']:
                    if dialog['operation'] == 2:
                        self.storage_job('l4d2-config', rom=dialog['game']['rom'])
                    else:
                        self.storage_job('game', rom=dialog['game']['rom'], include_saves=bool(dialog['operation']))

    def game_cleanup_choices(self):
        choices = (tr('Wine-bottles uniquement'), tr('Wine-bottles + sauvegardes'))
        if matches_l4d2(Path(self.game_cleanup['game']['rom'])):
            choices += (tr('Réinitialiser config.cfg'),)
        return choices

    def draw_game_cleanup(self):
        dialog = self.game_cleanup
        self.box((190,270,1060,425),(36,45,65),(244,164,128))
        self.text(tr('NETTOYER LES DONNÉES DU JEU'),220,298,28,width=1000)
        self.text(dialog['game']['name'],220,350,24,width=1000)
        choices = self.game_cleanup_choices()
        operation = dialog['operation'] if dialog['confirming'] else dialog['choice']
        if dialog['confirming']:
            self.text(choices[operation],220,395,20,width=1000)
            choices = (tr('Annuler'), tr('Réinitialiser') if operation == 2 else tr('Supprimer définitivement'))
        else:
            self.text(tr('Le jeu d’origine et le profil Windows Party sont conservés.'),220,395,20,width=1000)
        if operation == 2:
            self.text(tr('Les config.cfg des joueurs sont mis de côté avec une copie de secours.'),220,424,20,width=1000)
            self.text(tr('Les sauvegardes et les Wine-bottles sont conservées.'),220,453,20,width=1000)
        else:
            self.text(tr('Les sauvegardes internes aux préfixes Wine seront effacées dans les deux cas.'),220,424,20,width=1000)
            self.text(tr('Les sauvegardes externalisées de Windows Party seront supprimées.') if operation else
                      tr('Les sauvegardes externalisées de Windows Party seront conservées.'),220,453,20,width=1000)
        for index, title in enumerate(choices):
            y = 490 + index*65
            focused = dialog['choice'] == index
            self.box((220,y,1000,50),(39,80,103) if focused else (29,39,55),(72,202,222) if focused else None)
            self.text(title,240,y+10,20,width=960)

    def volume(self, key):
        value = get(self.model.data, key)
        source = self.sm64_template_volumes if key.startswith('sm64coopdx.') else self.template_volumes
        return source[key.rsplit('.', 1)[-1]] if value == '' else value

    def slider(self, key, x, y, selected):
        value = self.volume(key)
        inherited = get(self.model.data, key) == ''
        draw = self.pg.draw
        draw.rect(self.canvas, (9,15,26), self.layout_rect((x,y+15,260,10)), border_radius=5)
        if value:
            draw.rect(self.canvas, (72,200,225) if selected else (78,124,153), self.layout_rect((x,y+15,max(5,int(260*value/100)),10)), border_radius=5)
        knob = x + int(260*value/100)
        draw.circle(self.canvas, (15,25,39), self.layout_point(knob,y+20), 12)
        draw.circle(self.canvas, (190,236,247) if selected else (136,164,192), self.layout_point(knob,y+20), 9, 2 if inherited else 0)
        self.text(f'{value} %', x+280, y+4, 20, (174,224,236), 95)
        if inherited:
            self.text('BASE' if key.startswith('sm64coopdx.') else 'JSON', x+365, y+8, 16, (129,153,182), 50)

    def close_fh2_panel(self):
        if self.fh2_rooms:
            self.fh2_rooms.closed.set()
        if self.fh2_link:
            self.fh2_link.stop.set()
        self.fh2_rooms = self.fh2_link = None
        self.fh2_confirm = False

    def fh2_action(self, action):
        rooms, link = self.fh2_rooms, self.fh2_link
        options = self.model.data['fh2']
        if action == 'back':
            self.close_fh2_panel()
        elif self.fh2_confirm:
            if action == 'ok':
                options.update(server='', publish=True)
                self.close_fh2_panel()
        elif link:
            if action == 'ok':
                if link.state == 'linked':
                    self.close_fh2_panel()
                else:
                    link.start()
        elif action == 'search':
            rooms.refresh()
        elif action == 'save':
            try:
                rooms.favorite()
            except ValueError as error:
                self.toast(str(error))
        elif action == 'add' or (action == 'ok' and not rooms.addresses):
            def enter(text):
                address = fh2.server_address(text)
                options.update(server=address, publish=False)
                rooms.rebuild()
                if address:
                    rooms.index = rooms.addresses.index(address)
                rooms.refresh()
            self.edit(tr('Serveur Horizon Connect (facultatif)'), '', enter)
        elif rooms.addresses:
            delta = {'up': -1, 'down': 1, 'prev': -7, 'next': 7}
            if action in ('left', 'right'):
                modes = fh2.JOIN_ACTIVITIES
                index = modes.index(options['join_activity'])
                options['join_activity'] = modes[(index + (1 if action == 'right' else -1)) % len(modes)]
            elif action in delta:
                rooms.index = (rooms.index + delta[action]) % len(rooms.addresses)
            elif action in ('ok', 'launch'):
                options.update(server=rooms.selected(), publish=False)
                self.close_fh2_panel()
                if action == 'launch':
                    self.launch()
                else:
                    self.toast(tr('Serveur choisi. Appuyez sur START/Options pour lancer FH2.'))

    def draw_fh2_panel(self):
        cyan, muted = (124, 227, 241), (170, 192, 216)
        self.box((98, 97, 1244, 688), (20, 30, 47), (91, 207, 228))
        if self.fh2_confirm:
            self.text(tr('Publier mon salon'), 146, 248, 36)
            self.text(self.model.data['fh2']['directory'] or tr('Annuaire PartyDeck'), 146, 326, 24, cyan, 1110)
            self.text(tr('Votre adresse playit.gg sera publiée chaque fois que vous hébergerez avec un annuaire actif.'), 146, 408, 22, width=1130)
            self.text(tr('Vous pouvez protéger le salon avec un mot de passe pour cette partie.'), 146, 460, 22, muted)
            self.text(tr('Sans mot de passe, toute personne ayant l’adresse peut rejoindre.'), 146, 510, 22, muted)
            if self.model.data['fh2']['server']:
                self.text(tr('Confirmer effacera aussi le serveur à rejoindre.'), 146, 580, 20, cyan)
            return
        link = self.fh2_link
        if link:
            self.text(tr('Associer playit.gg'), 145, 135, 36)
            self.text(link.message(), 146, 205, 20, cyan, 1140)
            if link.matrix:
                # Four white modules on each side, including at non-native resolutions.
                cx, cy = self.layout_point(720, 452)
                step = 10
                x0, y0 = cx-37*step//2, cy-37*step//2
                self.pg.draw.rect(self.canvas, 'white', (x0, y0, 37*step, 37*step))
                for y, row in enumerate(link.matrix):
                    for x, black in enumerate(row):
                        if black:
                            rect = (x0+(x+4)*step, y0+(y+4)*step, step, step)
                            self.pg.draw.rect(self.canvas, 'black', rect)
                self.text(link.url, 470, 659, 24, width=850)
                self.text(tr('Lien privé valable 10 minutes. Ne le partagez pas.'), 466, 714, 20, muted)
            else:
                self.text(tr('La connexion se fait sur votre téléphone. Aucun mot de passe à saisir ici.'), 146, 388, 24, width=1130)
                self.text(tr('Le PC garde cette association pour les prochaines parties.'), 146, 445, 22, muted)
            return
        rooms = self.fh2_rooms
        self.text(tr('Serveurs Horizon Connect'), 143, 126, 36)
        self.text(rooms.message(), 145, 191, 20, cyan, 1150)
        if rooms.own:
            self.text(tr('Mon adresse · {p0}', p0=rooms.own), 145, 220, 16, muted, 1150)
        if rooms.addresses:
            self.text(f'{rooms.index+1} / {len(rooms.addresses)}', 1190, 140, 20, muted, 120)
            for x, title in ((183, tr('Serveur')), (734, tr('Origine')), (902, tr('Balade libre')),
                             (1064, 'Road Trip'), (1216, 'Ping')):
                self.text(title, x, 248, 18, muted, 150)
            offset = max(0, rooms.index-6)
            for index, address in enumerate(rooms.addresses[offset:offset+7], offset):
                y = 290+(index-offset)*54
                selected = rooms.index == index
                self.box((129, y-6, 1182, 48), (39, 80, 103) if selected else (29, 42, 62),
                         cyan if selected else None)
                if address in rooms.favorites:
                    self.text('★', 141, y+1, 24, (255, 211, 96), 38)
                info = rooms.stats.get(address)
                locked = info and info.salt
                self.text(info.room_name if info and info.room_name else address,
                          183, y+4, 20, width=399 if locked else 528)
                if locked:
                    self.text(tr('Protégé'), 594, y+5, 18, (255,211,96), 119)
                source = (tr('Public') if address in rooms.public else
                          tr('En jeu') if address in rooms.saved else tr('Personnel'))
                self.text(source, 734, y+5, 18, muted, 158)
                info = rooms.stats.get(address)
                if info:
                    self.text(f'{info.free} / {info.capacity}', 904, y+4, 20, width=144)
                    self.text('—' if info.trip is None else str(info.trip), 1066, y+4, 20, width=135)
                    self.text(f'{info.ms} ms', 1208, y+5, 18, (117, 226, 173), 96)
                else:
                    self.text('…' if rooms.busy and address not in rooms.stats else tr('Sans réponse'),
                              904, y+4, 20, muted, 338)
            self.text(rooms.selected(), 144, 682, 16, cyan, 1150)
        else:
            self.text(tr('Aucun serveur enregistré'), 146, 350, 28)
            self.text(tr('Ajoutez l’adresse fournie par un hôte ou ouvrez My server dans FH2 pour héberger.'),
                      146, 405, 20, muted, 1130)
        activity = self.model.data['fh2']['join_activity']
        self.text(tr('Activité à rejoindre') + '    ‹  ' + label_value('fh2.join_activity', activity) + '  ›',
                  144, 727, 18, cyan, 1140)

    def edit_room_name(self, options):
        def remember(value):
            options['room_name'] = fh2.room_name(value)
        self.edit(tr('Nom du salon · 32 caractères maximum ou vide pour le nom automatique'),
                  options['room_name'], remember)
        self.keyboard['context'] = 'room-name'

    def room_password(self, callback, *, guest=False):
        label = tr('Mot de passe requis') if guest else tr('Mot de passe · 4 à 64 caractères ou vide pour retirer')
        self.edit(label, '', callback)
        self.keyboard['masked'] = True
        self.keyboard['context'] = 'password'

    def set_room_password(self, password):
        from partydeck_fh2_lock import derive
        self.hosting_ticket = derive(password)
        self.hosting_rom = self.model.rom

    def room_access(self, address, info, accept):
        info = info or fh2_online.status(address)
        if not info or not info.salt:
            accept(None)
            return
        def unlock(password):
            from partydeck_fh2_lock import verify
            target = fh2_online.public_endpoint(fh2_online.guest_address(address, info))
            if not target:
                raise ValueError(tr('Ce salon a changé. Actualisez la liste.'))
            accept(verify(password, info, target))
        self.room_password(unlock, guest=True)

    def edit(self, title, value, callback):
        self.keyboard = dict(title=title, value=str(value), row=0, col=0, shift=False, done=callback)
        self.pg.key.start_text_input()

    def finish_text(self):
        keyboard = self.keyboard
        try:
            keyboard['done'](keyboard['value'])
        except (ValueError, OSError) as error:
            if keyboard.get('masked'):
                keyboard['value'] = ''
            self.toast(str(error))
            return
        self.keyboard = None
        self.pg.key.stop_text_input()

    def draw_keyboard(self):
        k = self.keyboard
        self.box((200, 180, 1040, 600), (25, 34, 52), (91, 207, 228))
        self.text(k['title'], 230, 198, 28, width=980)
        self.box((224, 250, 992, 60), (12, 19, 33))
        shown = '•' * len(k['value']) if k.get('masked') else k['value']
        self.text(shown[-55:] + '│', 240, 263, 24, width=950)
        for r, keys in enumerate(self.keys):
            cell = 970 // len(keys)
            row_height = 360 // len(self.keys)
            for c, key in enumerate(keys):
                rect = (235+c*cell, 334+r*row_height, cell-7, row_height-6)
                self.box(rect, (47, 118, 144) if (r,c) == (k['row'],k['col']) else (38, 47, 66))
                self.text(key.upper() if k['shift'] and len(key)==1 else tr(key), rect[0]+9, rect[1]+14, 20, width=cell-17)

    def keyboard_action(self, action):
        k = self.keyboard
        if action == 'back':
            self.keyboard = None
            self.pg.key.stop_text_input()
            return
        if action == 'save' or (action == 'launch' and k.get('context') in ('password', 'room-name')):
            self.finish_text()
            return
        if action in ('up', 'down'):
            k['row'] = (k['row'] + (1 if action == 'down' else -1)) % len(self.keys)
            k['col'] = min(k['col'], len(self.keys[k['row']]) - 1)
        if action in ('left', 'right'):
            k['col'] = (k['col'] + (1 if action == 'right' else -1)) % len(self.keys[k['row']])
        if action == 'ok':
            key = self.keys[k['row']][k['col']]
            if key == 'Valider':
                self.finish_text()
            elif key == 'Maj':
                k['shift'] = not k['shift']
            elif key == 'Effacer':
                k['value'] = k['value'][:-1]
            elif key == 'Vider':
                k['value'] = ''
            else:
                k['value'] += ' ' if key == 'Espace' else key.upper() if k['shift'] else key

    def switch(self, callback):
        if self.model.data and self.model.dirty():
            self.pending = callback
            self.modal = tr('Modifications non enregistrées. Enregistrer avant de continuer ?')
        else:
            callback()

    def save(self, *, launching=False):
        try:
            if self.model.data:
                self.model.save()
                self.library = self.model.rows.index(self.model.rom) if self.model.rom in self.model.rows else 0
                self.toast(tr('Profil enregistré · prêt pour le prochain lancement'))
                return True
        except (ValueError, OSError, subprocess.CalledProcessError) as error:
            detail = ((error.stderr or '').strip() if isinstance(error,subprocess.CalledProcessError) else '') or str(error)
            message = tr('Enregistrement impossible : ') + detail
            print(message, file=sys.stderr, flush=True)
            if launching:
                self.launch_error = message
            else:
                self.toast(message)
        return False

    def fh2_agent_path(self):
        return self.model.base / 'fh2-playit' / profile_path(self.model.base, self.model.rom).name

    def fh2_auto_host(self):
        if not fh2.online(self.model.data):
            return False
        options = self.model.data['fh2']
        return options['online_auto_host'] and not options['server'] and playit_paired(self.fh2_agent_path())

    def launch(self, *, fh2_host=False):
        data = self.model.data or {}
        if data.get('play_mode') == 'online' and data.get('adapter') not in lan.ONLINE_ADAPTERS:
            self.launch_error = lan.online_error()
            return
        if self.storage_future is not None:
            self.toast(tr('Attendez la fin de l’analyse / du nettoyage.'))
            return
        hosting = fh2_host or self.fh2_auto_host()
        def start(ticket):
            if self.save(launching=True):
                self.room_ticket = ticket
                self.fh2_host_requested = hosting
                self.launch_pending = True
                self.storage_job('launch')
        if fh2.online(data) and data['fh2']['server'] and not hosting:
            self.room_access(data['fh2']['server'], None, start)
        elif hosting and self.hosting_rom == self.model.rom:
            start(self.hosting_ticket)
        else:
            start(None)

    def request_remove(self):
        recipe = recipe_for(self.model.rom,self.model.data.get('adapter'))
        self.removal = dict(name=self.model.rom.stem, common=recipe is not None)

    def confirm_remove(self):
        try:
            self.model.remove()
            self.library = self.model.rows.index(self.model.selected) if self.model.selected in self.model.rows else 0
            self.pane,self.tab,self.row = 'library',0,0
            self.removal = None
            if self.single:
                self.accepted,self.running = False,False
            self.toast(tr('Jeu retiré / dissocié. ROM et sauvegardes conservées. Actualisez les listes EmulationStation.'))
        except (OSError,ValueError,RuntimeError) as error:
            self.toast(str(error))

    def browse(self, directory=Path('/userdata/roms/windows')):
        try:
            with os.scandir(directory) as entries:
                children = [(entry.is_dir(), Path(entry.path)) for entry in entries]
        except OSError as error:
            self.toast(tr('Dossier inaccessible : ') + str(error))
            return
        self.browser = directory
        self.browser_directories = {path for is_dir, path in children if is_dir}
        children.sort(key=lambda child: (not child[0], child[1].name.casefold()))
        self.browser_rows = [directory.parent] + [path for is_dir, path in children
                                                   if is_dir or path.suffix.lower() == '.wsquashfs']
        self.row = 0

    def select_game(self, rom):
        if not is_rom(rom):
            self.toast(tr('Choisissez un dossier .wine/.pc ou un fichier .wsquashfs existant.'))
            return
        if self.add_mode == 'relink':
            try:
                relink_profile(self.model.base, self.model.rom, rom)
            except (OSError, ValueError, RuntimeError) as error:
                self.add_mode = None
                self.missing = self.model.rom
                self.toast(str(error))
                return
            self.model.reload()
            self.library = self.model.rows.index(rom) if rom in self.model.rows else 0
            self.toast(tr('Jeu rattaché. Actualisez les listes EmulationStation.'))
            if self.single:
                self.accepted, self.running = True, False
        manual_new = self.add_mode == 'manual' and not profile_path(self.model.base,rom).exists()
        self.model.select(rom, self.pending_common)
        if manual_new:
            self.model.data['adapter'] = 'standard'
            self.model.common_for_rom.pop(rom,None)
            self.model.saved = copy.deepcopy(self.model.data)
        self.pending_common = None
        self.add_mode = None
        self.pane, self.tab, self.row = 'settings', 0, 0

    def open_add(self):
        self.add_menu = 0
        self.catalog_picker = None
        self.pending_common = None
        self.add_mode = None

    def choose_catalog(self, recipe):
        self.catalog_picker = None
        self.add_mode = 'catalog'
        self.pending_common = recipe
        if len(recipe.matches) == 1:
            self.select_game(recipe.matches[0])
        else:
            self.missing = recipe

    def poll_catalog(self):
        future = self.catalog_future
        if future is None or not future.done():
            return
        self.catalog_future = None
        try:
            self.catalog_picker = future.result()
        except (OSError, ValueError) as error:
            self.catalog_picker = None
            self.add_menu = 0
            self.toast(str(error))

    def action(self, action, held_for=0):
        if self.voice_panel is not None and action!='quit':
            self.voice_panel.action(self,action)
            return
        if self.guide is not None:
            if action == 'back' and isinstance(self.guide, ElementGuide):
                self.open_guide()
            elif action in ('back', 'guide', 'quit'):
                self.guide = None
            elif isinstance(self.guide, GameGuide):
                if action == 'ok' and self.guide.controls:
                    self.open_controls()
                else:
                    self.guide.navigate(action)
            elif action in ('left', 'right'):
                self.guide.shifted = action == 'right'
            elif action in ('prev', 'next', 'ok'):
                self.guide.shifted = not self.guide.shifted
            if action != 'quit':
                return
        if self.storage_future is not None and self.storage_task in ('backup-export', 'backup-import'):
            self.poll_storage()
            return
        if self.update_future is not None:
            return
        if self.update_ready:
            if action in ('ok', 'back', 'quit'):
                self.restart_requested = action == 'ok'
                self.running = False
            return
        if self.uninstall_state:
            self.uninstall_action(action)
            return
        if self.launch_pending and action in ('back','quit'):
            self.room_ticket = None
            self.fh2_host_requested = False
            self.launch_pending = False
            if action == 'back':
                self.poll_storage()
                self.toast(tr('Lancement annulé.'))
                return
        self.poll_storage()
        if self.launch_pending and action != 'quit':
            if action == 'back':
                self.launch_pending = False
                self.toast(tr('Lancement annulé.'))
            return
        if action == 'quit':
            self.close_fh2_panel()
            self.launch_pending = False
            self.accepted = False
            self.keyboard = None
            self.pg.key.stop_text_input()
            self.browser, self.missing = None, None
            self.add_menu = self.catalog_picker = self.add_mode = self.pending_common = None
            if self.catalog_future is not None:
                self.catalog_future.cancel()
                self.catalog_future = None
            self.removal = None
            self.launch_requested = False
            self.switch(lambda: setattr(self, 'running', False))
            return
        if self.removal:
            if action == 'back':
                self.removal = None
            elif action == 'ok':
                self.confirm_remove()
            return
        if self.game_cleanup is not None:
            self.game_cleanup_action(action)
            return
        if self.launch_error:
            if action in ('ok', 'back'):
                self.launch_error = None
            return
        if self.add_menu is not None:
            if action in ('up','down','left','right'):
                self.add_menu = 1-self.add_menu
            elif action == 'back':
                self.add_menu = None
            elif action == 'ok':
                choice = self.add_menu
                self.add_menu = None
                if choice == 0:
                    self.catalog_picker = []
                    self.catalog_future = self.library_pool.submit(self.model.catalog_rows)
                    self.catalog_index = 0
                else:
                    self.add_mode = 'manual'
                    self.browse(self.model.windows)
            return
        if self.catalog_picker is not None:
            if action == 'back':
                if self.catalog_future is not None:
                    self.catalog_future.cancel()
                    self.catalog_future = None
                self.catalog_picker = None
                self.add_menu = 0
            elif self.catalog_picker:
                if action in ('up','down'):
                    self.catalog_index = (self.catalog_index+(1 if action=='down' else -1))%len(self.catalog_picker)
                elif action == 'ok':
                    self.choose_catalog(self.catalog_picker[self.catalog_index])
            return
        if self.missing is not None:
            if isinstance(self.missing, Path):
                if action == 'ok':
                    self.missing = None
                    self.add_mode = 'relink'
                    self.browse(self.model.windows)
                elif action == 'search':
                    self.missing = None
                    self.request_remove()
                elif action == 'back':
                    self.missing = None
                    if self.single:
                        self.running = False
                return
            if action == 'ok':
                self.pending_common = self.missing
                self.missing = None
                self.browse(self.model.windows)
            elif action == 'back':
                self.missing = self.pending_common = self.add_mode = None
                self.toast(tr('Vous devez disposer du jeu avant d’utiliser ce profil commun.'))
            return
        if self.keyboard:
            self.keyboard_action(action)
            return
        if self.fh2_rooms or self.fh2_link or self.fh2_confirm:
            self.fh2_action(action)
            return
        if self.modal:
            if action == 'ok':
                if self.save():
                    self.modal = None
                    self.pending()
            elif action == 'search':
                self.modal = None
                self.pending()
            elif action == 'back':
                self.modal = None
            return
        if self.desktop_open:
            self.desktop_action(action)
            return
        if self.storage_open:
            self.storage_action(action)
            return
        if self.browser is not None:
            if action == 'back':
                self.browser = None
                self.row = 0
                if self.add_mode == 'relink':
                    self.missing = self.model.rom
                self.add_mode = None
                if self.pending_common is not None:
                    self.pending_common = None
                    self.toast(tr('Ajout annulé : vous devez d’abord disposer du jeu.'))
            elif action in ('prev', 'next'):
                self.row = max(0, min(len(self.browser_rows)-1, self.row + (-9 if action == 'prev' else 9)))
            elif action in ('up', 'down'):
                self.row = (self.row + (1 if action == 'down' else -1)) % len(self.browser_rows)
            elif action == 'ok':
                path = self.browser_rows[self.row]
                if is_rom(path):
                    self.browser = None
                    self.select_game(path)
                else:
                    self.browse(path)
            return
        if action == 'guide':
            self.open_guide()
        elif action == 'launch':
            if self.pane == 'library' and self.library >= len(self.model.rows):
                return
            if self.model.rom is not None and self.model.data:
                if is_rom(self.model.rom):
                    self.launch()
                else:
                    self.missing = self.model.rom
            else:
                self.toast(tr('Sélectionnez un jeu'))
        elif action == 'add':
            self.switch(self.open_add)
        elif action == 'save':
            if self.model.rom is not None and not is_rom(self.model.rom):
                self.missing = self.model.rom
                return
            if self.save() and self.model.rom and self.single:
                self.accepted, self.running = True, False
        elif action == 'search':
            self.edit('Rechercher un jeu', self.model.filter, self.search)
        elif action == 'back':
            if self.pane == 'settings' and not self.single:
                self.pane = 'library'
            else:
                self.switch(lambda: setattr(self, 'running', False))
        elif action in ('prev', 'next') and self.model.data:
            available = self.available_tabs()
            current = available.index(self.tab) if self.tab in available else 0
            self.tab = available[(current + (1 if action == 'next' else -1)) % len(available)]
            self.row, self.pane = 0, 'settings'
        elif self.pane == 'library':
            if (action == 'next' and self.library < len(self.model.rows)
                    and isinstance(self.model.selected, CommonGame)):
                self.open_guide()
            elif action in ('up', 'down'):
                index = (self.library + (1 if action == 'down' else -1)) % (len(self.model.rows)+2)
                def select():
                    self.library = index
                    if index < len(self.model.rows):
                        self.model.select(self.model.rows[index])
                select() if index >= len(self.model.rows) else self.switch(select)
            elif action in ('ok', 'right'):
                if self.library == len(self.model.rows):
                    self.open_desktop()
                elif self.library == len(self.model.rows)+1:
                    self.open_storage()
                elif isinstance(self.model.selected, CommonGame):
                    self.missing = self.model.selected
                elif self.model.data:
                    if not is_rom(self.model.rom):
                        self.missing = self.model.rom
                    else:
                        self.pane, self.row = 'settings', 0
        elif self.model.data:
            rows = self.current_fields()
            buttons = 4 if self.has_guide() else 3
            if action in ('up', 'down'):
                self.row = (self.row + (1 if action == 'down' else -1)) % (len(rows)+buttons)
            elif action in ('left', 'right', 'ok'):
                if self.row >= len(rows):
                    if action == 'ok':
                        if self.row == len(rows):
                            self.launch()
                        elif self.row == len(rows)+1:
                            self.save()
                        elif self.row == len(rows)+2:
                            self.request_remove()
                        else:
                            self.open_guide()
                    elif action in ('left','right'):
                        self.row = len(rows)+(self.row-len(rows)+(-1 if action=='left' else 1))%buttons
                    return
                key, title, choices = rows[self.row]
                if key == 'online_name':
                    if action == 'ok':
                        self.edit_online_name()
                    return
                if key in ('fh2.browser', 'fh2.playit', 'fh2.publish', 'fh2.host', 'fh2.host_rules',
                           'fh2.password', 'fh2.room_name'):
                    if action != 'ok':
                        return
                    options = self.model.data['fh2']
                    if key == 'fh2.browser':
                        digest = profile_path(self.model.base, self.model.rom).stem
                        area = self.model.base / 'runtime' / digest / 'j1/fh2'
                        self.fh2_rooms = fh2_online.Browser(area, options)
                    elif key == 'fh2.playit':
                        self.fh2_link = Pairing(self.fh2_agent_path())
                    elif key == 'fh2.password':
                        self.room_password(self.set_room_password)
                    elif key == 'fh2.room_name':
                        self.edit_room_name(options)
                    elif key == 'fh2.host_rules':
                        self.tab = 2
                        self.row = next(i for i, row in enumerate(self.current_fields()) if row[0] == 'fh2.online_rivals')
                    elif key == 'fh2.host':
                        agent = self.fh2_agent_path()
                        if not playit_paired(agent):
                            self.fh2_link = Pairing(agent)
                            return
                        options['server'] = ''
                        self.launch(fh2_host=True)
                    elif options['publish']:
                        options['publish'] = False
                    else:
                        self.fh2_confirm = True
                    return
                if key == 'lan_code' and self.model.global_code:
                    if action == 'ok':
                        self.open_desktop()
                        self.desktop_row = DESKTOP_TITLES.index(GLOBAL_CODE)
                    return
                if key == D2R_RESTORE_DISPLAY:
                    if action == 'ok':
                        self.model.data[D2R] = restore_display_defaults(self.model.data[D2R])
                        self.toast(tr('Enregistrez pour rétablir l’affichage au prochain lancement.'))
                    return
                value = get(self.model.data, key)
                if key == 'input' and not self.model.data.get('keyboard_player', True):
                    self.toast(tr('Clavier/souris réservé aux menus ; joueurs attribués aux manettes.'))
                    return
                if '.volumes.' in key:
                    if action == 'ok':
                        put(self.model.data, key, '')
                        self.toast(tr('Volume repris depuis la configuration commune') if key.startswith('sm64coopdx.') else tr('Volume repris depuis le JSON commun'))
                    else:
                        put(self.model.data, key, max(0, min(100, self.volume(key) + (-5 if action == 'left' else 5))))
                elif key == f'{STORY_COOP}.camera_distance':
                    # Move legacy values between steps to the next stop in the chosen direction.
                    put(self.model.data, key, camera_distance_step(value, action, held_for))
                elif key.startswith(f'{STORY_COOP}.skins.') and action == 'ok':
                    self.edit(title, value, lambda text: put(self.model.data, key, text.strip()))
                elif choices:
                    index = choices.index(value) if value in choices else 0
                    put(self.model.data, key, choices[(index + (-1 if action == 'left' else 1)) % len(choices)])
                    if (self.model.data.get('adapter') == fh2.ADAPTER
                            and key in ('players','lan_players','play_mode','lan_role')):
                        slots = fh2.host_seats(self.model.data)
                        if slots and self.model.data['fh2']['host_player'] not in slots:
                            self.model.data['fh2']['host_player'] = 1
                    if (key in ('lan_pairing', 'lan_role', 'play_mode') and not self.model.global_code
                            and self.model.data['lan_pairing'] == 'code'):
                        if key == 'lan_role' and self.model.data['lan_role'] == 'guest':
                            self.model.data['lan_code'] = ''
                        elif self.model.data['lan_role'] == 'host' and not self.model.data['lan_code']:
                            self.model.data['lan_code'] = lan.new_code()
                    if key == 'adapter' and self.model.data['play_mode'] == 'online' and self.model.data[key] not in lan.ONLINE_ADAPTERS:
                        self.model.data['play_mode'] = 'split'
                    if key in ('adapter', 'play_mode'):
                        allowed = lan.local_counts(self.model.data['adapter'])
                        if self.model.data['lan_players'] != 'auto' and self.model.data['lan_players'] not in allowed:
                            self.model.data['lan_players'] = allowed[-1]
                        lan.expand_roster(self.model.data)
                    if key == 'adapter':
                        self.row = next(i for i, row in enumerate(self.current_fields()) if row[0] == 'adapter')
                    if key == 'adapter' and self.model.data[key] == STORY_COOP:
                        self.model.story_skins = story_skin_choices(self.model.base, self.model.rom)
                    if key == 'keyboard_player' and not self.model.data[key]:
                        self.model.data['input'] = 'auto'
                        self.toast(tr('Joueurs sur manettes ; clavier/souris disponible dans la fenêtre active pour les menus.'))
                elif action == 'ok':
                    def update(text):
                        result = int(text) if (key in (f'{STORY_COOP}.port','hkmultiplayer.port',f'{BL2}.port',f'{GOTY}.port','sm64coopdx.port','l4d2.port') or ('.volumes.' in key and text.strip())) else text
                        if '.volumes.' in key and text.strip() and not 0 <= result <= 100:
                            raise ValueError(tr('Volume : de 0 à 100 %, ou vide pour le JSON commun.'))
                        if key == f'{STORY_COOP}.port' and not 1024 < result < 65535:
                            raise ValueError(tr('Port : de 1025 à 65534.'))
                        if key == 'hkmultiplayer.port' and not 1024 <= result <= 65535:
                            raise ValueError(tr('Réglages Hollow Knight HKMultiplayer invalides.'))
                        if key == 'fh2.server':
                            result = fh2.server_address(text)
                            if result:
                                self.model.data['fh2']['publish'] = False
                        if key == 'fh2.directory':
                            result = fh2_online.directory(text)
                            if result != value:
                                self.model.data['fh2']['publish'] = False
                        if key in ('lan_code', 'lan_address'):
                            result = text.strip().lower()
                            if key == 'lan_code' and not result and self.model.data['lan_role'] == 'host':
                                result = lan.new_code()
                            lan.validate({key: result})
                        put(self.model.data, key, result)
                    self.edit(title, value, update)

    def search(self, text):
        self.model.filter_rows(text)
        self.library, self.pane = 0, 'library'

    def draw(self):
        if self.voice_panel is not None:
            self.voice_panel.draw(self)
            return
        self.poll_artwork()
        self.poll_catalog()
        self.poll_update()
        self.poll_uninstall()
        self.poll_storage()
        if self.layout_target != self.screen.get_size():
            self.resize_layout(self.screen.get_size())
        if self.guide is not None:
            back = control_label('back', self.input_mode)
            if isinstance(self.guide, GameGuide):
                cover, logo, _ = self.artwork()
                self.guide.draw(self.screen, back, control_label('ok', self.input_mode),
                                tuple(image for image in (cover, logo) if image is not None), self.logo)
            else:
                self.guide.draw(self.screen, back)
            self.pg.display.flip()
            return
        if self.tab not in self.available_tabs():
            self.tab, self.row = 0, 0
        self.canvas.blit(self.background, (0,0))
        self.box((386, 22, 1030, 100), (23, 29, 46))
        self.text('WINDOWS PARTY', 416, 37, 36,width=650)
        self.text(tr('Votre bibliothèque · vos règles · votre partie'), 418, 84, 16, (152, 167, 191),650)
        if self.logo is not None:
            self.canvas.blit(self.logo, self.layout_point(1110, 35))
        else:
            self.text(tr('CONFIGURATEUR'), 1100, 60, 20, (117, 213, 230), 280)
        self.draw_cover()
        self.box((24, 268, 340, 526), (20, 25, 40), (76, 197, 219) if self.pane == 'library' and not self.storage_open and not self.desktop_open else None)
        self.text(tr('BIBLIOTHÈQUE'), 46, 284, 20, (122, 209, 229))
        start_label = control_label('add', self.input_mode)
        self.text(tr('{p0} jeux · {p1} : ajouter', p0=len(self.model.rows), p1=start_label), 46, 322, 16, (160, 174, 199))
        visible = 7
        offset = max(0,min(self.library,len(self.model.rows)-1)-visible+1)
        for i, rom in enumerate(self.model.rows[offset:offset+visible], offset):
            y = 364 + (i-offset)*50
            selected = self.library == i
            if selected:
                self.box((38, y-7, 312, 45), (35, 75, 94), (72, 202, 222))
            self.library_title(rom.stem,50,y,284)
        self.box((38,750,312,36), (35,75,94) if self.library == len(self.model.rows)+1 else (29,39,55),
                 (72,202,222) if self.library == len(self.model.rows)+1 else None)
        self.text(tr('STOCKAGE'),50,758,16,width=284)
        selected=self.library==len(self.model.rows)
        self.box((38,708,312,36),(35,75,94) if selected else (29,39,55),(72,202,222) if selected else None)
        self.text(tr('PARAMÈTRES'),50,716,16,width=284)
        self.box((386, 142, 1030, 652), (20, 25, 40), (76,197,219) if self.storage_open or self.desktop_open else None)
        if self.desktop_open:
            self.draw_desktop()
        elif self.storage_open:
            self.draw_storage()
        elif self.model.data:
            self.text(self.model.rom.stem, 416, 161, 28, width=950)
            self.text((tr('MODIFIÉ · non enregistré') if self.model.dirty() else tr('Profil prêt')) + '  ·  ' + self.model.rom.suffix,
                      418, 208, 16, (144, 160, 186))
            tab_width = min(241,970//len(self.available_tabs()))
            for position, i in enumerate(self.available_tabs()):
                title = tab_title(self.model.data.get('adapter'), i)
                self.box((416+position*tab_width, 248, tab_width-13, 45), (41, 102, 127) if i == self.tab else (29, 36, 54))
                if i == self.tab:
                    self.pg.draw.line(self.canvas, (100,222,237), self.layout_point(430+position*tab_width,291), self.layout_point(416+(position+1)*tab_width-27,291), 3)
                self.text(title, 434+position*tab_width, 258, 20,width=tab_width-40)
            rows = self.current_fields()
            if self.tab:
                linked = self.model.data.get('play_mode') == 'lan'
                subtitle = (tr('Borderlands 2 · affichage automatique · VSync et PhysX indépendants') if self.model.data['adapter'] == 'borderlands2' else '')
                if self.model.data['adapter'] == 'borderlands2' and self.tab == 2:
                    subtitle = tr('Borderlands 2 · nom privé par joueur · vide : conserver le nom actuel')
                if self.model.data['adapter'] == GOTY and self.tab == 1:
                    subtitle = tr('Ces réglages s’appliquent uniquement si plusieurs joueurs partagent le même écran.')
                if self.model.data['adapter'] == GOTY and self.tab == 2:
                    if linked:
                        subtitle = tr('Connexion automatique à J1 · Chaque joueur valide son personnage et lance sa campagne.')
                    elif self.model.data[GOTY]['private_matchmaking']:
                        subtitle = tr('J{p0} lance sa campagne. Chaque invité valide son personnage dans son salon.',
                                      p0=self.model.data[GOTY]['host_player'])
                if self.model.data['adapter'] == 'sm64coopdx':
                    subtitle = tr('SM64CoopDX · configuration commune · réglages privés pour chaque joueur')
                if self.model.data['adapter'] == 'l4d2-goldberg':
                    subtitle = (tr('Sans bordure et résolution automatiques · langue : fichiers du jeu requis') if self.tab==2
                                else tr('Left 4 Dead 2 · Steam ID distincts et persistants · noms personnalisables'))
                if self.model.data['adapter'] == 'celestenet':
                    subtitle = (tr('CelesteNet · noms et skins des joueurs') if self.tab == 2 else
                                tr('En mode manuel, choisissez « Se connecter localement » dans les options CelesteNet.'))
                if self.model.data['adapter'] == STORY_COOP:
                    subtitle = (tr('Story Co-op · noms et skins des joueurs') if self.tab == 2
                                else tr('Story Co-op · réglages communs aux joueurs de cette session'))
                if self.model.data['adapter'] in BLACK_OPS_PROFILES:
                    subtitle = tr('Réglages Plutonium LAN · choisissez le mode au lancement') if self.tab == 1 else ''
                if self.model.data['adapter'] == DST:
                    subtitle = tr('Résolution adaptée au partage')
                if self.model.data['adapter'] == dying.ADAPTER:
                    selected = rows[self.row][0] if self.row < len(rows) else ''
                    settings = self.model.data[dying.ADAPTER]
                    option = selected.partition('.')[2]
                    if option in ('horizontal_mode', 'vertical_mode'):
                        if settings[option] == 'auto':
                            subtitle = (tr('HUD 140 % · Missions, textes et boutons 160 % · Champ de vision du jeu')
                                        if option == 'horizontal_mode' else
                                        tr('HUD 140 % · Missions, textes et boutons 160 % · +45° en vertical'))
                        elif settings[option] == 'game':
                            subtitle = tr('HUD, menus et champ de vision du jeu pour ce partage uniquement.')
                        else:
                            subtitle = tr('Les valeurs personnalisées sont conservées lors des changements de préréglage.')
                    elif selected == 'dying-light.language':
                        subtitle = tr('La langue sélectionnée doit être installée dans le jeu.')
                    elif selected == 'dying-light.auto_join':
                        subtitle = tr('Après le prologue, choisissez LAN et fermez les dialogues sur chaque écran.')
                    elif option.endswith('_hud_scale'):
                        subtitle = tr('À deux avec résolution adaptée, « Réglage du jeu » rétablit le HUD et les textes d’origine.')
                    elif option.endswith('_text_scale'):
                        subtitle = tr('Avec le HUD actif, ajustez les objectifs sous la mini-carte indépendamment des icônes.')
                    elif option.endswith('_prompt_scale'):
                        subtitle = tr('Ajustez les interactions, les messages, les menus et la carte. Menus et tutoriels limités à 160 %.')
                    elif option in dying.FOV_CHOICES:
                        subtitle = tr('À deux sur le même écran, cette valeur s’ajoute au champ de vision de base du jeu.')
                    elif linked or settings['private_lan']:
                        subtitle = tr('Après le prologue, choisissez LAN. Hôte de la partie · J{p0}', p0=1 if linked else settings['host_player'])
                    else:
                        subtitle = tr('Résolution adaptée au partage')
                if self.model.data['adapter'] == fh2.ADAPTER:
                    selected = rows[self.row][0] if self.row < len(rows) else ''
                    if selected.startswith('fh2.online_') and selected[4:] in fh2.ONLINE_RULES:
                        selected = 'fh2.' + selected[len('fh2.online_'):]
                    if not selected:
                        subtitle = ''
                    elif selected == 'fh2.skip_launcher':
                        subtitle = tr('Démarre Forza Horizon 2 même si Fast & Furious était le dernier jeu lancé.')
                    elif selected == 'online_name':
                        subtitle = tr('Pseudo commun à PartyDeck Online sur ce PC. Validé ici, il est enregistré immédiatement.')
                    elif selected == 'fh2.music_j1_only':
                        subtitle = tr('J2 à J8 gardent les moteurs, les voix et les effets, y compris sur le second PC.')
                    elif selected == 'fh2.host_mode':
                        subtitle = tr('Sur la route, relâchez les boutons pour lancer la partie. Le choix manuel reste disponible.')
                    elif selected == 'fh2.auto_join':
                        subtitle = tr('Les invités suivent l’hôte au démarrage et lors des changements d’activité.')
                    elif selected == 'fh2.host_player':
                        subtitle = tr('L’hôte choisit les épreuves. Si sa manette est absente, J1 héberge cette session.')
                    elif selected == 'fh2.host_rules' or (selected == 'fh2.rivals' and fh2.online(self.model.data)):
                        subtitle = tr('Choisissez un niveau pour régler les IA par mode. Ces options s’appliquent aux salons que vous hébergez.')
                    elif selected == 'fh2.rivals':
                        subtitle = tr('Choisissez un niveau pour régler les IA par mode. Désactivé coupe toutes les IA.')
                    elif selected == 'fh2.king_count':
                        subtitle = tr('De 1 à 10 IA, selon les places libres. Ce nombre vaut aussi pour Roi en Road Trip.')
                    elif selected == 'fh2.infected_count':
                        subtitle = tr('De 1 à 10 IA, selon les places libres. Ce nombre vaut aussi pour Infecté en Road Trip.')
                    elif selected in ('fh2.ai_king','fh2.ai_infected'):
                        subtitle = tr('Arènes expérimentales · Ce réglage vaut aussi pour les manches en Road Trip.')
                    elif selected in ('fh2.ai_free','fh2.ai_trip'):
                        subtitle = tr('Ce réglage concerne les courses. Roi et Infecté ont leurs propres interrupteurs.')
                    elif selected == 'fh2.grid_mode':
                        subtitle = tr('Départ aléatoire ou derrière les IA, avec l’hôte en dernière position.')
                    elif selected == 'fh2.traffic':
                        subtitle = tr('« Sur la route » coupe la circulation en course et pendant les chargements. En cas de blocage, désactivez-la.')
                    elif selected == 'fh2.online_amd':
                        subtitle = tr('Applique la protection v48 en ligne sur les GPU AMD compatibles.')
                    elif selected == 'fh2.render_resolution':
                        subtitle = tr('Automatique suit la zone de chaque joueur. Les hauteurs fixes et le réglage d’Azimuth s’appliquent en plein écran.')
                    elif selected == 'fh2.frame_rate':
                        subtitle = tr('Choisissez une limite adaptée à votre écran. Azimuth peut limiter les FPS selon sa fréquence.')
                    elif selected == 'fh2.vertical_distance':
                        subtitle = tr('En vue extérieure, Automatique rapproche la caméra quand le champ s’élargit. Une valeur négative la rapproche aussi.')
                    elif selected == 'fh2.vertical_height':
                        subtitle = tr('En vue extérieure, une valeur positive monte la caméra et une valeur négative la baisse.')
                    elif selected == 'fh2.vertical_fov':
                        subtitle = tr('Pour les deux joueurs en vertical. Les cinq caméras sont limitées à 90°. « Par défaut » conserve le cadrage actuel.')
                    elif selected == 'fh2.graphics':
                        subtitle = tr('Personnalisé utilise les détails déjà configurés dans Azimuth pour FH2.')
                    elif self.tab == 3:
                        subtitle = tr('Ce réglage s’applique à tous les joueurs de ce PC sans modifier la configuration solo.')
                    elif selected == 'fh2.server':
                        subtitle = tr('Un serveur choisi a priorité sur l’hébergement. Le jeu le rejoint une fois la voiture sur la route.')
                    elif selected == 'fh2.browser':
                        subtitle = tr('Consultez les joueurs et le ping des salons publics, de vos favoris et des serveurs enregistrés en jeu.')
                    elif selected == 'fh2.playit':
                        subtitle = tr('Associez ce PC une fois depuis votre téléphone avec un compte playit.gg vérifié.')
                    elif selected == 'fh2.online_auto_host':
                        subtitle = tr('Avec playit.gg associé et aucun serveur choisi, START/Options crée votre salon et vous y connecte.')
                    elif selected == 'fh2.password':
                        subtitle = tr('Pour cette partie uniquement. Validez un champ vide pour retirer le mot de passe.')
                    elif selected == 'fh2.room_name':
                        subtitle = tr('Le nom est visible dans la liste des salons, même avec un mot de passe.')
                    elif selected == 'fh2.host':
                        subtitle = (tr('Démarre le tunnel, rejoint votre activité et annonce le salon si l’annuaire est actif.')
                                    if self.model.data['fh2']['publish'] else
                                    tr('Démarre le tunnel et rejoint votre activité sans publier le salon.'))
                    elif selected == 'fh2.online_activity':
                        subtitle = tr('Quand vous hébergez, cette activité démarre une fois la voiture sur la route.')
                    elif selected == 'fh2.join_activity':
                        subtitle = tr('Automatique suit les joueurs du salon. Manuel laisse le choix dans le menu Social.')
                    elif selected == 'fh2.directory':
                        subtitle = tr('Vide pour l’annuaire PartyDeck commun à tous. Une adresse workers.dev permet de changer de communauté.')
                    elif selected == 'fh2.publish':
                        subtitle = tr('Public par défaut. Choisissez Non répertorié pour masquer le salon. Son adresse reste utilisable.')
                    else:
                        subtitle = tr('FH2 · Choisissez des noms de 1 à 15 caractères, sans symbole spécial.')
                if self.model.data['adapter'] == element.ADAPTER:
                    selected = rows[self.row][0] if self.row < len(rows) else ''
                    if selected == f'{element.ADAPTER}.private_lan':
                        subtitle = tr('En LAN privé, créez un salon puis cliquez sur Inviter. Les autres restent au menu principal.')
                    elif selected == f'{element.ADAPTER}.controller_icons':
                        subtitle = tr('Les joueurs à la manette voient les boutons Xbox. Les joueurs au clavier gardent les lettres.')
                    elif selected == f'{element.ADAPTER}.horizontal_hud_scale':
                        subtitle = tr('En partage horizontal à deux, essayez 150 % pour agrandir les boutons et les textes en jeu.')
                    elif selected == f'{element.ADAPTER}.music_j1_only':
                        subtitle = tr('Seul J1 garde la musique. Tous les joueurs conservent leurs bruitages.')
                    elif selected == f'{element.ADAPTER}.right_cursor_speed':
                        subtitle = tr('Clavier · X/Y/RB → A/C/L    LB + A/B/X/Y/RB → D/W/F/N/E    L3/R3 → X/U    LB + R3 → P')
                    else:
                        subtitle = tr('Sticks · curseur    A/B · clic gauche/droit    LT/RT · zoom −/+    SELECT · Espace    START · Échap')
                if self.model.data['adapter'] == D2R:
                    mode = self.model.data[D2R]['hud_mode']
                    subtitle = ''
                    if self.tab == 3:
                        if mode == 'auto':
                            subtitle = tr('Grand en horizontal à deux ou à 3–4 joueurs · interface d’origine autrement')
                        elif mode in D2R_HUD_PRESETS:
                            preset = D2R_HUD_PRESETS[mode]
                            subtitle = tr('Textes {p0} % · barre {p1} % · panneaux {p2} %',
                                          p0=preset['text_scale'], p1=preset['hudScale'], p2=preset['panelScale'])
                if self.model.data['adapter']=='hollowknight-hkmultiplayer':
                    subtitle=tr('HKMultiplayer · J1 ouvre le monde · connexion et code automatiques')
                if self.model.data['adapter']=='nfsmw-lan':
                    if self.tab == 1:
                        subtitle = tr('Ouvrez LAN sur chaque écran. En automatique, J1 crée le serveur et tous les invités le rejoignent.')
                    elif self.tab == 4:
                        if self.row < len(rows) and rows[self.row][0] == 'nfsmw.anti_aliasing':
                            subtitle = tr('Le FSAA du jeu utilise le MSAA. Le SMAA nécessite Widescreen Fix ou Fusion Fix.')
                        else:
                            subtitle = tr('Anticrénelage, VSync et traitement visuel sont indépendants du préréglage.')
                    elif self.tab == 3:
                        if self.row < len(rows) and rows[self.row][0] == 'nfsmw.multiplayer':
                            subtitle = tr('Sur deux PC, le choix de l’hôte s’applique à tous les joueurs.')
                        else:
                            subtitle = tr('Fichiers de langue requis · déblocage via Extra Options')
                    else:
                        subtitle = tr('En campagne Together, les invités rejoignent automatiquement J1.')
                if self.model.data['adapter'] == nfsu2.ADAPTER:
                    if self.tab == 2:
                        subtitle = tr('Extra Options doit être installé dans le dossier scripts du jeu.')
                    elif (linked or self.model.data[nfsu2.PROFILE]['private_lan']) and self.model.data[nfsu2.PROFILE]['auto_lan']:
                        subtitle = tr('J1 choisit Réseau local · les invités le rejoignent depuis le menu principal.')
                    else:
                        subtitle = (tr('Underground 2 · Un joueur crée le serveur LAN, puis les autres le rejoignent.')
                                    if linked or self.model.data[nfsu2.PROFILE]['private_lan'] else
                                    tr('Réseau partagé : connexion au LAN du PC'))
                if self.model.data['adapter'] == bo3.ADAPTER:
                    selected = rows[self.row][0] if self.row < len(rows) else ''
                    if selected == 'bo3.language':
                        subtitle = tr('La langue sélectionnée doit être installée dans le jeu.')
                    elif selected == 'bo3.offline':
                        subtitle = tr('En ligne, un seul joueur par PC. Activez le mode hors ligne pour jouer en écran scindé.')
                    elif selected == 'bo3.lan_offline':
                        subtitle = tr('Activé par défaut en LAN. Le réglage du mode Split reste indépendant.')
                    elif selected == 'bo3.orientation':
                        subtitle = tr('À deux hors ligne, jouez en haut et en bas ou côte à côte.')
                    elif selected == 'bo3.view':
                        subtitle = tr('Sur écran large, remplissez chaque moitié ou gardez le cadrage d’origine avec des bandes noires.')
                    elif selected == 'bo3.native_download':
                        subtitle = tr('PartyDeck récupère l’EXE compatible (106 Mo) si nécessaire. Désactivez pour laisser BOIII le proposer.')
                    else:
                        subtitle = tr('Hors ligne · Campagne à 2, Zombies ou Multijoueur jusqu’à 4 · A pour rejoindre')
                if self.model.data['adapter'] == fh2.ADAPTER and self.tab == 2 and len(rows)>7 and self.row < len(rows):
                    self.text(subtitle, 418, 310, 16, (150, 169, 193), 850)
                    self.text(f'{self.row+1} / {len(rows)}', 1300, 310, 16, (144, 223, 234), 85)
                else:
                    self.text(subtitle, 418, 310, 16, (150, 169, 193), 950)
            elif self.model.data.get('play_mode') == 'online' and self.model.data.get('adapter') not in lan.ONLINE_ADAPTERS:
                self.text(tr('Online indisponible pour ce jeu. Choisissez Split ou LAN dans Mode de jeu.'),
                          418, 310, 16, (255, 201, 90), 950)
            elif self.model.data.get('adapter') == bo3.ADAPTER and self.model.data.get('play_mode') == 'online':
                self.text(tr('BO3 · Un joueur par PC. START ouvre les serveurs Ezz et les modes de BOIII.'),
                          418, 310, 16, (150, 169, 193), 950)
            elif self.model.data.get('adapter') == fh2.ADAPTER and self.model.data.get('play_mode') != 'lan':
                subtitle = (tr('Internet activé pour J1 · Serveurs Horizon Connect et hébergement via playit.gg')
                            if fh2.online(self.model.data) else tr('Choisissez l’hôte et les IA dans Joueurs, puis l’activité de départ dans Options.'))
                self.text(subtitle, 418, 310, 16, (150, 169, 193), 950)
            elif self.model.data.get('play_mode') == 'lan':
                selected = rows[self.row][0] if self.row < len(rows) else ''
                manual = self.model.data['lan_pairing'] == 'code'
                adapter = self.model.data['adapter']
                subtitle = tr('J1 héberge · Jusqu’à {total} joueurs sur les deux PC · Grille à 3 ou 4 sur un écran',
                              total=lan.capacity(adapter))
                if adapter == fh2.ADAPTER:
                    subtitle = tr('Le PC hôte choisit le joueur qui dirige la partie et les IA dans Joueurs.')
                elif adapter == GOTY:
                    subtitle = tr('Jusqu’à 4 joueurs · Jonction automatique à J1 après le lancement des campagnes.')
                elif adapter == BO2:
                    subtitle = tr('Multijoueur jusqu’à 8 · Zombies à 5–8 expérimental sur les cartes compatibles')
                elif adapter == BO1:
                    subtitle = tr('Multijoueur jusqu’à 8 · Zombies jusqu’à 4 · L’hôte choisit le mode au lancement')
                elif adapter == 'l4d2-goldberg':
                    subtitle = tr('Campagne jusqu’à 4 · Versus et Collecte jusqu’à 8 · Choix du mode sur l’hôte')
                elif adapter == nfsu2.ADAPTER:
                    subtitle = tr('Jusqu’à 4 en course classique · 5 ou 6 uniquement en mode URL')
                elif adapter == 'nfsmw-lan':
                    subtitle = tr('Jusqu’à 4 en course LAN · Jusqu’à 8 en campagne Together')
                elif adapter == 'standard':
                    subtitle = tr('Jusqu’à 8 joueurs sur les deux PC si le jeu le permet')
                if selected == 'lan_players' and self.model.data['lan_players'] == 'auto':
                    subtitle = (tr('Détection des manettes au lancement sur chaque PC · Jusqu’à {total} joueurs au total',
                                   total=lan.capacity(adapter)) if not self.model.data.get('keyboard_player', True)
                                else tr('Détection comme en Split sur chaque PC · Clavier et souris autorisés · {total} joueurs max.',
                                        total=lan.capacity(adapter)))
                elif selected == 'lan_role' and self.model.data['lan_role'] == 'host' and not lan.host_starts_first(self.model.data):
                    subtitle = tr('Après un départ, le PC invité peut revenir avec le même nombre de joueurs. Gardez le jeu ouvert.')
                elif selected == 'lan_start':
                    subtitle = tr('En démarrage immédiat, les joueurs de l’hôte gardent leur place. L’invité peut rejoindre en cours de jeu.')
                elif selected == 'lan_pairing' and not manual:
                    subtitle = tr('Réseau de confiance uniquement. Lancez le même jeu sur les deux PC, sans code à saisir.')
                elif selected == 'lan_address':
                    subtitle = tr('Laissez vide pour détecter les parties ou indiquez l’IPv4 du PC hôte.')
                elif selected == 'lan_code' and self.model.global_code:
                    subtitle = tr('Le code global se modifie dans Paramètres pour tous les jeux de ce PC.')
                elif selected == 'lan_code' and self.model.data['lan_role'] == 'guest':
                    subtitle = tr('Recopiez le code de l’hôte. Indiquez son IPv4 si la détection échoue.')
                elif self.model.data['adapter'] == fable3.ADAPTER:
                    subtitle = tr('Fable III accepte un seul joueur par PC en LAN.')
                elif self.model.data['adapter'] == bo3.ADAPTER:
                    subtitle = tr('BO3 expérimental · 4 par PC en Multijoueur, 4 au total en Zombies, 2 par PC en campagne')
                self.text(subtitle, 418, 310, 16, (150, 169, 193), 950)
            auto_host = self.fh2_auto_host()
            offset = max(0, min(self.row, len(rows)-1) - 6)
            for i, (key, title, choices) in enumerate(rows[offset:offset+7], offset):
                y = 348+(i-offset)*57
                if i == self.row and self.pane == 'settings':
                    self.box((410, y-6, 986, 51), (41, 65, 91), (90, 210, 229))
                    self.pg.draw.rect(self.canvas, (118,224,241), self.layout_rect((412,y+3,4,33)), border_radius=2)
                self.text(title, 430, y+5, 20, width=500)
                if '.volumes.' in key:
                    self.slider(key, 958, y, i == self.row and self.pane == 'settings')
                else:
                    value = (tr('Rétablir') if key == D2R_RESTORE_DISPLAY
                             else label_value(key, get(self.model.data, key)))
                    if key == 'play_mode' and self.model.data[key] == 'online' and self.model.data['adapter'] not in lan.ONLINE_ADAPTERS:
                        value = tr('Online indisponible')
                    if key == 'online_name':
                        value = self.online_name or self.model.data['fh2']['names'][0]
                    if key == 'fh2.password':
                        value = tr('Protégé') if self.hosting_ticket and self.hosting_rom == self.model.rom else tr('Sans mot de passe')
                    if key == 'fh2.playit' and playit_paired(self.fh2_agent_path()):
                        value = tr('Association enregistrée')
                    if key == 'fh2.server' and auto_host:
                        value = tr('Aucun')
                    if key == 'input' and not self.model.data.get('keyboard_player', True):
                        value = tr('Manettes uniquement')
                    if key == 'lan_code' and self.model.global_code:
                        value = tr(GLOBAL_CODE)
                    if choices:
                        self.text('‹ ' + value + ' ›', 958, y+5, 20, (144, 223, 234), 416)
                    else:
                        focused = i == self.row and self.pane == 'settings'
                        self.box((946, y-1, 433, 42), (34, 47, 65),
                                 (99, 203, 219) if focused else (63, 83, 107))
                        self.text(value, 961, y+6, 20, (221, 236, 243), 400)
            remove_label = tr('DISSOCIER LE JEU') if recipe_for(self.model.rom,self.model.data.get('adapter')) else tr('RETIRER LE JEU')
            labels = [tr('LANCER EN HÔTE') if auto_host else tr('LANCER LA PARTIE'), tr('ENREGISTRER'), remove_label]
            if self.has_guide():
                labels.append(tr('GUIDE'))
            for i, label in enumerate(labels):
                active = self.pane == 'settings' and self.row == len(rows)+i
                rect = self.footer_rect(i)
                self.box(rect, (35,93,108) if i == 0 or (i == 3 and active) else (39,46,66),
                         (134,236,238) if active else None)
                self.text(label, rect[0]+14, 757, 16, width=rect[2]-24)
                if i == 3:
                    self.text(control_label('guide', self.input_mode), rect[0]+rect[2]-40, 757, 16, (144, 223, 234), 32)
        else:
            if isinstance(self.model.selected, CommonGame):
                self.text(tr(self.model.selected.name), 430, 365, 28, width=900)
                self.text(tr('Profil prêt · le jeu doit être présent sur votre Batocera.'), 430, 420, 20, width=900)
                self.text(tr('Choisissez le jeu pour préparer votre session.'), 430, 470, 20, width=900)
                rect = self.footer_rect(3)
                shortcut = control_label('guide', self.input_mode)
                self.box(rect, (39,46,66))
                self.text(tr('GUIDE'), rect[0]+14, 757, 16, width=rect[2]-70)
                self.text(shortcut, rect[0]+rect[2]-46, 757, 16, (144, 223, 234), 40)
            else:
                self.text(tr('Préparez votre première partie'), 430, 365, 36, width=900)
                self.text(start_label + tr(' : choisir un jeu .wine, .pc ou .wsquashfs'), 430, 430, 24, width=900)
        self.box((24,805,1392,80), (20,27,43))
        context = self.help_context()
        hint_context = self.keyboard.get('context', context) if context == 'keyboard' else context
        hints = context_hints(hint_context, self.input_mode, len(self.available_tabs()) > 1)
        spacing = min(380, 1350 // max(1, len(hints)))
        for i, (action, label) in enumerate(hints):
            self.hint(action, label, 45+i*spacing, 815, width=spacing-12)
        volume_selected = (self.model.data and self.browser is None and self.pane == 'settings'
                           and self.row < len(self.current_fields()) and '.volumes.' in self.current_fields()[self.row][0])
        navigation = tr('Flèches : naviguer') if self.input_mode == 'keyboard' else tr('Croix directionnelle / stick : naviguer')
        quit_hint = tr('Échap : retour / quitter') if self.input_mode == 'keyboard' else 'HK + ' + control_label('launch', self.input_mode) + tr(' : quitter')
        subtitle = (tr('Gauche / droite : volume par pas de 5 % · ') + control_label('ok', self.input_mode) + tr(' : valeur JSON commun') if volume_selected and context == 'main'
                    else navigation + ' · ' + quit_hint)
        if volume_selected and context == 'main' and self.model.data.get('adapter') == 'sm64coopdx':
            subtitle = tr('Gauche / droite : volume par pas de 5 % · ') + control_label('ok',self.input_mode) + tr(' : valeur de la configuration commune')
        if context in ('confirm','missing','relink','remove','game-cleanup','update-running','update-done'):
            subtitle = ''
        elif context.startswith('fh2-') or context == 'browser':
            subtitle = navigation
        elif context == 'desktop':
            subtitle=tr('Gauche / droite : choisir · réglages enregistrés automatiquement')
        elif context == 'storage':
            subtitle = tr('Gauche / droite : ajuster · ') + control_label('ok', self.input_mode) + tr(' : saisir / exécuter · réglages enregistrés automatiquement')
        if context == 'keyboard':
            subtitle = tr('Saisie directe au clavier · Retour arrière : effacer') if self.input_mode == 'keyboard' else tr('Maj, espace, effacement et caractères spéciaux sur le clavier virtuel')
        self.text(subtitle,
                  45,858,16,(151,171,195),1320)
        if self.browser is not None:
            self.box((160, 150, 1120, 640), (25, 34, 52), (91, 207, 228))
            self.text(tr('CHOISIR UN JEU'), 195, 175, 28)
            self.text(self.browser, 195, 225, 16, width=1040)
            self.text(f'{self.row+1} / {len(self.browser_rows)}', 195, 250, 16, width=1040)
            offset = max(0, self.row-8)
            for i, path in enumerate(self.browser_rows[offset:offset+9], offset):
                y = 278+(i-offset)*50
                if i == self.row:
                    self.box((180, y-4, 1080, 45), (39, 80, 103))
                self.text(tr('.. / retour au dossier parent') if i == 0 else
                          path.name + (' /' if path in self.browser_directories else ''), 200, y, 20, width=1030)
        if self.add_menu is not None:
            self.box((200,260,1040,330),(25,34,52),(91,207,228))
            self.text(tr('AJOUTER UN JEU'),230,287,28,width=980)
            for index,(title,hint) in enumerate((
                (tr('Depuis le catalogue'),tr('Utiliser un profil prédéfini')),
                (tr('Manuellement'),tr('Choisir un jeu sans profil prédéfini')))):
                y = 360+index*100
                self.box((225,y-10,990,82),(39,80,103) if index==self.add_menu else (29,39,55),
                         (72,202,222) if index==self.add_menu else None)
                self.text(title,250,y,24,width=920)
                self.text(hint,250,y+35,16,(160,184,204),920)
        if self.catalog_picker is not None:
            self.box((160,150,1120,640),(25,34,52),(91,207,228))
            self.text(tr('CATALOGUE · PROFILS PRÉDÉFINIS'),195,178,28,width=1040)
            hint = ('Recherche des jeux…' if self.catalog_future is not None
                    else 'Choisissez un profil, puis le fichier de votre jeu.')
            self.text(tr(hint), 195, 225, 16, width=1040)
            offset = max(0,self.catalog_index-7)
            for index,recipe in enumerate(self.catalog_picker[offset:offset+8],offset):
                y = 285+(index-offset)*55
                self.box((180,y-6,1080,46),(39,80,103) if index==self.catalog_index else (29,39,55),
                         (72,202,222) if index==self.catalog_index else None)
                self.text(tr(recipe.name),200,y,20,width=1030)
        if self.fh2_rooms or self.fh2_link or self.fh2_confirm:
            self.draw_fh2_panel()
        if self.keyboard:
            self.draw_keyboard()
        if self.modal:
            self.box((230, 340, 980, 210), (36, 45, 65), (100, 213, 230))
            self.text(self.modal, 255, 368, 24, width=920)
        if self.missing is not None:
            self.box((210,310,1020,250), (36,45,65), (100,213,230))
            if isinstance(self.missing, Path):
                self.text(tr('Jeu introuvable'), 240,340,28,width=950)
                self.text(self.missing.name, 240,395,20,width=950)
            else:
                self.text(tr('Plusieurs versions détectées') if len(self.missing.matches)>1 else tr('Choisir le fichier du jeu') if self.missing.matches else tr('Jeu non détecté dans Windows'), 240,340,28,width=950)
                self.text(tr('Vous devez disposer du jeu pour utiliser ce profil commun.'),240,395,20,width=950)
        if self.removal:
            self.box((190,295,1060,305), (36,45,65), (244,164,128))
            self.text(tr('DISSOCIER CE JEU ?') if self.removal['common'] else tr('RETIRER CE JEU DE WINDOWS PARTY ?'),220,325,28,width=1000)
            self.text(self.removal['name'],220,380,24,width=1000)
            self.text(tr('Le profil commun et vos options resteront disponibles.') if self.removal['common'] else tr('Le lanceur et ses options Windows Party seront retirés.'),220,445,20,width=1000)
            self.text(tr('Le jeu d’origine et toutes ses sauvegardes seront conservés.'),220,495,20,width=1000)
        if self.launch_pending:
            self.box((230,340,980,210), (36,45,65), (100,213,230))
            self.text(tr('PRÉPARATION DE LA PARTIE'),255,368,28,width=920)
            self.text(tr('Vérification de l’espace libre et entretien du stockage…'),255,425,20,width=920)
            self.text(control_label('back',self.input_mode) + tr(' : annuler'),255,480,16,width=920)
        if self.game_cleanup is not None:
            self.draw_game_cleanup()
        if self.launch_error:
            self.box((190,280,1060,360), (36,45,65), (244,164,128))
            self.text(tr('LANCEMENT INTERROMPU'),220,308,28,width=1000)
            for index, line in enumerate(textwrap.wrap(self.launch_error, width=85)[:6]):
                self.text(line,220,365+index*34,20,width=1000)
        if self.uninstall_state:self.draw_uninstall()
        if self.update_future is not None or self.update_ready:
            self.box((270, 325, 900, 190), (27,36,54), (91,207,228))
            self.text(tr('Mise à jour installée' if self.update_ready else 'Mise à jour de PartyDeck en cours…'),
                      310, 390, 28, width=815)
        if time.monotonic() < self.notice_until:
            self.box((100, 743, 1240, 57), (48, 73, 91))
            self.text(self.notice, 120, 759, 20, width=1200)
        self.present()

    def present(self):
        if self.canvas.get_size() == self.screen.get_size():
            self.screen.blit(self.canvas, (0, 0))
        else:
            self.pg.transform.smoothscale(self.canvas, self.screen.get_size(), self.presented_frame)
            if self.presented_frame is not self.screen:
                self.screen.blit(self.presented_frame, (0, 0))
        self.pg.display.flip()

    def poll_rooms(self):
        if self.fh2_rooms and not self.fh2_rooms.pending.empty():
            self.fh2_rooms.poll()
            return True
        return False

    def run(self, single=False):
        self.single = single
        keymap = {self.pg.K_UP:'up', self.pg.K_DOWN:'down', self.pg.K_LEFT:'left', self.pg.K_RIGHT:'right',
                  self.pg.K_RETURN:'ok', self.pg.K_ESCAPE:'back', self.pg.K_F1:'guide', self.pg.K_F2:'save', self.pg.K_F3:'search',
                  self.pg.K_INSERT:'add', self.pg.K_F5:'launch', self.pg.K_PAGEUP:'prev', self.pg.K_PAGEDOWN:'next'}
        if self.pads.online_shortcuts:
            keymap.update({self.pg.K_F4:'nickname', self.pg.K_F6:'online_guide', self.pg.K_F7:'voice',
                           self.pg.K_F8:'filters'})
        redraw_events = {self.pg.WINDOWEXPOSED, self.pg.WINDOWSHOWN, self.pg.WINDOWRESTORED,
                         self.pg.WINDOWSIZECHANGED, self.pg.WINDOWRESIZED, self.pg.VIDEOEXPOSE}
        redraw = True
        uninstall_frame = None
        try:
            while self.running:
                for event in self.pg.event.get():
                    if event.type == self.pg.QUIT:
                        self.action('back')
                        redraw = True
                    elif event.type in (self.pg.JOYDEVICEADDED, self.pg.JOYDEVICEREMOVED):
                        self.pads.refresh()
                        if not self.pads.devices:
                            self.input_mode = 'keyboard'
                        redraw = True
                    elif event.type == self.pg.TEXTINPUT and self.keyboard:
                        self.input_mode = 'keyboard'
                        self.keyboard['value'] += event.text
                        redraw = True
                    elif event.type == self.pg.MOUSEMOTION:
                        self.pg.mouse.set_visible(self.has_guide() and self.help_context() in ('main', 'guide'))
                    elif event.type == self.pg.MOUSEBUTTONUP and event.button == 1:
                        self.guide_click(event.pos)
                        redraw = True
                    elif event.type == self.pg.KEYDOWN:
                        self.pg.mouse.set_visible(False)
                        self.input_mode = 'keyboard'
                        redraw = True
                        if self.keyboard and event.key == self.pg.K_BACKSPACE:
                            self.keyboard['value'] = self.keyboard['value'][:-1]
                        elif self.keyboard and event.key == self.pg.K_RETURN:
                            self.finish_text()
                        elif event.key in keymap:
                            self.action(keymap[event.key])
                    elif event.type in redraw_events:
                        redraw = True
                for action in self.pads.poll(repeat_pages=self.help_context()=='browser'):
                    self.pg.mouse.set_visible(False)
                    self.input_mode = self.pads.family
                    self.action(action, time.monotonic() - self.pads.pressed_at[action])
                    redraw = True
                now = time.monotonic()
                if self.voice_panel is not None:
                    redraw |= self.voice_panel.poll(self)
                redraw |= self.poll_rooms()
                if self.fh2_link and self.fh2_link.ready.is_set():
                    self.fh2_link.poll()
                    redraw = True
                if self.notice_until and now >= self.notice_until:
                    self.notice_until = 0
                    redraw = True
                if self.uninstall_state == 'running':
                    frame = int(now * 3)
                    redraw |= frame != uninstall_frame
                    uninstall_frame = frame
                futures = (self.update_future, self.uninstall_future, self.storage_future, self.catalog_future,
                           self.artwork_request[1] if self.artwork_request else None)
                if (redraw or self.layout_target != self.screen.get_size()
                        or any(future is not None and future.done() for future in futures)):
                    self.draw()
                    redraw = False
                self.clock.tick(60)
        finally:
            if self.voice_panel is not None:
                self.voice_panel.stop_test()
            self.close_fh2_panel()
            self.pg.quit()
            self.artwork_pool.shutdown(wait=False, cancel_futures=True)
            self.library_pool.shutdown(wait=False, cancel_futures=True)
            if self.storage_pool is not None:
                self.storage_pool.shutdown(wait=False, cancel_futures=True)
        return self.accepted


def configure(base, rom=None, single=False):
    try:
        app = App(base, rom)
        if not single:
            app.library_pool.submit(sync_library_scrapes, app.model.base)
        accepted = app.run(single)
        if app.restart_requested:
            launcher = str(Path(base) / 'windows-party')
            os.execv(launcher, [launcher, 'configurer', *([str(rom)] if rom is not None else [])])
        # Hand off this launch only, including the single-game configurator used by ES.
        if accepted and getattr(app, 'fh2_host_requested', False) is True and fh2.online(app.model.data):
            os.environ[fh2.HOST_REQUEST] = profile_path(app.model.base, app.model.rom).stem
        else:
            os.environ.pop(fh2.HOST_REQUEST, None)
        if accepted and getattr(app, 'room_ticket', None) and fh2.online(app.model.data):
            from partydeck_fh2_lock import handoff
            handoff(os.environ, profile_path(app.model.base, app.model.rom).stem, app.room_ticket,
                    not app.fh2_host_requested)
        if app.launch_requested:
            data = app.model.data
            if ((data.get('adapter') == bo3.ADAPTER and data.get('play_mode') == 'online')
                    or (fh2.online(data) and not app.fh2_host_requested and not data['fh2']['server'])):
                from partydeck_online import launch
                return launch(base, rom=app.model.rom)
            launcher = str(Path(base) / 'windows-party')
            os.execv(launcher, [launcher, 'party', str(app.model.rom), data['players'], data['split'], data['input']])
        return app.model.rom if accepted and single else accepted
    except ImportError as error:
        raise RuntimeError(tr('Pygame 2 est requis pour le configurateur à la manette. '
                           'Ancienne interface : PARTYDECK_UI=legacy windows-party configurer')) from error


def bo3_progress_labels(stage, source, received, rate):
    """Only curl's byte count advances the transfer bar."""
    if stage in ('download', 'steam_download'):
        size = bo3.steam_manifest()['package']['size'] if stage == 'steam_download' else bo3.PATCH_SIZE
        received = max(0, min(received, size))
        ratio = received / size
        unit = tr('Mo')
        def mb(value):
            amount = f'{value/1_000_000:.1f}'
            return amount.replace('.', ',') if get_language() == 'fr' else amount
        detail = f'{mb(received)} / {mb(size)} {unit}'
        if rate:
            detail += f'   ·   {mb(rate)} {unit}/s'
        if stage == 'steam_download':
            heading = tr('Téléchargement du composant Steam')
        else:
            heading = tr('Téléchargement de l’EXE') if source == 1 else tr('Téléchargement de secours')
        return heading, detail, ratio
    if stage == 'steam_verify':
        return tr('Vérification du composant Steam'), 'SteamService.exe   ·   SHA-256', None
    if stage == 'verify':
        return tr('Vérification du téléchargement'), 'BlackOps3.exe   ·   SHA-256', None
    if stage == 'local':
        return tr('Vérification de la copie locale'), 'BlackOps3.exe   ·   SHA-256', None
    if stage == 'cache':
        return tr('Vérification du cache'), 'BlackOps3.exe   ·   SHA-256', None
    if stage == 'prepare':
        return tr('Préparation de la session'), 'Wine   /   Proton', None
    return tr('Lancement de BOIII'), tr('Exécutable compatible vérifié'), None


def draw_bo3_progress(pg, screen, fonts, stage, source, received, rate, elapsed):
    heading, detail, ratio = bo3_progress_labels(stage, source, received, rate)
    width, height = screen.get_size()
    scale = min(width/1280, height/720)
    cx, cy = width//2, height//2
    cyan, white, muted = (102, 225, 238), (244, 249, 255), (166, 188, 206)
    def rect(x, y, w, h, color, radius=0):
        pg.draw.rect(screen, color, (cx+round(x*scale), cy+round(y*scale),
                                     round(w*scale), round(h*scale)), border_radius=round(radius*scale))
    def label(value, x, y, size, color, right=False):
        text = fonts[size].render(value, True, color)
        screen.blit(text, (cx+round(x*scale)-(text.get_width() if right else 0), cy+round(y*scale)))
    screen.fill((13, 19, 30))
    rect(-474, -195, 948, 390, (28, 40, 56), 22)
    label('PARTYDECK', -418, -150, 21, cyan)
    label('Black Ops III', -418, -113, 44, white)
    for x in (357, 380, 403):
        rect(x, -138, 12, 72, (255, 142, 59), 2)
    rect(-418, -30, 836, 2, (50, 67, 87))
    label(heading, -418, 4, 29, white)
    rect(-418, 69, 836, 14, (52, 74, 94), 7)
    if ratio is not None:
        label(f'{int(ratio*100)} %', 418, 4, 29, cyan, True)
        rect(-418, 69, int(836*ratio), 14, cyan, 7)
        urls = bo3.steam_manifest()['package']['urls'] if stage == 'steam_download' else bo3.PATCH_URLS
        label(tr('Source {p0}/{p1}', p0=source, p1=len(urls)), 418, 112, 21, muted, True)
    elif stage == 'launch':
        rect(-418, 69, 836, 14, (104, 221, 175), 7)
    else:
        rect(-418 + 342*(1-math.cos(elapsed*3)), 69, 152, 14, cyan, 7)
    label(detail, -418, 112, 21, muted)


def bo3_progress():
    """Run on the private X11 display. EOF also closes the UI if the launcher exits."""
    import pygame as pg
    import select
    try:
        pg.display.init()
        pg.font.init()
        pg.display.set_caption('PartyDeck BO3')
        screen = pg.display.set_mode((0, 0), pg.FULLSCREEN)
        pg.mouse.set_visible(False)
        scale = min(screen.get_width()/1280, screen.get_height()/720)
        fonts = {s: pg.font.SysFont('DejaVu Sans', max(1, round(s*scale)), bold=s != 21)
                 for s in (21, 29, 44)}
        pipe = sys.stdin.buffer.raw
        stage = None
        started = minimum = 0.0
        clock = pg.time.Clock()
        while True:
            if any(e.type == pg.QUIT for e in pg.event.get()):
                return
            now = time.monotonic()
            # Keep short verification steps legible even with a warm cache.
            if (not stage or now - started >= minimum) and select.select([pipe], [], [], 0)[0]:
                line = pipe.readline()
                if not line:
                    return
                stage, source, path = json.loads(line)
                started = now
                minimum = 0.45 if stage in ('verify', 'steam_verify', 'local', 'cache', 'launch') else 0
                received = 0
            if stage:
                if path:
                    try:
                        received = os.stat(path).st_size
                    except FileNotFoundError:
                        pass  # curl is connecting or the verified file has moved.
                elapsed = now - started
                rate = received / elapsed if elapsed >= 0.5 else 0
                draw_bo3_progress(pg, screen, fonts, stage, source, received, rate, elapsed)
                pg.display.flip()
            clock.tick(12)
    finally:
        pg.quit()


def launch_error_dialog(title, message):
    import pygame as pg

    try:
        pg.display.init()
        if pg.display.get_driver() in ('dummy', 'offscreen'):
            return False
        pg.font.init()
        pg.joystick.init()
        screen = pg.display.set_mode((960, 540), pg.SCALED | pg.FULLSCREEN)
        pg.display.set_caption(title)
        font = pg.font.SysFont('DejaVu Sans', 20)
        heading = pg.font.SysFont('DejaVu Sans', 30)
        lines = [font.render(line, True, (230, 235, 243))
                 for block in message.splitlines()
                 for line in (textwrap.wrap(block, width=65) or [''])]
        visible = 10
        bottom = max(0, len(lines) - visible)
        offset = 0
        button = pg.Rect(360, 446, 240, 50)
        clock = pg.time.Clock()
        pads = Pads(pg)
        # A held button used to launch the game must not dismiss its error.
        pads.poll()
        keys = {pg.K_UP: 'up', pg.K_DOWN: 'down', pg.K_RETURN: 'ok', pg.K_ESCAPE: 'back'}
        while True:
            actions = []
            for event in pg.event.get():
                if event.type == pg.QUIT or (event.type == pg.MOUSEBUTTONUP and button.collidepoint(event.pos)):
                    return True
                if event.type == pg.KEYDOWN and event.key in keys:
                    actions.append(keys[event.key])
                elif event.type in (pg.JOYDEVICEADDED, pg.JOYDEVICEREMOVED):
                    pads.refresh()
                    pads.poll()
                elif event.type == pg.MOUSEWHEEL:
                    offset = max(0, min(bottom, offset - event.y))
            actions.extend(pads.poll())
            if {'ok', 'back', 'quit'}.intersection(actions):
                return True
            offset = max(0, min(bottom, offset + actions.count('down') - actions.count('up')))
            screen.fill((17, 22, 34))
            screen.blit(heading.render(tr('LANCEMENT INTERROMPU'), True, (244, 164, 128)), (64, 42))
            for index, line in enumerate(lines[offset:offset + visible]):
                screen.blit(line, (64, 108 + index * 29))
            if bottom:
                screen.blit(font.render(f'{offset + 1}–{min(offset + visible, len(lines))}/{len(lines)}  ↑ ↓',
                                        True, (151, 185, 204)), (64, 408))
            pg.draw.rect(screen, (48, 73, 91), button, border_radius=8)
            label = tr('Fermer')
            if pads.devices:
                label += ' · ' + control_label('ok', pads.family)
            text = font.render(label, True, (230, 235, 243))
            screen.blit(text, text.get_rect(center=button.center))
            pg.display.flip()
            clock.tick(30)
    except pg.error:
        return False
    finally:
        pg.quit()
