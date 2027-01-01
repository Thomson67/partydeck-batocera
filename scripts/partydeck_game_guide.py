"""Offline profile guides. Option IDs refer to the same tabs as the configurator."""
from dataclasses import dataclass

from partydeck_i18n import tr


@dataclass(frozen=True)
class Profile:
    title: str
    accent: str
    modes: str
    ready: str
    steps: tuple
    options: tuple


PROFILES = {
    'fh2': Profile(
        'Forza Horizon 2', 'ff599d',
        'Horizon Connect • Split, LAN et jeu en ligne',
        'Lancez FH2 une fois dans Azimuth et installez un GE-Proton-UMU compatible avec UMU_DIRECT_GAME. Rejoignez la route sur chaque écran.',
        (
            ('Démarrer en Split ou LAN', 'Sur la route, relâchez les boutons. L’hôte choisit Balade libre ou Road Trip. Si nécessaire, ouvrez Pause avec Start et confirmez avec X ou Carré.'),
            ('Courir en Balade libre', 'Le chef (étoile) roule jusqu’au départ et lance la course. Les autres acceptent l’invitation. Les icônes vertes de voiture indiquent les défis collector.'),
            ('Changer d’activité', 'L’hôte change de mode via Pause → Social. Les invités suivent depuis la route. En manuel, Pause → View (Créer sur DualSense) ou F12 → activité → Server List → PartyDeck LAN.'),
            ('En ligne · 1 joueur', 'Dans Options, choisissez un serveur ou associez playit.gg par QR code. Sans serveur choisi, START/Options héberge par défaut sur un PC associé.'),
        ),
        (
            (1, 'Réglez la partie au démarrage et la jonction des invités.'),
            (2, 'Nommez les joueurs. Sur le PC hôte, choisissez le joueur hôte, le niveau et les modes avec IA.'),
            (3, 'Choisissez le préréglage, les FPS, la VSync et l’anticrénelage pour les joueurs de ce PC.'),
        ),
    ),
    'dying-light': Profile(
        'Dying Light', 'ffad51',
        'Campagne en coop • LAN privé',
        'Après la première nuit, chaque joueur doit fermer le tutoriel de coopération et attendre que le jeu confirme l’activation du LAN.',
        (
            ('Tous les joueurs', 'Jouer → LAN\nUne fois le prologue terminé par chacun, choisissez LAN et chargez vos campagnes.'),
            ('Invité · connexion manuelle', 'Pause → Matchmaking → Partie rapide\nValidez le message. Si le choix est grisé, reprenez le jeu et attendez le réseau local.'),
            ('Invité · connexion automatique', 'Fermez les dialogues et laissez les commandes des invités au repos. Chacun tente de rejoindre l’hôte dès que sa campagne est prête.'),
        ),
        (
            (1, 'La jonction automatique est désactivée par défaut. En Split, choisissez l’hôte. En LAN, activez-la sur les deux PC pour rejoindre J1 à 2–4 joueurs.'),
            (2, 'Réglez séparément le partage horizontal et vertical. En mode personnalisé, ajustez le champ de vision, le HUD, les objectifs, les textes et les boutons.'),
        ),
    ),
    'fable3-coop': Profile(
        'Fable III', '73d8ff',
        '2 joueurs maximum • Split sur un seul PC • Un joueur par PC en LAN • Pas de mode hybride',
        'Chargez un héros par joueur et avancez dans l’introduction. Vous pouvez vous rejoindre dès que les deux mondes sont chargés et que chaque héros a accès au Sanctuaire.',
        (
            ('Session', 'En Split, réglez « Partage de l’écran » sur Horizontal ou Vertical. En LAN, cette option est masquée et chacun joue en plein écran.'),
            ('Jonction automatique', 'Laissez les deux héros en jeu. PartyDeck envoie l’invitation depuis l’hôte et l’accepte pour l’invité.'),
            ('Jonction manuelle', 'Sanctuaire → Friends and Invitations\nSur l’écran de l’invité, sélectionnez l’hôte puis « Join ».'),
        ),
        (
            (1, 'En Split, choisissez le joueur hôte. En LAN, J1 héberge la partie. Vous pouvez choisir la langue, passer les logos et activer la jonction automatique.'),
            (3, 'Par défaut, seul J1 entend la musique, même si J2 héberge. Réglez la VSync, le champ de vision, les textes et les menus. En Split, vous pouvez atténuer les voix en double.'),
        ),
    ),
    'borderlands-goty': Profile(
        'Borderlands GOTY Enhanced', 'ffcb5c',
        'Campagne en coop • Connexion LAN privée',
        'Chaque joueur doit pouvoir contrôler son personnage dans sa campagne. La connexion démarre dès que le profil de l’invité est chargé.',
        (
            ('Hôte', 'En LAN, J1 héberge automatiquement. En Split, activez la connexion dans Joueurs et choisissez l’hôte. Lancez votre campagne hors ligne.'),
            ('Invités', 'Dans chaque salon, choisissez ou créez un personnage. Validez, puis appuyez sur Jouer si le salon reste ouvert.'),
            ('En jeu', 'Laissez la campagne locale démarrer. PartyDeck rejoint l’hôte dès que les personnages sont prêts, sans recherche de salon LAN.'),
        ),
        (
            (1, 'Le HUD, les champs de vision, la qualité graphique et la VSync suivent les réglages du jeu avec un seul joueur par écran.'),
            (2, 'Réglez la langue et les noms. En Split, choisissez aussi l’hôte et la connexion automatique.'),
        ),
    ),
    'borderlands2': Profile(
        'Borderlands 2', 'ffcb5c',
        'Campagne en coop • Réseau local',
        'Au démarrage, l’image peut rester fixe pendant la recherche des DLC. Attendez le menu. Avec la jonction automatique, les invités peuvent déjà rejoindre le salon.',
        (
            ('Hôte', 'Pour reprendre une campagne, choisissez un personnage puis Continuer. Pour une nouvelle partie, terminez la création du personnage.'),
            ('Invités', 'Restez au menu. En Split, le nom de l’hôte peut rester vide. Sur deux PC, indiquez le même nom d’hôte dans Joueurs. En cas de doublon, choisissez le salon.'),
            ('Jonction manuelle', 'Options de réseau → Réseau local\nSur chaque écran invité, ouvrez « Trouver des parties » et sélectionnez le salon de l’hôte.'),
        ),
        (
            (1, 'Réglez qualité, VSync et PhysX. Les préréglages par sens de partage ajustent le champ de vision, le HUD et les menus. En vertical, ajustez aussi l’arme à l’écran.'),
            (2, 'Donnez un nom distinct à chacun. Choisissez la langue, l’hôte, le port et la connexion automatique via le SDK privé.'),
        ),
    ),
    'element-td2': Profile(
        'Element TD 2', '65edc4',
        'Défense de tours • Coop et affrontements en LAN',
        'Attendez que tout le monde soit au menu principal. Un salon auto-hébergé peut rester invisible dans la liste des parties.',
        (
            ('Hôte', 'Multijoueur → Créer partie\nChoisissez la région LAN. Seul l’hôte crée le salon. En Split, activez le LAN privé dans Options.'),
            ('Invitation', 'Cliquez sur « Inviter » sous la liste des joueurs. Les invités restent au menu principal. PartyDeck accepte pour eux.'),
            ('Départ', 'Vérifiez que tous les noms figurent dans le salon. Choisissez les règles et lancez la partie.'),
        ),
        (
            (1, 'Réglez la vitesse de chaque stick et affichez les icônes manette. En partage horizontal, agrandissez le HUD. Le LAN privé prépare les invitations. La musique peut rester sur J1 uniquement.'),
        ),
    ),
    'black-ops-1': Profile(
        'Call of Duty: Black Ops', 'ff9c6a',
        'Multijoueur et Zombies • Plutonium T5 en LAN',
        'Les invités rejoignent quand J1 lance la carte. En LAN, Zombies accepte 4 joueurs au total. Au-delà, choisissez Multijoueur.',
        (
            ('Mode de jeu', 'Au lancement, choisissez Multijoueur ou Zombies dans le sélecteur PartyDeck.'),
            ('J1', 'Ouvrez le salon privé si nécessaire, choisissez la carte et les règles, puis lancez la partie.'),
            ('Invités', 'Avec la jonction automatique, restez au menu, console fermée. En Zombies, laissez le chargement se terminer.'),
        ),
        (
            (1, 'Choisissez la langue et automatisez l’ouverture du salon privé et la connexion à J1.'),
            (2, 'Adaptez le rendu horizontal, la résolution verticale et le champ de vision de chaque partage.'),
            (3, 'Réglez les bots en chacun-pour-soi, l’équilibrage ou les effectifs par équipe et les alliés en Zombies.'),
        ),
    ),
    'black-ops-2': Profile(
        'Call of Duty: Black Ops II', 'ff9c6a',
        'Multijoueur et Zombies • Plutonium T6 en LAN',
        'J1 lance la carte pour déclencher la connexion. En Zombies à plus de 4, choisissez une carte compatible Plutonium et jouez sans bots. Ce mode est expérimental.',
        (
            ('Mode de jeu', 'Au lancement, choisissez Multijoueur ou Zombies dans le sélecteur PartyDeck.'),
            ('J1', 'En ligne → Parties personnalisées\nSi le salon ne s’ouvre pas automatiquement, suivez ce chemin. Choisissez la carte et lancez la partie.'),
            ('Invités', 'Restez au menu, console fermée, pour rejoindre automatiquement. Si J1 change de carte, revenez au menu.'),
        ),
        (
            (1, 'Choisissez la langue et automatisez l’ouverture de Parties personnalisées et la jonction à J1. Réglez le rendu horizontal et le champ de vision de chaque partage. En Zombies, choisissez le nombre de bots alliés.'),
        ),
    ),
    'black-ops-3': Profile(
        'Call of Duty: Black Ops III', 'ff913c',
        'Un seul joueur par PC en ligne • Campagne à 2 • Zombies et Multijoueur à 4 en local',
        'Pour jouer sur un seul PC, choisissez le mode Split. Pour deux PC, ouvrez la page LAN de ce guide.',
        (
            ('Préparation', 'Allumez les manettes avant de lancer le jeu. Dans Session, laissez Joueurs sur Automatique ou choisissez le nombre de manettes.'),
            ('Choix du mode', 'Le mode en ligne est limité à un seul joueur par PC. Pour le solo local ou l’écran scindé, choisissez Jouer hors ligne, puis Campagne, Zombies ou Multijoueur.'),
            ('Invités', 'Dans le salon, appuyez sur A avec chaque manette invitée pour rejoindre, sur B pour quitter. La campagne se joue à 2 maximum en écran scindé.'),
        ),
        (
            (1, '« Démarrer hors ligne » est activé par défaut en LAN. Le mode Split a son propre réglage. En LAN, le PC invité utilise une identité BOIII distincte. Son nom peut se terminer par (A).\n\nÀ deux, choisissez Horizontal (haut/bas) ou Vertical (gauche/droite). « Plein écran » remplit chaque moitié. « Bandes noires » conserve le cadrage d’origine.\n\nChoisissez la langue du jeu. En LAN, BOIII gère les noms avec une ou deux manettes sur ce PC. À trois ou quatre, le mod utilise vos noms personnalisés.\n\nBO3 Local Splitscreen 2.8.0 de LocalPlayer123.'),
        ),
    ),
    'sm64coopdx': Profile(
        'SM64CoopDX', '74ddf7',
        'Plateforme en coop • Connexion directe',
        'Les invités rejoignent quand l’hôte a ouvert sa sauvegarde et que son serveur répond.',
        (
            ('Préparation', 'Dans Options, choisissez le fichier de sauvegarde commun. En Split, choisissez aussi l’hôte. En LAN, J1 héberge.'),
            ('Connexion automatique', 'Laissez l’hôte démarrer. Les invités se connectent à son serveur sans avoir à saisir d’adresse.'),
            ('Connexion manuelle', 'Héberger → Connexion Directe\nCôté invité, ouvrez Rejoindre → Connexion Directe et saisissez l’adresse et le port de l’hôte.'),
        ),
        (
            (1, 'Réglez la VSync, l’anticrénelage, le filtrage des textures et la distance d’affichage.'),
            (2, 'Ajustez la caméra libre, sa sensibilité et le sens des axes.'),
            (3, 'Choisissez la langue, les noms et personnages, la connexion automatique, l’hôte, le port et la sauvegarde.'),
            (4, 'Réglez les volumes et limitez la musique à J1 pour éviter l’écho.'),
        ),
    ),
    'l4d2-goldberg': Profile(
        'Left 4 Dead 2', 'a7e589',
        'Campagne, Réalisme, Versus, Versus Réalisme, Survie, Survie versus, Collecte et Mutation',
        'En LAN, les invités démarrent avec J1 par défaut. En Split, ils attendent que le serveur réponde sur la carte.',
        (
            ('Avant de lancer', 'Choisissez un mode et une campagne ou une carte dans PartyDeck. En Campagne et en Réalisme, réglez aussi la difficulté.'),
            ('Hôte', 'Si vous avez choisi « Choisir dans le jeu », créez un salon dans le mode voulu, choisissez un serveur local et lancez la partie.'),
            ('Invités', 'Si J1 choisit la carte en jeu ou si la connexion échoue, choisissez « Démarrage des invités LAN → Attendre la carte » sur le PC invité.'),
        ),
        (
            (1, 'Donnez un nom différent à chaque joueur pour retrouver facilement vos partenaires dans la partie.'),
            (2, 'Par défaut, Auto applique 90° en plein écran ou en grille, 75° en partage horizontal et 105° en vertical. Vous pouvez choisir un angle fixe ou le réglage du jeu pour chaque affichage.'),
        ),
    ),
    'nfsmw-lan': Profile(
        'NFS Most Wanted (2005)', 'ffd269',
        'Courses LAN • Campagne Together',
        'J1 choisit le mode pour tous. Pour en changer, quittez le jeu sur chaque PC et relancez-le depuis PartyDeck.',
        (
            ('Courses LAN · 2 à 4 joueurs', 'Ouvrez LAN sur chaque écran. Par défaut, J1 crée le serveur et tous les invités le rejoignent automatiquement. J1 crée la course, puis les invités choisissent le salon et leur voiture. Together reste désactivé pour éviter les voitures en double.'),
            ('Campagne Together · 2 à 8 joueurs', 'Choisissez un profil et lancez votre carrière sur chaque écran. Les invités rejoignent J1 automatiquement. Commencez le prologue ensemble ou terminez-le tous avant de vous retrouver en ville.\nF8 affiche « Connected », HOST chez J1 et CLIENT chez les invités. Laissez les rôles Host/Join et l’adresse IP inchangés.'),
        ),
        (
            (1, 'Seul J1 héberge. Sur deux PC, choisissez le même réglage de connexion automatique.'),
            (2, 'Dès 5 joueurs, seule la campagne est disponible. Extra Options permet de passer le prologue.'),
            (4, 'Sur chaque PC, réglez séparément la qualité, l’anticrénelage et la VSync. Le traitement visuel est désactivé par défaut.'),
            (3, 'Sur le PC de J1, fixez le mode multijoueur ou gardez « Choisir au lancement ».\nLB + RB ou L1 + R1 saisit et valide le nom LAN.'),
        ),
    ),
    'nfsu2-lan': Profile(
        'NFS Underground 2', '93baff',
        'Courses multijoueurs • Réseau local',
        'Les invités rejoignent le serveur de J1. À 5 ou 6 joueurs, choisissez une course URL. Les autres courses acceptent 4 joueurs au maximum.',
        (
            ('J1', 'Depuis le menu principal, choisissez Réseau local. PartyDeck crée le serveur. Choisissez votre voiture et créez la course.'),
            ('Invités', 'Restez au menu principal. Après la connexion au serveur de J1, choisissez votre voiture et ouvrez la liste des salons.'),
            ('Départ', 'Vous rejoignez automatiquement le seul salon visible. Si plusieurs salons apparaissent, choisissez celui de J1.'),
        ),
        (
            (1, 'Les sept options sont activées par défaut. Vérifiez-les sur chaque PC. Si le jeu demande un nom, LB + RB ou L1 + R1 le saisit et le valide.'),
            (2, 'Réglez le champ de vision pour chaque sens de partage. Avec Extra Options, débloquez le contenu et gardez la musique sur J1.'),
        ),
    ),
    'hollowknight-hkmultiplayer': Profile(
        'Hollow Knight', 'abbfff',
        'Aventure en coop • HKMultiplayer • 4 joueurs maximum',
        'Les invités peuvent entrer dès que J1 a ouvert le monde coop. Les sauvegardes solo restent séparées.',
        (
            ('Préparation', 'Activez la connexion automatique dans Réseau et sélectionnez le monde commun dans Coop.'),
            ('J1', 'Laissez le jeu démarrer normalement. J1 ouvre le dernier monde coop ou celui choisi dans le profil.'),
            ('Invités', 'Restez au menu principal. PartyDeck utilise le même code pour tous les joueurs et rejoint le monde de J1.'),
        ),
        (
            (1, 'Réglez la connexion automatique, le port et les noms des joueurs.'),
            (2, 'Choisissez le monde et les règles de réanimation, le coût en ÂME, le partage de la carte et les voyages en groupe.'),
            (3, 'Ajustez la caméra et les manettes. Affichez les noms et la vie des alliés. Modifiez les PV des ennemis et des boss.'),
        ),
    ),
    'celestenet': Profile(
        'Celeste', 'ffa4c3',
        'Plateforme à plusieurs • Serveur local CelesteNet',
        'Chaque joueur garde sa progression. Pour vous voir, connectez-vous au serveur puis entrez dans la même salle du même chapitre.',
        (
            ('Connexion automatique', 'Lancez les jeux et laissez Everest charger les mods. PartyDeck démarre le serveur et connecte chaque écran.'),
            ('Connexion manuelle', 'Dans les options de CelesteNet, choisissez la connexion au serveur local (« Connect to local server » en anglais).'),
            ('Rendez-vous', 'Chargez vos sauvegardes et rejoignez la même salle de la montagne. Vérifiez les noms au-dessus des personnages.'),
        ),
        (
            (1, 'Choisissez la langue et la musique sur J1. Passez la recherche de mises à jour des mods et activez la connexion automatique via le mode débogage d’Everest.'),
            (2, 'Donnez un nom à chacun. Si des apparences sont installées, choisissez-en une par joueur.'),
        ),
    ),
    'dont-starve-together': Profile(
        'Don’t Starve Together', 'ffbe80',
        'Survie en coop • Monde hors ligne en LAN',
        'Les invités rejoignent le monde hors ligne de J1. En LAN, prévoyez jusqu’à 6 places au total selon le mode choisi.',
        (
            ('J1', 'Créez un monde hors ligne ou reprenez un monde existant. Laissez le chargement se terminer.'),
            ('Invités', 'Restez au menu principal. PartyDeck recherche le monde de J1 et vous y connecte automatiquement.'),
            ('Ensemble', 'Choisissez chacun un survivant. Si le monde est complet, vérifiez le nombre de places et le mode choisis par J1.'),
        ),
        (
            (1, 'Relancez automatiquement le dernier monde de J1. Désactivez cette option pour en choisir un autre à chaque partie.'),
            (3, 'Choisissez la langue, le plein écran et la musique sur J1. Ajustez la taille de l’interface et des textes. En vertical, vous pouvez aussi éloigner la caméra.'),
        ),
    ),
    'ocarina-story-coop': Profile(
        'Ship of Harkinian', '79e2b9',
        'Zelda Ocarina of Time • Story Co-op • Jusqu’à 8 joueurs en LAN',
        'Le groupe se forme au démarrage du serveur local. Chaque joueur doit ensuite choisir un fichier de sauvegarde sur son écran.',
        (
            ('Préparation', 'Dans Réseau, activez la formation automatique du groupe. Gardez le même code de campagne pour reprendre votre aventure.'),
            ('Tous les joueurs', 'PartyDeck démarre le serveur. J1 crée le groupe et les invités le rejoignent. Choisissez une sauvegarde par écran.'),
            ('Vérifier le groupe', 'Network → Zelda Online → Open Window\nAppuyez sur Échap puis suivez ce chemin pour rouvrir le panneau de connexion.'),
        ),
        (
            (1, 'Réglez le groupe, le code, le port, le fichier SoH, les positions, la téléportation, le cycle jour/nuit et le partage des ressources et de la progression.'),
            (2, 'Choisissez le nom et l’apparence de chaque joueur.'),
            (4, 'Ajustez la caméra libre, la distance, les axes de visée et les bandes noires.'),
            (3, 'Ajustez la résolution, les textures, la VSync, l’anticrénelage, le HUD, les menus et le son.'),
        ),
    ),
    'd2rloader': Profile(
        'Diablo II: Resurrected', 'ff987e',
        'Campagne en LAN • Personnages hors ligne avec D2RLoader',
        'Chaque joueur doit choisir un personnage hors ligne. Les invités peuvent entrer une fois que la partie LAN de J1 est ouverte.',
        (
            ('Tous les joueurs', 'Créez ou sélectionnez vos personnages hors ligne. Choisissez Multijoueur sur chaque écran.'),
            ('J1', 'Avec l’hébergement automatique, laissez J1 ouvrir la partie. En manuel, créez une seule partie LAN sur J1.'),
            ('Invités', 'Attendez la connexion directe à J1. En manuel, choisissez le mode LAN et rejoignez la partie de J1.'),
        ),
        (
            (1, 'Automatisez l’hébergement et la connexion. Choisissez la langue des voix et des textes. Limitez la musique à J1.'),
            (2, 'À deux en horizontal, Ultrawide est automatique. Par défaut, la minicarte est en haut à droite et le zoom est à 3 crans. Maintenez L3 + R3 pour basculer.'),
            (4, 'Choisissez la qualité, l’échelle de résolution, la résolution dynamique, la VSync et l’anticrénelage.'),
            (3, 'À deux en horizontal, le HUD utilise par défaut toute la largeur, de grandes polices et un chat de taille moyenne.'),
        ),
    ),
    'standard': Profile(
        'Profil standard', '79def1',
        'Parties indépendantes • Réseau local selon le jeu',
        'Ce profil lance une fenêtre par joueur. Pour jouer ensemble, il faut que le jeu propose lui-même un mode multijoueur compatible.',
        (
            ('Préparation', 'Vérifiez que chaque joueur peut ouvrir le menu du jeu et contrôler sa propre fenêtre.'),
            ('Hôte', 'Si le jeu propose un réseau local, créez une partie dans son menu multijoueur. Sur deux PC, vérifiez le nombre de places proposé par le jeu.'),
            ('Invités', 'Ouvrez la liste des parties sur le même réseau et choisissez le salon de l’hôte. La connexion est manuelle.'),
        ),
        (),
    ),
}


