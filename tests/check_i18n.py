"""Batocera locale precedence, English UI/options, and unchanged profile values."""
import os
os.environ['SDL_VIDEODRIVER']='dummy'
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from types import SimpleNamespace
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import partydeck_i18n as lang
import partydeck_es as es
import partydeck_dying_light as dying
import partydeck_element_td2_guide as gamepad
from partydeck_couch import App,AUTO_UPDATE,GLOBAL_CODE,BO1_TABS,STORAGE_GAME_ROW,STORAGE_OPTIONS,control_label,context_hints,fields,label_value
from partydeck_profiles import defaults,save_profile,read_profile,profile_path,edit_profile_legacy
from partydeck_profiles import MENU_DESCRIPTIONS
from partydeck_anchor import graphics_defaults
from partydeck_story_coop import defaults as story_defaults
from partydeck_storage import DEFAULTS,human,preflight
from partydeck_catalog import COMMON
from partydeck_couch import tab_title
from partydeck_game_guide import BO3_LAN_MODES, BO3_LAN_RETURN, BO3_LAN_STEPS, ONLINE_GUIDES, PROFILES, GameGuide
import partydeck_voice_panel as voice_panel

assert set(PROFILES) == {game.adapter for game in COMMON} | {'standard'}
assert {'fh2', 'black-ops-3'} <= ONLINE_GUIDES.keys()
assert len(ONLINE_GUIDES['black-ops-3']) == 4
from partydeck_bo3_host import rule_label
for language, title, mode in [('fr','Serveur dédié Ezz','Mêlée générale'), ('en','Ezz dedicated server','Free-for-all')]:
    lang.set_language(language)
    assert lang.tr('Serveur dédié Ezz') == title and rule_label('dm') == mode
    assert lang.tr('Confirmer la publication du serveur') == (
        'Confirmer la publication du serveur' if language == 'fr' else 'Confirm public hosting')
    assert lang.tr('UPnP ouvrira temporairement le port UDP {p0} sur la box.', p0=27018) == (
        'UPnP ouvrira temporairement le port UDP 27018 sur la box.' if language == 'fr' else
        'UPnP will temporarily forward UDP port 27018 on your router.')
    assert lang.tr('À ressaisir') == ('À ressaisir' if language == 'fr' else 'Enter again')
    assert lang.tr('Préparation des fichiers locaux…') == (
        'Préparation des fichiers locaux…' if language == 'fr' else 'Preparing local files…')
    assert lang.tr('Redirection UPnP temporaire') == (
        'Redirection UPnP temporaire' if language == 'fr' else 'Temporary UPnP forwarding')
    assert lang.tr('Vérification du serveur…') == (
        'Vérification du serveur…' if language == 'fr' else 'Verifying server files…')
    assert lang.tr('Téléchargement · {p0} %', p0=94) == (
        'Téléchargement · 94 %' if language == 'fr' else 'Downloading · 94%')
    assert lang.tr('Vérification · {p0} %', p0=33) == (
        'Vérification · 33 %' if language == 'fr' else 'Verifying · 33%')
lang.set_language('fr')
for adapter, guide in PROFILES.items():
    data = {'adapter': adapter}
    dummy = SimpleNamespace(model=SimpleNamespace(data=data))
    assert tuple(i for i, _ in guide.options) == App.available_tabs(dummy)[1:], adapter
    strings = [guide.modes, guide.ready, *(s for step in guide.steps for s in step),
               *(s for _, s in guide.options)]
    for section in ONLINE_GUIDES.get(adapter, ()):
        text = [section.title, section.sidebar, *(s for row in section.steps + section.details for s in row)]
        for value in text:
            assert value in lang.EN
            assert not any(term in value or term in lang.EN[value] for term in ('Split', ' LAN'))
        strings.extend(text)
    if adapter == 'black-ops-3':
        strings.extend([BO3_LAN_MODES, 'Jeu local', 'LAN à deux PC', 'Retour au salon',
                        *(s for pair in BO3_LAN_STEPS + BO3_LAN_RETURN for s in pair)])
    for locale in ('fr', 'en'):
        lang.set_language(locale)
        assert control_label('guide', 'keyboard') == 'F1'
        assert control_label('guide', 'ps') == control_label('guide', 'xbox') == 'R3'
        page = GameGuide(Mock(), data, tab_title)
        assert page.options == [(tab_title(adapter, i), lang.tr(s)) for i, s in guide.options]
        if adapter == 'fable3-coop':
            limits = ('2 joueurs maximum', 'Un joueur par PC en LAN', 'Pas de mode hybride') if locale == 'fr' else (
                '2 players maximum', 'One player per PC over LAN', 'No hybrid mode')
            assert all(limit in lang.tr(guide.modes) for limit in limits)
            assert lang.tr(es.OPTIONS['split'][0]) in lang.tr(guide.steps[0][1])
        for s in strings:
            assert s in lang.EN, (adapter, s)
            assert lang.tr(s) == (s if locale == 'fr' else lang.EN[s])
        assert lang.tr('Guide de jeu') == ('Guide de jeu' if locale == 'fr' else 'Game guide')

for language, title, restart in (
        ('fr', 'METTRE À JOUR PARTYDECK', 'Relancer PartyDeck'),
        ('en', 'UPDATE PARTYDECK', 'Restart PartyDeck')):
    lang.set_language(language)
    for text in (*voice_panel.LABELS, *voice_panel.MODES.values(), *voice_panel.CONNECTIONS.values(),
                 *voice_panel.BO3_VOICE.values(),
                 *voice_panel.MIC_LABELS, *voice_panel.MIC_MODES.values(),
                 *voice_panel.MIC_HINTS, *voice_panel.MIC_STATUS.values()):
        assert text in lang.EN and lang.tr(text) == (text if language == 'fr' else lang.EN[text])
    assert voice_panel.label('listen') == ('Écoute seule' if language == 'fr' else 'Listen only')
    for text in (
        'En salon',
        'Jusqu’à 200 % pour les voix reçues. Le son du jeu et le gain du micro restent inchangés.',
        'Indicateur vocal',
        'Blanc sans fond',
        'Noir sans fond',
        'Blanc sur fond sombre',
        'Noir sur fond clair',
        'Masqué',
        'Choisissez la couleur du pseudo et son fond. X / Carré dans le salon vocal masque ou réaffiche le dernier style.',
        'X / Carré · Indicateur actif',
        'X / Carré · Indicateur masqué',
        'Choisissez entre 4 et 64 caractères.',
        'Ce salon a changé. Actualisez la liste.',
        'Protection indisponible sur ce PC.',
        'Mot de passe incorrect ou salon indisponible.',
        'Mot de passe du salon',
        'Nom du salon',
        'Nom du salon · 32 caractères maximum ou vide pour le nom automatique',
        'Nom du salon invalide. Utilisez jusqu’à 32 caractères, avec des lettres, chiffres ou espaces.',
        'Le nom est visible dans la liste des salons, même avec un mot de passe.',
        'Mot de passe requis',
        'Mot de passe · 4 à 64 caractères ou vide pour retirer',
        'Au lancement, vos choix seront mémorisés pour ce jeu, sauf le mot de passe.',
        'Public affiche le salon. Non répertorié le masque. Pour limiter l’accès, saisissez un mot de passe de 4 à 64 caractères et validez avec START/Options.',
        'PartyDeck Online mémorise le nom du salon, l’activité, la visibilité et les réglages des IA au lancement. Le mot de passe vaut pour cette partie.',
        'Protégé',
        'Sans mot de passe',
        'Pour cette partie uniquement. Validez un champ vide pour retirer le mot de passe.',
        'Mot de passe requis pour cette partie, même avec l’adresse.',
        'Sans mot de passe, toute personne ayant l’adresse peut rejoindre.',
        'Vous pouvez protéger le salon avec un mot de passe pour cette partie.',
        'En attente',
        'Micro coupé',
        'SALON VOCAL',
        'Aucun autre participant vocal',
        'Son coupé',
        'MES RÉGLAGES',
        'Le micro reste fermé en écoute seule.',
        'Réglages audio enregistrés sur ce PC.',
        'Réglages limités au salon actuel.',
        'A / Croix  ·  Couper ou rétablir      ← →  ·  Régler',
        'Y / Triangle  ·  Mon micro      START  ·  Enregistrer      B  ·  Fermer',
        'START  ·  Enregistrer      B  ·  Fermer',
        'Salon vocal en jeu · Maintenez HK + Haut de la croix, puis relâchez. Clavier · Ctrl + F8',
        'Micro en attente',
        'Sortie en attente',
        'Validez le périphérique avec A / Croix.',
        'Par défaut · {device}',
        '← →  ·  Choisir      A / Croix  ·  Utiliser ce périphérique',
    ):
        assert text in lang.EN and lang.tr(text) == (text if language == 'fr' else lang.EN[text])
    for mode in ('xbox', 'ps'):
        assert dict(context_hints('password', mode))['launch'] == ('Valider' if language == 'fr' else 'Done')
        assert dict(context_hints('room-name', mode))['launch'] == ('Valider' if language == 'fr' else 'Done')
        assert 'launch' not in dict(context_hints('keyboard', mode))
    assert lang.tr('Bip de 2 s') == ('Bip de 2 s' if language == 'fr' else '2 s tone')
    assert lang.tr('Micro fermé') == ('Micro fermé' if language == 'fr' else 'Microphone off')
    assert lang.tr('La sortie a perdu du son. Essayez une autre sortie vocale puis relancez le test.').startswith(
        'La sortie' if language == 'fr' else 'Audio dropped out')
    assert set(MENU_DESCRIPTIONS) == {'configurator', 'online'}
    assert len(set(MENU_DESCRIPTIONS.values())) == 2
    for description in MENU_DESCRIPTIONS.values():
        assert description in lang.EN and lang.EN[description] != description
        assert lang.tr(description) == (description if language == 'fr' else lang.EN[description])
    assert lang.tr('METTRE À JOUR PARTYDECK') == title
    assert lang.tr('Copie sans reflink vérifiée pour {p0}.', p0='d3d12core.dll') == (
        'Copie sans reflink vérifiée pour d3d12core.dll.' if language == 'fr' else
        'Verified copy without reflink for d3d12core.dll.')
    manual_celeste = 'En mode manuel, choisissez « Se connecter localement » dans les options CelesteNet.'
    assert lang.tr(manual_celeste) == (manual_celeste if language == 'fr' else
                                       'For manual connection, choose “Connect to local server” in CelesteNet settings.')
    assert lang.tr('Aucun fichier local') == ('Aucun fichier local' if language == 'fr' else 'No local file')
    assert lang.tr('Fichier local présent') == ('Fichier local présent' if language == 'fr' else 'Local file present')
    assert lang.tr('Actualisation du thème différée ({p0}).', p0='ES') == (
        'Actualisation du thème différée (ES).' if language == 'fr' else 'Theme refresh postponed (ES).')
    assert lang.tr('Manette {p0} : reconnexion automatique indisponible, accès direct conservé.', p0='J2') == (
        'Manette J2 : reconnexion automatique indisponible, accès direct conservé.' if language == 'fr'
        else 'Controller J2: automatic reconnection unavailable, using direct input.')
    assert lang.tr(AUTO_UPDATE) == ('Mise à jour automatique de PartyDeck' if language == 'fr' else 'Automatic PartyDeck updates')
    assert tuple(lang.tr(s) for s in es.GLOBAL.values()) == (
        ('Mode de jeu global', 'Rôle LAN de ce PC') if language == 'fr'
        else ('Global game mode', 'This PC’s LAN role'))
    assert lang.tr('Par jeu') == ('Par jeu' if language == 'fr' else 'Per game')
    assert lang.tr(GLOBAL_CODE) == ('Code LAN global' if language == 'fr' else 'Global LAN code')
    assert lang.tr('Défini · Afficher ou modifier') == ('Défini · Afficher ou modifier' if language == 'fr' else 'Set · View or edit')
    system = ET.Element('system')
    es.install(system)
    session_keys = {key for profile in ('standard', 'sm64coopdx')
                    for mode, role in (('split','host'), ('lan','host'), ('lan','guest'))
                    for key, _, _ in fields(0, profile, session=dict(play_mode=mode, lan_role=role, lan_pairing='code'))}
    assert len(system) == 10
    assert set(es.OPTIONS) == {node.get('value')[6:] for node in system}
    assert session_keys - set(es.OPTIONS) == {'adapter', 'lan_address', 'lan_code'}
    assert set(es.OPTIONS) <= session_keys
    for node in system:
        key = node.get('value')[6:]
        name, values = es.OPTIONS[key]
        assert node.get('group') == 'Session' and name in lang.EN
        assert node.get('name') == (name if language == 'fr' else lang.EN[name])
        assert 'auto' not in [item.get('value') for item in node]
        assert [item.get('value') for item in node] == [es.encode(v) for v in values]
        assert all(item.get('name') for item in node)
    modes = system.find("feature[@value='party_play_mode']")
    assert [item.get('value') for item in modes] == ['split', 'lan', 'online']
    assert modes[-1].get('name') == 'Online' and 'Online' in modes.get('description')
    assert lang.tr('Online indisponible') == ('Online indisponible' if language == 'fr' else 'Online unavailable')
    assert [item.get('name') for item in system.find("feature[@value='party_lan_role']")] == (
        ['Héberger la partie', 'Rejoindre la partie'] if language == 'fr' else ['Host game', 'Join game'])
    assert lang.tr('Mise à jour de PartyDeck en cours…') == ('Mise à jour de PartyDeck en cours…' if language == 'fr' else 'Updating PartyDeck…')
    assert context_hints('update-running', 'keyboard') == []
    assert dict(context_hints('update-done', 'keyboard'))['ok'] == restart

