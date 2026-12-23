# Connexions automatiques / Automatic sessions

## Utilisation

Les profils existants reçoivent les nouvelles options à leur chargement. Elles
ne s'appliquent que lorsqu'au moins deux joueurs participent. L'hôte est J1 par
défaut ; le profil permet de choisir J2, J3 ou J4 et le port. Un hôte absent de
la session ou un port UDP déjà occupé provoque un refus avant le lancement.

| Profil | Réglage | Fonctionnement |
| --- | --- | --- |
| Borderlands 2 | Joueurs → Connexion automatique à l’hôte (SDK privé) | Faites Continuer sur l’hôte. Les invités ouvrent le navigateur LAN du jeu et sélectionnent le salon de l’hôte. |
| Borderlands GOTY Enhanced | Activée en LAN. En Split, voir Joueurs → Connexion automatique en LAN privé. | Le joueur hôte lance sa campagne. Chaque invité valide son personnage dans son salon. PartyDeck lance sa campagne locale avant la connexion. |
| SM64CoopDX | Options → Héberger et rejoindre automatiquement | L'hôte démarre un serveur avec la sauvegarde choisie dans le profil ; les clients attendent son ouverture de port, puis démarrent en connexion directe. |
| Left 4 Dead 2 | Options → Héberger et rejoindre automatiquement | Avec « Choisir dans le jeu », l'hôte choisit le mode et le type de serveur dans le salon. Une carte sélectionnée dans le mini-lanceur démarre sur l'hôte dans le mode choisi. Les invités démarrent avec J1 en LAN par défaut. En Split, ils attendent la carte. |
| Hollow Knight | Réseau → Héberger et rejoindre automatiquement | Connexion locale via HKMultiplayer. |
| NFS Underground 2 | Réseau → Héberger sur J1 et rejoindre automatiquement | Les sept options sont activées par défaut. Seul J1 ouvre **Réseau local**. Les invités attendent au menu principal. Une fois connectés, chacun choisit sa voiture. J1 crée la course. Les invités ouvrent la liste des salons et rejoignent le seul salon visible. À cinq ou six, choisissez **URL**. |
| Most Wanted 2005 · Courses LAN | Courses LAN → Hébergement sur J1 et connexion auto de tous | Activé par défaut. À 2–4, J1 choisit **Courses LAN** dans PartyDeck. Ouvrez **LAN** sur chaque écran. J1 crée le serveur. Chaque invité le rejoint si J1 est le seul hôte. PartyDeck saisit les noms, même sur le second PC. J1 crée la course et les invités choisissent le salon et leur voiture. |
| Most Wanted 2005 · Campagne Together | Options → Mode multijoueur → Campagne Together | À 2–8, J1 héberge automatiquement. Chaque joueur lance sa carrière. Le réglage de connexion des courses LAN est indépendant. |

Dans **Most Wanted**, J1 peut garder **Choisir au lancement** ou fixer le mode
dans **Options → Mode multijoueur**. Le PC invité suit le choix de J1.
Pour changer de mode, quittez le jeu sur chaque PC et relancez-le depuis PartyDeck.
Le mod Together reste désactivé en course LAN pour éviter les voitures en double.

Pour SM64CoopDX, la sauvegarde 1 reprend la valeur initiale du modèle commun.
Le choix 1–4 est explicite dans le profil. Les sauvegardes des clients restent
individuelles ; le fichier de l'hôte n'est pas copié sur leurs profils.

En LAN automatique, Left 4 Dead 2 ouvre un écran de préparation à la manette
avant de lancer les joueurs. Les modes Campagne, Mutation, Réalisme, Versus,
Versus Réalisme, Survie, Survie versus et Collecte proposent une campagne ou
une sélection de cartes compatibles. La difficulté est réglable en Campagne
et Réalisme. Les choix s'appliquent à la session en cours. « Choisir dans le
jeu » ouvre le salon pour les cartes et variantes supplémentaires.

## Borderlands 2 : SDK privé