BO3_LAN_MODES = 'LAN • Zombies à 4 au total • Multijoueur jusqu’à 8 en test • Campagne en 1 + 1'
BO3_LAN_STEPS = (
    ('Sur les deux PC',
     'Dans Session, choisissez LAN. J1 héberge, l’autre PC rejoint. Réglez le nombre de manettes de chaque côté et gardez « Démarrer hors ligne » activé.'),
    ('Zombies et Multijoueur',
     'Au choix du mode, appuyez sur A si vous avez une 2e manette. Seul J1 ouvre Zombies ou Multijoueur. Ajoutez les manettes 3 et 4 dans le salon du mode.'),
    ('J1 lance avec les joueurs locaux',
     'En Zombies, lancez à 3/4 en 3 + 1, 2/4 en 2 + 2 ou 1/4 en 1 + 1. Les invités rejoignent pendant le chargement de J1 ou dès son entrée en jeu. En multi, choisissez votre classe avec A.'),
    ('Campagne en 1 + 1',
     'Un personnage par PC. J1 ouvre Campagne, J2 attend au choix du mode. Quand les deux écrans affichent 2 joueurs, J1 choisit « Reprendre l’histoire ». J2 reste sur « Aperçu mission ».'),
)
BO3_LAN_RETURN = (
    ('3 + 1 · Départ de J2 ou J3',
     'J2 ou J3 peut quitter avec B et revenir avec A sur la même manette. Vérifiez les noms avant de lancer. J4 rejoint automatiquement.'),
    ('2 + 2 · Départ de J2 ou J4',
     'Le second joueur de chaque PC part avec B et revient avec A. Si les duos se séparent, attendez deux noms par PC. J1 peut alors lancer.'),
    ('Quitter partie en multi',
     'En 1 + 1 ou 2 + 2, le chef invité sort avec son groupe. Si EXE_CONFIGSTRINGMISMATCH3 apparaît, validez OK. Attendez la prochaine carte de J1.'),
)

