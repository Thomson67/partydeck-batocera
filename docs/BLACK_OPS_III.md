# Black Ops III dans PartyDeck

[English](#english) · [Installation LAN](../README.md#lan-sur-deux-pc) · [Aide réseau](LAN.md)

## Online

1. Associez Black Ops III au configurateur. Dans **Session → Mode de jeu**, choisissez **Online** et lancez le jeu. Vous pouvez aussi ouvrir **PartyDeck Online** et sélectionner **Black Ops III** avec **LB/RB**.
2. **Gauche/droite** filtre les serveurs Ezz par mode. **X** ajoute ou retire un favori. **Y** actualise la liste. La fiche distingue les joueurs humains des bots. **Select** permet de saisir une IPv4 publique avec son port.
3. **A/Croix** ou **START** lance BOIII avec une manette. Passez l’écran titre ou les écrans de première configuration si nécessaire. Au menu en ligne, PartyDeck demande une seule connexion au serveur choisi. BOIII gère les contenus requis et la saisie éventuelle du mot de passe.
4. Pour héberger, choisissez **Créer un salon** en tête de liste ou appuyez sur **R3**.

Après avoir quitté une partie, ouvrez le navigateur de serveurs de BOIII et restez quelques secondes sur **ALL SERVERS** ou sur l’onglet du mode voulu. Si la liste est vide, PartyDeck demande à BOIII de réafficher les fiches reçues avec vos filtres. En l’absence de fiches exploitables, il relance la recherche jusqu’à deux fois par ouverture. Il ne rejoint pas automatiquement le serveur quitté. Les onglets **Récents**, **Favoris**, **Amis** et **LAN** restent indépendants.

Après une déconnexion, PartyDeck vérifie la liste de l’onglet ouvert même si le compteur précédent indique encore des serveurs. Sur **ALL SERVERS**, si les deux tentatives échouent, un message distingue une liste sans adresse reçue des adresses dont les fiches restent indisponibles. Les réponses tardives et les actualisations manuelles restent prises en compte tant que le navigateur est ouvert.

Au lancement, PartyDeck peut résoudre les noms des deux annuaires Ezz par défaut pour la durée de la session. Le fichier d’origine et les listes personnalisées sont conservés.

### Créer et rejoindre un groupe PartyDeck

- **Hôte** · **Non répertorié** conserve les invitations BOIII et la partie rapide. Pour apparaître dans PartyDeck, passez **Visibilité** sur **Public** avec **A**. Personnalisez le nom du salon ou gardez le pseudo Online proposé. Choisissez **Campagne**, **Zombies**, **Multijoueur** ou **Menu complet BOIII**, puis confirmez la publication. Pour les modes bonus, choisissez ensuite le mode dans le jeu. Seuls les modes offrant un groupe BOIII en ligne peuvent apparaître.
- **Avant de jouer** · Attendez **PARTY IS OPEN**. Si le groupe reste fermé, ouvrez-le dans BOIII. En campagne, attendez les invités à la sélection de mission. Fermer le groupe ou démarrer la carte retire l’annonce. Une coupure réseau peut la laisser visible pendant 270 secondes. Au retour, un groupe rouvert peut réapparaître pendant ce lancement.
- **Invité** · Appuyez sur **Y/Triangle** pour actualiser. Sélectionnez le groupe marqué **PartyDeck** et validez avec **A** ou **START**. Passez l’écran titre si nécessaire. **Restez au choix des modes** pour attendre l’hôte sans limite de temps. Choisissez un mode pour annuler la recherche.
- **Recherche du groupe** · Si l’hôte tarde à apparaître, si le groupe est fermé ou si le service Amis est indisponible, la recherche continue. Si BOIII ne lance pas la connexion, PartyDeck réessaie après 10, puis 20, puis 30 secondes entre les essais. « Connexion au groupe BOIII… » signifie que BOIII a accepté la demande et gère la suite. La liste d’amis habituelle est restaurée à la fermeture du jeu.
- **Identité BOIII** · Deux PC peuvent avoir le même identifiant malgré des pseudos différents. Dans un groupe PartyDeck, l’invité utilise l’identité secondaire de BOIII (`-alias`). Sur un serveur dédié Ezz, c’est le joueur qui rejoint son propre serveur depuis le panneau d’hébergement qui utilise cette identité. Son pseudo peut se terminer par `(A)`. Les joueurs qui rejoignent un serveur Ezz depuis la liste, les favoris ou une adresse gardent leur identité habituelle.
- **Serveur dédié Zombies** · Si la liste Ezz indique zéro joueur au moment de la sélection, PartyDeck attend 30 secondes au choix des modes avant de lancer la connexion ou de demander le mot de passe. Cela laisse le temps à l’hôte de charger la carte. Changer de mode annule l’attente. Si la liste indique déjà un joueur, la connexion est immédiate. Pour les serveurs dédiés Zombies identifiés dans la liste, le client invité utilise le port UDP local 27019. Aucune redirection supplémentaire à configurer sur la box.
- **Si la connexion échoue** · Vérifiez que l’hôte est encore au salon et que **PARTY IS OPEN** est affiché. Si les deux PC utilisent toujours le même code ami, vérifiez que PartyDeck est à jour sur le PC invité. Changer le pseudo ne change pas le code.
- **Confidentialité** · Le nom et le mode sont publics. L’annuaire affiche un identifiant temporaire. Toute personne qui demande à rejoindre un groupe public peut récupérer et conserver le code ami permanent de l’hôte. Choisissez **Non répertorié** pour éviter cette diffusion. PartyDeck conserve le nom, le mode et la visibilité. Chaque publication demande une nouvelle confirmation.

**Recréer un serveur** · Ouvrez **Créer un salon**. Le lanceur présélectionne votre dernier choix. **Serveur dédié Ezz** reste accessible quelle que soit la visibilité PartyDeck. Ses réglages sont indépendants du salon PartyDeck. Le nom, le port, l’annonce Ezz, le choix UPnP et la jonction au démarrage sont conservés. Multijoueur et Zombies gardent chacun leurs cartes et leur nombre de places. Retrouvez aussi les règles, les bots, la durée et le score en Multijoueur.

Avec **START**, confirmez l’annonce Ezz et, le cas échéant, la redirection temporaire du port. **B** annule. Le lanceur mémorise uniquement si un mot de passe était demandé. Ressaisissez-le ou validez volontairement le champ **Mot de passe** vide pour retirer la protection. Les anciens profils Ezz conservent leurs réglages disponibles. Les options absentes restent désactivées jusqu’à votre premier choix.

**Mot de passe** · Le cadenas signale un serveur Ezz protégé. BOIII demande le mot de passe pour le rejoindre. La commande **Créer un salon** ouvre les modes du jeu et les invitations. Elle ne permet pas de définir un mot de passe de groupe. Le code de PartyDeck Voice protège uniquement le groupe vocal.

### Filtrer les salons

Appuyez brièvement sur **Y/Triangle** pour actualiser ou maintenez la touche pour ouvrir les filtres (**F8** au clavier). Changez les valeurs avec gauche/droite. Le compteur indique le nombre de salons correspondants dans l’onglet. **A/Croix** applique les filtres, **B/Cercle** annule et **X/Carré** réinitialise les critères avant validation. Ils restent actifs dans les autres onglets jusqu’à la fermeture du lanceur.

**PartyDeck uniquement** conserve les annonces FH2 et BOIII de l’annuaire PartyDeck. **Ezz uniquement** conserve les serveurs Ezz. Les groupes PartyDeck apparaissent avant les serveurs Ezz. Le nombre de places et la latence des groupes sont inconnus. Désactivez ces deux filtres pour les voir. Les favoris et la saisie manuelle restent réservés aux adresses de serveurs.

L’annuaire interroge les deux listes publiques de [BOIII 3.1.0](https://github.com/Ezz-lol/boiii-free/releases/tag/v3.1.0) en UDP puis demande les fiches des serveurs annoncés. Il ne faut pas de compte playit.gg. Pour héberger et jouer sur le même PC, ouvrez **Créer un salon → Serveur dédié Ezz** et activez **Rejoindre au démarrage**. Si la liste est vide ou si le jeu reste au menu, le navigateur intégré de BOIII reste disponible. Les adresses ajoutées manuellement et les favoris absents de l’annuaire ne sont pas interrogés par PartyDeck.

### Choisir le vocal

Dans l’onglet BO3, appuyez sur **LT/L2** ou **F7** et validez avec **A/Croix**. PartyDeck conserve le choix pour les prochains lancements en ligne de BO3 sur ce PC.

- **Réglage du jeu** laisse BOIII utiliser sa préférence actuelle.
- **Activé** ou **Désactivé** règle le chat vocal natif au menu en ligne. Le microphone, le volume, le micro ouvert et la touche pour parler restent gérés par BOIII. Les règles du serveur s’appliquent.
- **Groupe privé PartyDeck** demande à BOIII de couper son vocal. Désignez un seul **hôte vocal**, même si tous les joueurs rejoignent le même serveur Ezz. L’hôte partage son code en privé. Les invités choisissent **Rejoindre le vocal** et entrent ce code. Laissez l’adresse vide sur le réseau local. À distance, les invités indiquent l’IPv4 de l’hôte vocal, joignable en UDP sur 48437 et 48438. Choisissez **Micro actif** ou **Écoute seule** et validez avec **START/Options**. Les périphériques et niveaux suivent les réglages généraux de PartyDeck Voice.

### Pseudo en ligne

**L3** ou **F4** modifie le pseudo Online partagé. BOIII le lit dès le démarrage dans une copie temporaire de ses préférences. Le lanceur affiche la forme utilisée en jeu, sans accents et limitée à 15 caractères. Un champ vide conserve le nom habituel de BOIII. Le pseudo partagé reste inchangé pour FH2 et PartyDeck Voice lors de la conversion. Les noms de Split et du LAN restent indépendants.

## LAN sur deux PC

**Qui lance la partie ?** J1 choisit le mode sur le PC hôte. En Zombies ou en Multijoueur, J1 peut lancer dès que chaque PC affiche ses propres joueurs. En Campagne, attendez que les deux écrans affichent les deux joueurs dans le même salon.

Dans le configurateur, sélectionnez BO3 et appuyez sur **R3** ou **F1**. Le guide s’ouvre sur **Jeu local** en Split et sur **LAN à deux PC** en LAN. **A** ou **Entrée** change de page. **Gauche** affiche le jeu local, **droite** le LAN. **B** ou **Échap** ferme le guide. La consultation du guide ne change aucun réglage.

## Préparer les deux PC

1. Utilisez la même version de PartyDeck et les mêmes cartes sur les deux PC. Allumez les manettes avant de lancer le jeu. Une seule instance de BOIII tourne par PC.
2. Sur les deux PC, choisissez **Session → Mode de jeu → LAN**. Dans **Rôle de ce PC**, choisissez **Héberger la partie** chez J1 et **Rejoindre la partie** chez les invités. Conservez la même association LAN des deux côtés.
3. Réglez **Joueurs sur ce PC** selon le tableau ou utilisez **Automatique** et vérifiez le décompte. Si le clavier ajoute un joueur, désactivez **Clavier/souris utilisable comme joueur**.
4. Laissez **Démarrer hors ligne** activé dans les options BO3. PartyDeck relie les deux PC en réseau local. Lancez le profil sur les deux PC. Avec les réglages par défaut, vous avez 150 secondes pour lancer le second.
5. Le nom du chef invité peut se terminer par `(A)`. BOIII attribue les noms avec une ou deux manettes. À trois ou quatre sur un même PC, Local Splitscreen utilise les noms du profil.

## Zombies et Multijoueur

Le premier nombre désigne le PC hôte. Le second désigne le PC invité. Les numéros ci-dessous indiquent les joueurs à l’écran. L’ordre physique des manettes peut varier.

| Répartition | Chez J1 | Chez les invités | Première carte Zombies chez J1 |
|---|---|---|---|
| **3 + 1** | J1, J2, J3 | J4 seul | Lancez à **3/4** |
| **2 + 2** | J1, J2 | J3, J4 | Lancez à **2/4** |
| **1 + 1** | J1 seul | J2 seul | Lancez à **1/4** |

1. Au choix du mode, appuyez sur **A** avec la deuxième manette de chaque PC qui en possède une. **Seul J1 ouvre Zombies ou Multijoueur.** Le PC invité attend au choix du mode et PartyDeck prépare la jonction.
2. Dans le salon du mode, ajoutez avec **A** la troisième manette locale et, si nécessaire, la quatrième. Vérifiez les noms sur chaque écran. En 2 + 2, deux noms par écran suffisent. La carte affichée chez l’invité peut encore différer.
3. J1 choisit la carte, les règles puis **Lancer partie**. Les invités rejoignent automatiquement pendant le chargement ou à l’entrée en jeu. En match à mort par équipe, laissez le jeu affecter l’équipe puis validez la classe avec **A**.
4. Pour rejouer avec le même groupe, fermez le rapport de bataille et relancez depuis J1. Pour passer de Zombies à Multijoueur en 3 + 1, J1 revient au choix des modes avec **B** et choisit le nouveau mode. J4 peut laisser sa manette au repos.

### Quitter le salon et revenir

Utilisez **B** sur la manette du joueur secondaire dans le salon, puis **A** sur la même manette pour revenir. Attendez la mise à jour des noms avant de lancer. **B sur J1** commande la sortie du salon. Éteindre une manette peut laisser sa place occupée.

- **3 + 1 avec le module du trio.** Après une carte, J2 peut partir en laissant J1 et J3. J3 peut partir en laissant J1 et J2. J1 peut alors jouer une carte en **2 + 1** avec J4. Pour revenir en **3 + 1**, appuyez sur **A** et attendez les trois noms locaux. Si le premier **B** a seulement fermé un écran, relâchez-le puis réessayez une fois dans le salon. Si les deux secondaires sont partis, faites-en revenir un avant de lancer.
- **2 + 2 avec le module des duos.** J2 et J4 sont les seconds joueurs de leur PC. Quand J2 part et revient dans le salon partagé, le compteur peut passer de 4 à 3 puis à 4. Quand J4 revient, le PC invité peut retourner au choix des modes. Dès que chaque écran montre deux noms, J1 lance. Les invités rejoignent automatiquement.
- **1 + 1 ou 2 + 2 en cours de partie.** Si le chef invité choisit **Quitter partie**, tout son groupe sort. J1 peut continuer. Les invités peuvent rester au choix des modes jusqu’au prochain lancement de J1. La jonction reprend automatiquement. Une perte complète du serveur interrompt la carte.

## Campagne en 1 + 1

Avec une manette et un personnage par PC, démarrez les deux jeux hors ligne en LAN. Si BO3 demande la création d’un personnage au premier lancement, terminez cette étape sur le profil concerné.

1. J1 ouvre **Campagne**. J2 attend au choix du mode. PartyDeck ouvre la campagne et rejoint automatiquement le salon de J1.
2. Attendez **2 joueurs** sur les deux écrans. J1 est chef de groupe. J2 voit **Aperçu mission**.
3. Chez J1, choisissez **Reprendre l’histoire** pour continuer une campagne existante. J2 n’a rien à valider. Pour voir le prologue en entier à deux, laissez la cinématique se terminer.

Le [complément audio du prologue](../plugins/BO3/README.md#campagne-lan-en-11) utilise les pistes locales de J2. Le volume peut différer. Si des pistes manquent ou sur les autres missions, gardez le son de J1.

## Problèmes connus

| À l’écran | Marche à suivre |
|---|---|
| `EXE_CONFIGSTRINGMISMATCH3` chez les invités après **Quitter partie** en Multijoueur | Validez **OK**. Vérifiez que le ou les noms locaux restent affichés. Attendez la prochaine carte de J1. Le groupe a pu rejouer en 1 + 1 et 2 + 2. |
| **0 joueur** chez J2 après fermeture de BO3 par J1 en pleine mission | Quittez la mission avant de fermer BO3. Si le salon reste vide après **OK**, évitez **Reformer le groupe** et les retraits forcés. Pour repartir, relancez la session LAN sur les deux PC. La récupération sans redémarrage reste à vérifier. |

## Version de référence

Le tag [bo3-lan-1d02f1b](https://github.com/Thomson67/partydeck-batocera/tree/bo3-lan-1d02f1b) désigne le code de jeu testé sur `test/lan` avec BOIII 3.1.0 et Local Splitscreen 2.8.0. Les deux pages du guide sont un ajout ultérieur.

Depuis la version 1.5.0, l’installateur récupère [PartyDeck BO3 LAN 1.0.0](https://github.com/Thomson67/partydeck-dependencies/releases/tag/PartyDeck-BO3-LAN-v1.0.0) sur chaque PC. Les DLL correspondent à la référence ci-dessus. L’installation automatique est postérieure au tag. Laissez le ZIP d’origine de Local Splitscreen intact. Aucune copie manuelle n’est nécessaire.

Les [modules LAN](../plugins/BO3/lan/README.md) sont installés avec leur notice dans `/userdata/system/windows-party/plugins/BO3/`. Le mode 3 + 1 utilise `bo3-pd-lan-experiment.dll` chez J1 et le 2 + 2 utilise `bo3-pd-native.dll` sur les deux PC. Le 1 + 1 et le Split local conservent leur fonctionnement habituel.

PartyDeck vérifie la taille et le SHA-256 de chaque fichier. Si une DLL manque, PartyDeck utilise son cache ou télécharge le paquet. Si les deux sources sont indisponibles, le journal signale une installation différée. PartyDeck réessaie au lancement LAN concerné. Sans le module du trio, le groupe reste fixe après la première carte. Sans le module des duos, le retour d’un joueur peut échouer.

Les essais ont porté sur Shangri-La en Zombies, Knockout ou Combine en Multijoueur selon la répartition, et le prologue de campagne en 1 + 1. La coupure de manettes a été simulée sur les relais en 2 + 2. Les coupures Bluetooth physiques, toutes les cartes et le Multijoueur à huit restent à vérifier.

## English

[LAN setup](../README.en.md#two-pc-lan) · [Network troubleshooting](LAN.md#english)

### BOIII Online

1. Link Black Ops III in the configurator. Choose **Session → Game mode → Online** and launch the game, or open **PartyDeck Online** and switch to **Black Ops III** with **LB/RB**.
2. Use **left/right** to filter Ezz servers by mode, **X** to toggle a favorite, **Y** to refresh and **Select** to enter a public IPv4 address and port. Player counts exclude bots.
3. Press **A/Cross** or **START** to launch with one controller. Complete any title or first-run prompts. Once the online menu is ready, PartyDeck requests a single connection. BOIII handles passwords and required content.
4. To host, select **Create a lobby** at the top or press **R3**.

After leaving a match, open the BOIII server browser and stay on **ALL SERVERS** or the desired game mode for a few seconds. If the list is empty, PartyDeck asks BOIII to rebuild it from the received server details using your filters. If no usable details arrive, it retries the search up to twice per browser opening. It will not automatically rejoin the server you left. **Recent**, **Favorites**, **Friends** and **LAN** remain independent.

After a disconnect, PartyDeck checks the current list even if the previous counter still shows servers. On **ALL SERVERS**, if both retries fail, a message distinguishes missing server addresses from missing server details. Late replies and manual refreshes are still processed while the browser is open.

At launch, PartyDeck can resolve the two default Ezz directory names for this session. It preserves the original file and custom lists.

### Host and join a PartyDeck group

- **Host** · Keep **Unlisted** for BOIII invitations and quick match. Press **A** on **Visibility** to switch to **Public**. Name the lobby or keep the suggested Online nickname. Select **Campaign**, **Zombies**, **Multiplayer** or **Full BOIII menu** and confirm the listing. For bonus modes, select the mode in the game. Listing requires a mode with a joinable online BOIII party.
- **Before starting** · Wait for **PARTY IS OPEN**. If it stays closed, open the party in BOIII. For Campaign, wait for guests on the mission selection screen. Closing the party or starting a map withdraws the listing. After a network failure it may linger for 270 seconds. A reopened party can appear again during the same launch.
- **Guest** · Press **Y/Triangle** to refresh. Choose the group labelled **PartyDeck** and press **A** or **START**. Complete any title prompts and **stay at mode selection** to wait for the host without a time limit. Choose a mode to cancel the search.
- **Looking for the party** · The search continues if the host is slow to appear, the party is closed or Friends is unavailable. If BOIII does not start the connection, PartyDeck waits 10 seconds before retrying, then 20, then 30 seconds between attempts. “Joining the BOIII party…” means BOIII has accepted the request and handles the connection from there. Exit the game to recover your usual friends list.
- **BOIII identity** · Two PCs can share the same identifier even with different nicknames. In a PartyDeck group, the guest uses BOIII’s alternate identity (`-alias`). On a dedicated Ezz server, the local player uses this identity when joining their own server from the hosting panel. Their nickname may end in `(A)`. Players joining an Ezz server from the list, favorites or an address keep their usual identity.
- **Dedicated Zombies servers** · If the Ezz listing shows zero players when selected, PartyDeck waits 30 seconds at mode selection before connecting or asking for the password. This gives the host time to load the map. Selecting a mode cancels the wait. If the listing already shows a player, the connection starts immediately. For dedicated Zombies servers identified in the list, the guest uses local UDP port 27019. No additional port forwarding is required.
- **If joining fails** · Check that the host is still in the lobby with **PARTY IS OPEN** displayed. If both PCs still use the same friend code, check that PartyDeck is up to date on the guest PC. Changing your nickname does not change the code.
- **Privacy** · Names and modes are public. The directory shows a temporary ID. Anyone requesting to join a public party can obtain and keep the host’s permanent friend code. Keep **Unlisted** to avoid sharing it. PartyDeck remembers the name, mode and visibility. Each public launch requires fresh confirmation.

**Host again** · Open **Create room** to return to your last choice. **Ezz dedicated server** remains available regardless of PartyDeck visibility. It keeps its own name, port, Ezz listing, UPnP preference and join-on-start setting. Multiplayer and Zombies each remember their map rotation and slots. Multiplayer also keeps rules, bots, time and score limits.

Press **START** to review and confirm the Ezz listing and optional temporary port forwarding. **B** cancels. The launcher remembers only whether a password was required. Re-enter it or explicitly submit a blank **Password** field to remove protection. Existing Ezz profiles retain their available settings. Previously unsaved options start off until you choose them.

**Passwords** · The lock icon marks a password-protected Ezz server. BOIII prompts you when you join. **Create a lobby** opens game modes and invitations without a party password field. The PartyDeck Voice code applies to voice chat only.

#### Filter lobbies

Tap **Y/Triangle** to refresh or hold it for filters (**F8** on the keyboard). Use left/right to change each setting. The counter shows matches in this tab. **A/Cross** applies, **B/Circle** cancels and **X/Square** resets before applying. Filters apply across tabs until you close the launcher.

**PartyDeck only** shows FH2 and BOIII groups listed in the PartyDeck directory. **Ezz only** shows Ezz servers. PartyDeck groups appear first. Their latency and free slot count are unknown, so clear those filters to see them. Favorites and manual entry apply to server addresses.

PartyDeck uses the public [BOIII 3.1.0](https://github.com/Ezz-lol/boiii-free/releases/tag/v3.1.0) UDP directories and requests details from listed servers only. No playit.gg account is required. To host and play on the same PC, open **Create a lobby → Ezz dedicated server** and enable **Join on startup**. If the list is empty or the game stays at the menu, use the built-in BOIII browser. Manual addresses and unlisted favorites are available without a status query.

#### Choose voice chat

In the BO3 tab, press **LT/L2** or **F7** and confirm with **A/Cross**. The choice is saved for future BO3 Online launches on this PC.

- **In-game setting** leaves the current BOIII preference in place.
- **Enabled** and **Disabled** set native voice chat at the online menu. BOIII controls microphone selection, volume and push-to-talk. Server rules apply.
- **Private PartyDeck group** asks BOIII to disable game chat. Pick one voice host, even if everyone joins the same Ezz server. The host privately shares the group code. Guests choose **Join voice chat** and enter this code. Leave the address blank on the same local network. Remote guests need the voice host’s IPv4 address and direct UDP connectivity on ports 48437 and 48438. Choose your mic or listening mode and confirm with **START/Options**. Audio devices and levels follow the shared PartyDeck Voice settings.

#### Online nickname

**L3** or **F4** changes the shared Online nickname. BOIII reads it at startup from a temporary copy of its preferences. The launcher shows the in-game version, without accents and limited to 15 characters. Leave it blank to keep your usual BOIII name. FH2 and PartyDeck Voice retain the original spelling. Local and LAN player names stay independent.

### Two-PC LAN

**Who starts the game?** P1 chooses the mode on the host PC. In Zombies and Multiplayer, start when each PC shows its own local players. In Campaign, wait until both screens show both players in the same lobby.

In the configurator, select BO3 and press **R3** or **F1**. The guide opens on **Local play** in Split mode and **Two-PC LAN** in LAN mode. **A** or **Enter** switches pages. **Left** shows local play, **right** shows LAN. **B** or **Esc** closes the guide. Reading the guide leaves the profile unchanged.

### Set up both PCs

1. Use matching PartyDeck versions and maps. Turn on the controllers before launch. Each PC runs a single instance of BOIII.
2. Select **Session → Game mode → LAN** on both PCs. Set **This PC’s role** to **Host game** for P1 and **Join game** on the guest PC. Use the same LAN pairing method.
3. Set **Players on this PC** using the table or choose **Automatic** and check the count. If the keyboard adds an extra player, disable **Allow keyboard/mouse as a player**.
4. Keep **Start offline** enabled in BO3 options. PartyDeck connects the PCs over LAN. Launch the profile on both PCs within the default 150-second window.
5. The guest leader’s name may end in `(A)`. BOIII handles names with one or two controllers. With three or four on one PC, Local Splitscreen uses names from the profile.

### Zombies and Multiplayer

The host count comes first. Player numbers refer to the players on screen. Physical controller order can vary.

| Players | Host PC | Guest PC | First Zombies map on P1’s screen |
|---|---|---|---|
| **3 + 1** | P1, P2, P3 | P4 alone | Start at **3/4** |
| **2 + 2** | P1, P2 | P3, P4 | Start at **2/4** |
| **1 + 1** | P1 alone | P2 alone | Start at **1/4** |

1. At mode selection, press **A** on each PC’s second controller if present. **Only P1 opens Zombies or Multiplayer.** The guest PC waits at mode selection while PartyDeck prepares to join.
2. In the mode lobby, press **A** on the third local controller and the fourth if needed. Check both screens. Two names per screen are enough in 2 + 2. The guest map preview can still differ.
3. P1 chooses the map and rules, then **Start Game**. Guests join automatically while P1 loads the map or enters the game. In Team Deathmatch, wait for team assignment, then press **A** to confirm your class.
4. To play again with the same group, dismiss the after-action report and start from P1. To switch from Zombies to Multiplayer in 3 + 1, P1 presses **B** to return to mode selection and picks the new mode. P4 can wait.

### Leaving and rejoining

In the lobby, press **B** on a secondary controller to leave and **A** on that controller to return. Check names before starting. **B on P1** exits the lobby. Switching off a controller can leave its seat occupied.

- **3 + 1 with the trio plugin.** After a map, P2 can leave P1 and P3 together, or P3 can leave P1 and P2 together. P1 can play a **2 + 1** map with P4. To restore **3 + 1**, press **A** and wait for three local names. If **B** only closed a screen, release it and try once in the lobby. If both secondary players left, bring one back before starting.
- **2 + 2 with the pairs plugin.** P2 and P4 are the secondary players on their respective PCs. When P2 leaves and returns in the shared lobby, the count can go from 4 to 3 and back to 4. P4’s return may take the guest PC back to mode selection. Once each screen shows two names, P1 can start. Both guests join automatically.
- **During a match in 1 + 1 or 2 + 2.** When the guest leader selects **Leave Game**, that PC’s group leaves together. P1 can keep playing. Guests can wait at mode selection until P1 starts the next map. They rejoin automatically. Losing the server ends the match.

### Campaign in 1 + 1

Use one controller and one character per PC. Start both games offline over LAN. Complete character creation on each profile if prompted.

1. P1 opens **Campaign**. P2 waits at mode selection. PartyDeck opens Campaign and joins P1’s lobby automatically.
2. Wait for **2 players** on both screens. P1 leads the party. P2 sees **Mission Overview**.
3. P1 selects **Resume Story** to continue an existing campaign. P2 can wait. Let the cutscene play through to see the entire prologue together.

[Prologue audio](../plugins/BO3/README.md#lan-campaign-with-one-player-per-pc) uses local tracks on P2. Volume may differ. Keep P1’s sound on if tracks are missing or for other missions.

### Known issues

| Symptom | What to do |
|---|---|
| `EXE_CONFIGSTRINGMISMATCH3` on the guest PC after **Leave Game** in Multiplayer | Press **OK**. Check the local names. Wait for P1’s next map. Both 1 + 1 and 2 + 2 groups were able to play again. |
| **0 players** on P2 after P1 closes BO3 during a mission | Leave the mission before closing BO3. If the lobby stays empty after **OK**, avoid **Rebuild party** and forced removals. Restart the LAN session on both PCs. Recovery without a restart remains unverified. |

### Reference version

Tag [bo3-lan-1d02f1b](https://github.com/Thomson67/partydeck-batocera/tree/bo3-lan-1d02f1b) identifies the gameplay code tested on `test/lan` with BOIII 3.1.0 and Local Splitscreen 2.8.0. The two-page guide was added later.

Starting with version 1.5.0, the installer downloads [PartyDeck BO3 LAN 1.0.0](https://github.com/Thomson67/partydeck-dependencies/releases/tag/PartyDeck-BO3-LAN-v1.0.0) on each PC. The DLLs match the tested version above. Automatic installation was added after the tag. Leave the original Local Splitscreen ZIP untouched. No manual copying is required.

The [LAN plugins](../plugins/BO3/lan/README.md) and their notices are installed under `/userdata/system/windows-party/plugins/BO3/`. The 3 + 1 setup uses `bo3-pd-lan-experiment.dll` on the host. The 2 + 2 setup uses `bo3-pd-native.dll` on both PCs. The 1 + 1 and local Split modes keep their usual behavior.

PartyDeck checks file sizes and SHA-256 digests. Missing plugins are restored from cache or downloaded. If neither source is available, the log reports a deferred installation. PartyDeck retries before the next relevant LAN session. Without the trio plugin, the trio stays fixed after the first map. Without the pairs plugin, a player may fail to rejoin.

Tests covered Shangri-La in Zombies, Knockout or Combine in Multiplayer depending on the setup, and the 1 + 1 Campaign prologue. Controller loss was simulated at the relay level in 2 + 2. Physical Bluetooth outages, every map and eight-player Multiplayer remain unverified.