En partage horizontal à deux, chaque instance reçoit la taille de sa fenêtre dès le premier lancement.
Sur un écran 1920×1080, cela donne 1920×540 par joueur. Si le jeu doit créer son fichier
`WillowEngine.ini`, PartyDeck lui présente une copie privée de `DefaultEngine.ini` à cette taille.
Le choix du préréglage du HUD et la connexion manuelle restent indépendants de la résolution.

En multijoueur, une instance par PC lit en arrière-plan les petits fichiers de configuration des DLC
et leurs paquets de démarrage pendant que Wine se lance. Cette lecture anticipée est expérimentale.
Elle s’arrête après 16 Mio ou environ six secondes. Le jeu reste responsable de détecter les contenus
installés. Le gain éventuel dépend du stockage et de l’état du cache.

Avec la connexion automatique, le SDK demande au jeu de charger les paquets DLC de façon
synchrone pendant la première recherche à l’écran titre. L’image peut rester fixe quelques
secondes. Le jeu termine lui-même ses vérifications et retrouve son réglage habituel avant
le menu. Le solo et la connexion manuelle conservent le chargement habituel.

Dans le dossier `runtime/<identifiant du jeu>/jN/logs`, `bl2-dlc.log` indique le volume lu par cette
instance. Quand le SDK est actif, `bl2-startup.log` indique les étapes observées depuis son chargement
et, si disponible, la résolution au premier menu. Les temps sont relatifs à chaque instance.
Une étape peut avoir commencé avant le chargement du SDK. L’écart entre deux lignes peut aussi
inclure d’autres tâches du jeu. Pour chronométrer la recherche, soustrayez le temps de
`DoDlcEnumeration` à celui de `DownloadPatcherFiles` dans le même journal.

Le premier lancement multijoueur avec cette option télécharge le SDK officiel
Willow2 v3.8 (environ 13 Mo compressés). Le SHA-256 est fixé dans le module ;
une archive différente est refusée. Le téléchargement est conservé dans
`/userdata/system/windows-party/dependencies/willow2-sdk-v3.8.zip`.

Le compagnon active Réseau local sur l’hôte et les invités. L’hôte choisit son personnage et continue sa partie.
En LAN sur deux PC, PartyDeck ajoute `-multihome=192.168.247.11` au lancement de J1 pour que le salon
annonce son adresse privée aux invités locaux et distants. Ce réglage s’applique aussi en jonction manuelle.
Si votre lanceur définit déjà `-multihome`, son choix est conservé. En cas de blocage sur « Connexion en cours »,
vérifiez que cette option ne désigne pas une autre adresse.
Le port par défaut est 7777. PartyDeck attend qu’un processus de l’hôte ouvre le port avant
d’ouvrir le navigateur LAN des invités. Un nom d’hôte renseigné dans **Joueurs** reste
prioritaire. En écran partagé sur un PC, si le champ est vide, PartyDeck utilise le nom que
le jeu donne à l’hôte pour cette session. Si ce nom est indisponible ou en LAN sur deux PC,
le nom par défaut reste `j1` pour J1. Le jeu ne rejoint automatiquement qu’un seul salon
compatible portant le nom attendu. En cas d’absence ou de doublon, choisissez le salon
manuellement. Le compagnon ne modifie aucun personnage ni
aucune sauvegarde. La sélection du personnage client reste à vérifier en jeu.
Dans **Joueurs → Langue du jeu**, choisissez une langue installée pour toutes les instances,
en mode manuel ou automatique. **Conserver** utilise la langue habituelle du jeu.

Une DLL `ddraw.dll` différente ou un SDK incompatible déjà présent est conservé.
Dans ce cas, un message dans le journal explique que le LAN reste manuel.
Notre option ne remplace pas les DLL d'autres mods. Le mode manuel ou un
lancement à un seul joueur désactive le compagnon de cette copie privée.

Chaque client lance une seule connexion automatique par lancement, après le signal de disponibilité de l’hôte.
Si le jeu signale un échec, le joueur peut réessayer depuis le menu Réseau local. Une sortie volontaire après connexion
ne force pas le joueur à revenir dans la partie. Un nouvel identifiant de
session empêche de reprendre un ancien signal de disponibilité.