@dataclass(frozen=True)
class OnlinePage:
    title: str
    sidebar: str
    steps: tuple
    details: tuple


ONLINE_GUIDES = {
    'black-ops-3': (
        OnlinePage("Rejoindre sur Ezz", "Accès au serveur", (
            ("Ouvrir Black Ops III",
             "Choisissez Online dans Mode de jeu ou ouvrez PartyDeck Online et sélectionnez Black Ops III avec LB/RB. Un joueur par PC."),
            ("Choisir le mode",
             "Utilisez gauche et droite pour filtrer les serveurs. La fiche indique la carte, les bots, la latence et le mod éventuel."),
            ("Rejoindre",
             "Validez le serveur avec A ou START. Passez l’écran titre si nécessaire, puis laissez BOIII établir la connexion."),
            ("Retrouver un serveur",
             "Ajoutez un favori avec X. Si vous connaissez son adresse publique, utilisez Saisir une adresse avec son port."),
        ), (
            ("Salon protégé",
             "Saisissez le mot de passe dans BOIII. PartyDeck ne le conserve pas."),
            ("Carte ou mod requis",
             "Vérifiez les contenus proposés dans BOIII avant de les accepter."),
            ("Filtres",
             "Maintenez Y ou Triangle pour filtrer les salons. Au clavier, utilisez F8."),
        )),
        OnlinePage("Jouer entre amis", "Groupe BOIII", (
            ("Créer un groupe",
             "Dans l’onglet Black Ops III, sélectionnez Créer un salon en haut de la liste ou appuyez sur R3."),
            ("Choisir Public",
             "Le nom, la visibilité et le mode sont mémorisés. Confirmez à chaque lancement public pour partager votre code ami."),
            ("Régler la partie",
             "Lancez le mode. Attendez PARTY IS OPEN puis les invités avant de démarrer la carte ou la mission."),
            ("Rejoindre le groupe",
             "Y actualise les salons. Validez avec A. Restez au choix des modes pour rejoindre. Choisir un mode annule la recherche."),
        ), (
            ("Hébergement",
             "Public est sans mot de passe. Chaque invité peut conserver votre code ami permanent."),
            ("Connexion",
             "Recherche sans limite de temps. Le pseudo de l’invité peut finir par (A). Aucun compte playit.gg requis."),
            ("Vocal",
             "LT ou L2 règle le vocal du jeu. En groupe privé PartyDeck, désignez un hôte vocal et partagez le même code."),
        )),
        OnlinePage("Tous les modes", "Disponibilité", (
            ("Multijoueur",
             "Rejoignez un serveur Ezz, choisissez Partie rapide ou ouvrez Multijoueur pour les parties personnalisées."),
            ("Zombies",
             "Filtrez les cartes Zombies ou organisez votre propre groupe depuis le jeu."),
            ("Campagne",
             "Choisissez Créer un salon, Public puis Campagne. Attendez votre groupe à la sélection de mission."),
            ("Autres modes",
             "Le menu complet de BOIII donne accès aux contenus installés, dont Dead Ops Arcade II, Nightmares et Freerun."),
        ), (
            ("Annuaire Ezz",
             "Seuls les serveurs publiés et compatibles qui répondent sont affichés."),
            ("Modes bonus",
             "Les possibilités en ligne dépendent du mode et du contenu installé."),
            ("Retour au menu",
             "Après avoir quitté un serveur, vous pouvez en choisir un autre dans BOIII."),
        )),
        OnlinePage("Serveur dédié Ezz", "Hébergement sur Batocera", (
            ("Installation facultative",
             "Dans Créer un salon, ouvrez Serveur dédié Ezz. Installez le serveur Steam gratuit avec A. Prévoyez 6 Go libres. Aucun compte requis."),
            ("Règles et rotation",
             "Réglez le mode, les places et les cartes avec gauche et droite. Les bots sont réservés au Multijoueur. Zombies utilise les cartes du jeu."),
            ("Inviter des joueurs",
             "Choisissez un mot de passe. Annonce Ezz affiche votre IP publique. Activez la redirection UPnP temporaire ou redirigez le port UDP sur la box."),
            ("Démarrer",
             "START lance le serveur. Confirmez toute annonce publique. Vos réglages et vos rotations par mode sont mémorisés."),
        ), (
            ("Confidentialité",
             "Sans annonce, une connexion directe reste possible. Le mot de passe est à ressaisir à la prochaine session."),
            ("Arrêter",
             "Quitter le jeu ramène au panneau. Arrêter le serveur déconnecte tout le groupe. Fermer le lanceur arrête aussi le serveur."),
            ("Accès Internet",
             "La préférence UPnP est mémorisée. La redirection reste temporaire et nécessite votre confirmation."),
        )),
    ),
    'fh2': (
        OnlinePage("Rejoindre un salon", "Trouver ses amis", (
            ("Avant de rejoindre",
             "Un joueur par PC. Seul l’hôte a besoin d’un compte playit.gg. Lancez FH2 une fois dans Azimuth avant votre première partie."),
            ("Choisir un salon",
             "Dans PartyDeck Online, choisissez Forza Horizon 2 avec LB/RB. Dans le configurateur, ouvrez Options → Serveurs Horizon Connect."),
            ("Rejoindre la bonne activité",
             "Sélectionnez le salon. Gauche et droite changent l’activité. Choisissez celle de l’hôte, puis appuyez sur START/Options."),
            ("Une fois sur la route",
             "Relâchez les commandes quelques secondes. Si la connexion ne démarre pas, ouvrez Pause → Social et choisissez la même activité."),
        ), (
            ("Salon absent",
             "Dans le lanceur, Y ou Triangle actualise la liste. Demandez à l’hôte si son tunnel est prêt et son salon public."),
            ("Invitation directe",
             "Avec SELECT ou SHARE, entrez l’adresse et le port reçus de l’hôte, par exemple ami.ply.gg:12345. X ou Carré ajoute un favori."),
            ("Votre pseudo",
             "L3 ou F4 dans le lanceur, ou Joueurs dans le configurateur. Videz le champ pour reprendre le nom de J1."),
        )),
        OnlinePage("Héberger avec playit.gg", "Première connexion", (
            ("Compte de l’hôte",
             "Sur votre téléphone, ouvrez playit.gg. Connectez-vous ou créez un compte, puis confirmez votre adresse e-mail."),
            ("Associer ce PC",
             "Dans le lanceur, R3 ou F1 ouvre Créer un salon. Choisissez Associer playit.gg. Dans le configurateur, ce choix se trouve dans Options."),
            ("Valider sur le téléphone",
             "Scannez le QR code ou recopiez le lien privé. Autorisez ce PC puis revenez au salon. L’association reste enregistrée."),
            ("Démarrer la partie",
             "Choisissez l’activité et la visibilité. Dans Nom du salon, saisissez un nom ou laissez le champ vide. Lancez FH2 en hôte, puis relâchez les commandes sur la route."),
        ), (
            ("Le tunnel",
             "Horizon Connect crée ou réutilise le tunnel. Attendez que le serveur soit prêt. Partagez seulement l’adresse du salon."),
            ("Accès au salon",
             "Public affiche le salon. Non répertorié le masque. Pour limiter l’accès, saisissez un mot de passe de 4 à 64 caractères et validez avec START/Options."),
            ("Échec de création",
             "Si vous voyez RequiresVerifiedAccount, vérifiez l’e-mail du compte associé. Pour changer de compte, appuyez sur X ou Carré dans Créer un salon."),
        )),
        OnlinePage("Courses et réglages du salon", "Options du serveur", (
            ("Réglages de l’hôte",
             "PartyDeck Online mémorise le nom du salon, l’activité, la visibilité et les réglages des IA au lancement. Le mot de passe vaut pour cette partie."),
            ("Courses en Balade libre",
             "Le chef marqué d’une étoile roule jusqu’au départ. Si la carte est vide, ouvrez les filtres avec LB/L1 et affichez les épreuves de course et Playground Games."),
            ("Départ en Road Trip",
             "Votez, puis conduisez chacun jusqu’au départ. Attendez que tous aient chargé leur voiture et la scène avant le départ."),
            ("Changer d’activité",
             "Dans Pause → Social, choisissez tous la même activité. Pour les courses par équipes, le chef choisit Équipe dans les règles en jeu."),
        ), (
            ("Difficulté et modes",
             "Les IA sont désactivées par défaut. Choisissez un niveau, puis activez les courses en Balade libre, les courses Road Trip, Roi ou Infecté séparément."),
            ("Nombre d’IA",
             "Roi et Infecté acceptent chacun de 1 à 10 IA selon les places libres. Ces nombres valent aussi pour les arènes en Road Trip."),
            ("Grille de départ",
             "Choisissez Aléatoire ou En fond de grille. Les IA complètent la grille sur les tracés compatibles. L’annuaire compte seulement les humains."),
        )),
    ),
}