for language, titles in (
        ('fr', ('Résolution classique', 'Zoom fin · maintenir L3 + R3 pour basculer',
                'Placement de la carte', 'Rétablir l’affichage d’origine')),
        ('en', ('Legacy resolution', 'Fine zoom · hold L3 + R3 to toggle',
                'Map placement', 'Restore original display'))):
    lang.set_language(language)
    d2r_app = SimpleNamespace(model=SimpleNamespace(data={'adapter': 'd2rloader'}))
    assert App.available_tabs(d2r_app) == (0, 1, 2, 4, 3)
    assert tuple(label for _, label, _ in fields(2, 'd2rloader')) == titles
    for tab in (2, 3):
        horizontal = fields(tab, 'd2rloader', session={'split': 'horizontal', 'players': '2'})
        assert all(key != 'd2rloader.horizontal_ultrawide' for key, _, _ in horizontal)
        for key, _, choices in horizontal:
            if key.startswith('d2rloader.horizontal.'):
                for choice in choices:
                    assert label_value(key, choice) == label_value(key.replace('.horizontal.', '.'), choice)
    from partydeck_d2rloader import lan_runtime
    for remote in ({}, {'d2r_wide': 1}, {'d2r_runtime': 'unknown'}, {'d2r_runtime': []}):
        try:
            lan_runtime(False, hosting=False, peer=remote)
            raise AssertionError('Unrecognized LAN runtime')
        except ValueError as error:
            assert ('Mettez PartyDeck à jour' if language == 'fr' else 'Update PartyDeck') in str(error)
    assert label_value('d2rloader.legacy_resolution', '640x480') == '640×480'
    assert label_value('d2rloader.fine_zoom', 4) == ('4 cran(s) de molette' if language == 'fr' else '4 mouse wheel step(s)')
    assert label_value('d2rloader.large_font', 'keep') == ('Réglage du jeu' if language == 'fr' else 'In-game setting')
    assert label_value('d2rloader.text_scale', 115) == ('115 % du mod' if language == 'fr' else '115% of mod size')
    assert label_value('d2rloader.chat_font', 'extra_large') == ('Très grande' if language == 'fr' else 'Extra large')
    assert label_value('d2rloader.automap', 'keep') == ('Réglage du jeu' if language == 'fr' else 'In-game setting')
    assert label_value('d2rloader.automap', 'left') == ('Minicarte en haut à gauche' if language == 'fr' else 'Minimap in the top left')
    assert label_value('d2rloader.automap', 'right') == ('Minicarte en haut à droite' if language == 'fr' else 'Minimap in the top right')
    assert label_value('d2rloader.automap', 'full') == ('Carte en plein écran' if language == 'fr' else 'Fullscreen map')
    assert label_value('d2rloader.ultrawide_hud', 'full') == ('Pleine largeur' if language == 'fr' else 'Full width')
    assert label_value('d2rloader.hud_mode', 'stock') == ('Interface d’origine' if language == 'fr' else 'Original interface')
    modes = fields(3, 'd2rloader')[0][2]
    assert tuple(label_value('d2rloader.hud_mode', mode) for mode in modes) == (
        ('Automatique', 'Interface d’origine', 'Petit', 'Moyen', 'Grand', 'Très grand', 'Personnalisé')
        if language == 'fr' else ('Automatic', 'Original interface', 'Small', 'Medium', 'Large', 'Extra large', 'Custom'))

for locale, title, labels in (
    ('fr', 'Langue du jeu', ['Conserver','Français','Anglais','Allemand','Italien','Espagnol','Japonais','Coréen','Chinois traditionnel']),
    ('en', 'Game language', ['Keep current','French','English','German','Italian','Spanish','Japanese','Korean','Traditional Chinese']),
):
    lang.set_language(locale)
    key, label, choices = next(field for field in fields(2, 'borderlands2') if field[0] == 'borderlands2.game_language')
    assert label == title and [label_value(key, choice) for choice in choices] == labels
    assert lang.tr('Borderlands 2 · J1 utilise l’adresse LAN privée {p0}.', p0='192.168.247.11') == (
        'Borderlands 2 · J1 utilise l’adresse LAN privée 192.168.247.11.' if locale == 'fr' else
        'Borderlands 2 · P1 uses the private LAN address 192.168.247.11.')

for language, lan, together in (
        ('fr', 'Courses LAN', 'Campagne Together'),
        ('en', 'LAN races', 'Together campaign')):
    lang.set_language(language)
    assert lang.tr('Courses LAN') == lan
    assert lang.tr('Campagne Together') == together
    assert label_value('adapter', 'nfsmw-lan') == 'NFS Most Wanted 2005 · LAN + Together'
    mw_guide = PROFILES['nfsmw-lan']
    ready = lang.tr(mw_guide.ready)
    fr = language == 'fr'
    assert ('J1 choisit' if fr else 'P1 chooses') in ready
    assert ('relancez-le depuis PartyDeck' if fr else 'relaunch it from PartyDeck') in ready
    assert [lang.tr(title) for title, _ in mw_guide.steps] == (
        ['Courses LAN · 2 à 4 joueurs', 'Campagne Together · 2 à 8 joueurs'] if fr else
        ['LAN races · 2–4 players', 'Together campaign · 2–8 players'])
    race, career = (lang.tr(body) for _, body in mw_guide.steps)
    assert ('Ouvrez LAN' if fr else 'Open LAN') in race
    assert ('voitures en double' if fr else 'duplicate cars') in race
    assert ('votre carrière' if fr else 'your career') in career
    assert 'prologue' in career and ('en ville' if fr else 'free roam') in career
    assert ('F8 affiche' if fr else 'Press F8') in career
    assert all(status in career for status in ('Connected', 'HOST', 'CLIENT', 'Host/Join', 'IP'))
    assert all(('automatiquement' if fr else 'automatically') in body for body in (race, career))
    # Native LAN automation can be off while Together still connects at launch.
    race_label = 'Automatisation des courses LAN' if language == 'fr' else 'LAN race automation'
    for auto in (False, True):
        data = dict(adapter='nfsmw-lan', players='2', nfsmw=dict(private_lan=True, auto_lan=auto))
        page = GameGuide(Mock(), data, tab_title)
        assert page.summary[-1] == (race_label, lang.tr('Activée' if auto else 'Désactivée'))
    key = lang.tr('Mode multijoueur')
    for mode in ('ask', 'lan', 'together'):
        data['nfsmw']['multiplayer'] = mode
        expected = label_value('nfsmw.multiplayer', mode)
        assert dict(GameGuide(Mock(), data, tab_title).summary)[key] == expected
        network = dict(data, play_mode='lan', players='1', lan_players='auto')
        for role in ('host', 'guest'):
            page = GameGuide(Mock(), dict(network, lan_role=role), tab_title)
            assert dict(page.summary)[key] == (expected if role == 'host' else ('Choix de J1' if fr else 'P1 decides'))
    assert key not in dict(GameGuide(Mock(), dict(data, players='1'), tab_title).summary)
    assert fields(0, 'nfsmw-lan')[1] == ('players', 'Joueurs' if language == 'fr' else 'Players',
                                             ['auto', '1', '2', '3', '4'])
    assert fields(1, 'nfsmw-lan') == [
        ('nfsmw.auto_lan', 'Hébergement sur J1 et connexion auto de tous' if language == 'fr'
         else 'P1 hosts and all guests join automatically', [True, False]),
        ('nfsmw.throttle', 'Fréquence du serveur LAN' if language == 'fr' else 'LAN server throttle',
         [1, 6, 10, 30, 60])]
    assert tab_title('nfsmw-lan', 4) == ('Graphismes' if language == 'fr' else 'Graphics')
    assert fields(4, 'nfsmw-lan') == [
        ('nfsmw.preset', 'Préréglage graphique' if language == 'fr' else 'Graphics preset',
         ['keep', 'low', 'medium', 'high', 'max']),
        ('nfsmw.anti_aliasing', 'Anticrénelage' if language == 'fr' else 'Anti-aliasing',
         ['keep', 'off', 'smaa', 'fsaa1', 'fsaa2', 'fsaa3']),
        ('nfsmw.vsync', 'VSync', ['keep', 'on', 'off']),
        ('nfsmw.visual_treatment', 'Traitement visuel' if language == 'fr' else 'Visual treatment',
         ['off', 'on', 'keep'])]
    for key, _, choices in fields(4, 'nfsmw-lan'):
        labels = [label_value(key, choice) for choice in choices]
        if key == 'nfsmw.preset':
            assert labels == (['Conserver les réglages', 'Bas', 'Moyen', 'Élevé', 'Max'] if language == 'fr'
                              else ['Keep current settings', 'Low', 'Medium', 'High', 'Max'])
        elif key == 'nfsmw.anti_aliasing':
            assert labels == (['Conserver', 'Désactivé', 'SMAA (mod)', 'MSAA (jeu) · niveau 1', 'MSAA (jeu) · niveau 2',
                               'MSAA (jeu) · niveau 3'] if language == 'fr' else
                              ['Keep current', 'Disabled', 'SMAA (mod)', 'MSAA (game) · level 1', 'MSAA (game) · level 2',
                               'MSAA (game) · level 3'])
        else:
            assert labels == [lang.tr({'keep':'Conserver', 'on':'Activé', 'off':'Désactivé'}[v]) for v in choices]
    assert ('tous les invités' if language == 'fr' else 'all guests') in race
    assert lang.tr('Most Wanted J{p0} · demande de jonction au serveur LAN envoyée.', p0=4).startswith(
        'Most Wanted J4' if language == 'fr' else 'Most Wanted P4')
    assert fields(2, 'nfsmw-lan') == [
        ('nfsmw.together_skip_prologue',
         'Passer le prologue (Extra Options)' if language == 'fr' else 'Skip the prologue (Extra Options)',
         ['keep', 'on', 'off']),
        ('nfsmw.together_peer_stream',
         'Charger le monde autour du partenaire' if language == 'fr' else 'Load the world around the partner',
         ['keep', 'on', 'off']),
    ]
    assert fields(3, 'nfsmw-lan') == [
        ('nfsmw.language', 'Langue du jeu' if language == 'fr' else 'Game language',
         ['keep', 'french', 'english_us', 'english_uk', 'german', 'italian', 'spanish', 'dutch',
          'swedish', 'danish', 'polish', 'russian']),
        ('nfsmw.unlock_content', 'Débloquer tous les contenus' if language == 'fr' else 'Unlock all content',
         [True, False]),
        ('nfsmw.music_j1_only', 'Musique uniquement pour J1' if language == 'fr' else 'Music on player 1 only',
         [True, False]),
        ('nfsmw.controller_enter', 'LB + RB / L1 + R1 : nom du joueur et validation' if language == 'fr'
         else 'LB + RB / L1 + R1: enter player name and confirm', [True, False]),
        ('nfsmw.multiplayer', 'Mode multijoueur' if language == 'fr' else 'Multiplayer mode',
         ['ask', 'lan', 'together']),
    ]
    assert tuple(label_value('nfsmw.multiplayer', key) for key in ('ask', 'lan', 'together')) == (
        'Choisir au lancement' if language == 'fr' else 'Choose at launch', lan, together)
    assert tuple(label_value('nfsmw.language', choice) for choice in fields(3, 'nfsmw-lan')[0][2]) == (
        ('Conserver', 'Français', 'Anglais (États-Unis)', 'Anglais (Royaume-Uni)', 'Allemand', 'Italien',
         'Espagnol', 'Néerlandais', 'Suédois', 'Danois', 'Polonais', 'Russe') if language == 'fr' else
        ('Keep current', 'French', 'English (US)', 'English (UK)', 'German', 'Italian', 'Spanish',
         'Dutch', 'Swedish', 'Danish', 'Polish', 'Russian'))
    assert not any(key.startswith('nfsmw.') for key, *_ in fields(0, 'nfsmw-lan'))
    assert lang.tr('Le déblocage des contenus exige Extra Options et son fichier INI.') == (
        'Le déblocage des contenus exige Extra Options et son fichier INI.' if language == 'fr'
        else 'Unlocking content requires Extra Options and its INI file.')
    for key in ('nfsmw.together_skip_prologue', 'nfsmw.together_peer_stream'):
        assert tuple(label_value(key, mode) for mode in ('keep', 'on', 'off')) == (
            ('Réglage du mod', 'Activé', 'Désactivé') if language == 'fr' else ('Mod setting', 'Enabled', 'Disabled'))

