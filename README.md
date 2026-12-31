# Windows Party pour Batocera

[Français](README.md) · [English](README.en.md)

Jouez en écran partagé sur un PC, en LAN sur deux PC Batocera ou en ligne dans Forza Horizon 2.

- Formats `.wine`, `.pc` et `.wsquashfs`, conservés dans le système Windows.
- De un à quatre joueurs par PC et jusqu’à huit en LAN selon le jeu et le mode.
- Configurateur entièrement utilisable à la manette ou au clavier, clavier virtuel.
- Interface française lorsque Batocera est en français ; anglaise sinon.
- Paramètres globaux d’écran et de GPU, profils et options propres à chaque jeu.
- Sauvegardes séparées des parties solo, sans dupliquer les ROMs.
- Compatibilité Xorg et Wayland ; affichage multi-écran et reconnexion d’une station.

Le lancement repose sur le Gamescope de PartyDeck et sur Wine/les runners de
Batocera. Le dépôt ne distribue ni jeux, ni DLLs de jeux, ni sauvegardes Nucleus.

## Windows Party 1.6.1

La [version 1.6.1](docs/release-1.6.1.md) corrige le blocage de la manette pendant les vibrations et permet de nommer les salons FH2. Dans **PartyDeck Online → Créer un salon → Nom du salon**, saisissez jusqu’à 32 caractères et validez avec **START/Options**. Laissez le champ vide pour garder le nom automatique.

[Forza Horizon 2 avec Horizon Connect](docs/FH2.md) est disponible en Split, LAN, hybride et en ligne. FH2 exige Azimuth 1.0.4 et GE-Proton-UMU avec `UMU_DIRECT_GAME`.

