# Windows Party pour Batocera

Profil de test **Hollow Knight / HKMultiplayer 0.36.2** : connexion et code
automatiques, entrée native désactivée avec HIDRAW conservé.
Voir [le guide](docs/HOLLOW_KNIGHT_HKMULTIPLAYER.md).

Lancer plusieurs instances d’un jeu Windows sur un seul PC, avec des contrôles
attribués à chaque joueur et des fenêtres disposées en écran partagé.

- Formats `.wine`, `.pc` et `.wsquashfs`, conservés dans le système Windows.
- De un à quatre joueurs ; partage horizontal ou vertical à deux joueurs.
- Configurateur entièrement utilisable à la manette ou au clavier, clavier virtuel.
- Interface française lorsque Batocera est en français ; anglaise sinon.
- Paramètres globaux d’écran et de GPU, profils et options propres à chaque jeu.
- Sauvegardes séparées des parties solo, sans dupliquer les ROMs.
- Compatibilité Xorg et Wayland ; affichage multi-écran et reconnexion d’une station.

Le lancement repose sur le Gamescope de PartyDeck et sur Wine/les runners de
Batocera. Le dépôt ne distribue ni jeux, ni DLLs de jeux, ni sauvegardes Nucleus.

Ancien profil distinct [Hollow Knight / HKMP](docs/HOLLOW_KNIGHT_HKMP.md) : adaptation
de l'écran, serveur J1 et connexion automatiques après chargement d'une partie,
pseudos et options coop, activation privée d'ESoulLink et GhostHunter déjà installés.

## Installation

La branche `test/l4d2-session-setup` réunit les profils multijoueurs de test,
les bottles Windows mutualisées et le catalogue EmulationStation déplacé vers
`/userdata/system/windows-party-library`.
Fermez les jeux et le configurateur avant installation ou migration.

```bash
(
  fichier=$(mktemp /tmp/windows-party-install.XXXXXX) || exit 1
  trap 'rm -f -- "$fichier"' EXIT
  revision=test/l4d2-session-setup
  curl --http1.1 --retry 5 --retry-all-errors --retry-delay 2 -fsSL \
    "https://raw.githubusercontent.com/Thomson67/partydeck-batocera/$revision/install.sh" \
    -o "$fichier" && PARTYDECK_REVISION="$revision" bash "$fichier"
)
```

Après installation, redémarrez EmulationStation. Le système **Windows Party**
contient le configurateur et les jeux ajoutés. Lors d’une mise à jour,
l’installateur migre les lanceurs et les métadonnées du catalogue existant
vers le nouveau chemin et conserve l’ancien dossier en secours.