for language, left, right, lan in (
        ('fr', 'Vitesse du curseur · stick gauche', 'Vitesse du curseur · stick droit', 'LAN privé local (sans Internet)'),
        ('en', 'Cursor speed · left stick', 'Cursor speed · right stick', 'Local private LAN (no Internet)')):
    lang.set_language(language)
    assert 'dying-light' in {key: choices for key, _, choices in fields(0, 'dying-light')}['adapter']
    fr = language == 'fr'
    assert fields(1, 'dying-light') == [
        ('dying-light.private_lan', lan, [True, False]),
        ('dying-light.host_player', 'Joueur hôte' if fr else 'Host player', [1, 2, 3, 4]),
        ('dying-light.auto_join', 'Rejoindre automatiquement l’hôte' if fr else 'Automatically join the host', [False, True]),
        ('dying-light.language', 'Langue du jeu' if fr else 'Game language', list(dying.LANGUAGES))]
    assert fields(2, 'dying-light') == [
        ('dying-light.horizontal_mode', 'Préréglage du partage horizontal' if fr else 'Horizontal split preset',
         ['auto', 'game', 'custom']),
        ('dying-light.horizontal_fov', 'Champ de vision en partage horizontal' if fr
         else 'Horizontal split-screen field of view', [*range(-25, 0, 5), -1, *range(0, 51, 5)]),
        ('dying-light.horizontal_hud_scale', 'Taille du HUD (horizontal)' if fr
         else 'HUD size (horizontal split)', [0, *range(100, 161, 10)]),
        ('dying-light.horizontal_text_scale', 'Texte des missions (horizontal)' if fr
         else 'Mission text (horizontal split)', list(range(100, 201, 10))),
        ('dying-light.horizontal_prompt_scale', 'Textes et boutons (horizontal)' if fr
         else 'Text and buttons (horizontal split)', list(range(100, 201, 10))),
        ('dying-light.vertical_mode', 'Préréglage du partage vertical' if fr else 'Vertical split preset',
         ['auto', 'game', 'custom']),
        ('dying-light.vertical_fov', 'Champ de vision en partage vertical' if fr
         else 'Vertical split-screen field of view', [-1, *range(0, 61, 5)]),
        ('dying-light.vertical_hud_scale', 'Taille du HUD (vertical)' if fr
         else 'HUD size (vertical split)', [0, *range(100, 161, 10)]),
        ('dying-light.vertical_text_scale', 'Texte des missions (vertical)' if fr
         else 'Mission text (vertical split)', list(range(100, 201, 10))),
        ('dying-light.vertical_prompt_scale', 'Textes et boutons (vertical)' if fr
         else 'Text and buttons (vertical split)', list(range(100, 201, 10)))]
    assert label_value('dying-light.horizontal_hud_scale', 0) == ('Réglage du jeu' if fr else 'In-game setting')
    assert label_value('dying-light.horizontal_text_scale', 170) == '170 %'
    assert label_value('dying-light.horizontal_prompt_scale', 150) == '150 %'
    assert label_value('dying-light.vertical_hud_scale', 0) == ('Réglage du jeu' if language == 'fr' else 'In-game setting')
    assert label_value('dying-light.vertical_hud_scale', 140) == '140 %'
    assert label_value('dying-light.vertical_text_scale', 160) == '160 %'
    assert label_value('dying-light.vertical_prompt_scale', 170) == '170 %'
    hint = 'Ajustez les interactions, les messages, les menus et la carte. Menus et tutoriels limités à 160 %.'
    assert lang.tr(hint) == (hint if language == 'fr' else
                              'Resize prompts, messages, menus and the map. Menus and tutorials stop growing at the 160% setting.')
    hint = 'À deux avec résolution adaptée, « Réglage du jeu » rétablit le HUD et les textes d’origine.'
    assert lang.tr(hint) == (hint if language == 'fr' else
                              'With two players and resolution fitting, “In-game setting” restores the original HUD and text.')
    hint = 'Avec le HUD actif, ajustez les objectifs sous la mini-carte indépendamment des icônes.'
    assert lang.tr(hint) == (hint if language == 'fr' else
                              'With the HUD enabled, resize objectives below the minimap independently of the icons.')
    for key in ('dying-light.horizontal_fov', 'dying-light.vertical_fov'):
        assert label_value(key, -1) == ('Réglage du jeu' if language == 'fr' else 'In-game setting')
        assert label_value(key, 0) == '+0°'
        assert label_value(key, 35) == '+35°'
    hint = 'À deux sur le même écran, cette valeur s’ajoute au champ de vision de base du jeu.'
    assert lang.tr(hint) == (hint if language == 'fr' else
                              'For two players on one screen, this value adds to the game’s base field of view.')
    assert label_value('adapter', 'dying-light') == 'Dying Light · LAN'
    assert label_value('dying-light.host_player', 2) == ('J2' if fr else 'P2')
    assert label_value('dying-light.horizontal_fov', -15) == '-15°'
    assert label_value('dying-light.vertical_fov', 60) == '+60°'
    for key in ('dying-light.horizontal_mode', 'dying-light.vertical_mode'):
        assert [label_value(key, v) for v in dying.DISPLAY_MODES] == (
            ['Automatique', 'Réglages par défaut du jeu', 'Personnalisé'] if fr else ['Automatic', 'Game defaults', 'Custom'])
    for hint in ('Après le prologue, choisissez LAN et fermez les dialogues sur chaque écran.',
                 'HUD 140 % · Missions, textes et boutons 160 % · Champ de vision du jeu',
                 'HUD, menus et champ de vision du jeu pour ce partage uniquement.'):
        assert (lang.tr(hint) == hint) == fr
    for key, name in dying.LANGUAGES.items():
        assert (label_value('dying-light.language', key) == name) == fr, key
    setting = dying.DEFAULTS.copy()
    app = SimpleNamespace(model=SimpleNamespace(data={'adapter': 'dying-light', 'dying-light': setting},
                                               celeste_skins=(), story_skins=()), tab=2)
    assert App.available_tabs(app) == (0, 1, 2)
    for mode, count in (('auto', 2), ('game', 2), ('custom', 6)):
        setting['vertical_mode'] = mode
        assert len(App.current_fields(app)) == count
    setting['vertical_hud_scale'] = 0
    assert len(App.current_fields(app)) == 4
    setting['horizontal_mode'] = 'custom'
    all_display = fields(2, 'dying-light')
    assert App.current_fields(app) == all_display[:8]
    setting['vertical_hud_scale'] = 140
    assert App.current_fields(app) == all_display
    setting['horizontal_hud_scale'] = 0
    assert App.current_fields(app) == all_display[:3] + all_display[5:]
    setting['horizontal_mode'] = 'game'
    assert App.current_fields(app) == all_display[:1] + all_display[5:]
    setting['vertical_mode'] = 'auto'
    assert App.current_fields(app) == [all_display[0], all_display[5]]
    app.tab = 1
    assert len(App.current_fields(app)) == 4
    for count in (2, 3, 4):
        app.model.data['players'] = str(count)
        assert App.current_fields(app)[1][2] == list(range(1, count+1))
        assert 'dying-light.auto_join' in [r[0] for r in App.current_fields(app)]
    with patch.dict(app.model.data, play_mode='lan', lan_players='2'):
        assert [r[0] for r in App.current_fields(app)] == ['dying-light.auto_join', 'dying-light.language']
    setting['private_lan'] = False
    assert [r[0] for r in App.current_fields(app)] == ['dying-light.private_lan', 'dying-light.language']
    assert 'element-td2' in dict((key, choices) for key, _, choices in fields(0, 'element-td2'))['adapter']
    assert fields(1, 'element-td2') == [
        ('element-td2.cursor_speed', left, [50, 75, 100, 125, 150, 175, 200]),
        ('element-td2.right_cursor_speed', right, [0, 25, 50, 75, 100, 125, 150, 175, 200]),
        ('element-td2.controller_icons', 'Icônes manette dans le HUD' if language == 'fr'
         else 'Controller icons in the HUD', [True, False]),
        ('element-td2.horizontal_hud_scale', 'Taille du HUD (horizontal)' if language == 'fr'
         else 'HUD size (horizontal split)', [100, 110, 125, 150, 175]),
        ('element-td2.music_j1_only', 'Musique uniquement pour J1' if language == 'fr'
         else 'Music on player 1 only', [True, False]),
        ('element-td2.private_lan', lan, [True, False])]
    hint = lang.tr('Seul J1 garde la musique. Tous les joueurs conservent leurs bruitages.')
    assert ('bruitages' if language == 'fr' else 'sound effects') in hint
    assert label_value('element-td2.horizontal_hud_scale', 150) == '150 %'
    hud_hint = lang.tr('En partage horizontal à deux, essayez 150 % pour agrandir les boutons et les textes en jeu.')
    assert ('essayez 150 %' if language == 'fr' else 'try 150%') in hud_hint
    assert lang.tr('Les joueurs à la manette voient les boutons Xbox. Les joueurs au clavier gardent les lettres.').startswith(
        'Les joueurs' if language == 'fr' else 'Controller players')
    assert label_value('element-td2.cursor_speed', 100) == '100 %'
    assert label_value('element-td2.right_cursor_speed', 25) == '25 %'
    assert label_value('element-td2.right_cursor_speed', 0) == ('Désactivé' if language == 'fr' else 'Disabled')
    hint = lang.tr('Sticks · curseur    A/B · clic gauche/droit    LT/RT · zoom −/+    SELECT · Espace    START · Échap')
    assert ('LT/RT · zoom −/+' if language == 'fr' else 'LT/RT · zoom out/in') in hint
    space = 'Espace' if language == 'fr' else 'Space'
    assert 'SELECT · ' + space in hint and gamepad.command('SELECT', False) == space
    assert lang.tr('Table des tours') == ('Table des tours' if language == 'fr' else 'Tower Table')
    shortcuts = lang.tr('Clavier · X/Y/RB → A/C/L    LB + A/B/X/Y/RB → D/W/F/N/E    L3/R3 → X/U    LB + R3 → P')
    assert shortcuts == ('Clavier' if language == 'fr' else 'Keyboard') + (
        ' · X/Y/RB → A/C/L    LB + A/B/X/Y/RB → D/W/F/N/E    L3/R3 → X/U    LB + R3 → P')
    assert lang.tr('En LAN privé, créez un salon puis cliquez sur Inviter. Les autres restent au menu principal.').startswith(
        'En LAN privé' if language == 'fr' else 'On a private LAN')
    assert label_value('adapter', 'element-td2') == 'Element TD 2 · Pad2Key'
    assert lang.tr('COMMANDES') == ('COMMANDES' if language == 'fr' else 'CONTROLS')
    assert lang.tr('Vendre') == ('Vendre' if language == 'fr' else 'Sell')
    assert lang.tr('Améliorer') == ('Améliorer' if language == 'fr' else 'Upgrade')
    assert lang.tr('Périodique') == ('Périodique' if language == 'fr' else 'Periodic')
    assert lang.tr('Avec LB') == ('Avec LB' if language == 'fr' else 'Hold LB')
    prefix = 'Touche ' if language == 'fr' else 'Key '
    clicks = ['Clic gauche', 'Clic droit'] if language == 'fr' else ['Left click', 'Right click']
    buttons = ['A', 'B', 'X', 'Y', 'RB', 'L3', 'R3']
    assert [gamepad.command(b, False) for b in buttons] == clicks + [prefix + k for k in 'ACLXU']
    assert [gamepad.command(b, True) for b in [*buttons[:5], 'R3']] == [prefix + k for k in 'DWFNEP']
    assert [gamepad.tower_name(b, False) for b in buttons] == [
        None, None, *(['Garde', 'Canon', 'Lumière'] if language == 'fr' else ['Arrow', 'Cannon', 'Light']),
        None, None]
    assert [gamepad.tower_name(b, True) for b in [*buttons[:5], 'R3']] == (
        ['Obscurité', 'Eau', 'Feu', 'Nature', 'Terre', 'Périodique'] if language == 'fr'
        else ['Darkness', 'Water', 'Fire', 'Nature', 'Earth', 'Periodic'])
    assert App.available_tabs(SimpleNamespace(model=SimpleNamespace(data={'adapter': 'element-td2'}))) == (0, 1)
    assert fields(2, 'element-td2') == []

for language, music, locale in (('fr', 'Musique uniquement pour J1', 'Français'),
                                ('en', 'Music on player 1 only', 'French')):
    lang.set_language(language)
    assert dict((key, title) for key, title, _ in fields(3, 'dont-starve-together'))['dst.music_j1_only'] == music
    assert label_value('dst.language', 'french') == locale
    distance = 'Distance de la caméra en partage vertical' if language == 'fr' else 'Camera distance in vertical split-screen'
    assert ('dst.vertical_camera_distance', distance, [100, 110, 120, 130, 140, 150, 160]) in fields(3, 'dont-starve-together')
    assert label_value('dst.vertical_camera_distance', 130) == '130 %'

for language, resume in (('fr', 'Relancer automatiquement le dernier monde'),
                         ('en', 'Automatically resume the last world')):
    lang.set_language(language)
    assert fields(1, 'dont-starve-together') == [('dst.resume_last_world', resume, [False, True])]
    dst_app = SimpleNamespace(model=SimpleNamespace(data={'adapter': 'dont-starve-together'}))
    assert 1 in App.available_tabs(dst_app)

for language, title, remove in (('fr', 'Jeu introuvable', 'Retirer le jeu'),
                                ('en', 'Game not found', 'Remove the game')):
    lang.set_language(language)
    assert lang.tr('Jeu introuvable') == title
    assert dict(context_hints('relink', 'keyboard'))['search'] == remove

for language,host,automatic,campaign in (
        ('fr','Joueur hôte','Héberger et rejoindre automatiquement','Choisir dans le jeu'),
        ('en','Host player','Host and join automatically','Choose in game')):
    lang.set_language(language)
    for adapter in ('borderlands2','sm64coopdx','l4d2-goldberg'):
        available=[field for tab in range(5) for field in fields(tab,adapter)]
        assert next(label for key,label,choices in available if key.endswith('.host_player'))==host
    assert lang.tr('Héberger et rejoindre automatiquement')==automatic
    assert label_value('l4d2.campaign','menu')==campaign
    assert label_value('l4d2.campaign','c1m1_hotel')=='1 · Dead Center'
    assert label_value('l4d2.campaign','c14m1_junkyard')=='14 · The Last Stand'
    l4d2_options={key for key,_,_ in fields(2,'l4d2-goldberg')}
    assert {'l4d2.campaign','l4d2.campaign_mode'}.isdisjoint(l4d2_options)
    fov_labels=(('Champ de vision en plein écran','Champ de vision en partage horizontal','Champ de vision en partage vertical')
                if language=='fr' else ('Full-screen field of view','Horizontal split-screen field of view','Vertical split-screen field of view'))
    for mode,title,default in zip(('fullscreen','horizontal','vertical'),fov_labels,(90,75,105)):
        key=f'l4d2.{mode}_fov'
        for play_mode in ('split','lan'):
            assert (key,title,[-1,0,*range(75,121,5)]) in fields(2,'l4d2-goldberg',session=dict(play_mode=play_mode))
        assert label_value(key,-1)==f'Auto ({default}°)'
        assert label_value(key,default)==f'{default}°'
        assert label_value(key,0)==('Réglage du jeu' if language=='fr' else 'In-game setting')
    key='l4d2.lan_wait_map'
    assert key not in l4d2_options
    title,now,wait=(('Démarrage des invités LAN','En même temps que J1','Attendre la carte')
                    if language=='fr' else ('LAN guest launch','With P1','Wait for the map'))
    session=dict(play_mode='lan',l4d2={'automatic':True})
    assert (key,title,[False,True]) in fields(2,'l4d2-goldberg',session=session)
    assert label_value(key,False)==now and label_value(key,True)==wait
    session['l4d2']['automatic']=False
    assert key not in {k for k,_,_ in fields(2,'l4d2-goldberg',session=session)}
from partydeck_bo2 import MODES as BO2_MODES