Dans **Windows Party → PartyDeck Online**, changez de jeu avec **LB/RB** et rejoignez un salon avec **A/Croix** ou **START**. Maintenez **Y/Triangle** pour filtrer les salons. **R3** ouvre **Créer un salon** pour [FH2](docs/FH2.md#partydeck-online) et [Black Ops III](docs/BLACK_OPS_III.md#online). Sur BO3, choisissez **Public** pour annoncer le groupe et partager votre code ami BOIII avec les invités, ou gardez **Non répertorié** pour les invitations en jeu. **LT/L2** règle le vocal. Un joueur par PC en ligne.

Le configurateur et PartyDeck Online ont chacun une [fiche avec cinq visuels](assets/launchers/README.md), une description et les crédits. La miniature (`thumbnail`) utilise le boîtier 3D et le champ `boxart` la jaquette 2D. La mise à jour conserve vos visuels et textes personnalisés.

Activez [PartyDeck Voice](docs/FH2.md#partydeck-voice) dans **Paramètres** pour parler en LAN ou en ligne. **HK + Haut** ou **Ctrl + F8** ouvre le panneau en jeu pour régler le micro, la sortie et le volume de chaque personne. **HK + START** quitte la session.

Pour passer d’une version précédente ou de `test/fh2` à la stable, suivez [l’installation](#installation) sur chaque PC. Gardez vos profils et sauvegardes. Utilisez les mêmes versions du jeu et des mods sur les deux PC.

## LAN sur deux PC

Redémarrez EmulationStation après la mise à jour. La rubrique **Session** apparaît dans les options avancées du système **Windows Party** et de chaque jeu. Dans **PartyDeck → Paramètres**, **Mode de jeu global** et **Rôle LAN de ce PC** règlent directement les deux options système correspondantes.

Dans **Session → Mode de jeu**, choisissez **Online** pour ouvrir directement l’onglet des serveurs du jeu lancé. Vous pouvez l’activer pour un seul jeu ou pour le système entier. Si un jeu ne prend pas en charge PartyDeck Online, un message vous invite à choisir **Split** ou **LAN** dans les options de ce jeu.

Pour chacune des dix options partagées, le choix du jeu dans ES est prioritaire, suivi du réglage système, puis du profil PartyDeck. **Auto** dans ES rétablit cet héritage. Pour compter les manettes même si le système impose un nombre de joueurs, choisissez **Détection automatique**.

L’onglet **Session** de PartyDeck affiche les valeurs utilisées au lancement. Enregistrer une modification d’une option partagée crée une exception dans ES pour ce jeu et cette option uniquement. ES peut nécessiter un redémarrage pour afficher les changements faits depuis PartyDeck.

**Profil du jeu**, **IPv4 de l’hôte** et **Code LAN commun** se règlent uniquement dans PartyDeck. Les anciennes valeurs ES de ces trois champs sont ignorées. Si vous aviez saisi une adresse ou un code uniquement dans ES, renseignez-les dans PartyDeck pour les réutiliser.

1. Dans **Session → Mode de jeu**, passez de **Split** (par défaut) à **LAN** sur les deux PC.
2. Choisissez **Héberger la partie** sur un PC et **Rejoindre la partie** sur l’autre. Sur un réseau de confiance, laissez **Association LAN → Automatique** sur les deux PC et le champ IPv4 vide. Aucun code à saisir. Si plusieurs hôtes correspondent, choisissez l’adresse de votre hôte à la manette ou au clavier.
3. Pour **Joueurs sur ce PC**, sélectionnez **Automatique** sur chaque PC ou fixez un nombre. Les nouveaux profils utilisent la détection automatique. Les choix déjà enregistrés sont conservés. Allumez vos manettes avant de lancer le jeu. Comme en Split, une manette avec clavier et souris peut compter pour deux joueurs. Pour jouer uniquement à la manette, désactivez **Clavier/souris utilisable comme joueur**.
4. Utilisez les mêmes options réseau et ports de jeu des deux côtés. Par défaut, lancez le profil sur les deux PC à moins de 150 secondes d’intervalle. PartyDeck teste la liaison avant de démarrer Wine.

**Revenir après avoir quitté le jeu.** Après un démarrage à deux PC, J1 peut rester en jeu. Relancez le même profil sur le PC invité avec le même nombre de joueurs. En association automatique, gardez la même adresse IPv4 sur ce PC. PartyDeck rétablit le LAN pour tous les profils. Le jeu doit encore accepter les joueurs dans la partie ou le salon.

Pour commencer avec J1 avant la première connexion de l’invité, choisissez **Session → Démarrage de l’hôte → Démarrer sans attendre** sur les [profils compatibles](docs/LAN.md#rejoindre-j1-en-cours-de-jeu).

**Un code pour tous les jeux.** Dans **PartyDeck → Paramètres → Code LAN global**, saisissez une fois sur chaque PC le même code de 10 à 24 lettres ou chiffres. Les parties LAN et hybrides utilisent alors le code manuel par défaut. Le code reste dans PartyDeck. Videz le champ et validez pour retrouver les réglages et codes de chaque jeu.

Dans ES, laissez **Association LAN → Auto** pour hériter du code global. **Détection automatique** force une connexion sans code pour le jeu ou le système concerné. Sans code global, vous pouvez toujours choisir **Session → Association LAN → Code manuel** et définir un code par jeu.

Chaque PC détecte ses périphériques au lancement. L’écran d’attente affiche les commandes locales puis la répartition des joueurs entre les deux PC. Un seul joueur utilise tout l’écran, deux utilisent le partage choisi et trois ou quatre une grille. Black Ops III conserve son propre affichage.

Le PC hôte reçoit les premiers numéros de joueur. Avec 4 + 4, l’hôte utilise J1 à J4 et le second PC J5 à J8. Les manettes et les écrans sont attribués localement. Les sauvegardes restent sur leur PC dans le dossier du numéro attribué. Gardez la même répartition pour retrouver vos personnages. Le mode Split retrouve son nombre de joueurs et son hôte précédents. Le choix du GPU est global dans **Paramètres → GPU par défaut**.

**[Guide LAN par jeu](docs/LAN.md)** · [Notes de version 1.6.1](docs/release-1.6.1.md) · [Version 1.6.0](docs/online-release.md)

## Version 1.5.0

- **LAN sur deux PC** permet de répartir jusqu’à huit joueurs selon le jeu et le mode. Dans **Session**, choisissez **Héberger la partie** sur un PC et **Rejoindre la partie** sur l’autre.

- **Black Ops III** installe automatiquement les modules LAN pour les groupes 3 + 1 et 2 + 2. Ouvrez le guide avec **R3** ou **F1** pour voir les étapes de chaque mode. La [fiche BO3](docs/BLACK_OPS_III.md) détaille les limites connues et la campagne en 1 + 1.
- **Borderlands 2** règle la résolution dès le premier démarrage en partage horizontal. La recherche des DLC est accélérée avec la connexion automatique. L’image peut rester fixe quelques secondes. En Split, PartyDeck reconnaît le nom du salon même si le nom de l’hôte est vide dans le profil.
- **Diablo II Resurrected** active Ultrawide et des réglages de lisibilité dédiés à deux en horizontal. **Fable III** réserve par défaut la musique à J1 pour les nouveaux profils.

### Left 4 Dead 2

- Dans **Options**, les trois champs de vision sont sur **Auto** par défaut. Chaque écran utilise **Auto (90°)** en plein écran ou en grille, **Auto (75°)** en partage horizontal et **Auto (105°)** en partage vertical.
- Pour chaque affichage, vous pouvez aussi choisir un angle fixe de 75° à 120° par pas de 5°, ou **Réglage du jeu** pour laisser L4D2 gérer le champ de vision. Le champ de vision de l’arme reste inchangé.
- À la mise à jour, les anciennes valeurs par défaut passent sur **Auto**. Les autres angles et les choix **Réglage du jeu** sont conservés.
- Les invités LAN démarrent avec J1 par défaut. Si la connexion expire, réglez **Options → Démarrage des invités LAN → Attendre la carte** sur le PC invité. Le mode Split garde la détection de la carte.
- Pour les installations compatibles dans `C:\game\bin`, PartyDeck fournit le chemin à Goldberg au lancement pour éviter un blocage intermittent. La DLL, l’archive et les sauvegardes d’origine restent intactes.

## Version 1.4.2

- **Black Ops III avec Wine-Proton** — Le lancement pouvait s’arrêter sur « Steam must be installed » même avec le bon runner. PartyDeck prépare désormais le composant manquant dans la bottle privée de J1. Vous pouvez garder votre runner actuel sans installer Steam ni ajouter un autre runner.
- **Premier lancement** — Si le composant est absent, PartyDeck télécharge un paquet de 29,4 Mo directement chez Valve et affiche la progression. Après vérification, il conserve uniquement le composant nécessaire pour les prochains lancements, y compris hors ligne.

## Version 1.4.1

- **Black Ops III** — Si `BlackOps3.exe` est incompatible, PartyDeck télécharge par défaut une version compatible directement depuis Batocera. L’écran affiche la progression, le volume reçu et le débit. PartyDeck vérifie la copie et la conserve pour les prochains lancements. Le jeu d’origine reste intact.
- **Choix du runner** — Le profil BO3 reconnaît aussi les dossiers Wine-Proton dont le nom contient un numéro de version. Vous installez le runner de votre choix et le sélectionnez dans EmulationStation.
- **Xorg sur AMD** — Sur les PC équipés uniquement de GPU AMD avec le pilote `amdgpu`, le serveur Xwayland portable de Gamescope utilise les bibliothèques Mesa fournies avec PartyDeck lorsqu’elles sont disponibles. Ce correctif ne modifie ni Wayland ni le serveur Xwayland du système.

## Version 1.4.0

- **Black Ops III** rejoint le catalogue avec [BO3 Local Splitscreen 2.8.0 de LocalPlayer123](plugins/BO3/README.md) et ezz BOIII 3.1.0. En ligne, un seul joueur peut participer par PC. Hors ligne, la campagne accueille jusqu’à deux joueurs, Zombies et Multijoueur jusqu’à quatre. Allumez les manettes avant de lancer le jeu, puis appuyez sur **A** avec chaque manette invitée dans le salon. La détection de quatre manettes sous Batocera reste à confirmer.
- **Options de Black Ops III**. Choisissez la langue, les noms et le démarrage hors ligne. À deux, jouez côte à côte ou l’un au-dessus de l’autre, avec ou sans bandes noires. Les réglages du jeu sont conservés par défaut.
- **Guides de jeu**. Appuyez sur **R3** (clic sur le stick droit) ou **F1** dans le configurateur pour ouvrir et fermer la fiche du jeu. Retrouvez les étapes de connexion et les réglages choisis sans quitter votre profil.
- **Dying Light**. La jonction automatique à deux attend que les deux joueurs soient prêts, quelle que soit la langue du jeu. Cette option reste expérimentale et désactivée par défaut. Les journaux détaillés sont désormais facultatifs.
- **Element TD 2**. Le correctif LAN pour **GE-Proton 10-25** concerne la création de partie par J1 et la connexion des invités au chargement de la carte. Le schéma des commandes reste accessible depuis **GUIDE**.

## Version 1.3.0

- **Dying Light** rejoint le catalogue pour 2 à 4 joueurs en LAN privé. Choisissez l’hôte, la langue et des réglages d’affichage indépendants pour le partage horizontal et vertical. Une fois le prologue terminé par chaque joueur, vous pouvez activer la jonction automatique à deux. Cette option reste expérimentale et désactivée par défaut.
- **Clavier et souris sous Wayland.** En écran partagé, Gamescope garde le pointeur dans la fenêtre active et transmet les mouvements relatifs de la souris. Si vous attribuez le clavier et la souris à J2, sa fenêtre reçoit les commandes au lancement et reprend le focus après la fermeture des commandes virtuelles.
- **Thèmes EmulationStation.** Windows Party utilise les visuels natifs du thème, notamment ceux d’Animatics-DX. La mise à jour retire les anciens fichiers générés qui masquaient ces visuels et restaure le chemin des figurines modifié par PartyDeck. Les thèmes personnalisés sont conservés. Redémarrez EmulationStation pour voir le résultat.

## Version 1.2.1

- **GPU dédié prioritaire.** En mode Automatique, PartyDeck privilégie la carte dédiée détectée, même si l’écran est branché sur le GPU intégré. Choisissez une carte dans **Paramètres → GPU par défaut**. Choisissez **Configuration système** pour conserver les réglages GPU de Batocera.
- **Reprise après une interruption avec UMU.** PartyDeck peut libérer le dossier de montage vide qui bloquait la relance d’un joueur avec le code 96, notamment sur Fable III. Les fichiers du jeu et les sauvegardes sont préservés.

## Version 1.2.0

- **Element TD 2** rejoint le catalogue. Chaque manette contrôle son propre curseur. Le guide illustré et les icônes en jeu indiquent les raccourcis. Les menus s’adaptent au partage vertical et vous pouvez agrandir le HUD en partage horizontal.
- **Don’t Starve Together** utilise toute la hauteur de l’écran en partage vertical. Vous pouvez éloigner la caméra et les invités rejoignent automatiquement le monde de J1 sur le réseau local.

## Version 1.1.0

- **Fable III** rejoint le catalogue. Jouez à deux sur le même PC, choisissez qui héberge la partie et laissez le deuxième joueur la rejoindre automatiquement. Vous pouvez couper la musique du deuxième joueur pour éviter de l’entendre en double.
- **Plusieurs écrans** peuvent accueillir les joueurs d’une même session. Dans **Paramètres → Écrans des joueurs**, attribuez un écran à chacun. Deux joueurs qui partagent un écran peuvent toujours jouer côte à côte ou l’un au-dessus de l’autre.
- **Zelda – Ocarina of Time (Ship of Harkinian)** utilise toute la hauteur de l’écran en partage vertical. Le menu pause tient dans chaque moitié et vous pouvez régler séparément la taille des boutons et de la mini-carte. La distance de la caméra libre se règle aussi à la manette.
- **NFS Underground 2** affiche le compteur et le classement dans chaque moitié de l’écran. Vous pouvez choisir un angle de vue différent pour le partage horizontal et vertical. **NFS Most Wanted (2005)** passe à *Most Wanted Together 1.15.0* pour la campagne en coop.
- **Black Ops II, Left 4 Dead 2 et Celeste** profitent d’ajustements en partage vertical, notamment pour les menus de Black Ops II, la santé dans Left 4 Dead 2 et le choix des chapitres dans Celeste.
- **Sauvegarde et jeu hors ligne**. Depuis les paramètres, vous pouvez sauvegarder votre installation PartyDeck, vos profils et vos parties, puis les restaurer. Les mods compatibles déjà téléchargés peuvent être réutilisés hors ligne ou exportés vers un autre PC.

[Notes de la version 1.1.0 en français et en anglais](https://github.com/Thomson67/partydeck-batocera/releases/tag/v1.1.0)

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

PartyDeck détecte les visuels natifs de `windows-party` à l’installation, lors
des mises à jour manuelles et à l’ouverture du configurateur ou d’un profil.
Après un changement de thème, ouvrez le configurateur puis redémarrez
EmulationStation. PartyDeck retire uniquement son propre fichier de logo
si le thème prend en charge le système. Les autres thèmes conservent la
présentation Windows avec le logo Windows Party.

À l’ouverture du configurateur ou au lancement d’un jeu Windows Party,
PartyDeck vérifie la branche installée. Si une mise à jour est disponible,
il l’installe avant de poursuivre le lancement. Hors connexion, la version
installée démarre. Vous pouvez désactiver cette vérification dans
**Paramètres → Mise à jour automatique de PartyDeck**.

**Paramètres → Mettre à jour PartyDeck** permet aussi de récupérer manuellement les dernières modifications de
la branche Git utilisée à l’installation. **Mettre à jour le runtime** installe
l’AppImage officielle et vérifie son SHA-256 et ses composants avant activation.
Fermez les jeux avant de lancer une mise à jour.

```bash
/userdata/system/windows-party/windows-party mettre-a-jour-batocera
/userdata/system/windows-party/windows-party mettre-a-jour
```

Au démarrage de chaque Gamescope, PartyDeck vise une limite de 65 536 fichiers
ouverts. Si le plafond hérité est inférieur, PartyDeck le relève dans le processus
du joueur quand le noyau l’autorise. Les limites effectives figurent dans
`gamescope.log`.

Le correctif de fuite des buffers de curseur Xwayland s’applique à tous les jeux
sur les versions compatibles de Gamescope et wlroots. Sous Xorg, si Gamescope
recrée son affichage en boucle au démarrage, PartyDeck relance une fois
l’instance du joueur concerné.

## Mods hors ligne

PartyDeck conserve les paquets du catalogue dans son cache avec une taille et une empreinte SHA-256 vérifiées. `dependances auditer` parcourt les noms de fichiers des jeux et de leurs archives Windows pour repérer les mods intégrés. `dependances verifier-maj` compare les versions du catalogue aux publications des projets suivis. Une nouvelle version de la branche PartyDeck peut ensuite distribuer une sélection testée.

Pour emporter les ressources sur un autre PC déjà équipé de PartyDeck, adaptez le chemin au point de montage de votre clé USB.

```bash
/userdata/system/windows-party/windows-party dependances exporter "/media/USB/partydeck-mods.zip"
/userdata/system/windows-party/windows-party dependances importer "/media/USB/partydeck-mods.zip"
```

`dependances lister` affiche les groupes disponibles. Ajoutez leurs noms à la commande d’export pour limiter le pack, ou utilisez `dependances preparer PROFIL` pour remplir uniquement le cache local. Les deux installations doivent utiliser un catalogue compatible. Les jeux, les runners et leurs runtimes Steam/Mono sont à préparer séparément. Les réglages et sauvegardes restent dans leurs dossiers par joueur.

## Utilisation

Ouvrez **Configurer Windows Party** dans EmulationStation pour ajouter votre jeu, choisir le nombre de joueurs et régler le partage d’écran.

Dans la bibliothèque ou les réglages d’un jeu, appuyez sur **R3** (clic sur
le stick droit) ou **F1** pour ouvrir ou fermer le guide du jeu sélectionné.
Vous pouvez aussi sélectionner **GUIDE** en bas à droite.
La fiche indique les modes disponibles, le moment où les invités peuvent
rejoindre et les étapes à suivre sur chaque écran. La colonne de droite
résume les onglets propres au jeu. Les valeurs en bas reprennent les choix
du profil, même avant l’enregistrement. **B** ou **Échap** revient à la
ligne de départ sans modifier vos réglages.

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

**Reconnexion des manettes.** Allumez les manettes avant de lancer le jeu.
Si une manette s’éteint en cours de partie, rallumez-la. PartyDeck conserve
sa place en solo, en écran partagé et en LAN. Les commandes reviennent au
neutre pendant la coupure. Pour un récepteur USB sans identifiant unique,
réutilisez le même port. En Bluetooth, reconnectez la même manette sans
changer de mode.

PartyDeck présente au jeu une manette virtuelle stable. Les vibrations
classiques sont relayées si le matériel les prend en charge. Les fonctions
HIDRAW natives ne traversent pas ce relais. Si la manette ne peut pas être
identifiée de façon fiable ou si le relais est indisponible, PartyDeck
conserve l’accès direct. Une coupure peut alors nécessiter de relancer le jeu.

Le profil [Forza Horizon 2](docs/FH2.md#dualsense-et-dualsense-edge) utilise
toujours l’accès direct pour les DualSense et DualSense Edge physiques.

Les sources restent dans `/userdata/roms/windows` ; les entrées Windows Party
sont de petits lanceurs. Les médias de scraping du jeu original sont réutilisés.
Le runner peut être choisi dans les options ES de Windows Party ; Auto reprend
celui du jeu Windows d’origine.
Pour les manettes en accès direct, **Activer HIDRAW** propose Auto, Activé ou
Désactivé, globalement ou par jeu. Auto hérite du réglage Windows d’origine.
Chaque instance conserve uniquement l’accès aux manettes qui lui sont attribuées.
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
du GPU. Ce réglage vaut pour tous les jeux de ce PC. Un écran indisponible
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

Sous Wayland en multijoueur, Windows Party demande à Gamescope de garder la
souris dans la fenêtre active et de transmettre les mouvements relatifs au jeu.
Pour réserver la souris à un joueur, activez **Clavier/souris utilisable comme
joueur** dans **Session**, puis choisissez **Clavier/souris · J1** ou
**Clavier/souris · J2** dans **Attribution des contrôles**. Cette fenêtre prend
le focus après le placement. Pour Dying Light et les autres jeux sans Pad2Key,
elle reçoit le clavier et la souris via SDL. Fermer les commandes virtuelles
de l’autre joueur lui rend le focus. Si tous les joueurs utilisent une manette, la
souris suit la fenêtre active. Les curseurs Pad2Key restent indépendants.
Pour comparer avec le fonctionnement précédent, lancez la session avec
`PARTYDECK_WAYLAND_MOUSE=0`. Le journal de session indique le mode demandé
sur les lignes `PartyDeck Wayland mouse`.

**Sunshine et Moonlight.** Connectez Moonlight avant de lancer le jeu. Pour
jouer au clavier depuis le PC client, activez **Clavier/souris utilisable
comme joueur** dans **Session** et choisissez **Clavier/souris · J1** ou
**Clavier/souris · J2** dans **Attribution des contrôles**. En LAN, le choix
désigne le joueur local sur le PC concerné. Sur les profils compatibles, le
journal indique `Sunshine/Moonlight (SDL)` quand PartyDeck reconnaît les
périphériques de Sunshine et active cette méthode. Le clavier et la souris
branchés sur Batocera peuvent alors piloter le même joueur. Chaque manette
locale ou transmise par Moonlight garde sa propre attribution.

## Jeux du catalogue

- Borderlands GOTY Enhanced et Borderlands 2
- Call of Duty Black Ops et Black Ops II
- Call of Duty Black Ops III · Écran scindé 4 joueurs
- Celeste
- Diablo II: Resurrected
- Don’t Starve Together
- Dying Light · LAN
- Element TD 2 · Pad2Key
- Fable III
- Hollow Knight
- Left 4 Dead 2
- Need for Speed Most Wanted (2005) et Underground 2
- Ship of Harkinian (Zelda OoT)
- SM64CoopDX

### Black Ops III · Écran scindé 4 joueurs

Associez le profil à votre jeu `.wine`, `.pc` ou `.wsquashfs`. Branchez une
manette par joueur et choisissez **Auto** ou le nombre de manettes dans
**Session**. PartyDeck lance une seule instance dans une vue privée du jeu.
BO3 gère le découpage de l’écran. Le lancement solo habituel reste disponible.

PartyDeck utilise [BO3 Local Splitscreen 2.8.0 de LocalPlayer123](https://www.nexusmods.com/callofdutyblackops3/mods/53)
pour gérer jusqu’à quatre joueurs sur un même PC. Le ZIP original publié par MaxiMods11 est inclus
avec autorisation et vérifié par SHA-256. Il est également disponible sur le
[miroir des dépendances](https://github.com/Thomson67/partydeck-dependencies/releases/tag/BO3-Local-Splitscreen-v2.8.0).
Voir les [crédits et licences](plugins/BO3/README.md).

En **LAN**, sélectionnez BO3 dans le configurateur et appuyez sur **R3** ou **F1**.
La page **LAN à deux PC** s’ouvre directement avec un profil LAN. **A** ou
**Entrée** change de page. En Zombies et Multijoueur, J1 lance avec les joueurs
locaux de chaque PC, par exemple à **2/4 en 2 + 2** chez J1. Le groupe invité
rejoint automatiquement. En campagne **1 + 1**, attendez deux noms sur chaque
écran avant de choisir **Reprendre l’histoire** chez J1.

Le [guide LAN de Black Ops III](docs/BLACK_OPS_III.md) détaille les départs
avec **B**, les retours avec **A**, l’installation des modules LAN, les
problèmes connus et leurs solutions. Le tag [bo3-lan-1d02f1b](https://github.com/Thomson67/partydeck-batocera/tree/bo3-lan-1d02f1b)
conserve la version de jeu validée avant l’ajout de la deuxième page.

Au premier lancement, PartyDeck télécharge [ezz BOIII 3.1.0](https://github.com/Thomson67/partydeck-dependencies/releases/tag/ezz-boiii-v3.1.0)
depuis le miroir et utilise la [publication officielle](https://github.com/Ezz-lol/boiii-free/releases/tag/v3.1.0)
en secours. Le téléchargement est vérifié puis mis en cache.

**Options → Télécharger l’EXE via PartyDeck** est activé par défaut.
Si votre `BlackOps3.exe` est incompatible, PartyDeck utilise directement
les sources d’ezz depuis Batocera et conserve la copie vérifiée (106 Mo)
pour les prochains lancements. Désactivez cette option pour laisser BOIII
proposer lui-même le téléchargement sous Wine.

L’écran de PartyDeck indique le pourcentage, le volume reçu, le débit moyen
et la source utilisée. Si la copie locale ou en cache est valide, PartyDeck
la réutilise sans télécharger à nouveau l’EXE.

Vous pouvez aussi déposer votre propre copie compatible dans
`/userdata/system/windows-party/bo3/BlackOps3.exe`. Elle est prioritaire
même si l’option est désactivée. PartyDeck contrôle la taille, le SHA-256 et
la version PE `06531394` avant de monter la copie pour la session.
Le jeu d’origine et le fichier `.wsquashfs` restent intacts.

Dans les options avancées du jeu sous Windows Party (EmulationStation),
sélectionnez le runner que vous avez installé.

Avec **Wine-Proton**, vous pouvez lancer BOIII sans installer le client Steam
sur Batocera. PartyDeck conserve les chemins Steam personnalisés et vérifie
la bottle privée de J1, Steam Linux et le runner sélectionné. Il ne consulte
aucun autre runner. Une copie personnelle de `SteamService.exe` placée dans
`/userdata/system/windows-party/bo3/legacycompat/` est également acceptée.

Si le composant manque, laissez Batocera connecté à Internet au premier lancement.
PartyDeck affiche la progression du téléchargement du paquet de Valve (29,4 Mo).
Il vérifie le paquet et le fichier extrait avec les empreintes SHA-256 du
[manifeste de dépendances](https://github.com/Thomson67/partydeck-dependencies/blob/9aa0cdaf9a64a740600fe1d4d1576ac2bf42855f/externes/BO3-Steam-legacycompat-1792618285.json).
Seul `legacycompat/SteamService.exe` est conservé en cache et enregistré comme
`steam.exe` dans la bottle de J1. Les lancements suivants réutilisent cette copie
hors ligne. Cette étape est indépendante de l’option de téléchargement de
`BlackOps3.exe` et n’active pas Steam Input.

Pour le jeu avec T7 Patch, la session ezz privilégie le son intégré de Wine.
Si la paire de DLL est reconnue, la session utilise temporairement l’API Valve
`steam_api64_o.dll`. Le jeu solo et le fichier `.wsquashfs` restent inchangés.

Si BO3 plante avant le menu, relancez-le une fois après le téléchargement de
l’exécutable compatible. Si le problème persiste, relevez le message d’erreur
affiché au lancement et consultez le dernier journal de session PartyDeck.

Allumez toutes les manettes avant de lancer PartyDeck. **Le mode en ligne
est limité à un seul joueur par PC.** L’écran scindé est réservé au mode hors ligne.

Pour le solo local ou l’écran scindé, choisissez **Jouer hors ligne** dans le
jeu ou activez **Options → Démarrer hors ligne** dans PartyDeck. Choisissez
**Campagne** (2 joueurs maximum), **Zombies** ou **Multijoueur** (jusqu’à 4).
Dans le salon, chaque invité appuie sur **A** pour rejoindre ou **B** pour
quitter. Pour rejouer en ligne, désactivez **Démarrer hors ligne** et relancez
le jeu. Le client ezz conserve son accès au réseau.

Dans **Options**, deux réglages s’appliquent en écran scindé à deux joueurs.

- **Orientation à deux** permet de choisir **Horizontal** (haut et bas) ou
  **Vertical** (gauche et droite).
- **Affichage à deux** permet de choisir **Plein écran** pour remplir chaque
  moitié de l’écran ou **Bandes noires** pour conserver le cadrage d’origine
  sur écran large.

Par défaut, **Réglage du jeu** laisse BO3 gérer chaque choix. À trois ou
quatre joueurs, le mod gère la disposition des vues.

**Langue du jeu** conserve le réglage du jeu par défaut. Pour changer de langue,
choisissez un pack déjà installé. PartyDeck vérifie les fichiers de base dans
`zone` et applique le choix à une copie temporaire de `localization.txt` pour
cette session. Le fichier d’origine est conservé.

Si J2 manque, branchez les deux manettes avant de lancer et réglez **Session →
Joueurs → 2**. Si le jeu n’en propose qu’une dans **Options → Commandes →
Écran scindé**, vérifiez que les deux manettes sont reconnues dans
EmulationStation. En accès direct, vous pouvez également modifier
**Activer HIDRAW** pour ce jeu dans Windows Party, puis relancer.

L’auteur indique que sa configuration Steam utilise Steam Input.
La détection des quatre manettes
sous Wine sur Batocera reste à vérifier.

### NFS Underground 2 · Courses LAN

Pour l’automatisation, utilisez la version PC **1.2 nord-américaine** avec
un chargeur ASI et un dossier `scripts`. Ouvrez le guide avec **R3** ou **F1**.
Dans **Session**, choisissez **Split** sur un PC ou **LAN** sur deux PC.

Les **sept options de l’onglet Réseau** sont activées par défaut. Sur un profil
déjà enregistré, vérifiez-les sur chaque PC. Pour que les PC se détectent
automatiquement, utilisez les mêmes réglages pour **Héberger sur J1 et rejoindre
automatiquement** et **Afficher tous les types de courses**.

1. **J1 seul** choisit **Réseau local** dans le jeu. Les invités restent au menu principal. PartyDeck crée le serveur, puis connecte les invités. Si le jeu demande un nom, **LB + RB** ou **L1 + R1** le saisit et le valide.
2. **Chacun choisit sa voiture.** J1 crée une course. À cinq ou six joueurs, choisissez **URL**. Les autres courses acceptent jusqu’à quatre joueurs.
3. **Les invités ouvrent la liste des salons.** Elle s’actualise toutes les trois secondes environ. Si un seul salon apparaît, les invités le rejoignent avec leur voiture. S’il y en a plusieurs, sélectionnez celui de J1. Confirmez si le jeu le demande.

Pour choisir un serveur manuellement, désactivez les deux options d’hébergement
et de connexion au serveur sur chaque PC. Pour choisir uniquement le salon
vous-même, désactivez **Rejoindre le salon avec la voiture choisie**.

À deux sur un écran 1920 × 1080, PartyDeck demande 1920 × 540 par joueur en
partage horizontal et 960 × 1080 en vertical. Les deux champs de vision se
règlent séparément dans **Options**. Les réglages de contenu et de musique
demandent **Extra Options**.

Pour **2 à 4 joueurs sur un même PC**, gardez `SingleCoreAffinity = 1` si
votre version de Widescreen Fix propose ce réglage. Si le mod affecte plusieurs
instances au même processeur logique, PartyDeck attribue à chacune un cœur
physique distinct quand c’est possible. Si les cœurs sont moins nombreux que
les joueurs, PartyDeck équilibre la charge entre les cœurs disponibles.
Seuls les threads limités à un processeur sont déplacés. Vos réglages de
fréquence d’affichage, de limite d’images par seconde et de VSync sont conservés.

En LAN, chaque PC gère ses propres joueurs. Par exemple, en **1 + 3**, le PC
de J1 garde ses réglages et l’autre PC répartit J2, J3 et J4 automatiquement.

### NFS Most Wanted (2005) · Courses LAN et campagne Together

Utilisez la version PC **1.3**. Dans le configurateur, **R3** ou **F1** ouvre le guide.
Le choix **Split** ou **LAN** dans **Session** détermine si vous jouez sur un ou deux PC.
Les deux configurations permettent de jouer en course ou en campagne.

**J1 choisit pour tout le groupe.** Dans **Options → Mode multijoueur**, gardez
**Choisir au lancement** pour afficher les deux modes à 2–4 joueurs, ou fixez
un mode sur le PC de J1. Le PC invité suit ce choix. En solo, le jeu démarre
directement. À 5–8 joueurs, seul Together est disponible et le choix par défaut
lance directement la campagne.

**Pour changer de mode**, quittez le jeu sur chaque PC et relancez-le depuis
PartyDeck. Si une voiture apparaît en double ou saute sur place, vérifiez que
J1 a sélectionné **Courses LAN** dans PartyDeck. Ce mode démarre sans le mod
Together. Revenir au menu du jeu et déconnecter les invités laisse le mod chargé.

#### Courses LAN · 2 à 4 joueurs

1. Dans PartyDeck, J1 choisit **Courses LAN**. Sur deux PC, donnez la même valeur à **Courses LAN → Hébergement sur J1 et connexion auto de tous**. Cette option est activée par défaut. Les anciens profils conservent leur réglage.
2. Dans le jeu, ouvrez **LAN** sur chaque écran. En automatique, PartyDeck saisit les noms, J1 crée le serveur et les invités le rejoignent si J1 est le seul hôte. En manuel, J1 crée le serveur et chaque invité le sélectionne.
3. J1 crée la course. Une fois sur le serveur, chaque invité choisit le salon de la course et sa voiture. Si le décompte démarre, laissez-le se terminer.

Si la saisie du nom reste ouverte, utilisez **LB + RB** ou **L1 + R1** avec
le raccourci de validation activé dans **Options**.

#### Campagne Together · 2 à 8 joueurs

1. J1 choisit **Campagne Together**. PartyDeck prépare [Most Wanted Together 1.16.0 de StCost](https://github.com/StCost/nfs-most-wanted-together/releases/tag/v1.16.0). J1 héberge et les invités le rejoignent automatiquement, même si la connexion automatique des courses LAN est désactivée.
2. Sur chaque écran, créez ou sélectionnez un profil et lancez la carrière. Le menu Together peut rester fermé. Gardez les rôles **Host/Join** et l’adresse IP configurés par PartyDeck.
3. Commencez le prologue ensemble ou retrouvez-vous en circulation libre une fois le prologue terminé par tous. Si un joueur est déjà en ville et un autre encore dans le prologue, la connexion peut être établie sans que les voitures se voient.

Avec Extra Options, l’onglet **Together** permet de passer le prologue sur chaque PC.
Vous pouvez aussi y régler le chargement du monde autour du partenaire.

##### Vérifier la connexion Together

En campagne, appuyez sur **F8** dans la fenêtre active. Vérifiez que chaque
écran affiche **Connected**, avec **HOST** chez J1 et **CLIENT** chez les invités.

Si la jonction bloque, attendez 30 secondes en jeu. Vérifiez que tous les
joueurs ont choisi **Campagne Together**, utilisent la version PC 1.3 et
chargent la même version du mod. Si chaque écran indique **Connected** mais
que les voitures restent invisibles, vérifiez la progression dans le prologue.
En **Courses LAN**, PartyDeck désactive Together pour éviter les voitures en double.

#### Graphismes et écran partagé

Dans **Graphismes**, choisissez **Conserver les réglages** (par défaut),
**Bas**, **Moyen**, **Élevé** ou **Max**. Le préréglage ajuste le niveau de détail
général, les détails du monde et des voitures, les ombres, les reflets et le
filtrage des textures.
L’**anticrénelage** et la **VSync** conservent leurs valeurs actuelles par
défaut. Le **traitement visuel** est désactivé par défaut. Ces trois réglages
sont indépendants du préréglage et s’appliquent à tous les joueurs du PC.

Pour l’**anticrénelage**, choisissez **Conserver**, **Désactivé**,
**SMAA (mod)** ou **MSAA (jeu)**. Les niveaux 1 à 3 du MSAA correspondent
aux crans du curseur FSAA du jeu. Les niveaux disponibles dépendent du GPU
et du pilote. Le SMAA utilise Widescreen Fix ou Fusion Fix et désactive
le MSAA du jeu. Avec le SMAA, il est donc normal que le curseur du jeu
soit à zéro. En choisissant le MSAA, PartyDeck désactive le SMAA.

En split à deux, PartyDeck demande dès le démarrage la résolution de chaque
fenêtre, par exemple 1920 × 540 en horizontal ou 960 × 1080 en vertical sur
un écran 1920 × 1080.
Avec Widescreen Fix du 12 septembre 2026 en mode registre, PartyDeck vérifie
les réglages dans le préfixe Wine de chaque joueur au démarrage du jeu.
En mode portable, les réglages passent par `Settings.ini`.

### Don’t Starve Together

À deux côte à côte, laissez **Plein écran** activé pour remplir chaque moitié
de l’écran. Dans les options du profil, **Distance de la caméra en partage vertical**
règle le recul initial de 100 à 160 %, par pas de 10 %. La valeur par défaut
est de 130 %. Le zoom manuel reste disponible et ce réglage ne modifie pas
la vue en partage horizontal.

Si le joueur du bas utilise la souris, choisissez **Session → Attribution des
contrôles → Clavier/souris · J2** sur son PC et laissez **Plein écran** activé.
PartyDeck aligne la fenêtre du jeu sur sa moitié d’écran dès le menu de
démarrage. En LAN, J2 désigne ici le deuxième joueur de ce PC.

J1 crée ou reprend un monde hors ligne. PartyDeck adapte le nombre de places
au nombre de joueurs de la session, dans la limite du mode de jeu choisi.
Les invités attendent au menu et rejoignent le monde dès que J1 est prêt.

### Dying Light · LAN

Profil expérimental pour le premier Dying Light (`DyingLightGame.exe`).
Sélectionnez **Dying Light · LAN** dans le catalogue et associez votre jeu.
Le LAN privé est activé par défaut pour deux à quatre joueurs.

1. En split local, choisissez la campagne à rejoindre dans **Options → Joueur hôte**. En LAN sur deux PC, J1 du PC hôte héberge la partie. Chaque joueur garde ses commandes, son identifiant et sa sauvegarde.
2. Terminez le prologue avec chaque joueur. Dans **Jouer**, choisissez **LAN** dans chaque fenêtre (Y sur une manette Xbox).
3. Chargez la campagne de chaque joueur et fermez les tutoriels et les dialogues. Par défaut, les invités ouvrent le menu de pause et rejoignent l’hôte via **Matchmaking**.

**Options → Rejoindre automatiquement l’hôte** permet un essai de connexion
rapide par invité, de deux à quatre joueurs. Cette option expérimentale est
désactivée par défaut. Sur deux PC, activez-la des deux côtés et laissez les
commandes des invités au repos. En 2 + 2, J2 sur le PC hôte et J3 et J4 sur
le PC invité tentent chacun de rejoindre J1. Le retour du PC invité relance
les tentatives de ses seuls joueurs.

Quelle que soit la langue du jeu, PartyDeck vérifie séparément chaque invité
et l’hôte. Leurs HUD doivent être visibles sans dialogue et leurs ports UDP
20101 et 20111 ouverts. Si PartyDeck a détecté le démarrage des deux campagnes,
le délai de base est de **2 secondes** de jeu stable. Sinon, il est de
**4 secondes sur le PC invité** et de **12 secondes sur le PC hôte** ou en
split local. Les tentatives sur un même PC sont décalées de deux secondes
sur le PC invité et de trois secondes ailleurs. En 2 + 2, J3 et J4 ouvrent
donc généralement la pause après **4 et 6 secondes** de jeu stable. Le temps
de chargement de la partie s’ajoute à ce délai. Un dialogue, la disparition
d’un HUD ou la fermeture d’un port remet le compteur concerné à zéro.
PartyDeck ne lit aucun texte à l’écran.

Chaque joueur charge les mêmes repères visuels dans son interface privée.
Les petits traits bleus et violets indiquent à PartyDeck l’état des menus.
Seul l’invité reçoit des touches. PartyDeck utilise les flèches si nécessaire
et attend que **Matchmaking**, puis **Partie rapide**, soient sélectionnés
avant d’envoyer Entrée. Dans les six secondes suivantes, il valide une seule
fois si la boîte Oui/Non et son bouton Oui sont visibles ensemble. Il ne lit
pas le texte de la question. Si la fenêtre est différente, validez vous-même.
La fermeture du message ne confirme pas la connexion. Si **Matchmaking**
reste grisé dans la pause que PartyDeck vient d’ouvrir, PartyDeck revient
en jeu uniquement si **Reprendre** reste sélectionné. Il peut rouvrir
la pause deux fois au maximum, après 20 secondes de jeu stable avec les ports
ouverts à chaque essai. Si vous entrez
vous-même dans **Matchmaking**, PartyDeck vous laisse la main. Désactivez
l’auto-jonction et relancez le jeu pour retirer les repères.

**Options → Langue du jeu** s’applique à chaque fenêtre au prochain lancement.
Choisissez une langue installée ou laissez **Réglage du jeu**. PartyDeck
ne télécharge aucun pack de langue.

En LAN privé, PartyDeck applique côté invité un correctif pour le problème
de connexion signalé sur la version 1.55 par [Gyom03](https://github.com/Gyom03/DL-LAN-join-fix).
Si le jeu tente de rejoindre l’hôte sur le port UDP 0 (ou 9 après conversion par Wine),
PartyDeck utilise le port 20101. À trois ou quatre en jonction automatique,
les diffusions UDP des invités sur le port 20111 sont dirigées vers l’hôte
pour éviter qu’ils découvrent les campagnes des autres invités.
Si la recherche manuelle ne trouve rien, vérifiez que toutes les campagnes
indiquent bien **Réseau local**. Confirmez la connexion dans le jeu.

Le jeu doit proposer le mode LAN. La découverte des parties peut dépendre de
la version du jeu. Si `NemirtingasEpicEmu.json` existe déjà à côté du jeu ou
dans `nepice_settings`, PartyDeck en monte une copie privée par joueur en LAN.
J1 conserve ses identifiants valides. J2 à J4 reçoivent des identifiants
distincts et stables. Un invité peut donc voir une progression différente.
Le fichier d’origine est conservé. Aucun émulateur n’est installé.

#### Affichage

PartyDeck adapte toujours la résolution à chaque fenêtre dans Gamescope
et dans le `video.scr` du joueur. Sur un écran 1920 × 1080 à deux, chaque
joueur dispose de 960 × 1080 en vertical ou de 1920 × 540 en horizontal.

Chaque joueur conserve ses réglages graphiques dans son propre `video.scr`,
y compris après un changement de partage. PartyDeck réapplique au lancement
les réglages de partage activés. Quand une contrainte prend fin, le jeu
retrouve la valeur qu’il utilisait avant le partage pour ce réglage.

En partage vertical à deux avec **wine-proton**, PartyDeck demande une
fenêtre sans bordure à la taille de chaque écran Gamescope. Au démarrage,
PartyDeck vérifie la taille des fenêtres du jeu et corrige les écarts.
Les autres runners conservent leur mode d’affichage.

Pour deux joueurs sur le même écran, l’onglet **Affichage** propose deux
préréglages indépendants, un pour le **partage horizontal** et un pour le
**partage vertical**. Vous pouvez les régler tous les deux sans modifier la
session. Au lancement, PartyDeck applique celui du partage choisi.

- **Automatique** règle le HUD à 140 % et les missions, textes et boutons à 160 %. Le champ de vision reste celui du jeu en horizontal et augmente de 45° en vertical.
- **Réglages par défaut du jeu** rétablit l’interface et le champ de vision du jeu pour cette orientation.
- **Personnalisé** affiche le champ de vision et la taille du HUD. Si le HUD est actif, vous pouvez aussi régler le texte des missions et les autres textes et boutons. Chaque orientation conserve ses valeurs quand vous changez de mode.

Les profils existants reprennent les réglages d’interface communs des deux
côtés. Si vous aviez forcé le champ de vision horizontal, ce partage passe
en **Personnalisé** pour conserver votre choix.

Les valeurs proposées vont de **−25° à +50°** en horizontal et de
**+0° à +60°** en vertical, par pas de 5°. Elles remplacent `ExtraGameFov`.
**+0°** correspond à la vue de base. Le moteur peut limiter les valeurs extrêmes.

#### HUD et menus en partage vertical ou horizontal

Dans **Affichage → Personnalisé**, **Taille du HUD** déplace la vie,
la progression et la mini-carte vers le haut, et les indicateurs
d’équipement vers le bas. Choisissez de **100 %** (déplacement seul) à
**160 %**, avec **140 %** par défaut. **Texte des missions**
redimensionne séparément les objectifs sous la mini-carte, de **100 %**
à **200 %**, avec **160 %** par défaut.

En horizontal, la vie et la liste des joueurs se placent près du bord gauche,
la mini-carte et les objectifs près du bord droit. Les barres d’XP restent centrées.

**Textes et boutons** règle les indications d’interaction, les
icônes de manette, les messages multijoueurs et les dialogues de **100 %**
à **200 %** (défaut **160 %**). À **100 %**, les indications gardent leur
taille d’origine. Pour rester dans la fenêtre, les fiches de tutoriel et de
contenu débloqué sont limitées à **160 %** en vertical et à environ **127 %**
en horizontal. Dans ce dernier cas, le texte sous les images est légèrement réduit
pour tenir dans le cadre.
Les dialogues sont limités à **165 %**.
Les bandeaux d’aide sont limités à **170 %**. Les missions gardent leur réglage séparé.

À **140 %** de HUD, le nom et la barre du coéquipier passent à **200 %**
dans la liste et sur le personnage. Les roues de sélection passent à **180 %**
en vertical et à environ **161 %** en horizontal.
À **100 %** de HUD, ces éléments gardent leur taille d’origine.

**Textes et boutons** agit aussi sur la carte, les quêtes,
l’inventaire, les plans, les compétences, le stockage et les tenues.
À **160 %**, PartyDeck agrandit les menus de **4 %** en vertical et de **24 %**
en horizontal, autour de leur centre. Les libellés du curseur de carte
gagnent **40 %** dans leur panneau. Dans **Quêtes**, le résumé,
le journal et les objectifs utilisent des caractères plus grands. Le résumé
est aussi plus clair. En horizontal, le fond noir couvre les listes de
l’inventaire, des plans, du stockage et des tenues. Le nombre de lignes
visibles s’adapte au zoom pour laisser les commandes du bas accessibles.
Dans **Tenues**, le calcul réserve aussi la place du sélecteur de personnage.
Les menus cessent de grandir au-delà de ce réglage. Choisissez **100 %**
pour garder leur apparence d’origine tout en conservant le placement du HUD.

Relancez la session après un changement. Pour retrouver la disposition et
les textes d’origine, choisissez **Réglage du jeu** pour la taille du HUD.
Le viseur, les repères du monde et le menu principal gardent leurs positions.
Le solo, les écrans individuels et les grilles conservent leur interface d’origine.

Pour la session, PartyDeck adapte `hud.xui` et, si disponibles,
`hud_overlay.xui`, les menus de jeu et les polices des fiches de tutoriel dans une copie privée
de `DW/Data3.pak`. Une fenêtre supplémentaire inconnue garde son aspect
d’origine sans désactiver le HUD.

#### Manette DualSense

Connectez vos DualSense ou DualSense Edge en USB ou Bluetooth avant de lancer la partie.
En multijoueur, PartyDeck active automatiquement le module XInput intégré pour chaque
DualSense détectée. Chaque joueur dispose d’une manette Xbox 360 virtuelle et le module
transmet ses commandes au premier emplacement XInput de sa fenêtre. Les anciens profils
en bénéficient aussi. Vous pouvez laisser le réglage HIDRAW tel quel.

Le jeu affiche les icônes Xbox. Les vibrations et les gâchettes adaptatives sont désactivées.
Si le jeu contient déjà une DLL XInput du même nom, PartyDeck la préserve et utilise
uniquement la manette virtuelle. Si `uinput` est indisponible, le runner prend le relais.

### Element TD 2 · Pad2Key

Choisissez ce profil dans le catalogue. Chaque manette dispose d’une souris
et d’un clavier virtuels que Gamescope réserve à sa fenêtre. Les deux sticks
déplacent le même curseur. Pour jouer avec une manette et un clavier physique, activez
**Clavier/souris utilisable comme joueur** dans **Session** et choisissez
**Clavier/souris · J2** dans **Attribution des contrôles**.

Dans **GUIDE**, sélectionnez **Ouvrir les commandes** avec **A** ou **Entrée**.
Passez du schéma des commandes à celui des combinaisons avec **Gauche / Droite**
ou **LB / RB**. **B** ou **Échap** revient à la fiche du jeu.

Les boutons suivent les repères Xbox. Maintenez **LB** avant d’appuyer sur
le bouton voulu. Vous pouvez enchaîner les raccourcis en gardant **LB** enfoncé.

| Bouton | Appui simple | Avec LB |
|---|---|---|
| A (en bas) | Clic gauche | D (Obscurité) |
| B (à droite) | Clic droit | W (Eau) |
| X | A (Garde) | F (Feu) |
| Y | C (Canon) | N (Nature) |
| RB | L (Lumière) | E (Terre) |
| R3 (clic du stick droit) | U (Améliorer) | P (Périodique) |

Cliquez sur le stick gauche (**L3**) pour vendre la tour sélectionnée (**X**).
La croix envoie les flèches du clavier et **Start**
envoie Échap. Vous pouvez maintenir les clics pour faire glisser le curseur.

En partie, appuyez sur **Select** (touche **View** avec les deux rectangles
sur Xbox) puis relâchez pour ouvrir la **Table des tours**. Pad2Key envoie
**Espace** au relâchement pour que **Select + Start** reste disponible pour
quitter la session si Select est votre touche de raccourci Batocera.

L’option **Icônes manette dans le HUD** est activée par défaut. Sur la barre
de construction, les raccourcis **A C L D W F N E P** deviennent **X**, **Y**,
**RB**, **LB + A**, **LB + B**, **LB + X**, **LB + Y**, **LB + RB** et **LB + R3**.
Les deux rectangles de **Select** remplacent **Espace** sur le dernier bouton.
Quand vous sélectionnez une tour, sa fiche reprend les six repères des éléments
et affiche **R3** pour l’améliorer (**U** au clavier) et **L3** pour la vendre
(**X** au clavier). Tous les boutons restent
cliquables. La fenêtre du joueur auquel vous avez attribué le clavier ou
la souris garde ses lettres. Un clavier partagé pour le chat
ne change pas les repères des joueurs à la manette.

Ces repères utilisent l’ordre standard des tours de la version 1.9.5. Si vous
avez changé les raccourcis dans le jeu, désactivez cette option et relancez
la partie pour retrouver les lettres. Les fichiers d’origine restent intacts.

À chaque lancement, PartyDeck utilise la disposition QWERTY américaine
dans les fenêtres pilotées à la manette. Avec les raccourcis par défaut
et le chat fermé, **X** sélectionne **Garde** et **LB + B** sélectionne
**Eau**. Un clavier partagé pour le chat suit aussi le QWERTY dans ces
fenêtres. Batocera et le joueur auquel vous avez attribué le clavier
et la souris conservent leur disposition habituelle.

**R2/RT** zoome et **L2/LT** dézoome dans la fenêtre du joueur. Un appui bref
envoie un cran de molette. Maintenez la gâchette pour continuer à zoomer
ou dézoomer. Les deux gâchettes enfoncées ensemble suspendent le zoom.

Dans **Options**, réglez séparément la vitesse du curseur pour chaque stick.
Le stick gauche conserve votre réglage de 50 à 200 %. Le stick droit démarre
à 100 %. Vous pouvez le désactiver ou choisir de 25 à 200 % par pas de 25.
Essayez 50 % à droite pour placer les tours avec précision. Si vous bougez
les deux sticks à la fois, le plus incliné commande le curseur.

Le profil intègre ces commandes et laisse votre fichier `.keys` solo intact.
Les contrôles virtuels de la Wine Toolbox sont désactivés pour ce profil.

À deux sur le même écran, l’un en haut et l’autre en bas, choisissez
**Options → Taille du HUD (horizontal)**. Les deux joueurs gardent la taille
d’origine à 100 % et peuvent passer à 110, 125, 150 ou 175 %. Essayez
**150 %** à 1920 × 540 par joueur, enregistrez puis relancez la partie.
Le classement, les ressources, les vagues, les commandes des tours et la
mini-carte s’agrandissent. Les dégâts s’affichent à côté des ressources.
PartyDeck limite l’agrandissement si la largeur disponible est insuffisante.
Les menus et le zoom sur la carte restent inchangés.

En multijoueur, **Options → Musique uniquement pour J1** est activé par
défaut. J1 garde son volume habituel et les autres joueurs conservent
leurs bruitages. Pour rétablir les volumes précédents, désactivez cette
option, enregistrez puis relancez le jeu. Un volume déjà réglé à zéro
dans le jeu reste à zéro.

À deux côte à côte, chaque joueur garde la résolution de sa moitié d’écran.
Sur la version 1.9.5, PartyDeck réduit automatiquement les sous-menus trop
larges, dont la liste des salons, le lobby et les réglages accessibles
depuis le menu principal ou depuis la pause en cours de partie. Dans les fenêtres
étroites, le tableau des joueurs se place en haut à gauche. Le sélecteur de
vagues et le bouton « Démarrer la partie » se trouvent côte à côte juste
en dessous. Les ressources et les dégâts restent à droite. À 960 × 1080 par
joueur, ces panneaux sont réduits de 20 %.
En bas, la barre de construction et la fiche de la tour sélectionnée
s’adaptent à l’espace libre à gauche de la mini-carte. Pour garder les
descriptions de Garde et de Canon à l’écran, PartyDeck décale ensemble
le fond, le texte et les icônes de la fiche vers la droite. À 960 × 1080,
la fiche garde sa taille. La mini-carte et le menu principal restent inchangés.
Ces ajustements durent uniquement le temps de la session.

À plusieurs, le **LAN privé** est activé par défaut. PartyDeck sélectionne la
région [auto-hébergée en réseau local](https://steamcommunity.com/app/1018830/allnews/)
dans le profil Wine actif de chaque joueur au lancement. Si le jeu contient
déjà les fichiers locaux `steam_settings/configs.user.ini` et `configs.main.ini`
dans `Element TD 2_Data/Plugins/x86_64`, chaque instance reçoit une identité
distincte (**PartyDeck J1**, **PartyDeck J2**…) et les adresses des autres joueurs.
L’archive d’origine reste intacte.

Un salon **Auto-hébergé (LAN)** peut rester absent de la liste des parties.
Attendez que chaque joueur soit au menu principal. Un seul joueur choisit
**Multijoueur → Créer partie**, puis clique sur **Inviter** sous la liste des
joueurs. Les autres restent au menu principal. PartyDeck configure l’envoi
et l’acceptation des invitations entre les joueurs de cette session.

Sur les installations qui utilisent déjà Goldberg, PartyDeck prépare sa
[version compatible avec les invitations](https://github.com/Detanup01/gbe_fork/releases/tag/release-2026_09_27)
et vérifie son empreinte SHA-256. Le premier lancement peut nécessiter Internet
pour ce téléchargement. Seules les fenêtres du LAN privé utilisent cette copie
temporaire. Si elle est indisponible, le module du jeu reste en place et le
bouton **Inviter** peut rester sans effet. Désactiver le LAN privé laisse
le choix de région et les invitations au jeu au prochain lancement.

### Autres jeux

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

## Développement

Les tests de régression sont disponibles dans le dépôt Git. Les archives de
distribution excluent les tests et les notes de développement.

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

### Sauvegarde complète de PartyDeck

Dans **Configurer Windows Party → Paramètres Windows Party → Sauvegardes PartyDeck**, créez une archive ou sélectionnez celle à restaurer dans `/userdata/backups/partydeck/`. Fermez les sessions de jeu avant l’opération. En terminal, le chemin peut aussi désigner une clé USB ou un partage monté.

```bash
/userdata/system/windows-party/windows-party sauvegarde exporter "/userdata/backups/partydeck/ma-session.zip"
/userdata/system/windows-party/windows-party sauvegarde importer "/userdata/backups/partydeck/ma-session.zip"
```

L’archive contient l’installation PartyDeck (profils, réglages, runtime, mods, dépendances et caches locaux), sa bibliothèque EmulationStation, les préfixes privés des joueurs et leurs sauvegardes. Sur une autre machine, installez d’abord PartyDeck et rendez les jeux et runners externes disponibles aux chemins utilisés par les profils. Importez uniquement vos propres archives de confiance, car elles contiennent aussi le lanceur et des exécutables. Prévoyez la place de décompresser l’archive en plus de l’installation existante. Les dossiers remplacés sont conservés à côté de leur emplacement initial avec le suffixe `.before-import-…`.