SIZE = (1920, 1080)
SWITCH_PAGE = (1150, 971, 352, 80)
CLOSE = (1530, 971, 320, 80)
CONTROLS = (997, 971, 505, 80)
INK = (11, 19, 34)
WHITE = (247, 250, 255)
TEXT = (214, 225, 238)
DIVIDER = (50, 67, 87)


def mw_mode_label(choice):
    return tr({'ask': 'Choisir au lancement', 'lan': 'Courses LAN', 'together': 'Campagne Together'}[choice])


def connection_summary(adapter, data):
    """Display pending profile choices, never infer a live network state."""
    if data.get('play_mode') == 'lan':
        from partydeck_lan import settings
        data = settings(data)
        data['players'] = 'auto'
        yield tr('Mode de jeu'), tr('LAN')
        yield tr('Rôle de ce PC'), tr('Héberger la partie') if data['lan_role'] == 'host' else tr('Rejoindre la partie')
        local = '1' if adapter == 'fable3-coop' else data['lan_players']
        yield tr('Joueurs sur ce PC'), tr('Automatique') if local == 'auto' else local
    if adapter == 'fh2':
        if data.get('play_mode') != 'lan':
            yield tr('Mode de jeu'), tr('En ligne · 1 joueur') if data.get('play_mode') == 'online' else tr('Split')
        return
    if adapter == 'black-ops-3':
        if data.get('play_mode') == 'online':
            yield tr('Mode de jeu'), tr('En ligne · 1 joueur')
            return
        from partydeck_bo3 import LANGUAGES, ORIENTATIONS, VIEWS, offline_enabled
        options = data.get('bo3', {})
        offline = offline_enabled(options, data.get('play_mode') == 'lan')
        yield tr('Démarrer hors ligne'), tr('Activé') if offline else tr('Désactivé')
        if data.get('play_mode') == 'lan':
            return
        yield tr('Langue du jeu'), tr(LANGUAGES[options.get('language', 'keep')])
        choices = [tr(labels[options[key]]) for key, labels in (('orientation', ORIENTATIONS), ('view', VIEWS))
                   if options.get(key, 'keep') != 'keep']
        if choices:
            yield tr('À deux'), ' · '.join(choices)
        return
    section = {'l4d2-goldberg': 'l4d2', 'hollowknight-hkmultiplayer': 'hkmultiplayer',
               'black-ops-1': 'bo1', 'black-ops-2': 'bo2', 'nfsu2-lan': 'nfsu2',
               'nfsmw-lan': 'nfsmw'}.get(adapter, adapter)
    options = data.get(section, {})
    players = data.get('players')
    if players == '1':
        return
    if adapter == 'nfsmw-lan' and options:
        # A guest can have a different mode saved for local play.
        guest = data.get('play_mode') == 'lan' and data['lan_role'] == 'guest'
        yield tr('Mode multijoueur'), tr('Choix de J1') if guest else mw_mode_label(options.get('multiplayer', 'ask'))
    if 'private_lan' in options:
        yield tr('LAN privé'), tr('Activé') if options['private_lan'] else tr('Désactivé')
        if not options['private_lan']:
            return
    if 'host_player' in options:
        yield tr('Joueur hôte'), tr('J{p0}', p0=options['host_player'])
    for key in ('automatic', 'auto_join', 'automatic_join', 'private_matchmaking', 'auto_lan'):
        if key in options:
            if key == 'auto_lan':
                label = tr('Automatisation des courses LAN') if adapter == 'nfsmw-lan' else tr('Automatisation LAN')
            else:
                label = tr('Jonction automatique')
            yield label, tr('Activée') if options[key] else tr('Désactivée')
            break