for language, multiplayer, original, horizontal, automatic in (
        ('fr', 'Multijoueur', 'Lancement d’origine', 'Rendu en partage horizontal', 'Rejoindre automatiquement la partie de J1'),
        ('en', 'Multiplayer', 'Original launch', 'Horizontal split-screen rendering', 'Automatically join P1’s match')):
    lang.set_language(language)
    assert fields(1, 'black-ops-2') == [
        ('bo2.open_custom_lobby', 'Ouvrir Parties personnalisées au démarrage' if language == 'fr'
         else 'Open Custom Games at startup', [False, True]),
        ('bo2.automatic_join', automatic, [True, False]),
        ('bo2.language', 'Langue du jeu' if language == 'fr' else 'Game language', ['keep', 'french', 'english']),
        ('bo2.horizontal_render', horizontal, ['native', '720p', 'standard']),
        ('bo2.horizontal_fov', 'Champ de vision en partage horizontal' if language == 'fr'
         else 'Horizontal split-screen field of view', [0, *range(65, 121, 5)]),
        ('bo2.vertical_fov', 'Champ de vision en partage vertical' if language == 'fr'
         else 'Vertical split-screen field of view', [0, *range(65, 121, 5)]),
        ('bo2.zombie_bots', 'Bots alliés · Zombies' if language == 'fr' else 'Friendly bots · Zombies', list(range(4)))]
    assert lang.tr(BO2_MODES['original']) == original
    assert label_value('bo2.language', 'french') == ('Français' if language == 'fr' else 'French')
    assert label_value('bo2.language', 'english') == ('Anglais' if language == 'fr' else 'English')
    bo1_app = SimpleNamespace(model=SimpleNamespace(data={'adapter': 'black-ops-1'}))
    assert App.available_tabs(bo1_app) == (0, 1, 2, 3)
    assert tuple(map(lang.tr, BO1_TABS)) == ('Session', 'Options', 'Affichage' if language == 'fr' else 'Display', 'Bots')
    assert fields(1, 'black-ops-1') == [
        ('bo1.open_custom_lobby', 'Ouvrir le salon privé au démarrage' if language == 'fr'
         else 'Open Private Match at startup', [False, True]),
        ('bo1.automatic_join', automatic, [True, False]),
        ('bo1.language', 'Langue du jeu' if language == 'fr' else 'Game language', ['keep', 'french', 'english']),
    ]
    assert fields(2, 'black-ops-1') == [
        ('bo1.horizontal_render', horizontal, ['native', '720p', 'standard']),
        ('bo1.horizontal_fov', 'Champ de vision en partage horizontal' if language == 'fr'
         else 'Horizontal split-screen field of view', [0, *range(65, 111, 5)]),
        ('bo1.vertical_native', 'Résolution native en vertical' if language == 'fr'
         else 'Native vertical resolution', [False, True]),
        ('bo1.vertical_fov', 'Champ de vision en partage vertical' if language == 'fr'
         else 'Vertical split-screen field of view', [0, *range(65, 111, 5)]),
    ]
    assert label_value('bo1.vertical_fov', 100) == '100°'
    assert label_value('bo1.horizontal_fov', 85) == '85°'
    assert label_value('bo1.horizontal_fov', 0) == ('Réglage du jeu' if language == 'fr' else 'In-game setting')
    assert label_value('bo1.vertical_fov', 0) == ('Réglage du jeu' if language == 'fr' else 'In-game setting')
    assert fields(3, 'black-ops-1') == [
        ('bo1.private_bots', 'Bots en chacun-pour-soi' if language == 'fr' else 'Free-for-all bots', list(range(13))),
        ('bo1.team_total_bots', 'Total de bots en équipe · Équilibrage auto' if language == 'fr'
         else 'Total team bots · Auto balance', list(range(13))),
        ('bo1.allies_bots', 'Bots alliés · Modes en équipe' if language == 'fr' else 'Allies bots · Team modes', list(range(7))),
        ('bo1.axis_bots', 'Bots de l’Axe · Modes en équipe' if language == 'fr' else 'Axis bots · Team modes', list(range(7))),
        ('bo1.zombie_bots', 'Bots alliés · Zombies' if language == 'fr' else 'Friendly bots · Zombies', list(range(4))),
    ]
    assert label_value('bo1.team_total_bots', 0) == ('Par équipe (manuel)' if language == 'fr' else 'Per team (manual)')
    assert label_value('bo1.team_total_bots', 6) == '6'
    bo1_app.tab = 3
    bo1_app.model.celeste_skins = bo1_app.model.story_skins = ()
    for total in (0, 6):
        bo1_app.model.data['bo1'] = {'team_total_bots': total}
        assert App.current_fields(bo1_app) == [row for row in fields(3, 'black-ops-1')
                                                 if not total or row[0] not in ('bo1.allies_bots', 'bo1.axis_bots')]
    assert lang.tr('METTRE À JOUR LE RUNTIME') == ('METTRE À JOUR LE RUNTIME' if language == 'fr' else 'UPDATE RUNTIME')
    assert lang.tr('Recherche des jeux…') == ('Recherche des jeux…' if language == 'fr' else 'Looking for games…')
    assert lang.tr('Choisir le mode de jeu') == ('Choisir le mode de jeu' if language == 'fr' else 'Choose the game mode')
    assert label_value('adapter', 'ocarina-story-coop') == 'Ship of Harkinian (Zelda OoT)'
    assert 'ocarina-story-coop' in dict((key, values) for key, _, values in fields(0, 'ocarina-story-coop'))['adapter']
    assert label_value('bo2.horizontal_render', 'native') == {
        'fr': 'Résolution de chaque moitié', 'en': 'Match each half of the screen'}[language]
    assert label_value('bo2.horizontal_render', '720p') == {
        'fr': 'Ultrawide · hauteur minimale 720p', 'en': 'Ultrawide · 720p minimum height'}[language]
    for fr, en in (
        ('Black Ops démarrera ici dès que J1 lancera la carte Zombies.',
         'Black Ops will start here when P1 launches the Zombies map.'),
        ('Démarrage automatique. Aucune validation nécessaire.',
         'The game will start automatically. No input needed.'),
        ('Black Ops · Carte Zombies de J1 détectée. Démarrage du jeu.',
         'Black Ops · P1’s Zombies map detected. Starting the game.'),
        ('Black Ops {player} · Commandes manette par défaut restaurées après détection de buttons_zombietron.',
         'Black Ops {player} · Restored default controller bindings after detecting buttons_zombietron.'),
        ('Black Ops {player} · Paquet UDP reçu sur le PC hôte.',
         'Black Ops {player} · UDP packet received on the host PC.'),
        ('Black Ops II {player} · Aucune réponse de J1. Nouvelle tentative depuis le menu.',
         'Black Ops II {player} · No reply from P1. Retrying from the menu.'),
        ('Black Ops II {player} · Commande non lue par Plutonium. Dans la console du jeu, entrez {command}.',
         'Black Ops II {player} · Plutonium did not read the command. Enter {command} in the game console.'),
        ('Black Ops II {player} · Commande {command} envoyée au terminal de Plutonium.',
         'Black Ops II {player} · Sent {command} to the Plutonium terminal.'),
        ('Black Ops {player} · Démarrage en parallèle. Jonction automatique depuis le menu.',
         'Black Ops {player} · Starting in parallel. The game will join automatically from the menu.'),
        ('Black Ops II · Démarrage en parallèle. Connexion automatique dès que J1 lance une carte.',
         'Black Ops II · Starting in parallel. Guests will automatically join when P1 starts a map.'),
        ('Black Ops II {player} · Jeu détecté sur ce PC. En attente de la carte de J1.',
         'Black Ops II {player} · Game detected on this PC. Waiting for P1 to start a map.'),
        ('Black Ops {player} · Lancement de Plutonium avec +connect {address}.',
         'Black Ops {player} · Starting Plutonium with +connect {address}.'),
        ('Black Ops {player} · Premier envoi UDP vers J1.',
         'Black Ops {player} · First UDP packet sent to P1.'),
        ('Black Ops {player} · Réponse UDP de J1 reçue.',
         'Black Ops {player} · UDP reply received from P1.'),
    ):
        values = dict(player='J3', address='192.168.247.11:1111', command='reconnect')
        assert lang.tr(fr, **values) == (fr if language == 'fr' else en).format(**values)
    assert lang.tr('Black Ops {player} : chargement de la carte Zombies détecté.', player='J3') == (
        'Black Ops J3 : chargement de la carte Zombies détecté.' if language == 'fr'
        else 'Black Ops J3: Zombies map loading detected.')
    assert lang.tr('Black Ops II : signal de J1 reçu pour la partie {n}.', n=2) == (
        'Black Ops II : signal de J1 reçu pour la partie 2.' if language == 'fr'
        else 'Black Ops II: received P1’s signal for match 2.')
    assert lang.tr('Black Ops II {p0} : connexion confirmée par J1.', p0='J2') == {
        'fr': 'Black Ops II J2 : connexion confirmée par J1.',
        'en': 'Black Ops II J2: P1 confirmed the connection.',
    }[language]
    assert lang.tr('Black Ops II {p0} : attente de l’initialisation de {p1}.', p0='J2', p1='J1') == {
        'fr': 'Black Ops II J2 : attente de l’initialisation de J1.',
        'en': 'Black Ops II J2: waiting for J1 to initialize.',
    }[language]
    assert lang.tr(BO2_MODES['plutonium-mp']) == f'{multiplayer} · Plutonium LAN'
    assert lang.tr(BO2_MODES['plutonium-zm']) == 'Zombies · Plutonium LAN'
    assert next(game for game in COMMON if game.id == 'bo1').stem == 'COD Black Ops · Plutonium LAN'
    assert next(game for game in COMMON if game.id == 'bo2').stem == 'COD Black Ops II · LAN'
lang.set_language('fr')

# Diablo II HUD fields and preset values use the active UI language.
for language, expected in (
        ('fr', ('Barre du bas', 'Panneaux manette', 'Ajustés', 'Large')),
        ('en', ('Bottom HUD', 'Controller panels', 'Fitted', 'Wide'))):
    lang.set_language(language)
    labels = {key: label for key, label, _ in fields(3, 'd2rloader')}
    assert (labels['d2rloader.hudScale'], labels['d2rloader.panelScale'],
            label_value('d2rloader.menuTextFit', 'adjusted'),
            label_value('d2rloader.menuLayout', 'wide')) == expected
    assert label_value('d2rloader.hudBottomGap', 6) == '6 px'
    assert label_value('d2rloader.hudScale', 120) == '120 %'
    graphics = {key.split('.')[1]: label for key, label, _ in fields(4, 'd2rloader')}
    assert graphics == {
        'fr': {'graphics_preset': 'Préréglage graphique', 'resolution_scale': 'Échelle de résolution',
               'anti_aliasing': 'Anticrénelage', 'dynamic_resolution': 'Résolution dynamique', 'vsync': 'VSync'},
        'en': {'graphics_preset': 'Graphics preset', 'resolution_scale': 'Resolution scale',
               'anti_aliasing': 'Anti-aliasing', 'dynamic_resolution': 'Dynamic resolution', 'vsync': 'VSync'},
    }[language]
    assert label_value('d2rloader.resolution_scale', '75') == '75 %'
    assert label_value('d2rloader.anti_aliasing', 'smaa') == 'SMAA'
    assert label_value('d2rloader.anti_aliasing', 'taa') == 'TAA'
    assert label_value('d2rloader.audio_locale', 'frFR') == ('Français' if language == 'fr' else 'French')
    assert label_value('d2rloader.graphics_preset', 'very_high') == ('Très élevé' if language == 'fr' else 'Very high')
lang.set_language('fr')

for language, automatic, skin, default_skin in (
        ('fr', 'Créer et rejoindre le groupe automatiquement', 'J1 · Skin', 'Link standard'),
        ('en', 'Automatically create and join the party', 'Player 1 · Skin', 'Default Link')):
    lang.set_language(language)
    network = {key: label for key, label, _ in fields(1, 'ocarina-story-coop')}
    assert network['ocarina-story-coop.automatic'] == automatic
    time_mode = 'ocarina-story-coop.time_mode'
    assert network[time_mode] == ('Cycle jour/nuit' if language == 'fr' else 'Day/night cycle')
    assert label_value(time_mode, 'original') == (
        'Cycle d’origine par joueur' if language == 'fr' else 'Original cycle per player')
    for key, fr, en in (('rupees', 'Partager les rubis', 'Share rupees'),
                        ('ammo', 'Partager les munitions', 'Share ammo'),
                        ('healing', 'Partager les PV', 'Share healing')):
        assert network[f'ocarina-story-coop.consumables.{key}'] == (fr if language == 'fr' else en)
    player_fields = fields(2, 'ocarina-story-coop', story_skins=['linkle'])
    assert player_fields[1][:2] == ('ocarina-story-coop.skins.0', skin)
    assert len(player_fields[1][2]) == 22 and 'linkle' in player_fields[1][2]
    assert label_value(player_fields[1][0], 'link') == default_skin
    assert label_value(player_fields[1][0], '') == ('Mods du jeu' if language == 'fr' else 'Game mods')
    assert label_value(player_fields[1][0], 'linkle') == 'Linkle by DanatheElf'
    assert lang.tr('Story Co-op {p0} : fenêtre du jeu absente, relance de ce joueur.', p0='J1') == {
        'fr': 'Story Co-op J1 : fenêtre du jeu absente, relance de ce joueur.',
        'en': 'Story Co-op J1: game window missing, restarting this player.',
    }[language]
    assert not any(row[0].endswith('.freecam') for row in player_fields)
    assert App.available_tabs(SimpleNamespace(model=SimpleNamespace(data={'adapter': 'ocarina-story-coop'}))) == (
        0, 1, 2, 4, 3)
    gameplay = fields(4, 'ocarina-story-coop')
    assert gameplay[0][:2] == ('ocarina-story-coop.freecam',
        'Caméra libre au stick droit' if language == 'fr' else 'Free camera on right stick')
    distance_mode, distance = gameplay[1:3]
    assert distance_mode == ('ocarina-story-coop.camera_distance_mode',
                             'Distance de la caméra libre' if language == 'fr' else 'Free camera distance',
                             ['keep', 'game', 'fixed'])
    assert distance == ('ocarina-story-coop.camera_distance',
                        'Distance fixe de la caméra libre' if language == 'fr' else 'Fixed free camera distance',
                        list(range(100, 901, 5)))
    assert label_value(distance_mode[0], 'game') == (
        'Suivre la distance du jeu' if language == 'fr' else 'Follow the game’s camera distance')
    assert label_value(distance_mode[0], 'fixed') == ('Distance fixe' if language == 'fr' else 'Fixed distance')
    assert [row[0].split('.')[-1] for row in gameplay[3:-1]] == ['third_x', 'third_y', 'first_x', 'first_y']
    assert gameplay[-2][1] == ('Vue 1re personne et visée · inverser l’axe vertical' if language == 'fr'
                                else 'First person and aiming · invert vertical axis')
    assert gameplay[-1][:2] == ('ocarina-story-coop.remove_black_bars',
        'Supprimer les bandes noires en cinématique et en visée' if language == 'fr'
        else 'Remove black bars in cutscenes and while targeting')
    for key, _, choices in gameplay[3:]:
        assert choices == ['keep', 'on', 'off']
        assert label_value(key, 'keep') == ('Conserver' if language == 'fr' else 'Keep current')
    visual = fields(3, 'ocarina-story-coop')
    assert len(visual) == 14
    assert visual[8][0] == 'ocarina-story-coop.graphics.music_j1_only'
    key, label, choices = visual[4]
    assert label == ('Interface en partage vertical' if language == 'fr' else 'Vertical split interface')
    assert [label_value(key, mode) for mode in choices] == (
        ['Par défaut (PartyDeck)', 'Personnalisé', 'Tailles d’origine du jeu'] if language == 'fr'
        else ['PartyDeck default', 'Custom', 'Original game sizes'])
    for (field, label, sizes), expected in zip(visual[6:8], (
            ('Taille des boutons en partage vertical', 'Button size in vertical split'),
            ('Taille de la mini-carte en partage vertical', 'Minimap size in vertical split'))):
        assert label == expected[language != 'fr'] and sizes == [100, 85, 75, 65, 55]
        assert label_value(field, 75) == '75 %'
    key, label, choices = visual[5]
    assert label == ('Taille du menu pause en partage vertical' if language == 'fr' else 'Pause menu size in vertical split')
    assert choices == [0, 100, 75, 65, 55]
    assert label_value(key, 65) == '65 %'
lang.set_language('fr')

for language, title, message in (
        ('fr', 'Windows Party · Lancement interrompu', 'Manettes détectées : 1. Manettes nécessaires : 2.'),
        ('en', 'Windows Party · Launch stopped', 'Controllers detected: 1. Controllers required: 2.')):
    lang.set_language(language)
    assert lang.tr('Windows Party · Lancement interrompu') == title
    assert lang.tr('Manettes détectées : {p0}. Manettes nécessaires : {p1}.', p0=1, p1=2) == message
    assert lang.tr('Le lancement de la partie a échoué (code {p0}).', p0=139) == (
        'Le lancement de la partie a échoué (code 139).' if language == 'fr'
        else 'The game session failed (exit code 139).')
    assert lang.tr('Journal du lancement · {p0}', p0='/tmp/log') == (
        'Journal du lancement · /tmp/log' if language == 'fr' else 'Launch log · /tmp/log')
lang.set_language('fr')

# Surface the launcher's reason rather than its long argv, in either UI locale.
for selected,prefix in (('fr','Enregistrement impossible : '),('en','Could not save: ')):
    lang.set_language(selected)
    reason='Session is still running.'
    failed=SimpleNamespace(model=SimpleNamespace(data=True,save=Mock(
        side_effect=subprocess.CalledProcessError(1,['long','command'],stderr=reason+'\n'))),toast=Mock())
    assert App.save(failed) is False
    failed.toast.assert_called_once_with(prefix+reason)
lang.set_language('fr')

for locale in ('fr','fr_FR','fr-FR','FR_ca.UTF-8','fr_BE@euro',"'fr_FR'"):
    assert lang.locale_language(locale)=='fr'
for locale in ('en_US','de_DE','es_ES','zh_CN','C.UTF-8','','frr_FR','france'):
    assert lang.locale_language(locale)=='en'

for selected,labels in (('fr',('Langue du jeu','Activer la manette en jeu','Français','Conserver')),
                        ('en',('Game language','Enable gamepad in game','French','Keep current'))):
    lang.set_language(selected)
    assert [title for _,title,_ in fields(2,'l4d2-goldberg')][:2]==list(labels[:2])
    assert label_value('l4d2.language','french')==labels[2]
    assert label_value('l4d2.language','keep')==labels[3]