## Borderlands GOTY Enhanced

Le profil reconnaît l’édition Enhanced et son exécutable
`Binaries/Win64/BorderlandsGOTY.exe`. En LAN, J1 héberge automatiquement.
En Split, activez **Connexion automatique en LAN privé** et choisissez un participant de J1 à J4 dans **Joueurs → Joueur hôte**. L’hôte lance sa campagne hors ligne. PartyDeck ouvre le salon des invités sur leur écran.
Choisissez ou créez un personnage dans chaque salon invité. PartyDeck lance la campagne
locale après la validation du choix. Si vous êtes revenu au salon avec votre choix affiché,
vous pouvez aussi sélectionner **Jouer** à la manette.
Le SDK prépare la carte de l’hôte en mode écoute. Quand son port UDP est ouvert et son personnage
contrôlable, chaque invité rejoint l’hôte par la commande `open` une fois que son personnage
est jouable et que le gestionnaire de sauvegardes a confirmé son profil. Tant que le profil
est en attente, l’invité peut continuer à jouer dans sa campagne locale.
Si l’hôte revient au menu et lance une autre partie, les invités se reconnectent avec
leur personnage. Si le jeu a vidé le profil en mémoire, l’invité retrouve le salon pour choisir son personnage.
[Goldberg](https://github.com/Detanup01/gbe_fork/releases/tag/release-2026_09_27) reste en mode hors ligne.

L’onglet **Joueurs** permet de nommer chaque identité Goldberg et de choisir la langue commune à tous les joueurs. **Conserver** réutilise la
langue de la configuration Steam du jeu lorsqu’elle est disponible.
Les options de l’onglet **Image** s’appliquent uniquement aux écrans partagés. Avec un joueur en plein écran sur le premier PC et deux sur le second, seul le second utilise les réglages de HUD, de champ de vision, de qualité graphique et de VSync de PartyDeck. Le premier conserve ceux du jeu. Le champ de vision en écran partagé est réglable de 60° à 120°.
En partage vertical à deux sur un écran 1920 × 1080, PartyDeck demande 960 × 1080 par joueur. Avec l’exécutable ultralarge WSGF reconnu, PartyDeck corrige le rendu dans la copie privée de chaque joueur et démarre en fenêtre sans bordure. Le menu Vidéo mémorise ensuite le mode choisi par chaque joueur. Le jeu gère le réticule, le guidon et la lunette dans tous les modes de partage.
En partage vertical à deux, **Automatique** règle le champ de vision à 100° et augmente celui de l’arme de 20 % hors visée, pour chaque joueur. En partage horizontal à deux, le champ de vision automatique est de 75° et l’arme garde son cadrage d’origine. En mode automatique, le curseur du menu Vidéo permet ensuite de régler le champ de vision pour la session en cours. Les deux options sont indépendantes. Pour l’arme, les valeurs manuelles ajoutent de 5° à 30°.
Dans **Image → Taille du HUD en jeu**, le mode automatique utilise 125 % en portrait et 100 % ailleurs.
Les valeurs de 100 % à 150 % règlent la taille du HUD d’origine en partie. En portrait, la vie est ancrée à gauche, les munitions à droite et la mini-carte en haut à droite.
Pour réduire les ralentissements en coopération, PartyDeck désactive le chat vocal du jeu
et applique la même limite de 60 images par seconde à chaque joueur.

## Lanceurs et attentes

Les EXE reconnus sont `Borderlands2.exe`, `BorderlandsGOTY.exe`, `sm64coopdx.exe`
et `left4dead2.exe`.
Le module traite la commande native ou un batch d'entrée référencé par cette
commande ; il adapte uniquement les lignes qui lancent effectivement l'EXE.
Les scripts imbriqués et les commandes shell complexes non reconnues restent
manuels. Les options réseau préexistantes sont signalées comme un conflit :
sélectionnez le mode manuel pour conserver ce lancement personnalisé.

Les batchs ne sont modifiés que dans la vue privée. Leur état précédent est
restauré au changement de mode et avant de réappliquer des arguments, sauf si
le fichier a été modifié entre-temps. Les arguments ne s'accumulent pas.

SM64CoopDX attend jusqu'à 120 secondes l'hôte. Un batch
peut alors démarrer sans la commande de connexion ; une commande directe
conserve son argument de connexion, annulable dans le jeu. La vérification
de port SM64 est une vérification d'ouverture, pas une preuve de handshake
complet. Pour Left 4 Dead 2 en LAN, chaque invité lance le jeu avec `+connect` dès que
les PC sont associés et que J1 a validé le lancement. Si le serveur tarde à
répondre ou si J1 choisit la carte dans le jeu, les tentatives peuvent expirer.
Sur le PC invité, choisissez alors **Options → Démarrage des invités LAN →
Attendre la carte**. Comme en Split, PartyDeck attend la réponse A2S_INFO
du jeu 550 sur une carte jouable avant de lancer les invités. Passé 120 secondes
sans réponse, le jeu s’ouvre au menu. Ce choix est propre à chaque PC.

## Journaux de session

Les journaux de session sont dans `/userdata/system/windows-party/logs`.
Les plans de lancement sont dans `runtime/<jeu>/jN/autoconnect-launch.json`.

## Sources consultées

Consultation du 21 novembre 2026, sans redistribuer les handlers Nucleus :

- Nucleus Borderlands 2, handler v13, `YztSFvxEtWgjuGwTT` :
  https://hub.splitscreen.me/handler/YztSFvxEtWgjuGwTT
  Le texte du handler demande LAN puis Find Games manuellement.
- Nucleus Left 4 Dead 2, handler v17, `wFsXDjoAkHpL4XZm8` :
  https://hub.splitscreen.me/handler/wFsXDjoAkHpL4XZm8
  Ses réglages Source incluent `sv_lan 1` et `sv_allow_lobby_connect_only 0`.
- Nucleus Most Wanted, handler v10, `nBgGXtk5pTq9Taq2F` :
  https://hub.splitscreen.me/handler/nBgGXtk5pTq9Taq2F
- SM64CoopDX, sources des arguments et du démarrage réseau :
  https://github.com/coop-deluxe/sm64coopdx/blob/main/src/pc/cliopts.c
  https://github.com/coop-deluxe/sm64coopdx/blob/main/src/pc/pc_main.c
- Willow2 SDK v3.8 et API de mods :
  https://github.com/bl-sdk/willow2-mod-manager/releases/tag/v3.8
- Exemple de transition LAN via SDK, consulté comme référence d'API :
  https://github.com/PyrexBLJ/blsdk-mods/blob/main/AllMyHomiesHateSHiFT/__init__.py
  Notre compagnon est distinct et n'embarque pas ce mod ancien.

## English

Existing profiles default to automatic mode for multiplayer sessions. Single
player sessions leave automation disabled. The host defaults to P1, and can
be selected in each profile together with the UDP port.

Borderlands 2 enables the pinned, checksum-verified Willow2 SDK v3.8 in
each player's private overlay and requests LAN mode at the main menu. The host selects
a character and continues the game. Guests wait for the host to own the configured UDP port,
then open the native LAN browser. A host name set under **Players** takes priority.
In split screen on one PC, a blank name uses the host's in-game name for this session.
If that name is unavailable or the session spans two PCs, the default remains `j1` for P1.
Only a unique, compatible match is selected. If there is no match or the name is ambiguous,
select the lobby manually. If the game reports a failure, the player can retry from the LAN menu.
Existing incompatible loaders/SDK files are preserved, with
manual LAN fallback. The host chooses their character before starting the game.
In two-PC LAN sessions, PartyDeck adds `-multihome=192.168.247.11` to P1’s launch command so the
lobby advertises its private address to local and remote guests. This also applies to manual joins.
An existing `-multihome` argument takes precedence. If guests get stuck connecting, check that it
points to the correct address.
Under **Players → Game language**, select an installed language for all instances in manual or automatic mode. **Keep current** uses the game’s usual language.

With auto-join enabled, the SDK asks the game to load DLC packages synchronously during
the first title-screen check. The image may pause for several seconds. The game runs its
own checks and returns to its usual loading mode before the menu. Solo and manual sessions
keep their usual loading behavior. To time the check, subtract the `DoDlcEnumeration` timestamp
from `DownloadPatcherFiles` in the same player's `logs/bl2-startup.log`.

In Borderlands GOTY Enhanced, P1 automatically hosts LAN sessions. In Split, enable **Auto-join on a private LAN** and choose a participant under **Players → Host player**.
The selected host starts the offline campaign. PartyDeck opens the lobby on each guest screen.
Each guest selects or creates a character in that lobby. PartyDeck starts the local campaign
after confirmation. If the lobby still shows the chosen character, select **Play** on that controller.
Once the host is ready and listening on UDP, each guest joins with `open` when their own
character is playable and the save manager has confirmed the character profile. Guests can
continue playing locally while waiting for their profile. Player names and the game language
can be configured under **Players**. The **Graphics** tab applies only to shared screens. With one player on the first PC and two on the second, only the second PC uses the PartyDeck HUD, field of view, graphics quality and VSync settings. The first uses the game's own settings. The split-screen field of view ranges from 60° to 120°. For two-player vertical split on a 1920 × 1080 screen, PartyDeck requests 960 × 1080 per player. With the recognized WSGF ultrawide executable, PartyDeck corrects the viewport in each player’s private copy and starts in borderless mode. The Video menu then remembers each player’s choice. The game handles the crosshair, iron sights and scope in every layout.
In two-player vertical split, **Automatic** sets the field of view to 100° and increases the hip-fire weapon field of view by 20% for each player. In two-player horizontal split, **Automatic** sets the field of view to 75° and keeps the original weapon framing. In Automatic mode, the in-game Video slider can then change the field of view for the current session. The two options are independent. Manual weapon offsets add 5° to 30°.
**In-game HUD size** defaults to 125% in portrait and 100% elsewhere. Choose 100% to 150%
to adjust the stock gameplay HUD, with portrait anchors for health on the left, ammunition on the right and the minimap in the upper right.
When the host returns to the menu and starts another game, guests reconnect with their
character. If the game has cleared the cached profile, the guest can select a character in the lobby.
To reduce co-op lag, PartyDeck disables in-game voice chat and sets the same 60 FPS cap
for every player.

SM64CoopDX uses native `--server` / `--client` arguments and the selected host
save slot (1–4). Clients wait for the host port to open. L4D2 uses native Source
LAN settings and the map chosen in the setup screen or the game's lobby.
On LAN, guests launch with `+connect` once the PCs are paired and P1 confirms
launch. Connection attempts can expire if P1 picks a map in game or the host
loads slowly. On the guest PC, choose **Options → LAN guest launch → Wait
for the map**. As in Split, PartyDeck then waits for a valid AppID 550
A2S_INFO response on a playable map. Guests open at the menu after 120
seconds without a response. Each PC stores its own choice.

Known direct commands and referenced entry batches are supported. Unknown
complex/nested launchers remain manual; existing network arguments are not
silently replaced. Private batch edits are restored before reapplication and
when switching back to manual mode, unless a user changed the edited file.
Source games, archives, other tools and installed runners are not modified.

Hollow Knight uses HKMultiplayer.

In **NFS Underground 2**, all seven **Network** options are on by default.
Only P1 opens **LAN**. Guests wait at the main menu. Once connected, everyone
chooses a car. P1 creates the race and guests open the lobby list. They join
automatically when there is only one lobby. With five or six players, choose **URL**.

In **NFS Most Wanted 2005**, P1 chooses for everyone at launch or sets a fixed
mode in **Options → Multiplayer mode**. Quit on each PC and relaunch from
PartyDeck to switch modes. **LAN races** starts without Together to avoid
duplicate cars. All 2–4 players select **LAN** in the game. By default, P1 creates the server and every guest
joins when P1 is the only host. PartyDeck enters each player's name, including
on the second PC. P1 creates a race and guests choose their lobby and car.
In **Together campaign** for 2–8 players, everyone starts their career and
guests join P1 automatically, even if LAN race automation is off.
