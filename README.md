# Windows Party pour Batocera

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

## Installation

Sur **Batocera x86_64**, fermez les jeux et le configurateur, puis collez cette
ligne dans un terminal Batocera ou en SSH pour installer la version stable.

```bash
curl -fsSL https://raw.githubusercontent.com/Thomson67/partydeck-batocera/main/install.sh | bash
```

Cette même commande permet de passer d’une branche de test à la branche stable
`main` en conservant la bibliothèque, les profils et les sauvegardes. Les mises
à jour suivantes suivront `main`.

Après installation, redémarrez EmulationStation. Le système **Windows Party**
contient le configurateur et les jeux ajoutés. Lors d’une mise à jour,
l’installateur migre les lanceurs et les métadonnées du catalogue existant
vers le nouveau chemin et conserve l’ancien dossier en secours.

**Paramètres → Mettre à jour PartyDeck** récupère les dernières modifications de
la branche Git utilisée à l’installation. **Mettre à jour le runtime** installe
l’AppImage officielle et vérifie son SHA-256 et ses composants avant activation.
Fermez les jeux avant de lancer une mise à jour.

```bash
/userdata/system/windows-party/windows-party mettre-a-jour-batocera
/userdata/system/windows-party/windows-party mettre-a-jour
```

**English:** Close all games before updating. **Settings → Update PartyDeck** follows
the Git branch used to install the Batocera integration. **Update Runtime** checks
and installs the official PartyDeck AppImage.

Au démarrage de chaque Gamescope, PartyDeck vise une limite de 65 536 fichiers
ouverts. Si le plafond hérité est inférieur, PartyDeck le relève dans le processus
du joueur quand le noyau l’autorise. Les limites effectives figurent dans
`gamescope.log`.

Each Gamescope child targets an open-file limit of 65,536. PartyDeck raises a
lower inherited hard limit in the child if the kernel permits it. The effective
limits appear in `gamescope.log`.

Le correctif de fuite des buffers de curseur Xwayland s’applique à tous les jeux
sur les versions compatibles de Gamescope et wlroots. Sous Xorg, si Gamescope
recrée son affichage en boucle au démarrage, PartyDeck relance une fois
l’instance du joueur concerné.

The Xwayland cursor buffer leak fix applies to all games on compatible Gamescope
and wlroots builds. On Xorg, if Gamescope repeatedly recreates its display at
startup, PartyDeck restarts the affected player's instance once.

## Utilisation

Ouvrez **Configurer Windows Party** dans EmulationStation pour ajouter votre jeu, choisir le nombre de joueurs et régler le partage d’écran.

```bash
/userdata/system/windows-party/windows-party verifier
/userdata/system/windows-party/windows-party configurer
/userdata/system/windows-party/windows-party ajouter \
  "/userdata/roms/windows/Mon jeu.wsquashfs" 2 horizontal auto
```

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

## Jeux du catalogue

- Borderlands GOTY Enhanced et Borderlands 2
- Call of Duty Black Ops et Black Ops II
- Celeste
- Diablo II: Resurrected
- Don’t Starve Together
- Hollow Knight
- Left 4 Dead 2
- Need for Speed Most Wanted (2005) et Underground 2
- Ship of Harkinian (Zelda OoT)
- SM64CoopDX

Pour un jeu absent du catalogue, choisissez le profil **Standard**. La compatibilité avec plusieurs instances dépend du jeu.

[Guides des profils et des connexions automatiques](docs/)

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

La [mutualisation Windows](docs/SHARED_BOTTLES.fr.md) conserve les données des préfixes
par joueur. Le bilan Stockage distingue les bottles des sauvegardes.

**English:** Technical bottles live in `system/wine-bottles/windows-party`. Identical Windows files use shared read-only layers with private writes. Externalized saves live in `saves/windows-party`.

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

Les tests de régression sont disponibles dans le dépôt Git. Les archives de
distribution excluent les tests et les notes de développement.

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

Install with the command above. The canonical entry point is
`/userdata/system/windows-party/windows-party`. Open **Configure Windows Party**
from ES. **Settings** below the library selects the global display/GPU; per-game
Automatic inherits the global GPU. Output disconnects fall back to an active
screen while retaining the preference. Existing running windows are repositioned
when output geometry changes. Internal game resolution changes on the next launch.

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