for language,title in (('fr','RUNNER WINE'),('en','WINE RUNNER')):
    lang.set_language(language)
    assert lang.tr('RUNNER WINE')==title
    hint=lang.tr('Runner propre à Windows Party. Auto : utiliser le runner du jeu Windows d’origine.')
    assert ('original Windows' in hint) if language=='en' else ('d’origine' in hint)

for language, name, label, chord, unlock, music in (
    ('fr', 'NFS Underground 2 · LAN privé', 'LAN privé local (sans Internet)',
     'LB + RB / L1 + R1 : nom du joueur et validation',
     'Débloquer tous les contenus', 'Musique uniquement pour J1'),
    ('en', 'NFS Underground 2 · private LAN', 'Local private LAN (no Internet)',
     'LB + RB / L1 + R1: enter player name and confirm',
     'Unlock all content', 'Music on player 1 only'),
):
    lang.set_language(language)
    assert label_value('adapter', 'nfsu2-lan') == name
    assert fields(1, 'nfsu2-lan') == [('nfsu2.private_lan', label, [True, False]),
                                      ('nfsu2.auto_lan',
                                       'Héberger sur J1 et rejoindre automatiquement' if language == 'fr'
                                       else 'Host on J1 and join automatically', [True, False]),
                                      ('nfsu2.controller_enter', chord, [True, False]),
                                      ('nfsu2.all_race_types',
                                       'Afficher tous les types de courses' if language == 'fr'
                                       else 'Show all race types', [True, False]),
                                      ('nfsu2.lobby_refresh',
                                       'Rafraîchir automatiquement la liste des salons' if language == 'fr'
                                       else 'Automatically refresh the race lobby list', [True, False]),
                                      ('nfsu2.auto_join_server',
                                       'Rejoindre automatiquement le serveur LAN' if language == 'fr'
                                       else 'Automatically join the LAN server', [True, False]),
                                      ('nfsu2.auto_join_race',
                                       'Rejoindre le salon avec la voiture choisie' if language == 'fr'
                                       else 'Join the race lobby with the selected car', [True, False])]
    nfsu2_options = [('nfsu2.unlock_content', unlock, [True, False]),
                     ('nfsu2.music_j1_only', music, [True, False])]
    for split, fr, en in [('horizontal', 'horizontal', 'Horizontal'), ('vertical', 'vertical', 'Vertical')]:
        key = f'nfsu2.{split}_fov'
        title = f'Champ de vision en partage {fr}' if language == 'fr' else f'{en} split-screen field of view'
        nfsu2_options.append((key, title, [0, *range(40, 111, 5)]))
        assert label_value(key, 85) == '85°'
    assert fields(2, 'nfsu2-lan') == nfsu2_options
    stale_profile = {'adapter': 'nfsu2-lan', 'nfsu2': {'campaign_coop': True}}
    app = SimpleNamespace(model=SimpleNamespace(data=stale_profile, celeste_skins=(), story_skins=()), tab=0)
    assert App.current_fields(app) == fields(0, 'nfsu2-lan')
    app.tab = 1
    assert App.current_fields(app) == fields(1, 'nfsu2-lan')
    app.tab = 2
    assert App.current_fields(app) == nfsu2_options

from partydeck_lan import OPEN_HOSTS
from partydeck_display import GPU, gpu_label
radeon = GPU('0000:03:00.0', '1002:7550', 'AMD Radeon RX 9070 XT', 'DISCRETE_GPU')
for language,title,choice in (('fr','Mode de jeu','Configuration système'),('en','Game mode','System configuration')):
    lang.set_language(language)
    for game in ['standard', *(entry.adapter for entry in COMMON)]:
        modes = ['split', 'lan', 'online'] if game in ('fh2', 'black-ops-3') else ['split', 'lan']
        assert fields(0, game)[0] == ('play_mode', title, modes)
        assert not any(key == 'gpu' for key, *_ in fields(0, game))
        rows = fields(0, game, session=dict(play_mode='lan', lan_role='guest', lan_players='1'))
        assert rows[1][1] == ('Rôle de ce PC' if language == 'fr' else 'This PC’s role')
        assert rows[2] == ('lan_pairing', 'Association LAN' if language == 'fr' else 'LAN pairing', ['auto','code'])
        assert rows[3][0] == 'lan_address' and not any(k in ('split','players','gpu','lan_code') for k,*_ in rows)
        numbers = {k:v for k,_,v in rows}.get('lan_players', ['1'])
        assert numbers == (['1'] if game == 'fable3-coop' else ['auto','1','2','3'] if game in (
            'hollowknight-hkmultiplayer', 'borderlands2', 'borderlands-goty', 'dying-light') else ['auto','1','2','3','4'])
        manual = fields(0, game, session=dict(play_mode='lan', lan_role='guest', lan_players='1', lan_pairing='code'))
        assert manual[3][1] == ('Code LAN commun' if language == 'fr' else 'Shared LAN code')
        assert manual[4][0] == 'lan_address'
        assert 'lan_start' not in {k for k,*_ in manual + rows + fields(0, game)}
        host = fields(0, game, session=dict(play_mode='lan', lan_role='host'))
        startup = [item for item in host if item[0] == 'lan_start']
        name = 'Démarrage de l’hôte' if language == 'fr' else 'Host startup'
        assert startup == ([('lan_start', name, ['together', 'early'])] if game in OPEN_HOSTS else [])
    assert label_value('lan_start', 'together') == ('Attendre l’invité' if language == 'fr' else 'Wait for guest')
    assert label_value('lan_start', 'early') == ('Démarrer sans attendre' if language == 'fr' else 'Start immediately')
    assert lang.tr('PC invité déconnecté. La partie reste ouverte sur ce PC.') == (
        'PC invité déconnecté. La partie reste ouverte sur ce PC.' if language == 'fr'
        else 'Guest PC disconnected. The game stays open on this PC.')
    assert lang.tr('LAN interrompu. Si J1 est toujours en jeu, relancez le jeu sur ce PC pour le rejoindre.') == (
        'LAN interrompu. Si J1 est toujours en jeu, relancez le jeu sur ce PC pour le rejoindre.' if language == 'fr'
        else 'LAN disconnected. If P1 is still playing, restart the game on this PC to rejoin.')
    assert lang.tr('Après un départ, le PC invité peut revenir avec le même nombre de joueurs. Gardez le jeu ouvert.') == (
        'Après un départ, le PC invité peut revenir avec le même nombre de joueurs. Gardez le jeu ouvert.' if language == 'fr'
        else 'Keep the game open. The guest PC can rejoin with the same number of players.')
    assert lang.tr('Pour revenir dans cette partie, réglez « Joueurs sur ce PC » sur {count}.', count=2) == (
        'Pour revenir dans cette partie, réglez « Joueurs sur ce PC » sur 2.' if language == 'fr'
        else 'To rejoin this game, set “Players on this PC” to 2.')
    assert label_value('lan_pairing', 'auto') == ('Automatique' if language == 'fr' else 'Automatic')
    assert label_value('lan_pairing', 'code') == ('Code manuel' if language == 'fr' else 'Manual code')
    assert lang.tr('Choisissez le PC hôte') == ('Choisissez le PC hôte' if language == 'fr' else 'Choose the host PC')
    assert label_value('lan_role','host') == ('Héberger la partie' if language == 'fr' else 'Host game')
    assert label_value('lan_role','guest') == ('Rejoindre la partie' if language == 'fr' else 'Join game')
    linked = dict(play_mode='lan', lan_players='auto', lan_role='host')
    assert any(k == 'split' for k,*_ in fields(0, 'sm64coopdx', session=linked))
    goty = 'borderlands-goty'
    assert fields(2, goty, session=linked) == fields(2, goty)[2:]
    assert lang.tr('Ces réglages s’appliquent uniquement si plusieurs joueurs partagent le même écran.') == (
        'Ces réglages s’appliquent uniquement si plusieurs joueurs partagent le même écran.' if language == 'fr'
        else 'These settings only apply when multiple players share the same screen.')
    assert lang.tr('Jusqu’à 4 joueurs · Jonction automatique à J1 après le lancement des campagnes.') == (
        'Jusqu’à 4 joueurs · Jonction automatique à J1 après le lancement des campagnes.' if language == 'fr'
        else 'Up to 4 players · Automatically join P1 after starting the campaigns.')
    assert label_value('lan_players','auto') == ('Automatique' if language == 'fr' else 'Automatic')
    assert lang.tr('Joueurs sur ce PC : {local} · Autre PC : {remote} · Total : {total}', local=3, remote=2, total=5) == (
        'Joueurs sur ce PC : 3 · Autre PC : 2 · Total : 5' if language == 'fr'
        else 'Players on this PC: 3 · Other PC: 2 · Total: 5')
    assert label_value('lan_players','2') == '2 · Split + LAN'
    assert label_value('lan_players','4') == '4 · Split + LAN'
    split = dict(play_mode='split')
    linked = dict(play_mode='lan')
    assert label_value('play_mode', 'online') == ('En ligne · 1 joueur' if language == 'fr' else 'Online · 1 player')
    online = dict(play_mode='online')
    direct = ('fh2.skip_launcher', 'Lancer FH2 sans le menu Azimuth' if language == 'fr'
              else 'Skip the Azimuth menu and launch FH2', [True, False])
    music = ('fh2.music_j1_only', 'Musique uniquement pour J1' if language == 'fr'
             else 'Music on player 1 only', [True, False])
    for mode in (split, linked):
        follow = ('fh2.auto_join', 'Rejoindre l’hôte automatiquement' if language == 'fr'
                  else 'Auto-join the host', [True, False])
        host = ('fh2.host_mode', 'Partie au démarrage' if language == 'fr'
                else 'Startup activity', ['choose', 'freeroam', 'roadtrip', 'manual'])
        assert fields(1, 'fh2', session=mode)[:4] == [direct, music, host, follow]
    assert fields(1, 'fh2', session=dict(linked, lan_role='guest'))[:3] == [direct, music, follow]
    hidden = {'fh2.auto_confirm', 'fh2.native_events', 'fh2.single_queue', 'fh2.festival_fix', 'fh2.map_travel'}
    for mode in (split, linked, dict(linked, lan_role='guest'), online):
        assert not hidden.intersection(key for tab in (0, 1, 2, 3) for key, *_ in fields(tab, 'fh2', session=mode))
    assert lang.tr('Courir en Balade libre') == ('Courir en Balade libre' if language == 'fr'
                                               else 'Racing in Free Roam')
    traffic = ('fh2.traffic', 'Circulation partagée' if language == 'fr' else 'Shared traffic', [False, 'road'])
    assert traffic in fields(1, 'fh2', session=split)
    rivals = ('fh2.rivals', 'Niveau des IA' if language == 'fr' else 'AI difficulty',
              ['off','novice','easy','average','above_average','highly_skilled','expert','pro','unbeatable'])
    grid = ('fh2.grid_mode', 'Position de départ' if language == 'fr' else 'Starting position', ['random', 'last'])
    assert [label_value(grid[0], k) for k in grid[2]] == (
        ['Aléatoire', 'En fond de grille'] if language == 'fr' else ['Random', 'Back of the grid'])
    for mode in (split, linked):
        assert rivals in fields(2, 'fh2', session=mode)
        for level in ('off','expert'):
            opts = fields(2, 'fh2', session=dict(mode, fh2=dict(rivals=level)))
            assert (grid in opts) == (level != 'off')
            if level != 'off':
                names = ['IA · Courses en balade libre', 'IA · Courses Road Trip', 'IA · Roi',
                         'Nombre d’IA · Roi', 'IA · Infecté', 'Nombre d’IA · Infecté'] if language == 'fr' else [
                         'AI · Free Roam races', 'AI · Road Trip races', 'AI · King', 'AI count · King',
                         'AI · Infected', 'AI count · Infected']
                group = opts[opts.index(rivals)+1:opts.index(grid)]
                assert [title for _, title, _ in group] == names
                assert [k for k, *_ in group] == ['fh2.ai_free', 'fh2.ai_trip', 'fh2.ai_king',
                                                  'fh2.king_count', 'fh2.ai_infected', 'fh2.infected_count']
                assert group[3][2] == group[5][2] == list(range(1, 11))
                assert label_value('fh2.infected_count', 7) == '7'
                for king, infected in ((False, True), (True, False), (False, False)):
                    data = dict(rivals=level, ai_king=king, ai_infected=infected)
                    keys = {k for k, *_ in fields(2, 'fh2', session=dict(mode, fh2=data))}
                    assert ('fh2.king_count' in keys) == king
                    assert ('fh2.infected_count' in keys) == infected
            else:
                assert not any(k.startswith('fh2.ai_') or k.endswith('_count') for k, *_ in opts)
    for mode in (online, dict(linked, lan_role='guest')):
        opts = fields(2, 'fh2', session=dict(mode, fh2=dict(rivals='expert')))
        assert not any(key in (rivals[0], grid[0], 'fh2.king_count', 'fh2.infected_count') for key, *_ in opts)
    host_opts = fields(2, 'fh2', session=dict(online, fh2=dict(online_rivals='expert')))
    assert host_opts[1][1] == ('Serveur · Niveau des IA' if language == 'fr' else 'Server · AI difficulty')
    assert [k for k, *_ in host_opts[1:]] == ['fh2.online_' + k for k in (
        'rivals', 'ai_free', 'ai_trip', 'ai_king', 'king_count', 'ai_infected', 'infected_count', 'grid_mode')]
    assert [title for _, title, _ in host_opts[2:-1]] == names
    assert label_value('fh2.online_rivals', 'average') == ('Moyen' if language == 'fr' else 'Medium')
    assert label_value('fh2.online_grid_mode', 'last') == ('En fond de grille' if language == 'fr' else 'Back of the grid')
    hint = 'Jusqu’à 12 pilotes dès la première course si le jeu fournit un tracé compatible.'
    assert lang.tr(hint) == (hint if language == 'fr' else 'Up to 12 drivers from the first race when the game has a compatible racing line.')
    assert [label_value(rivals[0], k) for k in rivals[2]] == (
        ['Désactivé','Débutant','Facile','Moyen','Au-dessus de la moyenne','Très doué','Expert','Pro','Imbattable']
        if language == 'fr' else ['Disabled','New Racer','Easy','Medium','Above Average','Highly Skilled','Expert','Pro','Unbeatable'])
    assert [label_value(traffic[0], v) for v in traffic[2]] == (
        ['Désactivé', 'Sur la route'] if language == 'fr' else ['Disabled', 'On the road'])
    for mode in (linked, online):
        assert not any(key == traffic[0] for key, *_ in fields(1, 'fh2', session=mode))
    assert [label_value('fh2.host_mode', v) for v in host[2]] == (
        ['Choisir à la manette', 'Balade libre', 'Road Trip', 'Manuel'] if language == 'fr'
        else ['Choose with controller', 'Free Roam', 'Road Trip', 'Manual'])
    assert tab_title('fh2', 2) == ('Joueurs' if language == 'fr' else 'Players')
    host_seat = ('fh2.host_player', 'Joueur hôte' if language == 'fr' else 'Host player', [1, 2])
    assert host_seat in fields(2, 'fh2', session=dict(split, players='2'))
    assert tab_title('fh2', 3) == ('Graphismes' if language == 'fr' else 'Graphics')
    for mode in (split, linked, online):
        controls = fields(3, 'fh2', session=mode)
        titles = (
            ['Préréglage graphique', 'Résolution de rendu', 'Limite de FPS', 'VSync', 'Anticrénelage', 'Champ de vision (FOV) · vertical',
             'Distance caméra · vertical', 'Hauteur caméra · vertical'] if language == 'fr'
            else ['Graphics preset', 'Render resolution', 'FPS limit', 'VSync', 'Anti-aliasing', 'Field of view (FOV) · vertical',
                  'Camera distance · vertical', 'Camera height · vertical'])
        if mode == online:
            titles.insert(5, 'Protection AMD en ligne · v48' if language == 'fr' else 'Online AMD protection · v48')
            hint = 'Applique la protection v48 en ligne sur les GPU AMD compatibles.'
            assert lang.tr(hint) == (hint if language == 'fr' else
                                     'Enable v48 protection for online play on supported AMD GPUs.')
            assert controls[5][::2] == ('fh2.online_amd', [True, False])
        assert [title for _, title, _ in controls] == titles
        keep = 'Réglage d’Azimuth' if language == 'fr' else 'Use Azimuth setting'
        options = {k: [label_value(k, v) for v in vals] for k, _, vals in controls}
        assert options['fh2.graphics'] == [keep] + (
            ['Bas', 'Par défaut', 'Élevé', 'Ultra', 'Personnalisé'] if language == 'fr'
            else ['Low', 'Default', 'High', 'Ultra', 'Custom'])
        assert options['fh2.frame_rate'] == [keep] + [f'{n} FPS' for n in (30,60,90,120,144,165,240)]
        off, on = ('Désactivé', 'Activé') if language == 'fr' else ('Disabled', 'Enabled')
        assert options['fh2.vsync'] == [keep, off, on]
        assert options['fh2.antialiasing'] == [keep, off, 'MSAA 2×', 'MSAA 4×']
        stock = 'Original FH2' if language == 'fr' else 'FH2 original'
        automatic = 'Automatique' if language == 'fr' else 'Automatic'
        assert options['fh2.render_resolution'] == [
            automatic, '720p', '900p', '1080p', '1200p', '1440p', '1600p', '1800p', '2160p', keep]
        assert lang.tr('Automatique suit la zone de chaque joueur. Les hauteurs fixes et le réglage d’Azimuth s’appliquent en plein écran.').startswith(
            'Automatique suit' if language == 'fr' else 'Automatic fits')
        assert lang.tr('FH2 · Impossible de trouver l’adresse du serveur playit.gg. Actualisez les salons et réessayez.').startswith(
            'FH2 · Impossible' if language == 'fr' else 'FH2 · Could not')
        assert options['fh2.vertical_distance'][0] == automatic
        assert stock in options['fh2.vertical_distance']
        assert ('Par défaut' if language == 'fr' else 'Default') in options['fh2.vertical_height']
        assert '-50 cm' in options['fh2.vertical_distance'] and '+20 cm' in options['fh2.vertical_height']
    assert fields(1, 'fh2', session=online)[0] == direct
    assert lang.tr('FH2 · Dimensions de la zone de jeu invalides.') == (
        'FH2 · Dimensions de la zone de jeu invalides.' if language == 'fr' else 'FH2 · Invalid game viewport dimensions.')
    assert lang.tr('FH2 · J{p0} · {p1} en accès direct, sans reconnexion automatique.', p0=3, p1='DualSense Edge') == (
        'FH2 · J3 · DualSense Edge en accès direct, sans reconnexion automatique.' if language == 'fr'
        else 'FH2 · P3 · Direct DualSense Edge access, automatic reconnection off.')
    browser = fields(1, 'fh2', session=online)
    assert [k for k, *_ in browser] == ['fh2.skip_launcher', 'fh2.browser', 'fh2.server',
        'fh2.playit', 'fh2.online_auto_host', 'fh2.publish', 'fh2.online_activity', 'fh2.host_rules',
        'fh2.host', 'fh2.password', 'fh2.room_name', 'fh2.join_activity', 'fh2.directory']
    assert browser[7][1] == ('Options du serveur' if language == 'fr' else 'Server options')
    assert label_value('fh2.host_rules', '') == ('Courses et IA' if language == 'fr' else 'Races and AI')
    assert browser[9][1] == ('Mot de passe du salon' if language == 'fr' else 'Lobby password')
    assert browser[10][1] == ('Nom du salon' if language == 'fr' else 'Lobby name')
    assert label_value('fh2.room_name', '') == ('Automatique' if language == 'fr' else 'Automatic')
    assert label_value('fh2.room_name', 'Balade libre') == 'Balade libre'
    assert browser[11][1] == ('Activité à rejoindre' if language == 'fr' else 'Activity to join')
    for french, english in [('Tous les jeux', 'All games'), ('Favoris', 'Favorites'),
                            ('Créer un salon', 'Create a lobby'), ('PC associé', 'PC linked'),
                            ('Connexion à playit.gg', 'Connect to playit.gg'), ('IA', 'AI'),
                            ('Revenir à la création du salon', 'Back to lobby setup'),
                            ('Choisissez un niveau pour activer les IA.', 'Choose a difficulty to enable AI.'),
                            ('Les IA occupent les places libres au départ.', 'AI drivers fill the free spots at the start.'),
                            ('Association requise', 'Link required'), ('Création du salon…', 'Creating lobby…'),
                            ('Hébergement · 1 joueur sur ce PC', 'Hosting · 1 player on this PC'),
                            ('Lancer et rejoindre', 'Launch and join'), ('Latence', 'Latency'),
                            ('Saisir une adresse', 'Enter address'), ('Rejoindre', 'Join')]:
        assert lang.tr(french) == (french if language == 'fr' else english)
    assert [label_value('fh2.join_activity', v) for v in browser[11][2]] == (
        ['Automatique', 'Balade libre', 'Road Trip', 'Manuel'] if language == 'fr'
        else ['Automatic', 'Free Roam', 'Road Trip', 'Manual'])
    assert browser[4][1:] == ('Hébergement automatique' if language == 'fr' else 'Automatic hosting', [True, False])
    assert label_value('fh2.online_auto_host', True) == ('Activé' if language == 'fr' else 'Enabled')
    assert label_value('fh2.online_auto_host', False) == ('Désactivé' if language == 'fr' else 'Disabled')
    assert lang.tr('LANCER EN HÔTE') == ('LANCER EN HÔTE' if language == 'fr' else 'LAUNCH AS HOST')
    assert browser[8][1] == ('Héberger une partie' if language == 'fr' else 'Host a session')
    assert browser[6][1] == ('Activité à héberger' if language == 'fr' else 'Activity to host')
    assert browser[6][2] == ['freeroam', 'roadtrip']
    assert label_value('fh2.online_activity', 'freeroam') == ('Balade libre' if language == 'fr' else 'Free Roam')
    assert browser[1][1] == ('Serveurs Horizon Connect' if language == 'fr' else 'Horizon Connect servers')
    assert browser[3][1] == ('Associer playit.gg' if language == 'fr' else 'Link playit.gg')
    assert label_value('fh2.publish', False) == ('Non répertorié' if language == 'fr' else 'Unlisted')
    assert label_value('fh2.publish', True) == 'Public'
    assert lang.tr('Afficher le QR code') == ('Afficher le QR code' if language == 'fr' else 'Show QR code')
    assert lang.tr('Limite de l’annuaire atteinte. Les favoris et la saisie manuelle restent disponibles.') == (
        'Limite de l’annuaire atteinte. Les favoris et la saisie manuelle restent disponibles.' if language == 'fr'
        else 'Directory limit reached. Favorites and manual entry are still available.')
    for mode in (split, linked):
        assert not {k for k, *_ in browser[1:]}.intersection(k for k, *_ in fields(1, 'fh2', session=mode))
    names = fields(2, 'fh2', session=online)
    assert [k for k, *_ in names] == ['online_name', 'fh2.online_rivals']
    assert names[0][1] == ('Pseudo en ligne' if language == 'fr' else 'Online name')
    assert lang.tr('Nom de J1') == ('Nom de J1' if language == 'fr' else 'P1 name')
    assert label_value('fh2.server', '') == ('Choisir dans le jeu' if language == 'fr' else 'Choose in game')
    opts = {k: v for k, _, v in fields(0, 'fh2', session=online)}
    assert 'online' in opts['play_mode'] and not {'players', 'split', 'lan_role'} & opts.keys()
    assert 'online' not in dict((k,v) for k,_,v in fields(0, 'standard', session=split))['play_mode']
    for game, tab in (('fh2',2), ('sm64coopdx',3), ('l4d2-goldberg',3), ('celestenet',2), ('ocarina-story-coop',2)):
        names = {k:v for k,v,_ in fields(tab, game, session=linked) if '.names.' in k}
        assert len(names) == 8
        assert list(names.values())[-1] == ('J8 · Nom' if language == 'fr' else 'Player 8 · Name')
        assert len([k for k,*_ in fields(tab, game, session=split) if '.names.' in k]) == 4
    assert gpu_label([], 'system') == choice
    assert gpu_label([radeon], radeon.key) == 'AMD Radeon RX 9070 XT · 0000:03:00.0'
    assert ('indisponible' if language == 'fr' else 'unavailable') in gpu_label([], radeon.key)
    assert ('vide' if language == 'fr' else 'empty') in lang.tr(
        'UMU {player} · point de montage vide libéré pour {game}.', player='J2', game='Fable III')