def wrap(font, message, width):
    """Wrap by rendered width, preserving menu paths and non-breaking spaces."""
    message = message.replace('« ', '«\u00a0').replace(' »', '\u00a0»')
    lines = []
    line = ''
    for word in message.split(' '):
        candidate = line + ' ' + word if line else word
        if line and font.size(candidate)[0] > width:
            lines.append(line)
            line = word
        else:
            line = candidate
    return [*lines, line]


class GameGuide:
    """Local content, with dedicated pages for supported online games."""

    def __init__(self, pg, data, tab_title):
        self.pg = pg
        self.adapter = data.get('adapter', 'standard')
        self.profile = PROFILES.get(self.adapter, PROFILES['standard'])
        self.online_pages = ONLINE_GUIDES.get(self.adapter, ()) if data.get('play_mode') == 'online' else ()
        self.online_page = 0
        self.accent = pg.Color('#' + self.profile.accent)
        self.controls = self.adapter == 'element-td2'
        self.has_lan_page = self.adapter == 'black-ops-3' and not self.online_pages
        self.lan_page = self.has_lan_page and data.get('play_mode') == 'lan'
        # BO3 stores independent offline settings for Split and LAN.
        local = dict(data, play_mode='split') if self.has_lan_page else data
        self.options_summary = list(connection_summary(self.adapter, local))
        if self.lan_page:
            self.lan_summary = list(connection_summary(self.adapter, data))
        elif self.has_lan_page:
            self.lan_summary = [(tr('Mode de jeu'), tr('Split'))] if 'play_mode' in data else []
        self.options = [] if self.online_pages else [(tab_title(self.adapter, i), tr(text)) for i, text in self.profile.options]
        self.fonts = {}
        self.cache_key = None
        self.error = ''

    @property
    def summary(self):
        if self.online_pages:
            return [(tr('Pages du guide'), tr('Gauche / Droite ou LB/RB'))]
        return self.lan_summary if self.lan_page else self.options_summary

    @property
    def first_button(self):
        if self.has_lan_page or self.online_pages:
            return SWITCH_PAGE
        return CONTROLS if self.controls else CLOSE

    def navigate(self, action):
        if self.online_pages:
            if action in ('left', 'prev', 'right', 'next', 'ok'):
                step = -1 if action in ('left', 'prev') else 1
                self.online_page = (self.online_page + step) % len(self.online_pages)
            return
        if not self.has_lan_page:
            return
        if action in ('left', 'prev'):
            self.lan_page = False
        elif action in ('right', 'next'):
            self.lan_page = True
        elif action == 'ok':
            self.lan_page = not self.lan_page

    def font(self, size, bold=False):
        if (size, bold) not in self.fonts:
            self.fonts[size, bold] = self.pg.font.SysFont('DejaVu Sans', size, bold=bold)
        return self.fonts[size, bold]

    def text(self, message, x, y, size, color=WHITE, bold=False, align='midleft'):
        glyph = self.font(size, bold).render(message, True, color)
        self.surface.blit(glyph, glyph.get_rect(**{align: (x, y)}))

    def header(self, artwork):
        pg, draw, surface = self.pg, self.pg.draw, self.surface
        accent = self.accent
        # A low-contrast wash behind the game art, with a diagonal halftone.
        for x in range(1920):
            color = pg.Color(*INK).lerp(accent, .025 + .18 * (x / 1920)**3)
            draw.line(surface, color, (x, 0), (x, 216))
        for x in range(1200, 2110, 22):
            for y in range(10, 216, 22):
                draw.circle(surface, pg.Color(*INK).lerp(accent, .29), (x - y//2, y), 1 if x < 1450 else 2)
        draw.line(surface, DIVIDER, (0, 216), (1920, 216), 2)
        draw.line(surface, accent, (70, 216), (255, 216), 4)
        # Open-book icon.
        for direction in (-1, 1):
            points = [(90 + direction*dx, 49 + dy) for dx, dy in
                      ((0, -9), (8, -13), (19, -13), (19, 9), (9, 9), (0, 13))]
            draw.lines(surface, accent, True, points, 3)
        heading = 'PARTYDECK    /    ' + tr('Guide de jeu').upper()
        if self.online_pages:
            heading = 'PARTYDECK    /    ' + tr('Guide en ligne').upper()
            heading += f'    /    {self.online_page+1} / {len(self.online_pages)}'
        elif self.has_lan_page:
            page = '2 / 2    ' + tr('LAN à deux PC') if self.lan_page else '1 / 2    ' + tr('Jeu local')
            heading += '    /    ' + page.upper()
        self.text(heading, 130, 50, 24, accent, True)
        self.text(tr(self.profile.title), 66, 111, 58, bold=True)
        # Batocera can resolve DejaVu Sans to ExtraLight, which lacks U+2022.
        modes = BO3_LAN_MODES if self.lan_page else self.profile.modes
        if self.online_pages:
            modes = self.online_pages[self.online_page].title
        parts = [part.strip() for part in tr(modes).split('•')]
        size = 30
        gap = 32
        while size > 20 and (sum(self.font(size).size(part)[0] for part in parts)
                             + gap * (len(parts) - 1) > 1330):
            size -= 1
        x = 70
        for i, part in enumerate(parts):
            if i:
                draw.circle(surface, accent, (x + gap // 2, 174), 5)
                x += gap
            self.text(part, x, 174, size, TEXT)
            x += self.font(size).size(part)[0]
        if artwork:
            areas = [(1430, 16, 410, 184)] if len(artwork) == 1 else [(1430, 16, 143, 184), (1590, 16, 250, 184)]
            for image, area in zip(artwork, areas):
                rect = image.get_rect().fit(pg.Rect(area))
                surface.blit(pg.transform.smoothscale(image, rect.size), rect)
        else:
            # Local fallback for games without a box or a marquee.
            centers = (1600, 1720) if self.adapter == 'fable3-coop' else (1540, 1660, 1780)
            for x, col in zip(centers, (accent, WHITE, accent)):
                y = 83
                draw.circle(surface, col, (x, y), 23, 5)
                draw.arc(surface, col, (x-42, y+37, 84, 70), 0, 3.142, 5)
            for left, right in zip(centers, centers[1:]):
                x = (left + right) // 2
                draw.line(surface, WHITE, (x-10, 110), (x+10, 110), 4)
                draw.line(surface, WHITE, (x, 100), (x, 120), 4)

    def layout(self, blocks, width, height, size):
        # Fit each column as a unit so the smallest text stays consistent.
        while True:
            font = self.font(size)
            advance = font.get_linesize() + 2
            lines = [[line for part in body.splitlines() for line in wrap(font, part, width)]
                     for title, body in blocks]
            heights = [49 + len(row)*advance for row in lines]
            extra = height - sum(heights)
            if extra >= 0 or size <= 18:
                return size, advance, lines, heights, extra
            size -= 1

    def instructions(self):
        draw, surface, accent = self.pg.draw, self.surface, self.accent
        alternatives = self.adapter == 'nfsmw-lan' or self.lan_page
        if self.online_pages:
            blocks = [(tr(title), tr(body)) for title, body in self.online_pages[self.online_page].steps]
        elif self.lan_page:
            blocks = [(tr(title), tr(body)) for title, body in BO3_LAN_STEPS]
        else:
            heading = tr('Avant de commencer')
            if alternatives:
                heading = tr('Choisir le mode de jeu')
            elif self.profile.options and not self.has_lan_page:
                heading = tr('Quand rejoindre ?')
            blocks = [(heading, tr(self.profile.ready))]
            blocks.extend((tr(role), tr(body)) for role, body in self.profile.steps)
        size, advance, lines, heights, extra = self.layout(blocks, 886, 590, 31)
        y = 273
        gap = min(61, 25 + max(0, extra)//3)
        color = self.pg.Color(*INK).lerp(accent, .10)
        draw.rect(surface, color, (68, 243, 1002, heights[0]+38), border_radius=18)
        for i, (title, _) in enumerate(blocks):
            if not i:
                draw.circle(surface, accent, (113, y), 21, 4)
                draw.lines(surface, accent, False, [(113, y-12), (113, y), (122, y+5)], 4)
            else:
                if alternatives:
                    # These sections describe different modes.
                    draw.circle(surface, accent, (113, y), 10)
                else:
                    draw.circle(surface, accent, (113, y), 25)
                    self.text(str(i), 113, y, 29, INK, True, 'center')
                if i > 1:
                    draw.line(surface, DIVIDER, (160, y-gap//2-10), (1060, y-gap//2-10), 2)
            self.text(title, 160, y, 31, WHITE if i else accent, True)
            for j, line in enumerate(lines[i]):
                self.text(line, 160, y + 44 + j*advance, size,
                          accent if '→' in line else (TEXT if i else WHITE))
            y += heights[i] + gap + (19 if i == 0 else 0)

    def settings(self):
        draw, surface, accent = self.pg.draw, self.surface, self.accent
        draw.rect(surface, (23, 36, 55), (1100, 243, 750, 694), border_radius=21)
        for i, x in enumerate((1160, 1146, 1167)):
            y = 281 + i*12
            draw.line(surface, accent, (1136, y), (1176, y), 3)
            draw.circle(surface, accent, (x, y), 6)
        sidebar = tr('Retour au salon') if self.lan_page else tr('Réglages du profil')
        if self.online_pages:
            sidebar = tr(self.online_pages[self.online_page].sidebar)
        self.text(sidebar, 1200, 293, 35, bold=True)
        draw.line(surface, DIVIDER, (1136, 340), (1814, 340), 2)
        if self.online_pages:
            blocks = [(tr(title), tr(body)) for title, body in self.online_pages[self.online_page].details]
        elif self.lan_page:
            blocks = [(tr(title), tr(body)) for title, body in BO3_LAN_RETURN]
        else:
            blocks = self.options or [(tr('Profil standard'), tr(
                'Ce profil ne propose aucun réglage propre au jeu. Utilisez les menus du jeu pour choisir les règles et les options réseau.'))]
        size, advance, lines, heights, extra = self.layout(blocks, 674, 536, 29)
        gap = min(54, max(0, extra)//max(1, len(blocks)-1))
        y = 383
        for i, (title, _) in enumerate(blocks):
            self.text(title, 1136, y, 29, accent, True)
            for j, line in enumerate(lines[i]):
                self.text(line, 1136, y + 41 + j*advance, size, TEXT)
            y += heights[i] + gap

    def button(self, rect, key, label, active):
        area = self.pg.Rect(rect)
        fill = self.accent if active else (30, 47, 68)
        self.pg.draw.rect(self.surface, fill, area, border_radius=16)
        badge = self.pg.Rect(area.x+18, area.y+14, max(52, self.font(24, True).size(key)[0]+28), 52)
        self.pg.draw.rect(self.surface, INK, badge, border_radius=12)
        self.text(key, *badge.center, 24, self.accent if active else WHITE, True, 'center')
        self.text(label, badge.right+18, area.centery, 27, INK if active else WHITE, True)

    def footer(self):
        # Keep each label with its value, including when a second button is present.
        width = self.first_button[0] - 70 - 28

        def span(row):
            return sum(row) + 48 * (len(row) - 1)

        for size in range(26, 17, -1):
            normal, bold = self.font(size), self.font(size, True)
            widths = [normal.size(label)[0] + 16 + bold.size(value)[0]
                      for label, value in self.summary]
            if span(widths) <= width:
                rows = [self.summary]
                break
            # Find the most balanced break rather than leaving one short item alone.
            cuts = range(1, len(widths))
            needed, cut = min(((max(span(widths[:i]), span(widths[i:])), i) for i in cuts),
                              default=(span(widths), 0))
            if needed <= width:
                rows = [self.summary[:cut], self.summary[cut:]]
                break
        else:
            # Compact fallback for a wide substitute font. At most six pairs
            # are shown, so two per row will still clear the divider.
            rows = [self.summary[i:i+2] for i in range(0, len(self.summary), 2)]
        step = 32 if len(rows) > 2 else 42
        for i, row in enumerate(rows):
            x = 70
            y = 1011 + step*i - (step//2)*(len(rows)-1)
            for label, value in row:
                self.text(label, x, y, size, TEXT)
                x += normal.size(label)[0] + 16
                self.text(value, x, y, size, self.accent, True)
                x += bold.size(value)[0] + 48

    def render(self, back, ok, artwork, logo):
        self.surface = self.pg.Surface(SIZE, depth=32)
        self.surface.fill(INK)
        self.header(artwork)
        self.instructions()
        self.settings()
        self.pg.draw.line(self.surface, DIVIDER, (70, 953), (1850, 953), 2)
        if self.error:
            self.text(self.error, 70, 1011, 28, (255, 184, 135), True)
        elif self.summary:
            self.footer()
        elif logo is not None:
            self.surface.blit(logo, logo.get_rect(midleft=(70, 1011)))
        if self.online_pages:
            label = tr('Première page') if self.online_page == len(self.online_pages)-1 else tr('Page suivante')
            self.button(SWITCH_PAGE, ok, label, True)
        elif self.controls:
            self.button(CONTROLS, ok, tr('Ouvrir les commandes'), True)
        elif self.has_lan_page:
            self.button(SWITCH_PAGE, ok, tr('Jeu local') if self.lan_page else tr('LAN à deux PC'), True)
        self.button(CLOSE, back, tr('Retour'), False)
        return self.surface

    def draw(self, screen, back, ok, artwork, logo):
        area = self.pg.Rect((0, 0), SIZE).fit(screen.get_rect())
        key = (back, ok, artwork, logo, area.size, self.error, self.lan_page, self.online_page)
        if key != self.cache_key:
            image = self.render(back, ok, artwork, logo)
            self.page = image if area.size == SIZE else self.pg.transform.smoothscale(image, area.size)
            self.cache_key = key
        screen.fill(INK)
        screen.blit(self.page, area)

    def click(self, screen, position):
        area = self.pg.Rect((0, 0), SIZE).fit(screen.get_rect())
        if area.collidepoint(position):
            point = tuple((v-start)*full//length for v, start, full, length in
                          zip(position, area.topleft, SIZE, area.size))
            if self.pg.Rect(CLOSE).collidepoint(point):
                return 'back'
            if self.pg.Rect(self.first_button).collidepoint(point):
                return 'ok'