Dans **Paramètres → Mettre à jour PartyDeck**, installez la dernière AppImage stable de
[partydeck/partydeck](https://github.com/partydeck/partydeck/releases/latest). PartyDeck Batocera
vérifie son SHA-256 et valide les composants du runtime avant de l’activer. Fermez toute partie
avant la mise à jour. En SSH, utilisez `/userdata/system/windows-party/windows-party mettre-a-jour`.
La commande `mettre-a-jour-batocera` suit la branche utilisée pour installer l’intégration Batocera.

**English:** Use **Settings → Update PartyDeck** to install the latest stable AppImage from
[partydeck/partydeck](https://github.com/partydeck/partydeck/releases/latest). The Batocera integration
checks its SHA-256 and checks that the runtime components start before activating it. Close any
running game before updating. The SSH command is `windows-party mettre-a-jour` from the installation
directory. `mettre-a-jour-batocera` updates the installed branch of the Batocera integration.

Au démarrage de chaque Gamescope, PartyDeck vise une limite de 65 536 fichiers
ouverts. Si le plafond hérité est inférieur, PartyDeck le relève dans le processus
du joueur quand le noyau l’autorise. Les limites effectives figurent dans
`gamescope.log`. Les sessions Most Wanted Together consignent aussi le nombre et
le type de descripteurs ouverts dans le journal principal pour détecter une
éventuelle fuite.

Each Gamescope child targets an open-file limit of 65,536. PartyDeck raises a
lower inherited hard limit in the child if the kernel permits it. The effective
limits appear in `gamescope.log`. Most Wanted Together sessions also record the
number and types of open descriptors in the main session log to help detect leaks.

Le correctif de fuite des buffers de curseur Xwayland s’applique à tous les jeux
sur les versions compatibles de Gamescope et wlroots. Sous Xorg, si Gamescope
recrée son affichage en boucle au démarrage, PartyDeck relance une fois
l’instance du joueur concerné.

The Xwayland cursor buffer leak fix applies to all games on compatible Gamescope
and wlroots builds. On Xorg, if Gamescope repeatedly recreates its display at
startup, PartyDeck restarts the affected player's instance once.

## Utilisation

La branche de test propose l'hébergement et la connexion automatiques pour
SM64CoopDX et Left 4 Dead 2, ainsi qu'un compagnon SDK privé pour le LAN de
Borderlands 2. Le joueur hôte et le port sont configurables ; les profils
peuvent revenir au mode manuel. Voir les prérequis, les limites et la procédure
de test dans [Connexions automatiques](docs/AUTOMATIC_SESSIONS.md).

**English:** Test profiles support automatic SM64CoopDX/L4D2 sessions and a
private SDK LAN companion for Borderlands 2, with selectable host/port and
manual fallback. Live Batocera validation is required; see the linked guide.

```bash
/userdata/system/windows-party/windows-party verifier
/userdata/system/windows-party/windows-party configurer
/userdata/system/windows-party/windows-party ajouter \
  "/userdata/roms/windows/Mon jeu.wsquashfs" 2 horizontal auto
```

### CelesteNet en LAN

Préparez la version Windows de Celeste avec **Everest** et le **client
CelesteNet**. Lancez d’abord le jeu en solo pour vérifier que le mod apparaît.
Dans Windows Party, ouvrez **Session → Profil du jeu → Celeste / CelesteNet**
ou sélectionnez Celeste dans **Ajouter → Depuis le catalogue**, puis choisissez
de deux à quatre joueurs. Le premier lancement télécharge le
serveur officiel et, si nécessaire, le runtime .NET Linux. Les lancements
suivants réutilisent ces fichiers.

PartyDeck lance le serveur dans un réseau privé partagé. En multijoueur, la
connexion automatique via la console debug d’Everest et la musique sur J1
uniquement sont activées par défaut. Les autres joueurs gardent leurs
bruitages. L’onglet **Options** permet de modifier ces choix, de régler la
langue et d’ignorer les mises à jour de mods au démarrage. En connexion
manuelle, sélectionnez **Se connecter localement** dans les options CelesteNet
sur chaque joueur, puis choisissez le même chapitre.
L’onglet **Joueurs** permet de choisir un nom CelesteNet et un skin par joueur.
Les skins détectés proviennent des mods installés dans `Mods` et déclarés
compatibles avec Skin Mod Helper Plus. Pour un jeu `.wsquashfs`, lancez
d’abord une session multijoueur, puis rouvrez le configurateur pour afficher
les choix.
Le journal du serveur se trouve dans `runtime/<jeu>/celestenet/server.log`.

**English:** PartyDeck starts a server in a shared private network.
Automatic connection via Everest’s debug console and **Music on player 1
only** are enabled by default in multiplayer. Other players keep their sound
effects. Use **Options** to change these settings, set the game language, or
skip mod updates at startup. For a manual connection, select **Connect
Locally** in CelesteNet on each player and choose the same chapter.
Use the **Players** tab to set each player’s CelesteNet name and choose an
installed Skin Mod Helper Plus player skin. For a `.wsquashfs` game, start one
multiplayer session and then reopen the configurator to display the choices.

Pour les variantes d’affichage, conservez les DLL 16:9 à côté de
`Celeste.exe`. Dans chaque dossier de variante, placez la paire
`Celeste.dll` et `MMHOOK_Celeste.dll` produite en installant la même
version d’Everest sur une copie patchée, ainsi que `normal.sha256` contenant
l’empreinte SHA-256 du `Celeste.dll` 16:9 à la racine du jeu.

| Vue par joueur | Dossier de variante |
| --- | --- |
| 32:9, 1920 × 540 en split horizontal Full HD | `PartyDeck-32x9` |
| 8:9, 960 × 1080 en split vertical Full HD | `PartyDeck-8x9` |

PartyDeck choisit selon le ratio de chaque vue multijoueur. Les autres vues
utilisent les DLL standard, notamment le 2×2 sur un écran 16:9.

**English:** Keep the 16:9 DLLs beside `Celeste.exe`. Use `PartyDeck-32x9`
or `PartyDeck-8x9` for each matching DLL pair, built with the same Everest
version. In each folder put a `normal.sha256` with the SHA-256 of the root
16:9 `Celeste.dll`. PartyDeck selects the variant by each player's viewport.

La bibliothèque affiche uniquement les jeux ajoutés ; une nouvelle installation
commence avec une liste vide. **Inser / Select → Ajouter** propose deux choix :
**Depuis le catalogue** pour appliquer un profil prédéfini, ou **Manuellement**
pour choisir un jeu avec un profil standard vierge. Enregistrez ensuite pour
créer son entrée Windows Party. Les jeux déjà ajoutés restent conservés.

L’interface utilise tout le format de l’écran. Les noms de jeux disposent d’une
police plus petite et de deux lignes ; la jaquette du jeu sélectionné apparaît
en haut de la colonne gauche, au-dessus de la liste, à partir des images déjà scrapées dans Batocera (`gamelist.xml`,
boxart/box2d ou image/thumbnail). Les proportions sont conservées, sans modifier
les métadonnées. En descendant à la manette, l’ordre est jeux → Paramètres →
Stockage, comme à l’écran. **Start / Options** lance directement le jeu
sélectionné (**F5** au clavier). **Select / Share / Create** ouvre le menu
d’ajout. Le raccourci **HK + Start** reste réservé à la fermeture.

**English:** A fresh personal library is empty. Insert/Select → Add offers
**From the catalogue** (predefined profile) or **Manually** (blank standard
profile). Save to create the Windows Party entry; existing entries are kept.
The layout fills the screen, long titles use smaller type/two lines, and the
selected game’s existing Batocera cover is displayed above the list at upper left.
The title banner begins above the settings pane to its right. Navigation
follows games → Settings → Storage. Start/Options launches the selected game
(F5 on keyboard); Select/Share/Create opens Add. HK+Start still exits.
Les sources restent dans `/userdata/roms/windows` ; les entrées Windows Party
sont de petits lanceurs. Les médias de scraping du jeu original sont réutilisés.
Le runner peut être choisi dans les options ES de Windows Party ; Auto reprend
celui du jeu Windows d’origine.
L’option **Activer HIDRAW**, également disponible par jeu, propose Auto / Activé /
Désactivé. Auto hérite du réglage Windows d’origine. Chaque instance conserve
uniquement l’accès aux manettes qui lui sont attribuées.
**MangoHud** dispose du même choix Auto / Activé / Désactivé. Auto conserve le
réglage Windows/toolbox ; un choix explicite s’applique au jeu de chaque joueur.
Le runtime MangoHud de la toolbox est réutilisé s’il est installé ; sans lui,
l’activation Vulkan dépend des couches MangoHud déjà disponibles sur Batocera.
**Profil MangoHud** propose **Standard** (défaut en activation explicite),
**Minimal** (FPS) et **Détaillé** (CPU/GPU, températures, RAM/VRAM et frametimes).
Les couches Vulkan 32/64 bits de la toolbox sont déclarées dans des manifestes
propres à chaque joueur, également exposés au runtime UMU. Auto sans réglage
de profil conserve le fonctionnement Windows/toolbox existant.

Dans Most Wanted, **LB + RB** (PlayStation : **L1 + R1**) efface le texte initial **NOM / NAME** du champ actif,
saisit **J1**, **J2**, **J3** ou **J4** selon l’instance, puis valide avec **Entrée**.
À utiliser dans le champ de nom de sauvegarde ou de serveur. Une seule séquence
est envoyée jusqu’au relâchement ; ce raccourci est désactivable dans le profil
Most Wanted. Validation dans le jeu encore à tester.

**Paramètres**, en bas de la bibliothèque, propose le choix global de l’écran et
du GPU. Le GPU du jeu sur Automatique hérite de ce choix. Un écran indisponible
entraîne un repli sur un écran actif ; la préférence reste conservée. Le
branchement/débranchement d’une station entraîne un replacement des fenêtres.
Les sorties du système ne sont pas activées/désactivées par Windows Party.
Voir [les paramètres d’affichage](docs/GLOBAL_DISPLAY_GPU.md).

**Stockage** permet de consulter l’occupation et d’entretenir les caches et les
journaux. Les sauvegardes et les réglages ne sont pas soumis à un quota.
Dans **Jeux par taille**, sélectionnez un jeu pour nettoyer ses données Windows
Party. **Wine-bottles uniquement** conserve ses sauvegardes externalisées.
**Wine-bottles + sauvegardes** les supprime aussi. Les deux choix effacent les
sauvegardes encore stockées dans les préfixes. Le jeu d’origine et son profil
Windows Party sont conservés.

Les contrôles virtuels clavier/souris de la Wine Toolbox installée sont
réutilisés lorsqu’ils sont activés : HK+Select pour le clavier, HK+L3 pour la
souris. HK+Start reste la sortie du jeu. Les profils sont isolés par joueur.

## Profils de jeux

- **Ship of Harkinian / Anchor** : réseau, joueurs, graphismes et volumes ;
  musique limitée à J1 si souhaité.
- **Borderlands 2** : affichage adapté, préréglages graphiques, VSync, PhysX et
  noms des joueurs.
- **SM64CoopDX** : graphismes, caméra, langue, noms et volumes.
- **Left 4 Dead 2 / Goldberg** : identités distinctes et persistantes, contrôles,
  langue et affichage. Les fichiers de langue doivent être présents dans le jeu.
- **Most Wanted 2005** : courses LAN, campagne Together et adaptation des mods déjà présents.
- **Need for Speed Underground 2** : profil LAN privé pour 2 à 4 joueurs.
- **Standard** : lancement multiple et placement, sans options propres à un
  autre jeu. La compatibilité multi-instance dépend du jeu.

### Most Wanted 2005 – LAN + Together

Dans le profil **Most Wanted 2005 · LAN + Together**, sélectionnez **Joueurs → 1**
dans **Session** pour jouer en solo en plein écran avec la bouteille et les
sauvegardes de J1. PartyDeck prépare Together et le LAN privé pour les sessions
de 2 à 4 joueurs. Pour ces sessions, utilisez le jeu PC en version 1.3 et gardez
`server.cfg` et `server.dll` à côté de `speed.exe`. Chaque instance reçoit une IP
privée et utilise le port LAN `9900`. Ce réseau est isolé du réseau extérieur.

- **Courses LAN**. Dans le menu **LAN** du jeu, un joueur crée le serveur et le salon.
  Les autres joueurs rejoignent le serveur, puis le salon.
- **Campagne Together**. Dans le menu **Together** du jeu, J1 démarre l’hôte et
  les autres joueurs se connectent. Chacun crée ou charge sa carrière.
  Pour jouer le prologue ensemble, créez une nouvelle carrière sur chaque écran.

**Session** regroupe les réglages d’écran partagé. **Courses LAN** permet de
régler la fréquence du serveur et d’activer l’hébergement et la jonction
automatiques. En choisissant **LAN** dans le jeu, J1 crée le serveur, J2 attend
que celui de J1 soit le seul ouvert, puis le jeu reçoit les noms J1 et J2.
Le choix du salon et de la voiture reste manuel. **Campagne Together** contient les réglages
du mod et du prologue. **Options** regroupe le déblocage des contenus, la musique
sur J1 et le raccourci de saisie du nom. Le déblocage s’applique à tous les joueurs
et exige `NFSMWExtraOptions.asi` et `NFSMWExtraOptionsSettings.ini` dans `scripts`.

PartyDeck prépare [Together 1.10.7](https://github.com/StCost/nfs-most-wanted-together/releases/tag/v1.10.7)
et Ultimate ASI Loader au premier lancement multijoueur. Il réutilise le mod et le chargeur
`dinput8.dll` fournis par le jeu lorsqu’ils sont présents.

Avec Widescreen Fix ou FusionFix installé, PartyDeck règle la résolution au
lancement sur la zone réservée à chaque joueur, dès la première création de
sa bouteille. Sur un écran 1920 × 1080, le partage vertical donne 960 × 1080
par joueur. Le mode correspondant doit être disponible sur l’écran virtuel
pour les versions récentes du correctif.

Le mécanisme `partydeck_private_lan.PrivateLAN` est commun et réutilisable.
L’activation est explicitement autorisée par profil dans `PRIVATE_LAN_PROFILES`.
L’autovérification réseau peut être lancée indépendamment d’un jeu :

```bash
python3 /userdata/system/windows-party/partydeck_private_lan.py verifier 2
```

### Need for Speed Underground 2

Sélectionnez **Underground 2 · LAN privé** dans le catalogue, puis associez
votre jeu Windows (`.wine`, `.pc` ou `.wsquashfs`). Le jeu doit avoir
`speed2.exe`, `server.cfg` et `server.dll` dans le dossier de l’exécutable.
À partir de deux joueurs, PartyDeck prépare une adresse privée par instance
et un port commun. Dans le menu **LAN** du jeu, un joueur crée le serveur.
Les autres rejoignent ce serveur, puis l’un des joueurs crée le salon de course.
Sur Batocera, PartyDeck utilise `iptables` dans le LAN privé pour corriger
l’adresse de course des invités quand l’hôte du serveur crée aussi le salon.
En LAN privé, les réglages de l’onglet **Réseau** s’appliquent à tous les joueurs.
**Afficher tous les types de courses** élargit la liste aux courses publiques
qui n’ont pas encore commencé. **Rafraîchir automatiquement la liste des salons**
actualise la liste toutes les trois secondes pendant sa consultation.
**Rejoindre automatiquement le serveur LAN** se déclenche quand un seul serveur
de la session apparaît et saisit le nom du joueur (`J1` à `J4`).
**Rejoindre le salon avec la voiture choisie** utilise la voiture active quand
un seul salon est visible. Avec plusieurs serveurs ou salons, le joueur choisit.
Ces automatismes utilisent le chargeur ASI et l’exécutable PC 1.2 compatible.
**LB + RB / L1 + R1** saisit le nom du joueur et le valide.

## Dossiers et migration

| Emplacement | Contenu |
| --- | --- |
| `/userdata/system/windows-party/` | Programme et dépendances |
| `profiles/` | Profils de jeux |
| `templates/` | Configurations communes SoH et SM64CoopDX |
| `desktop.json`, `storage.json` | Réglages globaux |
| `runtime/<jeu>/j1…j4/` | Données de travail privées des joueurs |
| `logs/` | Journaux |
| `releases/`, `assets/` | Binaires et ressources graphiques |
| `archive/legacy/` | Anciens essais conservés lors de la migration |
| `/userdata/system/windows-party-library/` | Lanceurs et métadonnées ES |
| `/userdata/saves/windows-party/` | Sauvegardes externalisées par joueur et liens des anciennes installations |
| `/userdata/system/wine-bottles/windows-party/` | Bottles techniques privées, bases Windows et objets communs |

Lors de la mise à jour, le catalogue précédemment stocké dans
`/userdata/roms/windows-party/` est repris dans le nouvel emplacement.
L’ancien dossier est conservé pour permettre un retour à la version précédente.

**Test de mutualisation Windows :** [fonctionnement, migration et validation](docs/SHARED_BOTTLES.fr.md). Les données utilisateur encore internes aux préfixes sont conservées individuellement. Le bilan Stockage distingue maintenant les bottles des sauvegardes.

**English:** Technical bottles move to `system/wine-bottles/windows-party`; identical Windows files use shared read-only layers with private writes. Externalized saves remain in `saves/windows-party`. Internal saves and registry data remain private and preserved. See the test notes above.

L’ancienne installation est déplacée vers le nouveau dossier. Les profils,
paramètres, sauvegardes et fichiers utilisateur sont conservés. Les lanceurs
reconnus sont réécrits vers la commande `windows-party`. Les essais exploratoires
et leurs lanceurs identifiables sont archivés, jamais traités comme du cache.

Quelques liens de compatibilité, dont l’ancien chemin d’installation et
`party → runtime`, restent nécessaires aux chemins absolus déjà enregistrés
dans les préfixes Wine. Les nouveaux lanceurs utilisent uniquement le chemin
canonique. Les scripts personnalisés ne sont pas réécrits arbitrairement.

## Journaux et UMU

Le journal principal de chaque lancement est créé dans
`/userdata/system/windows-party/logs/partydeck-<date>-<identifiant>`.
PartyDeck vérifie chaque compositeur Gamescope avant de lancer Wine. Si
la chaîne d’affichage Vulkan est recréée en boucle, seul le compositeur du
joueur concerné est relancé une fois. Les journaux Gamescope se trouvent
dans `runtime/<jeu>/jN/logs/gamescope.log`.
En écran partagé, PartyDeck vérifie aussi le placement des fenêtres pendant
la partie. Une fenêtre recréée ou recentrée revient dans la zone de son joueur.
Les journaux UMU sont séparés par joueur dans
`runtime/<jeu>/jN/umu-logs/runner-*.log` ; les journaux Proton, lorsqu’activés,
sont dans le dossier voisin `proton-logs/`.

Le LAN privé est hors ligne : le runtime UMU/Steam nécessaire doit déjà être
installé. L’absence de route par défaut permet à UMU 1.4.4 de reconnaître ce
mode hors ligne. Le vérificateur du LAN contrôle aussi ce comportement avant
les échanges UDP entre joueurs.

**English:** Main launch logs are in `logs/partydeck-*`, per-player UMU logs in
`runtime/<game>/jN/umu-logs/runner-*.log`, and enabled Proton logs in the adjacent
`proton-logs/`. Private LAN is offline, so required UMU/Steam runtimes must be
installed beforehand. Having no default route lets UMU 1.4.4 detect offline mode;
the private LAN verifier checks this before its same-port UDP exchanges.

## Développement

Les vérifications automatisées se trouvent dans `tests/` : ces tests de
régression font partie du développement, pas des menus installés. Elles
couvrent les profils, les langues, l’isolation des fichiers, la sélection des
écrans, la fermeture des sessions et la migration. La création des espaces
réseau est bloquée dans l’environnement de développement ; la vérification
réelle du noyau s’effectue sur Batocera avec la commande réseau ci-dessus.

## English

Windows Party runs one to four Windows game instances on a single Batocera PC.
It supports `.wine`, `.pc` and `.wsquashfs`, controller-first configuration,
a virtual keyboard, per-game adapters, separate player saves and shared-screen
window placement on Xorg/Wayland. Game ROMs and scraped media are reused.
ES system and per-game options include **Enable HIDRAW** (Auto / Enabled /
Disabled). Auto inherits the original Windows game's setting. Each instance
retains access only to its assigned controllers.
**MangoHud** has the same Auto / Enabled / Disabled choices. Auto retains the
Windows/toolbox setting; explicit choices apply to each player's game. The
installed UWT MangoHud runtime is reused. Without it, Vulkan support depends
on the MangoHud layers available in Batocera.
**MangoHud profile** offers **Standard** (default when explicitly enabled),
**Minimal** (FPS) and **Detailed** (CPU/GPU, temperatures, RAM/VRAM, frametimes).
Toolbox 32/64-bit Vulkan layers use player-local manifests also exposed to UMU.
Auto with no profile selection retains the existing Windows/toolbox behavior.

For Most Wanted only, **LB + RB** (**L1 + R1** on PlayStation) clears the initial
**NOM / NAME** text from the active name field, types **J1**, **J2**, **J3** or **J4** for that instance, then sends
**Enter**. Use it with the save/server name field active. One sequence is sent
per chord press; the shortcut can be disabled in the profile.
Actual confirmation inside the game still needs testing.

Install with the command above. The canonical entry point is
`/userdata/system/windows-party/windows-party`. Open **Configure Windows Party**
from ES. **Settings** below the library selects the global display/GPU; per-game
Automatic inherits the global GPU. Output disconnects fall back to an active
screen while retaining the preference. Existing running windows are repositioned
when output geometry changes. Internal game resolution changes on the next launch.

In the **Most Wanted 2005 · LAN + Together** profile, select **Players → 1**
under **Session** to play solo in fullscreen with player 1's bottle and saves.
PartyDeck prepares Together and the private LAN for sessions with 2 to 4 players.
These sessions require PC version 1.3 with `server.cfg` and `server.dll` next to
`speed.exe`. Each instance gets a private IP and uses LAN port `9900`.

- In the game's **LAN** menu, one player creates the server and lobby. The
  others join the server, then the lobby.
- In the game's **Together** menu, P1 starts the host and the other players
  connect. Each player creates or loads a career. Start a new career on each
  screen to play the prologue together.

**Session** contains the split-screen settings. **LAN races** contains the
server throttle and optional automatic hosting and joining. On selecting **LAN**
in the game, P1 creates the server and P2 waits for P1 to be the only host.
PartyDeck enters both player names. Players still choose the lobby and car.
**Together campaign** contains the mod and prologue settings.
**Options** contains content unlocking, music on player 1 and the name shortcut.
Unlocking applies to all players and requires `NFSMWExtraOptions.asi` and
`NFSMWExtraOptionsSettings.ini` in `scripts`.

PartyDeck prepares [Together 1.10.7](https://github.com/StCost/nfs-most-wanted-together/releases/tag/v1.10.7)
and Ultimate ASI Loader on the first multiplayer launch and reuses an existing Together
installation or `dinput8.dll` loader supplied with the game.

With Widescreen Fix or FusionFix installed, PartyDeck sets the game resolution
to each player's region at launch, including in a new bottle. With a 1920 × 1080
display, vertical split allocates 960 × 1080 to each player. Recent versions of
the fix require the corresponding mode to be available on the virtual display.

For **Need for Speed Underground 2**, link your Windows game (`.wine`, `.pc`
or `.wsquashfs`) to **Underground 2 · private LAN** in the catalogue. Keep
`server.cfg` and `server.dll` next to `speed2.exe`. PartyDeck assigns a private
address to each instance and uses a common port. In the game's **LAN** menu,
one player creates the server and the others join it. Any player can then
create the race lobby. On Batocera, PartyDeck uses `iptables` inside the
private LAN to correct the guest race endpoint when the server host also
creates the lobby. With private LAN enabled, the **Network** settings apply
to all players. **Show all race types** lists public races that haven't started.
**Automatically refresh the race lobby list** updates it every three seconds
while a player browses it. **Automatically join the LAN server** enters the
player's name (`J1` to `J4`) when a single server from the session appears.
**Join the race lobby with the selected car** uses the active car when only one
lobby is visible. Players choose manually when several servers or lobbies are
listed. These automatic actions use the game's ASI loader and compatible 1.2 PC
executable. **LB + RB / L1 + R1** enters and confirms the player's name.

Migration renames the previous installation, preserves profiles/saves, rewrites
recognised generated launchers and archives old exploratory data. Compatibility
links preserve absolute paths inside existing Wine prefixes. Regression tests
remain in the source repository. No game, mod or Nucleus save binaries are
redistributed.

## Désinstaller Windows Party

Dans le configurateur : **Paramètres → Désinstaller Windows Party**. La
confirmation sélectionne Annuler par défaut. Après validation, le nettoyage
retire l’application, les caches, les profils, les lanceurs générés et le
système EmulationStation. Redémarrer EmulationStation après l’opération.

Les sauvegardes `/userdata/saves/windows-party` restent présentes. Les préfixes
privés, identités et anciennes données de jeu qui pourraient contenir une
progression sont déplacés dans `.uninstall-preserved` sous ce dossier, avant
toute suppression. Les parties privées et le travail persistant des joueurs
sont remis en place à la réinstallation ; les autres archives de récupération
restent disponibles. Les anciens programmes et profils ne sont pas restaurés.
Les fichiers personnalisés non reconnus restent en place et sont signalés.

Les jeux Windows sources, les runners partagés et les autres outils Batocera
ne sont pas supprimés. Une session active ou un montage encore présent bloque
la désinstallation. Aucune désinstallation n’est exécutée lors de la mise à jour.

**English:** Settings → Uninstall Windows Party shows a confirmation (Cancel
selected by default), then a responsive progress screen. It removes the app,
caches, profiles, generated launchers and its ES system. Saves are retained;
private prefixes, identities and legacy game data are preserved under
`saves/windows-party/.uninstall-preserved` before deletion. Reinstall restores
persistent player state, not the old application/profiles; other recovery
archives remain available. Unrecognized personal files are retained and
reported. Source games and shared tools remain untouched. Active sessions and
mounts block the operation. Restart EmulationStation afterwards. Updating the
application does not execute an uninstall.