for language,prefix in (('fr','Contrôles virtuels toolbox'),('en','Toolbox virtual controls')):
    lang.set_language(language)
    assert lang.tr('Contrôles virtuels toolbox : {p0}',p0='test').startswith(prefix)

with tempfile.TemporaryDirectory() as folder:
    root=Path(folder);conf=root/'batocera.conf';es=root/'es_settings.cfg'
    env={'LANG':'fr_FR.UTF-8'}
    def detect(environment=env):
        return lang.detect_language(environment,conf,es)
    with patch.object(lang.shutil,'which',return_value='/bin/batocera-settings-get'):
        for selected,expected in (('fr_FR\n','fr'),('de_DE\n','en'),('es_ES\n','en'),('en_US\n','en')):
            with patch.object(lang.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=selected)) as run:
                assert detect()==expected
                assert run.call_args.args[0]==['/bin/batocera-settings-get','system.language']
                assert run.call_args.kwargs['timeout']==2
        conf.write_text('#system.language=en_US\nsystem.language=de_DE\nsystem.language=fr_CA\n')
        with patch.object(lang.subprocess,'run',side_effect=subprocess.TimeoutExpired('settings',2)):
            assert detect()== 'fr'
    with patch.object(lang.shutil,'which',return_value=None):
        conf.write_text('system.language=de_DE\n')
        assert detect()=='en'  # Batocera wins over a French SSH environment.
        conf.write_text('system.language=fr_FR\n')
        assert detect({'LANG':'en_US'})=='fr'
        conf.unlink();es.write_text('<config><string name="Language" value="it_IT"/></config>')
        assert detect()=='en'
        es.write_text('<config><string name="Language" value="fr_FR"/></config>')
        assert detect({'LANG':'en_US'})=='fr'
        es.write_text('<invalid')
        assert detect({'LC_ALL':'de_DE','LANG':'fr_FR'})=='en'
        assert detect({'LANGUAGE':'fr_FR:en_US'})=='fr'
        assert detect({})=='en'
        assert detect({'PARTYDECK_LANGUAGE':'en','LANG':'fr_FR'})=='en'
    # Every translation keeps the same format placeholders.
    import string
    for source,target in lang.EN.items():
        names=lambda s: {f[1] for f in string.Formatter().parse(s) if f[1] is not None}
        assert names(source)==names(target),source
    lang.set_language('en')
    assert lang.tr('--field=Joueurs:CB')=='--field=Players:CB'
    assert lang.tr('--button=Annuler:1')=='--button=Cancel:1'
    assert lang.tr('--field=J{p0} — nom',p0=2)=='--field=Player 2 — name'
    assert control_label('ok','keyboard')=='Enter'
    assert control_label('back','keyboard')=='Esc'
    assert control_label('add','keyboard')=='Ins'
    assert control_label('ok','ps')=='Cross'
    assert ('save','Save') in context_hints('main','ps')
    assert ('tabs','Pages · hold') in context_hints('browser','ps')
    assert label_value('input','clavier-j1')=='Keyboard/mouse · P1'
    assert label_value('borderlands2.preset','medium')=='Medium'
    assert label_value('borderlands2.vsync','on')=='Enabled'
    assert label_value('borderlands2.vsync','off')=='Disabled'
    assert label_value('borderlands2.vsync','keep')=='Keep current'
    assert [title for _, title, _ in fields(1, 'borderlands2')] == [
        'Graphics preset', 'VSync', 'PhysX quality', 'Horizontal split preset', 'World FOV (horizontal split)', 'HUD size (horizontal split)',
        'HUD spacing (ultrawide)', 'Menu size (horizontal split)', 'Vertical split preset', 'World FOV (vertical split)', 'HUD size (vertical split)', 'ECHO menu size (vertical split)',
        'Weapon size (vertical split)', 'Weapon FOV (vertical split)', 'Weapon offset to the left (vertical split)',
        'Lower weapon (vertical split)']
    assert label_value('borderlands2.horizontal_fov', 80) == '80°'
    assert label_value('borderlands2.horizontal_hud_scale', 0) == 'In-game setting'
    assert [v for k, _, values in fields(1, 'borderlands2') if k == 'borderlands2.horizontal_hud_scale'
            for v in values if v > 100] == list(range(105, 201, 5))
    assert label_value('borderlands2.horizontal_hud_scale', 200) == '200 %'
    assert label_value('borderlands2.horizontal_hud_spread', 0) == 'Original'
    assert label_value('borderlands2.horizontal_menu_scale', 104) == '104 %'
    assert label_value('borderlands2.world_fov', 0) == 'In-game setting'
    for key in ('borderlands2.horizontal_mode', 'borderlands2.portrait_mode'):
        assert [label_value(key, mode) for mode in ('auto', 'custom', 'game')] == ['Automatic', 'Custom', 'Game defaults']
    assert label_value('borderlands2.world_fov', 135) == '135°'
    assert label_value('borderlands2.weapon_down', 0) == 'Original'
    assert label_value('borderlands2.weapon_size', 75) == '75 %'
    assert label_value('borderlands2.weapon_fov_offset', 15) == '+15°'
    assert label_value('borderlands2.echo_scale', 120) == '120 %'
    assert label_value('borderlands2.weapon_left', 0) == 'Original'
    assert label_value('borderlands2.names.0','')=='Keep current'
    assert label_value('borderlands2.names.0','Joueur français')=='Joueur français'
    assert fields(2,'borderlands2')[0][1]=='Player 1 · Name'
    assert dict((key,title) for key,title,_ in fields(2,'borderlands2'))['borderlands2.automatic']=='Automatically join the host (private SDK)'
    assert [title for _,title,_ in fields(2,'borderlands-goty')]==[
        'Auto-join on a private LAN', 'Host player', 'Game language', *[f'Player {i} · Name' for i in range(1,5)]]
    assert [title for _, title, _ in fields(1, 'borderlands-goty')] == [
        'Graphics preset', 'Field of view', 'Weapon field of view', 'In-game HUD size', 'VSync']
    assert label_value('borderlands-goty.hud_scale', 0) == 'Automatic (125% in portrait)'
    assert label_value('borderlands-goty.weapon_fov_offset', 15) == '+15°'
    assert label_value('borderlands-goty.hud_scale', 140) == '140 %'
    assert label_value('borderlands-goty.preset', 'low') == 'Low'
    assert label_value('borderlands-goty.fov', 0) == 'Auto (75° horizontal / 100° vertical)'
    assert label_value('borderlands-goty.fov', -1) == 'In-game setting'
    assert label_value('borderlands-goty.weapon_fov_offset', -1) == 'In-game setting'
    assert label_value('borderlands-goty.weapon_fov_offset', 0) == 'Automatic (+20% in vertical split)'
    assert label_value('borderlands-goty.fov', 95) == '95°'
    assert label_value('borderlands-goty.language','french')=='French'
    assert label_value('borderlands-goty.names.0','')=='Default'
    assert label_value('borderlands-goty.vsync','keep')=='Keep current'
    assert next(recipe.stem for recipe in COMMON if recipe.id=='borderlands-goty')=='Borderlands GOTY Enhanced · shared profile'
    assert label_value('ocarina-story-coop.graphics.texture_filter',0)=='N64 three-point'
    assert label_value('ocarina-story-coop.names.0','Enregistrer')=='Enregistrer'
    assert fields(2,'sm64coopdx')[0][1]=='Free camera'
    assert fields(1,'l4d2-goldberg')[0][1]=='Player 1 · Name'
    assert label_value('l4d2.names.0','Joueur français')=='Joueur français'
    assert fields(3,'sm64coopdx')[0][1]=='Game language'
    assert label_value('sm64coopdx.language','French')=='French'
    assert label_value('sm64coopdx.texture_filtering',2)=='N64 three-point'
    assert label_value('sm64coopdx.coop_draw_distance',6)=='Infinite'
    assert label_value('sm64coopdx.names.0','Joueur français')=='Joueur français'
    assert human(1024**3)=='1.0 GiB'
    assert 'shared profile' in COMMON[0].stem
    # Create French-named user data before switching the configurator to English.
    lang.set_language('fr')
    assert ('tabs','Pages · maintenir') in context_hints('browser','xbox')
    assert fields(2,'sm64coopdx')[0][1]=='Caméra libre'
    assert fields(1,'l4d2-goldberg')[0][1]=='J1 · Nom'
    assert label_value('sm64coopdx.language','French')=='Français'
    assert [title for _, title, _ in fields(1, 'borderlands2')][3:] == [
        'Préréglage du partage horizontal', 'Champ de vision du décor (horizontal)', 'Taille du HUD (horizontal)', 'Écartement du HUD (ultrawide)',
        'Taille des menus (horizontal)', 'Préréglage du partage vertical', 'Champ de vision du décor (vertical)', 'Taille du HUD (vertical)', 'Taille des menus ECHO (vertical)',
        'Taille de l’arme (vertical)', 'FOV de l’arme (vertical)', 'Arme vers la gauche (vertical)', 'Arme vers le bas (vertical)']
    assert label_value('borderlands2.horizontal_hud_scale', 0) == 'Réglage du jeu'
    assert label_value('borderlands2.horizontal_hud_scale', 125) == '125 %'
    assert label_value('borderlands2.horizontal_hud_spread', 0) == 'D’origine'
    assert label_value('borderlands2.world_fov', 0) == 'Réglage du jeu'
    for key in ('borderlands2.horizontal_mode', 'borderlands2.portrait_mode'):
        assert [label_value(key, mode) for mode in ('auto', 'custom', 'game')] == [
            'Automatique', 'Personnalisé', 'Réglages par défaut du jeu']
    assert label_value('borderlands2.weapon_down', 0) == 'D’origine'
    assert label_value('borderlands2.weapon_size', 75) == '75 %'
    assert label_value('borderlands2.weapon_left', 0) == 'D’origine'
    assert fields(2,'borderlands2')[0][1]=='J1 · Nom'
    assert dict((key,title) for key,title,_ in fields(2,'borderlands2'))['borderlands2.automatic']=='Connexion automatique à l’hôte (SDK privé)'
    assert [title for _,title,_ in fields(2,'borderlands-goty')]==[
        'Connexion automatique en LAN privé', 'Joueur hôte', 'Langue du jeu', *[f'J{i} · Nom' for i in range(1,5)]]
    assert [title for _, title, _ in fields(1, 'borderlands-goty')] == [
        'Préréglage graphique', 'Champ de vision', 'Champ de vision de l’arme', 'Taille du HUD en jeu', 'VSync']
    assert label_value('borderlands-goty.hud_scale', 0) == 'Automatique (125 % en portrait)'
    assert label_value('borderlands-goty.weapon_fov_offset', 15) == '+15°'
    assert label_value('borderlands-goty.hud_scale', 140) == '140 %'
    assert label_value('borderlands-goty.preset', 'low') == 'Bas'
    assert label_value('borderlands-goty.fov', 0) == 'Auto (75° horizontal / 100° vertical)'
    assert label_value('borderlands-goty.fov', -1) == 'Réglage du jeu'
    assert label_value('borderlands-goty.weapon_fov_offset', -1) == 'Réglage du jeu'
    assert label_value('borderlands-goty.weapon_fov_offset', 0) == 'Automatique (+20 % en vertical)'
    assert label_value('borderlands-goty.fov', 95) == '95°'
    assert label_value('borderlands-goty.language','french')=='Français'
    rom=root/'Enregistrer.wsquashfs';rom.touch()
    data=defaults(rom);data.update(adapter='ocarina-story-coop', **{'ocarina-story-coop': story_defaults()})
    data['ocarina-story-coop'].update(room='Annuler',names=['Enregistrer','Équipe','Moyen','Joueur4'])
    save_profile(root,rom,data)
    original=profile_path(root,rom).read_bytes()
    with patch('partydeck_couch.detect_language',return_value='en'):
        app=App(root,rom,windowed=True)
    assert lang.get_language()=='en' and ''.join(app.keys[0])=='qwertyuiop'
    rendered=[]
    original_text=app.text
    def record(value,*args,**kwargs):
        rendered.append(str(value));return original_text(value,*args,**kwargs)
    with patch.object(app,'text',side_effect=record):
        for tab in range(4):
            app.tab=tab;app.row=0;app.draw()
        app.tab=2;app.draw()
        assert 'Player 1 · Name' in rendered and 'Enregistrer' in rendered
        assert 'Network' in rendered and 'Graphics & audio' in rendered
        assert 'Master volume (%)' in [title for _,title,_ in fields(3, 'ocarina-story-coop')]
        app.edit('Player name','Enregistrer',lambda value:None);app.draw()
        assert {'Shift','Space','Backspace','Clear','Done'} <= set(rendered)
        app.action('back');app.request_remove();app.draw()
        assert 'UNLINK THIS GAME?' in rendered
        app.action('back')
        app.storage_open=True;app.storage_config=dict(DEFAULTS);app.draw()
        assert 'WINDOWS PARTY STORAGE' in rendered and 'Total caches (MiB)' in rendered
        app.storage_row = next(i for i, (key, _) in enumerate(STORAGE_OPTIONS) if key == 'keep_latest_runner')
        for language, title, hint in (
                ('fr', 'Supprimer les bottles des anciens runners',
                 'Jeux .wsquashfs · les sauvegardes internes aux anciennes bottles sont supprimées.'),
                ('en', 'Delete bottles from previous runners',
                 '.wsquashfs games · saves stored inside old bottles are deleted.')):
            lang.set_language(language)
            rendered.clear()
            app.draw_storage()
            assert {title, hint} <= set(rendered)
        for language, expected in (
                ('fr', ('Wine-bottles uniquement', 'Wine-bottles + sauvegardes', 'Supprimer définitivement')),
                ('en', ('Wine bottles only', 'Wine bottles + saves', 'Delete permanently'))):
            lang.set_language(language)
            rendered.clear()
            app.storage_result = dict(games=[dict(name=rom.stem, rom=str(rom))])
            app.storage_row = STORAGE_GAME_ROW
            app.storage_action('ok')
            app.draw_game_cleanup()
            app.game_cleanup_action('ok')
            app.draw_game_cleanup()
            assert set(expected) <= set(rendered)
            app.game_cleanup_action('back')
        app.storage_result = None
        app.storage_open=False
    assert profile_path(root,rom).read_bytes()==original
    with patch('partydeck_couch.subprocess.run',return_value=Mock(returncode=0)):
        assert app.save()
    after=read_profile(root,rom)
    assert after['ocarina-story-coop']['names']==data['ocarina-story-coop']['names'] and after['ocarina-story-coop']['room']=='Annuler'
    assert after['input']=='auto' and after['split']=='horizontal'
    # QWERTY uses translated command labels, but inserts literal characters.
    typed=[];app.edit('Player name','',typed.append);app.action('ok')
    assert app.keyboard['value']=='q'
    app.action('save');assert typed==['q']
    # Legacy editor choices translate back to stable, existing schema tokens.
    with patch('partydeck_profiles.yad',return_value=Mock(returncode=0,stdout='Automatic\x1fVertical\x1fKeyboard/mouse · P1\x1fFALSE\x1f\n')):
        assert edit_profile_legacy(root,rom)
    after=read_profile(root,rom)
    assert after['players']=='auto' and after['split']=='vertical' and after['input']=='clavier-j1'
    with patch('partydeck_storage.disks',return_value=[dict(path='/userdata',free=0,total=1024**3)]):
        try:
            preflight(root,root,dict(DEFAULTS,auto_clean=False))
            raise AssertionError('ignored disk threshold')
        except RuntimeError as error:
            assert str(error).startswith('Not enough disk space')
    app.pg.quit()
    with patch('partydeck_couch.detect_language',return_value='fr'):
        app=App(root,rom,windowed=True)
    assert ''.join(app.keys[0])=='azertyuiop' and control_label('ok','keyboard')=='Entrée'
    assert read_profile(root,rom)['ocarina-story-coop']['names']==data['ocarina-story-coop']['names']
    app.pg.quit()

print('Langues : priorité Batocera/SSH, FR sinon EN, options de jeux, clavier, stockage et données conservées vérifiés.')

# Global screen/GPU settings are translated without changing connector IDs.
from partydeck_display import Output,output_label
for language in ('fr','en'):
    lang.set_language(language)
    assert lang.tr('PARAMÈTRES')==('PARAMÈTRES' if language=='fr' else 'SETTINGS')
    assert lang.tr('Écrans des joueurs') == ('Écrans des joueurs' if language=='fr' else 'Player displays')
    assert lang.tr('Fable III · coop LAN') == ('Fable III · coop LAN' if language == 'fr' else 'Fable III · LAN co-op')
    assert not any(key.startswith('fable3-coop.') for key, _, _ in fields(0, 'fable3-coop'))
    fable_app = SimpleNamespace(model=SimpleNamespace(data={'adapter': 'fable3-coop'}))
    assert App.available_tabs(fable_app) == (0, 1, 3)
    game_language, intro, host, join = fields(1, 'fable3-coop')
    key, label, choices = game_language
    assert key == 'fable3-coop.language' and label == ('Langue du jeu' if language == 'fr' else 'Game language')
    assert set(choices) >= {'auto', 'fr-fr', 'en-uk', 'es-es', 'de-de', 'it-it'}
    assert label_value(key, 'auto') == ('Réglage du jeu' if language == 'fr' else 'In-game setting')
    assert label_value(key, 'fr-fr') == ('Français' if language == 'fr' else 'French')
    for choice in choices[1:]:
        assert label_value(key, choice) != choice
    assert host == ('fable3-coop.host_player', 'Joueur hôte' if language == 'fr' else 'Host player', [1, 2])
    assert label_value(host[0], 2) == ('J2' if language == 'fr' else 'P2')
    assert intro == ('fable3-coop.skip_intro', 'Passer les logos au démarrage' if language == 'fr' else 'Skip startup logos', [False, True])
    assert join == ('fable3-coop.auto_join', 'Rejoindre automatiquement l’hôte' if language == 'fr' else 'Automatically join the host', [True, False])
    assert fields(3, 'fable3-coop') == [('fable3-coop.vsync', 'VSync', [False, True]),
        ('fable3-coop.music_j1_only', 'Musique uniquement pour J1' if language == 'fr' else 'Music on player 1 only', [False, True]),
        ('fable3-coop.nearby_voice', 'Atténuer les voix en double chez l’invité' if language == 'fr' else 'Reduce duplicate dialogue on the guest', [False, True]),
        ('fable3-coop.fov', 'Champ de vision' if language == 'fr' else 'Field of view', [-1, 0, *range(45, 101, 5)]),
        ('fable3-coop.text_scale', 'Taille des textes de l’interface' if language == 'fr' else 'Interface text size', [0, 100, 110, 125, 140, 150]),
        ('fable3-coop.portrait_menu_scale', 'Taille des menus et du HUD (vertical)' if language == 'fr' else 'Menu and HUD size (vertical)', [100, 120, 140])]
    assert label_value('fable3-coop.fov', -1) == 'Auto (50° horizontal / 80° vertical)'
    assert label_value('fable3-coop.fov', 0) == ('Réglage du jeu' if language == 'fr' else 'In-game setting')
    assert label_value('fable3-coop.text_scale', 0) == ('Automatique (125 % en écran partagé)' if language == 'fr' else 'Automatic (125% in split screen)')
    assert label_value('fable3-coop.portrait_menu_scale', 120) == '120 %'
    assert label_value('fable3-coop.vsync', False) == ('Désactivé' if language == 'fr' else 'Disabled')
    assert lang.tr('Écran de J{n}', n=2) == ('Écran de J2' if language=='fr' else 'Player 2 display')
    assert lang.tr('Écran des jeux')==('Écran des jeux' if language=='fr' else 'Game display')
    assert lang.tr('GPU par défaut')==('GPU par défaut' if language=='fr' else 'Default GPU')
    assert output_label([Output('DP-4',(1920,0,1920,1080))],'DP-4')=='DP-4 · 1920×1080 · 1920,0'
    assert ('unavailable' if language=='en' else 'indisponible') in output_label([],'eDP-1')

# Bottle storage surfaces are available in both languages.
for locale,label in (('fr','Sauvegardes'),('en','Saves')):
    lang.set_language(locale)
    assert lang.tr('Sauvegardes {p0} · Bottles {p1} · Runtime {p2}',p0=1,p1=2,p2=3).startswith(label)
    assert lang.tr('Bottle encore montée : {p0}',p0='test').startswith('Bottle encore' if locale=='fr' else 'Bottle is still')
# HKMultiplayer uses a separate native API adapter and keeps assigned HIDRAW.
for language,controller,world in (
        ('fr','Désactiver l’entrée native · conserver HIDRAW','Dernier monde joué'),
        ('en','Disable native input · keep HIDRAW','Most recently played world')):
    lang.set_language(language)
    assert fields(3,'hollowknight-hkmultiplayer')[0][1]==controller
    assert label_value('hkmultiplayer.world','latest')==world
    assert label_value('hkmultiplayer.host.sharedMap',1)==('Activé' if language=='fr' else 'Enabled')
    for tab in (1,2,3):
        for key,label,choices in fields(tab,'hollowknight-hkmultiplayer'):
            if language=='en':assert label not in lang.EN, (key,label)
lang.set_language('fr')

# Explicit library-add choices and cover fallback follow the same language.
for language,title,manual,cover in (
        ('fr','Depuis le catalogue','Manuellement','Jaquette indisponible'),
        ('en','From the catalogue','Manually','Cover unavailable')):
    lang.set_language(language)
    assert lang.tr('Depuis le catalogue')==title
    assert lang.tr('Manuellement')==manual
    assert lang.tr('Jaquette indisponible')==cover
lang.set_language('fr')

for language,label in (('fr','Sélectionnez un jeu'),('en','Select a game')):
    lang.set_language(language)
    assert lang.tr('Sélectionnez un jeu')==label
lang.set_language('fr')

for language,label in (('fr','Lancer'),('en','Launch')):
    lang.set_language(language)
    assert lang.tr('Lancer')==label
lang.set_language('fr')

# Uninstall confirmation and preservation guarantees are available in FR/EN.
for language, label in (('fr','DÉSINSTALLER WINDOWS PARTY'),('en','UNINSTALL WINDOWS PARTY')):
    lang.set_language(language)
    assert lang.tr('DÉSINSTALLER WINDOWS PARTY')==label
    assert lang.tr('ANNULER')==('ANNULER' if language=='fr' else 'CANCEL')
    assert lang.tr('Conserve les sauvegardes et les préfixes contenant la progression.')==('Conserve les sauvegardes et les préfixes contenant la progression.' if language=='fr' else 'Keeps saves and prefixes containing player progress.')
    assert context_hints('uninstall-running','keyboard')==[]
lang.set_language('fr')

for language, expected in (('fr', 'Sauvegardes PartyDeck'), ('en', 'PartyDeck backups')):
    lang.set_language(language)
    assert lang.tr('Sauvegardes PartyDeck') == expected
lang.set_language('fr')

# BOIII groups controllers in one window and switches modes from the game menu.
for language, title, last in (
        ('fr', 'COD Black Ops III · Écran scindé 4 joueurs',
         'J4 · Nom'),
        ('en', 'COD Black Ops III · 4-player split screen',
         'Player 4 · Name')):
    lang.set_language(language)
    adapter = 'black-ops-3'
    assert lang.tr('Accepter et rendre public') == ('Accepter et rendre public' if language == 'fr' else 'Accept and make public')
    assert lang.tr('Groupe ouvert') == ('Groupe ouvert' if language == 'fr' else 'Open party')
    from partydeck_bo3_online import browser_labels, guest_labels
    assert browser_labels()['empty'] == ('Ezz · Aucune adresse de serveur reçue.' if language == 'fr'
                                         else 'Ezz · No server addresses received.')
    assert browser_labels()['details'] == ('Ezz · Adresses reçues, fiches indisponibles.' if language == 'fr'
                                           else 'Ezz · Addresses received, no server details available.')
    assert guest_labels()['waiting'] == ('Recherche du groupe BOIII…' if language == 'fr' else 'Looking for the BOIII party…')
    assert ('code ami' if language == 'fr' else 'friend code') in guest_labels()['same']
    assert ('code ami' if language == 'fr' else 'friend code') in lang.tr(ONLINE_GUIDES[adapter][1].steps[1][1])
    guest_step = lang.tr(ONLINE_GUIDES[adapter][1].steps[3][1])
    assert ('annule la recherche' if language == 'fr' else 'cancels the search') in guest_step
    guest_detail = lang.tr(ONLINE_GUIDES[adapter][1].details[1][1])
    assert '(A)' in guest_detail and ('invité' if language == 'fr' else 'guest') in guest_detail
    assert ('sans limite' if language == 'fr' else 'no time limit') in guest_detail
    assert ('Hôte en ligne' if language == 'fr' else 'Host online') in guest_labels()['closed']
    assert ('continue' if language == 'fr' else 'Still searching') in guest_labels()['offline']
    assert ('automatique' if language == 'fr' else 'automatically') in guest_labels()['refused']
    guest_log = lang.tr('BO3 · Salon PartyDeck · Identité d’invité BOIII (-alias).')
    assert ('Identité d’invité' if language == 'fr' else 'guest identity') in guest_log
    owner_log = lang.tr('BO3 · Serveur dédié · Identité secondaire de l’hôte (-alias).')
    assert ('Identité secondaire de l’hôte' if language == 'fr' else 'Alternate host identity') in owner_log
    delay = lang.tr('Connexion dans 30 s')
    assert delay == ('Connexion dans 30 s' if language == 'fr' else 'Connecting in 30 s')
    assert next(item for item in COMMON if item.id == 'bo3').stem == title
    assert label_value('adapter', adapter) == title
    assert App.available_tabs(SimpleNamespace(model=SimpleNamespace(data={'adapter': adapter}))) == (0, 1)
    assert tab_title(adapter, 1) == 'Options'
    assert 'Black Ops III' in PROFILES[adapter].title
    page = GameGuide(Mock(), {'adapter': adapter, 'bo3': {'language': 'french', 'offline': True}}, tab_title)
    assert page.summary == [(lang.tr('Démarrer hors ligne'), lang.tr('Activé')),
                            (lang.tr('Langue du jeu'), lang.tr('Français'))]
    assert 'LocalPlayer123' in page.options[0][1]
    assert ('BOIII gère les noms' if language == 'fr' else 'BOIII handles player names') in page.options[0][1]
    assert lang.tr('Rejoindre J1') == ('Rejoindre J1' if language == 'fr' else 'Join P1')
    assert page.has_lan_page and not page.lan_page
    assert 'LAN' in lang.tr(page.profile.ready)
    lan_steps = ' '.join(lang.tr(s) for step in BO3_LAN_STEPS for s in step)
    lan_return = ' '.join(lang.tr(s) for step in BO3_LAN_RETURN for s in step)
    assert lang.tr('Reformer le groupe') not in lan_steps + lan_return + lang.tr(page.profile.ready)
    assert ('3 et 4 dans le salon' if language == 'fr' else '3 and 4 in the mode lobby') in lan_steps
    assert ('Reprendre l’histoire' if language == 'fr' else 'Resume Story') in lan_steps
    assert ('J4 rejoint automatiquement' if language == 'fr' else 'P4 joins automatically') in lan_return
    assert all(key in lan_return for key in ('3 + 1', '2 + 2', '1 + 1', ' A ', ' B ', 'OK'))
    for fr, en in (('Reformer le groupe', 'Rebuild party'), ('Création du groupe', 'Rebuilding party'),
                   ('Attente de J1', 'Waiting for P1'), ('Ajouter la manette', 'Add controller'),
                   ('Nouvel essai', 'Try again')):
        assert lang.tr(fr) == (fr if language == 'fr' else en)
    assert ('2/4 en 2 + 2' if language == 'fr' else '2/4 in 2 + 2') in lan_steps
    assert ('pendant le chargement de J1' if language == 'fr' else 'while P1 loads the map') in lan_steps
    assert ('À trois ou quatre' if language == 'fr' else 'With three or four') in page.options[0][1]
    assert ('Seul J1 ouvre Zombies ou Multijoueur' if language == 'fr' else 'Only P1 opens Zombies or Multiplayer') in lan_steps
    for message in ('BO3 · LAN · Mode natif de BOIII sur ce PC (une ou deux manettes).',
                    'BO3 · Installation des modules LAN différée ({p0}).',
                    'BO3 · Préparation du salon local ({p0}). En attente de la carte de J1.',
                    'BO3 · Jonction pendant le chargement de J1 ({p0}).',
                    'BO3 · Salon de J1 ouvert ({p0}). Jonction avant le lancement de la carte.',
                    'BO3 · Partie de J1 détectée ({p0}).', 'BO3 · Commande de jonction lue dans le salon invité.',
                    'BO3 · Premier paquet du jeu invité envoyé à J1.',
                    'BO3 · J1 a quitté la carte. Attente de la prochaine partie.',
                    'BO3 · Même carte sur les deux PC, J1 voit les {p0} joueurs.',
                    'BO3 · Même carte, groupe incomplet chez J1 ({p0}/{p1}).',
                    'BO3 · J1 voit des invités, mais le PC invité est encore au menu.',
                    'BO3 · Commande automatique en attente de lecture dans le salon invité.',
                    'BO3 · Jonction non confirmée. Dernier essai automatique.',
                    'BO3 · Les deux joueurs principaux utilisent la même identité LAN malgré -alias.',
                    'BO3 · Identités LAN distinctes pour les deux joueurs principaux.'):
        assert lang.tr(message, p0='ZM', p1=4) == (message if language == 'fr' else lang.EN[message]).format(p0='ZM', p1=4)
    assert ('Sur les deux PC' if language == 'fr' else 'On both PCs') in lan_steps
    assert ('Au choix du mode' if language == 'fr' else 'At mode selection') in lan_steps
    assert ('prochaine carte de J1' if language == 'fr' else 'P1’s next map') in lan_return
    assert ('limité à un seul joueur par PC' if language == 'fr' else 'one player per PC') in lang.tr(page.profile.steps[1][1])
    assert ('Un seul joueur par PC en ligne' if language == 'fr' else 'One player per PC online') in lang.tr(page.profile.modes)
    assert 'Vertical' in page.options[0][1] and ('Bandes noires' if language == 'fr' else 'Black Bars') in page.options[0][1]
    assert page.options[0][0] == 'Options'
    assert ('Démarrer hors ligne' if language == 'fr' else 'Start offline') in page.options[0][1]
    assert ('identité BOIII distincte' if language == 'fr' else 'separate BOIII identity') in page.options[0][1]
    assert ('Jouer hors ligne' if language == 'fr' else 'Play Offline') in lang.tr(page.profile.steps[1][1])
    guests = lang.tr(page.profile.steps[2][1])
    assert ' A ' in guests and ' B ' in guests and '2' in guests and '4' in lang.tr(page.profile.modes)
    session = {key: choices for key, _, choices in fields(0, adapter)}
    assert set(session) == {'players', 'play_mode', 'configure_before_launch', 'adapter'}
    assert adapter in session['adapter'] and '4' in session['players']
    options = fields(1, adapter)
    assert [row[0] for row in options] == ['bo3.language', 'bo3.offline', 'bo3.orientation', 'bo3.view',
                                          'bo3.native_download', *[f'bo3.names.{i}' for i in range(4)]]
    assert options[4] == ('bo3.native_download', 'Télécharger l’EXE via PartyDeck' if language == 'fr'
                          else 'Download the EXE via PartyDeck', [False, True])
    assert label_value('bo3.native_download', True) == ('Activé' if language == 'fr' else 'Enabled')
    from partydeck_couch import bo3_progress_labels
    import partydeck_bo3 as bo3
    title, amount, ratio = bo3_progress_labels('download', 1, bo3.PATCH_SIZE//2, 1_500_000)
    assert ratio == .5 and title == ('Téléchargement de l’EXE' if language == 'fr' else 'Downloading the EXE')
    assert amount == ('53,0 / 106,1 Mo   ·   1,5 Mo/s' if language == 'fr' else '53.0 / 106.1 MB   ·   1.5 MB/s')
    assert bo3_progress_labels('download', 2, 0, 0)[2] == 0
    assert bo3_progress_labels('download', 2, bo3.PATCH_SIZE, 0)[2] == 1
    title, amount, ratio = bo3_progress_labels('steam_download', 2, bo3.steam_manifest()['package']['size']//2, 0)
    assert title == ('Téléchargement du composant Steam' if language == 'fr' else 'Downloading the Steam component')
    assert ratio == .5 and amount == ('14,7 / 29,4 Mo' if language == 'fr' else '14.7 / 29.4 MB')
    assert 'SteamService.exe' in bo3_progress_labels('steam_verify', 1, 0, 0)[1]
    for msg in ('BO3 · Manifeste Steam absent ou altéré. Réinstallez PartyDeck.',
                'BO3 · Téléchargement du composant Steam impossible ({p0}). Vérifiez la connexion et relancez le jeu.',
                'BO3 · Préparation du composant Steam impossible dans la bottle de J1 ({p0}).'):
        assert lang.tr(msg, p0='test') == (msg if language == 'fr' else lang.EN[msg]).format(p0='test')
    for stage in ('local', 'cache', 'verify', 'prepare', 'launch', 'steam_verify'):
        title, detail, ratio = bo3_progress_labels(stage, 0, 0, 0)
        assert ratio is None and title in (lang.EN if language == 'fr' else lang.EN.values())
    assert options[0][:2] == ('bo3.language', 'Langue du jeu' if language == 'fr' else 'Game language')
    assert options[1] == ('bo3.offline', 'Démarrer hors ligne' if language == 'fr' else 'Start offline', [False, True])
    assert options[2] == ('bo3.orientation', 'Orientation à deux' if language == 'fr' else 'Two-player orientation',
                          ['keep', 'horizontal', 'vertical'])
    assert options[3] == ('bo3.view', 'Affichage à deux' if language == 'fr' else 'Two-player view',
                          ['keep', 'fill', 'bars'])
    for key, _, choices in options[2:4]:
        assert label_value(key, 'keep') == ('Réglage du jeu' if language == 'fr' else 'In-game setting')
        assert len({label_value(key, choice) for choice in choices}) == 3
    assert label_value('bo3.orientation', 'vertical') == 'Vertical'
    assert label_value('bo3.view', 'fill') == ('Plein écran' if language == 'fr' else 'Fullscreen')
    assert label_value('bo3.view', 'bars') == ('Bandes noires' if language == 'fr' else 'Black Bars')
    assert label_value('bo3.offline', True) == ('Activé' if language == 'fr' else 'Enabled')
    assert label_value('bo3.language', 'french') == ('Français' if language == 'fr' else 'French')
    assert label_value('bo3.language', 'keep') == ('Réglage du jeu' if language == 'fr' else 'In-game setting')
    assert len({label_value('bo3.language', k) for k in options[0][2]}) == len(options[0][2])
    assert options[-1] == ('bo3.names.3', last, None)
    model = SimpleNamespace(data=defaults(Path('BO3.wine')), celeste_skins=(), story_skins=())
    screen = SimpleNamespace(tab=1, model=model)
    assert App.current_fields(screen) == options
    model.data.update(play_mode='lan', lan_role='guest', lan_players='2')
    assert App.current_fields(screen)[1] == ('bo3.lan_offline', options[1][1], [False, True])
    for enabled in (True, False):
        assert model.data['bo3']['lan_offline'] is enabled
        lan_guide = GameGuide(Mock(), model.data, tab_title)
        assert lan_guide.lan_page
        assert dict(lan_guide.summary)[options[1][1]] == label_value('bo3.lan_offline', enabled)
        lan_guide.navigate('left')
        assert dict(lan_guide.summary)[options[1][1]] == label_value('bo3.offline', False)
        lan_guide.navigate('right')
        assert dict(lan_guide.summary)[lang.tr('Joueurs sur ce PC')] == '2'
        assert model.data['play_mode'] == 'lan' and model.data['bo3']['lan_offline'] is enabled
        model.data['bo3']['lan_offline'] = False
    model.data.update(play_mode='split')
    assert App.current_fields(screen) == options and not model.data['bo3']['offline']
    assert label_value('bo3.names.0', 'Thomson') == 'Thomson'
lang.set_language('fr')
