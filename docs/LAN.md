# Essais LAN sur deux PC Batocera

[English](#english) · [Installation de la branche de test](../README.md#test-lan-sur-deux-pc)

## Vérifier la liaison sans jeu

Dans deux terminaux SSH, exécutez la première commande sur l’hôte puis la seconde sur l’invité. Le diagnostic recherche automatiquement l’autre PC, sans code à saisir. Ce test indépendant ne modifie aucun profil.

```bash
python3 /userdata/system/windows-party/partydeck_lan.py host
```

```bash
python3 /userdata/system/windows-party/partydeck_lan.py guest
```

Pour tester la détection des périphériques sans lancer de jeu, allumez les manettes puis utilisez `host --players auto` et `guest --players auto`. Ajoutez `--pads-only` pour ignorer le clavier et la souris sur le PC concerné. Le diagnostic utilise les règles du Split avec attribution automatique et un plafond de huit joueurs. Il ne lit aucun profil.

Pour tester les huit joueurs sans manettes ni jeu, utilisez ces commandes à la place. Le nombre après `--players` peut varier de 1 à 4 indépendamment sur chaque PC.

```bash
# Hôte / Host
python3 /userdata/system/windows-party/partydeck_lan.py host --players 4
```

```bash
# Invité / Guest
python3 /userdata/system/windows-party/partydeck_lan.py guest --players 4
```

Attendez **LAN vérifié entre les deux PC** sur les deux terminaux. Le test ouvre le même port UDP pour chaque joueur, vérifie que chacun reçoit les messages de tous les autres et libère les interfaces. En cas d’échec, gardez les deux sorties.

- **Second PC introuvable** — vérifiez que les deux PC sont à jour, les rôles opposés et la communication entre appareils sur le réseau. Si la diffusion est filtrée, relancez le test avec l’IPv4 réelle de l’hôte après `guest`, par exemple `guest 192.168.1.40`. La même option existe dans Session.
- **Pont indisponible** — vérifiez `ls -l /dev/net/tun` et la disponibilité des espaces réseau, du bridge et de veth sur chaque version de Batocera.
- **Association réussie, trafic du jeu bloqué** — transmettez les deux sorties du test avec les compteurs TX/RX. En jeu, les journaux sont dans `/userdata/system/windows-party/logs/`.

Si plusieurs hôtes sont disponibles en SSH, ajoutez l’IP choisie après `guest`. Pour tester le mode manuel, lancez `host --manual` et `guest --manual` puis recopiez le code temporaire.

Utilisez un réseau local de confiance. La découverte passe par UDP 39754 sur l’hôte. En automatique, tout PC du réseau local qui lance un profil compatible peut rejoindre la partie pendant la première attente. La clé temporaire est envoyée directement à l’invité. Le code manuel enregistré reste sur le PC. Pour contrôler les accès, choisissez **Association LAN → Code manuel** sur les deux PC. Dans les deux modes, le trafic du jeu reste en clair. Aucune redirection de port sur la box n’est nécessaire. Les jeux utilisent un réseau virtuel commun isolé d’Internet. Préparez sur chaque PC les téléchargements de premier lancement qui nécessitent Internet dans le jeu. Une perte de liaison laisse les jeux ouverts pour permettre de sauvegarder.

## Rejoindre J1 en cours de jeu

**Les deux PC ont démarré ensemble.** Si l’invité quitte le jeu, laissez J1 en jeu et relancez seulement le profil de l’invité. PartyDeck rétablit le LAN pour tous les profils, y compris en hybride. Gardez le même nombre de joueurs sur le second PC. En 2 + 2, l’hôte conserve J1 et J2 et l’invité retrouve J3 et J4. Si nécessaire, fixez **Joueurs sur ce PC** au nombre indiqué par PartyDeck.

En automatique, l’hôte attend le retour de l’IPv4 du premier invité. En association manuelle, réutilisez le même code. Après une coupure réseau, l’hôte peut mettre une vingtaine de secondes à détecter le départ. La liaison est vérifiée à chaque retour. Certains jeux exigent de revenir au salon ou d’attendre la carte suivante.

**Essai avec CelesteNet.** Démarrez ensemble, entrez dans le même chapitre puis quittez Céleste sur le PC invité. Laissez le serveur tourner sur J1. Relancez Céleste sur le PC invité et rejoignez le même chapitre. Avec la connexion automatique activée, PartyDeck demande à Everest de se reconnecter.

**J1 veut jouer avant la première arrivée du PC invité.**

Sur le PC de J1, choisissez **Session → Mode de jeu → LAN**, **Héberger la partie**, puis **Démarrage de l’hôte → Démarrer sans attendre**. Chargez la campagne ou le monde comme d’habitude. Sur le second PC, choisissez **LAN → Rejoindre la partie** et lancez le même jeu quand vous voulez. Pour Borderlands GOTY Enhanced, attendez que J1 puisse se déplacer, puis validez le personnage de l’invité. La jonction automatique reste active.

Cette option expérimentale est disponible pour Forza Horizon 2, SM64CoopDX, Borderlands GOTY Enhanced, Borderlands 2, CelesteNet, Zelda Story Co-op, Don’t Starve Together et Diablo II Resurrected. Elle se choisit avant le lancement. Une session lancée en Split seul ne peut pas passer en LAN en cours de jeu.

- **Attendre l’invité** reste le réglage par défaut. Les deux PC peuvent alors équilibrer les places avant de lancer le jeu.
- **Démarrer sans attendre** fixe les places de l’hôte au lancement. Si le jeu accepte quatre joueurs et que J1 et J2 partagent le premier PC, il reste deux places. Sur le second PC, **Automatique** limite les joueurs à ces places. Un nombre fixe trop élevé empêche la connexion.
- Un seul PC invité peut se connecter à la fois. Après son départ, l’hôte reste disponible tant que la session PartyDeck est ouverte. Relancez le jeu côté invité pour réessayer. Après une coupure réseau, la détection du départ peut prendre une vingtaine de secondes. Le jeu doit encore accepter de nouveaux joueurs.
- Avec **Démarrer sans attendre** et l’association automatique, un autre PC compatible du réseau local peut prendre la place libre. Utilisez le code manuel sur les deux PC pour réserver la partie aux personnes qui le connaissent.

## Détection des joueurs

Mettez les deux PC à jour. Dans **Session → Joueurs sur ce PC**, sélectionnez **Automatique** sur l’un des PC ou sur les deux. Ce réglage est indépendant de l’association LAN automatique ou par code. Les nouveaux profils démarrent avec ce choix. Les nombres déjà enregistrés restent fixes jusqu’à ce que vous les changiez.

- Allumez les manettes avant le lancement. PartyDeck détecte jusqu’à quatre joueurs locaux. Le nombre retenu pour cette partie ne remplace jamais le réglage automatique.
- Avec **Attribution des contrôles → Automatique**, une manette plus un clavier et une souris autorisés donnent deux joueurs. Sans manette, le duo clavier/souris peut jouer seul. Avec au moins deux manettes, seules les manettes sont affectées aux joueurs. Pour compter uniquement les manettes, désactivez **Clavier/souris utilisable comme joueur**.
- Si le jeu manque de places, PartyDeck conserve les nombres fixes. Quand les deux côtés sont automatiques, les manettes passent avant un duo clavier/souris ajouté automatiquement en deuxième place. PartyDeck équilibre ensuite les places. Pour un jeu à quatre, trois manettes de chaque côté donnent 2 + 2. Avec trois places fixes sur un PC, l’autre en obtient une. Deux nombres fixes incompatibles déclenchent une erreur.
- L’écran d’attente affiche les commandes locales, puis le nombre retenu de chaque côté. Le premier numéro sur le second PC dépend du nombre de joueurs chez l’hôte. Gardez une répartition fixe pour retrouver les mêmes numéros de sauvegarde.

## Affichage en LAN et en hybride

PartyDeck applique les réglages visuels du Split selon le nombre de joueurs **sur chaque écran**. Dans une partie à 1 + 2, le joueur seul garde l’affichage du jeu. Les deux autres retrouvent leurs réglages de Split pour le HUD, les textes et la caméra. Inverser les rôles hôte et invité ne change rien à cette règle. Les choix du profil restent enregistrés pour la prochaine partie en écran partagé.

Dans **Left 4 Dead 2 → Options**, laissez les trois champs de vision sur **Auto** pour adapter la vue à chaque écran. J1 seul sur le premier écran utilise **90°**. Sur le second écran, J2 et J3 utilisent **75°** en partage horizontal ou **105°** en vertical. La grille utilise la valeur du plein écran. Pour confier un affichage à L4D2, sélectionnez **Réglage du jeu** pour cet affichage.

## Limites LAN par profil

Dans **Session**, vous pouvez aussi choisir de un à quatre joueurs par PC. PartyDeck réserve au moins une place au second PC et vérifie la somme lors de l’association. Par exemple, un profil à six accepte 4 + 2, 3 + 3 et 2 + 4. En Split seul, le plafond reste de quatre sur un PC, dans la limite du jeu.

| Profil ou mode | Total sur les deux PC | Conditions |
| --- | ---: | --- |
| Fable III | 2 | Un joueur par PC. |
| Borderlands 2, Borderlands GOTY Enhanced, Dying Light, Hollow Knight HKMultiplayer | 4 | Jusqu’à 3 + 1 ou 2 + 2. |
| Don’t Starve Together | 6 | Vérifiez les places disponibles dans le monde hors ligne. |
| NFS Underground 2 | 6 | Choisissez une course URL à cinq ou six. Les autres courses sont limitées à quatre. |
| SM64CoopDX, CelesteNet, Zelda Story Co-op, Diablo II Resurrected, Element TD 2 | 8 | Les réglages du serveur ou du salon peuvent limiter le nombre de places. |
| [Forza Horizon 2](FH2.md) | 8 en test | GE-Proton-UMU requis. Dans Social, choisissez tous le même mode que J1 puis validez avec X. |
| NFS Most Wanted 2005 | 4 ou 8 | J1 choisit le mode pour les deux PC. Courses LAN à 2–4 ou Campagne Together à 2–8. Pour changer de mode, quittez le jeu sur les deux PC et relancez-le depuis PartyDeck. |
| Left 4 Dead 2 | 4 ou 8 | Campagne et coopération à quatre. Au-delà, le sélecteur propose les modes compatibles à deux équipes. |
| Black Ops | 4 ou 8 | Zombies à quatre. Au-delà, seul Multijoueur est proposé. |
| Black Ops II | 8 | Zombies à cinq ou plus reste expérimental sur les cartes compatibles Plutonium, sans bots. Revenez à quatre si la carte échoue. |
| Black Ops III | 8 en test | Zombies à 4 au total, campagne à 2 par PC. En Multijoueur, vérifiez les places disponibles pour le mode choisi. |
| Standard | 8 en test | Respectez la limite du jeu et du serveur. PartyDeck ne peut pas la détecter automatiquement. |

Ces plafonds indiquent ce que PartyDeck autorise sur la branche de test. Pour les modes choisis dans le jeu, vérifiez directement les places du salon. Avec 4 + 4, conservez J1 à J4 sur l’hôte et J5 à J8 sur l’invité pour retrouver vos sauvegardes. Black Ops III utilise une seule instance par PC.

## Essais en jeu

Dans **Session**, choisissez **Héberger la partie** et **Rejoindre la partie**. Pour jouer sans code, choisissez **Association LAN → Automatique** sur les deux PC. S’il y a plusieurs parties compatibles, sélectionnez l’IPv4 de l’hôte avec les flèches ou la croix directionnelle et validez. Avec le profil standard, les fichiers de jeu doivent avoir le même nom hors extension. Si leurs noms diffèrent, choisissez **Code manuel** sur les deux PC.

Pour tous les jeux, ouvrez **Paramètres → Code LAN global** et saisissez le même code sur chaque PC (10 à 24 lettres ou chiffres, sans distinction de casse). Laissez **Association LAN** sur **Auto** dans ES. Un choix explicite **Détection automatique** dans ES reste prioritaire. Videz le champ global et validez pour revenir aux réglages par jeu. Le code est conservé dans `/userdata/system/windows-party/lan-code` et dans les sauvegardes complètes de PartyDeck. Il apparaît uniquement à l’édition.

Installez les mêmes versions de jeu et de mods. Utilisez le même profil, le même port et les mêmes choix d’automatisation. En LAN le premier joueur du PC hôte est J1. Quand le jeu demande une adresse pour rejoindre J1, entrez **192.168.247.11**. Le champ IPv4 de PartyDeck sert à localiser le PC physique sur votre réseau domestique.

Les comportements ci-dessous sont à valider sur deux machines. Le test SSH seul ne valide aucun jeu.

| Profil | Premier essai conseillé |
| --- | --- |
| SM64CoopDX | Activez l’hébergement automatique. Essayez 4 + 1, puis 4 + 4 et vérifiez les noms de J5 à J8. |
| Left 4 Dead 2 | J1 choisit la campagne. Les invités démarrent avec J1 par défaut. Pour un hôte plus lent ou un choix en jeu, réglez **Options → Démarrage des invités LAN → Attendre la carte** sur le PC invité. |
| Borderlands 2 | Activez la connexion SDK, puis chargez la campagne sur J1. |
| Borderlands GOTY Enhanced | La connexion automatique est active sur les deux PC, quel que soit le réglage Split. J1 lance sa campagne hors ligne. Chaque invité valide son personnage et appuie sur Jouer si le salon reste ouvert. Attendez de pouvoir bouger dans chaque campagne, sans mettre en pause. |
| Black Ops | En Zombies et en Multijoueur, laissez les invités passer l’intro et atteindre le menu pendant que J1 prépare la carte. La jonction automatique fonctionne aussi pour les joueurs en Split sur le PC hôte. |
| Black Ops II | J1 choisit Multijoueur ou Zombies. Après la vérification du LAN, les deux PC lancent BO2 en parallèle. Les invités peuvent passer l’intro et rester au menu pendant que J1 prépare la carte. Pour tester la reconnexion, changez de carte sur J1 sans fermer BO2. |
| NFS Underground 2 | Vérifiez les sept options **Réseau** sur chaque PC. Seul J1 ouvre **Réseau local**. Les invités attendent au menu principal. Une fois connectés, choisissez vos voitures. J1 crée une seule course. Les invités ouvrent la liste des salons et la rejoignent automatiquement. Vérifiez le départ, puis lancez une deuxième course. |
| NFS Most Wanted 2005 | J1 choisit **Courses LAN**. Ouvrez **LAN** sur chaque écran. Vérifiez la connexion automatique au serveur de J1, y compris en 2 + 2. J1 crée la course, les invités choisissent le salon et leur voiture. En 1 + 2, vérifiez que chaque joueur a une seule voiture, même à la deuxième course. Relancez le jeu en **Campagne Together** et vérifiez la connexion avec F8. |
| Hollow Knight HKMultiplayer | J1 ouvre le monde. Le code interne du mod est commun aux deux PC. |
| CelesteNet et Zelda Story Co-op | Un seul serveur sur le PC hôte. Vérifiez les noms, l’arrivée des invités et le groupe Zelda. |
| Don’t Starve Together | J1 charge un monde hors ligne. Les invités attendent que le monde soit prêt. |
| Diablo II Resurrected | Choisissez les personnages hors ligne, puis ouvrez Multijoueur. Le suivi du serveur pilote la connexion automatique. |
| Fable III | Un joueur par PC. Chargez les deux héros et attendez la jonction. |
| Dying Light | Activez la jonction automatique sur les deux PC pour 2 à 4 joueurs. Après le prologue, choisissez LAN, chargez chaque campagne et fermez les dialogues. Les invités tentent de rejoindre J1. |
| Element TD 2 | Région LAN, salon auto-hébergé sur J1. Vérifiez l’invitation puis le lancement de la carte. |
| Black Ops III | En Zombies et Multijoueur, J1 lance la première carte avec ses joueurs locaux. Le PC invité rejoint pendant le chargement ou dès l’entrée en jeu. Voir ci-dessous. |
| Standard | Utilisez le menu LAN du jeu s’il est disponible. PartyDeck n’ajoute pas de multijoueur à un jeu solo. |

**Black Ops III en Zombies et Multijoueur**

1. Choisissez le nombre de manettes sur chaque PC. Avec une ou deux, BOIII gère les joueurs et leurs noms. Avec trois ou quatre, ce PC utilise Local Splitscreen et les noms personnalisés. En **1 + 3**, seul le PC invité charge donc le mod. Le mode Split local conserve ses réglages.
2. **Démarrer hors ligne** est activé par défaut en LAN. Les deux jeux démarrent ensemble. Le PC invité utilise une identité distincte (`-alias`) dont le nom peut finir par `(A)`. Aucune permission Lua supplémentaire n’est nécessaire.
3. Au choix du mode, ajoutez la deuxième manette de chaque PC avec **A**. **Seul J1 ouvre Zombies ou Multijoueur**. Le PC invité prépare le même mode en local. Ajoutez les troisième et quatrième manettes avec **A** dans le salon du mode choisi sur leur PC. Vérifiez le nombre de joueurs locaux de chaque côté.
4. **J1 lance la carte avec ses joueurs locaux**. En Zombies, cela donne **1/4 en 1 + 3**, **2/4 en 2 + 2** ou **3/4 en 3 + 1**. Le groupe rejoint automatiquement pendant le chargement de J1 ou dès son entrée en jeu.
5. Si le groupe est complet au retour, J1 peut relancer directement. Le PC invité peut attendre jusqu’à 1,5 seconde de plus à la relance pour recevoir les réglages de la carte.

**Retour au salon avec les manettes**

- Après **B**, appuyez sur **A** avec la même manette dans le salon du mode. Avec trois ou quatre joueurs locaux, laissez environ quatre secondes au mod et à PartyDeck. Si la place reste libre, la première manette peut choisir **Ajouter la manette 2**, **3** ou **4** selon la place affichée. Les numéros correspondent aux manettes de ce PC.
- Si le salon affiche **0 joueur**, revenez au choix du mode sur ce PC. Sur un hôte à trois ou quatre manettes, PartyDeck tente une fois de rétablir le groupe disparu. Si le groupe reste vide ou si une manette est encore comptée sans son joueur, choisissez **Reformer le groupe** avec la première manette. Attendez la fin de la récupération, puis ajoutez les joueurs manquants avec **A**. **Nouvel essai** permet de relancer la récupération.
- En **3 + 1**, vérifiez que J1 est revenu, ajoutez J2 au choix du mode, puis J3 dans le salon Zombies ou Multijoueur. J1 peut alors lancer la carte à trois. Le PC de J4 rejoint pendant le chargement ou à l’entrée en jeu.
- Si J4 a quitté et que son retour avec **A** échoue alors que J3 est encore chez J1, J3 peut choisir **Reformer le groupe**. J3 quitte alors le salon distant pour reformer son groupe avec J4. J1 garde son salon.
- Après récupération, le PC invité redemande la jonction une fois son groupe complet. Si le PC invité est sorti avec son groupe intact, choisissez **Rejoindre J1**. **Attente de J1** indique que la demande est enregistrée. Si J1 est au salon, il doit lancer la carte avec ses joueurs locaux.

**Diablo II Resurrected et Ultrawide**

Par défaut, le partage horizontal à deux utilise la résolution classique 640×480, un zoom de 3 crans, la minicarte en haut à droite et Ultrawide. Le HUD automatique utilise les grandes polices, le chat en taille moyenne et le HUD Ultrawide en pleine largeur. Ces réglages s’appliquent en local et en LAN selon le nombre de joueurs sur chaque écran.

Mettez PartyDeck à jour sur les deux PC. Avec **Attendre l’invité**, PartyDeck choisit D2RLoader 1.4.0-beta pour les deux PC si un écran utilise Ultrawide, et 1.4.1-beta dans les autres cas. Seuls les écrans en partage horizontal compatibles reçoivent le plugin. Vous pouvez désactiver **Ultrawide en partage horizontal à deux** dans **Affichage**.

Avec **Démarrer sans attendre**, l’hôte utilise 1.4.0-beta pour accueillir un invité en Ultrawide. À chaque reconnexion, l’invité reprend la version de l’hôte. Si la session a commencé en 1.4.1-beta et que vous souhaitez passer en Ultrawide, relancez le jeu sur les deux PC.

**Jonction automatique dans Black Ops et Black Ops II**

En Split local, en LAN et en hybride, chaque invité dispose de son propre terminal Plutonium. Une fois la partie de J1 détectée et le jeu de l’invité prêt, PartyDeck lui envoie `connect 192.168.247.11:1111`. Gardez les jeux ouverts entre deux parties. Les invités déjà entrés dans la partie de J1 utilisent ensuite `reconnect`. Si une rotation de carte conserve les joueurs connectés, ils ne reçoivent aucune commande.

Sur le second PC, si Plutonium lit la commande et qu’aucun paquet de jeu ne circule pendant 12 s, PartyDeck essaie une seconde fois l’adresse de J1. Les joueurs du PC hôte ne passent pas par ce relais. Si la connexion échoue, saisissez `connect 192.168.247.11:1111` dans la console du jeu. Sans terminal disponible, PartyDeck conserve l’ancienne méthode de saisie pour le joueur concerné. Dans le cas particulier de BO1 Zombies sur le second PC, le jeu attend alors la carte de J1 pour démarrer avec `+connect`.

**Manettes dans Black Ops Zombies.** Si la gâchette droite fait sauter au lieu de tirer, quittez BO1 puis relancez-le. Au démarrage, PartyDeck vérifie séparément les commandes de chaque joueur. Si le jeu a conservé le préréglage `buttons_zombietron` et ses cinq affectations d’origine, PartyDeck sauvegarde le fichier à côté de l’original avec le suffixe `.partydeck-zombietron.bak`, puis rétablit les boutons standard. Les dispositions personnalisées et les réglages des sticks restent intacts.

## English

[Install the test branch](../README.en.md#two-pc-lan-test). Run the SSH commands above on the host and guest, respectively. Both PCs pair automatically. For manual pairing, use `host --manual` and `guest --manual` and enter the temporary host code on the guest. Both must report **LAN verified between the two PCs**. Use `host --players 4` and `guest --players 4` to test all eight players without controllers or a game. Choose 1–4 independently per PC. Each player uses the same UDP port and must receive packets from every other player. Save both outputs on failure.

If discovery fails or SSH lists multiple hosts, append the host’s actual LAN IPv4 address to the guest command, for example `guest 192.168.1.40`. Check UDP 39754, device isolation on Wi-Fi, Linux network namespaces, bridge, veth and `/dev/net/tun`. Use a trusted LAN. With **LAN pairing → Automatic**, any compatible client on the LAN can join while the host is waiting for the first guest. The temporary key goes directly to the guest. The saved code stays on the PC. Select **Manual code** on both PCs to require the shared code. Game traffic is unencrypted in both modes. Router port forwarding is unnecessary. Games run without an Internet route. Complete in-game downloads in Split first. Game logs are under `/userdata/system/windows-party/logs/`.

Under **Session**, select **Host game** and **Join game**. To play without a code, choose **LAN pairing → Automatic** on both PCs. If multiple games match, select the host IPv4 address with the arrow keys or D-pad and confirm. With the standard profile, use matching game file names excluding extensions, or choose **Manual code** on both PCs.

For all games, open **Settings → Global LAN code** and enter the same code on each PC (10 to 24 letters or digits, case insensitive). Leave **LAN pairing** set to **Auto** in ES. Explicitly choosing **Automatic discovery** in ES takes priority. Clear the global field and confirm to restore per-game settings. The code is kept in `/userdata/system/windows-party/lan-code` and in full PartyDeck backups. It only appears while editing.

Use matching game builds, profiles, ports and automation settings. The first player on the host PC is P1. Enter **192.168.247.11** for P1 when a game asks for the server IP. PartyDeck’s own IPv4 field refers to the physical host. These scenarios still require testing on two machines.

### Automatic player detection

Update both PCs. Under **Session → Players on this PC**, choose **Automatic** on either or both PCs. This works with both automatic and code pairing. New profiles default to automatic detection. Saved counts stay fixed until changed.

- Turn on controllers before launching. Each PC detects up to four local players and keeps the automatic setting for the next launch.
- With automatic input assignment, a single controller plus an enabled keyboard and mouse gives two players. Without a controller, a keyboard and mouse together can play alone. With two or more controllers, only controllers count. Disable **Allow keyboard/mouse as a player** for controllers only.
- If the game is full, fixed counts take priority. With two automatic PCs, controllers take priority over a keyboard and mouse added automatically as a second player. PartyDeck then balances the remaining seats. In a four-player game, three controllers on each side give 2 + 2. Three fixed seats on one PC leave one for the other. Two incompatible fixed counts cause an error.
- The waiting screen shows local inputs followed by the final counts. The host count determines player numbers on the guest. Keep the same distribution to reuse the same saves.
- To test actual detection over SSH without a game, use `host --players auto` and `guest --players auto`. Add `--pads-only` on either PC for controllers only. This check uses automatic input assignment and an eight-player limit without loading any game profile.

### Joining a running game

**Both PCs started together.** If the guest leaves, keep P1 in the game and relaunch only the guest profile. PartyDeck restores the LAN for all profiles, including hybrid sessions. Keep the same guest player count. In a 2 + 2 game, the host keeps P1 and P2, and the guest returns as P3 and P4. If needed, set **Players on this PC** to the number PartyDeck requests.

With automatic pairing, the host waits for the original guest’s IPv4 address. With manual pairing, use the same code. After a network outage, detecting the departure can take about 20 seconds. PartyDeck checks the link on each return. Some games require returning to the lobby or waiting for the next map.

**CelesteNet test.** Start together and enter the same chapter. Quit Celeste on the guest PC and leave the server running on P1. Relaunch Celeste on the guest and enter the same chapter. With auto-join enabled, PartyDeck asks Everest to connect again.

**P1 wants to play before the guest first connects.**

On P1’s PC, choose **Session → Game mode → LAN**, **Host game**, then **Host startup → Start immediately**. Load the campaign or world as usual. On the other PC, select **LAN → Join game** and launch the same game later. For Borderlands GOTY Enhanced, let P1 enter the campaign and move, then confirm the guest character. Auto-join still runs.

This experimental option is available for Forza Horizon 2, SM64CoopDX, Borderlands GOTY Enhanced, Borderlands 2, CelesteNet, Zelda Story Co-op, Don’t Starve Together and Diablo II Resurrected. Select it before launching. A running Split-only game cannot switch to LAN.

- **Wait for guest** remains the default. Both PCs can balance seats before the game starts.
- **Start immediately** fixes the host seats at launch. In a four-player game with two local players, two seats remain. Automatic detection on the guest respects that limit. A higher fixed count prevents pairing.
- One guest PC can connect at a time. When it leaves, the host stays available while PartyDeck is running. Relaunch the guest game to retry. Network loss can take about 20 seconds to detect. The game must still accept new players.
- With **Start immediately** and automatic pairing, another compatible PC on the LAN may take the open slot. Use a manual code on both PCs to limit access to people with the code.

### LAN and hybrid display

PartyDeck applies Split display settings based on the number of players **on each screen**. In a 1 + 2 game, the single player keeps the game’s normal view. The other two players use their Split HUD, text and camera settings. Either PC can host. The profile keeps its settings for the next split-screen session.

In **Left 4 Dead 2 → Options**, leave all three field of view settings on **Auto** to adapt the view to each screen. P1 alone on the first screen uses **90°**. P2 and P3 on the other screen use **75°** for horizontal split or **105°** for vertical split. Grid view uses the full-screen value. Choose **In-game setting** for any layout you want L4D2 to control.

### LAN player limits

PartyDeck reserves one seat for the other PC and checks the combined count when pairing. A six-player game can use 4 + 2, 3 + 3 or 2 + 4. Split alone still supports up to four local players within the game’s limit.

| Profile or mode | Both PCs combined | Conditions |
| --- | ---: | --- |
| Fable III | 2 | One player per PC. |
| Borderlands 2, Borderlands GOTY Enhanced, Dying Light, Hollow Knight HKMultiplayer | 4 | Up to 3 + 1 or 2 + 2. |
| Don’t Starve Together | 6 | Check available slots in the offline world. |
| NFS Underground 2 | 6 | Use URL races with five or six players. Other races allow four. |
| [Forza Horizon 2](FH2.md#english) | 8 in testing | Requires GE-Proton-UMU. In Social, choose the same mode as P1 and confirm with X. |
| SM64CoopDX, CelesteNet, Zelda Story Co-op, Diablo II Resurrected, Element TD 2 | 8 | Server and lobby settings may lower the limit. |
| NFS Most Wanted 2005 | 4 or 8 | P1 selects the mode for both PCs. LAN races support 2–4 players and Together campaign supports 2–8. To switch modes, quit the game on both PCs and relaunch from PartyDeck. |
| Left 4 Dead 2 | 4 or 8 | Campaign and co-op allow four. Larger groups can choose compatible two-team modes. |
| Black Ops | 4 or 8 | Zombies allows four. Only Multiplayer is offered above four. |
| Black Ops II | 8 | Five or more in Zombies is experimental on compatible Plutonium maps, without bots. Try four if a map fails. |
| Black Ops III | 8 experimental | Four total in Zombies, two per PC in Campaign. In Multiplayer, check available slots for the selected mode. |
| Standard | 8 experimental | Check the game and server limits manually. |

These are PartyDeck limits for the test branch. Check the lobby for modes selected in-game. With 4 + 4, keep P1–P4 on the host and P5–P8 on the guest to reuse the same saves. Black Ops III uses a single instance per PC.

### In-game checks

| Profile | Suggested check |
| --- | --- |
| SM64CoopDX | Enable automatic hosting. Try 4 + 1 and then 4 + 4. Check P5–P8 names. |
| Left 4 Dead 2 | P1 selects the campaign. Guests start with P1 by default. For slower hosts or in-game map selection, set **Options → LAN guest launch → Wait for the map** on the guest PC. |
| Borderlands 2 | Enable SDK auto-join and load the host campaign. |
| Borderlands GOTY Enhanced | Auto-join is active on both PCs independently of Split settings. P1 starts an offline campaign. Each guest confirms a character and presses Play if the lobby stays open. Wait until everyone can move in their own campaign without pausing. |
| Black Ops | In Zombies and Multiplayer, guests can skip the intro and reach the menu while P1 prepares the map. Auto-join also covers split-screen guests on the host PC. |
| Black Ops II | P1 chooses Multiplayer or Zombies. After the LAN check, both PCs launch BO2 in parallel. Guests can skip the intro and stay at the menu while P1 sets up the match. To test reconnection, have P1 leave the map and start another without closing BO2. |
| NFS Underground 2 | Check all seven **Network** options on each PC. Only P1 opens **LAN**. Guests wait at the main menu. Once connected, choose your cars. P1 creates one race. Guests open the lobby list and join automatically. Check the start, then run a second race. |
| NFS Most Wanted 2005 | P1 selects **LAN races**. Open **LAN** on every screen. Check that all guests join P1’s server automatically, including in 2 + 2. P1 creates the race and guests select the lobby and their cars. With 1 + 2, check each player has just one car, even in a second race. Relaunch in **Together campaign** and press F8 to check the connection. |
| Hollow Knight, CelesteNet and Zelda Story Co-op | Start one world or server on the host. Check the guests and Zelda party. |
| Don’t Starve Together and Diablo II Resurrected | Load an offline world or choose offline characters. Guests wait for world or server readiness. |
| Fable III | One player per PC. Load both heroes before joining. |
| Dying Light | For 2–4 players, enable auto-join on both PCs. After the prologue, choose LAN, load each campaign and dismiss dialogs. Guests try to join P1. |
| Element TD 2 | Use the LAN region and self-host on P1. Check invitations and map loading. |
| Black Ops III | In Zombies and Multiplayer, P1 starts the first map with the local players. The guest PC joins while P1 loads the map or once P1 is in game. See below. |
| Standard | Join via the game’s LAN menu if supported. Single-player games require their own multiplayer support. |

**Black Ops III in Zombies and Multiplayer**

1. Select the controller count on each PC. BOIII handles players and names natively with one or two controllers. A PC with three or four uses Local Splitscreen and custom names. In **1 + 3**, only the guest PC loads the mod. Local Split mode keeps its settings.
2. **Start offline** defaults to on for LAN. Both games start together. The guest PC uses a separate identity (`-alias`) whose name may end in `(A)`. No extra Lua permissions are needed.
3. At mode selection, add the second controller on each PC with **A**. **Only P1 opens Zombies or Multiplayer**. The guest PC prepares the same mode locally. Add controllers three and four with **A** in that mode’s local lobby on their PC. Check the local player count on both PCs.
4. **P1 starts the map with the local players**. In Zombies this means **1/4 in 1 + 3**, **2/4 in 2 + 2** or **3/4 in 3 + 1**. The group joins automatically while P1 loads the map or once P1 is in game.
5. If everyone stays together on return, P1 can start the next match directly. The guest PC may wait up to 1.5 extra seconds on replay to receive map settings.

**Returning to the lobby with controllers**

- After leaving with **B**, press **A** on the same controller in the mode lobby. With three or four local players, allow about four seconds for the mod and PartyDeck. If the seat stays empty, use the primary controller to select **Add controller 2**, **3** or **4** as shown. Numbers refer to controllers on this PC.
- If the lobby shows **0 players**, return to mode selection on that PC. On a host with three or four controllers, PartyDeck tries once to restore the missing party. If it stays empty or a controller is still counted without its player, choose **Rebuild party** with the primary controller. Wait for recovery to finish, then add missing players with **A**. Choose **Try again** if needed.
- In **3 + 1**, check that P1 has returned, add P2 at mode selection, then add P3 in the Zombies or Multiplayer lobby. P1 can now start the map with three players. P4 joins during loading or once the match starts.
- If P4 leaves and **A** fails while P3 is still with P1, P3 can choose **Rebuild party**. P3 then leaves the remote lobby to restore the local party with P4. P1 keeps the lobby.
- Once the guest party is complete again, PartyDeck requests a new invitation. If the guest PC left with its party intact, choose **Join P1**. **Waiting for P1** confirms that the request is queued. If P1 is in the lobby, start the map with the local players.

**Diablo II Resurrected and Ultrawide**

Two players sharing a screen horizontally default to 640×480 legacy resolution, three zoom steps, the minimap in the top right and Ultrawide. The automatic HUD uses large fonts, medium chat text and a full-width Ultrawide HUD. These defaults follow the number of players on each screen in local and LAN sessions.

Update PartyDeck on both PCs. When starting together, PartyDeck selects D2RLoader 1.4.0-beta on both PCs if any screen uses Ultrawide, and 1.4.1-beta otherwise. Only compatible horizontal split screens receive the plugin. To turn it off, disable **Ultrawide for two players in horizontal split** under **Display**.

When starting before the guest, the host uses 1.4.0-beta so the guest can use Ultrawide. Reconnecting guests use the running host’s version. If you started a session with 1.4.1-beta, restart the game on both PCs to switch to Ultrawide.

**Auto-join in Black Ops and Black Ops II**

Each guest has a separate Plutonium terminal in local Split, LAN and hybrid sessions. Once PartyDeck detects P1’s match and the guest is ready, it sends `connect 192.168.247.11:1111`. Leave the games running between matches. Guests who previously joined P1 use `reconnect` for the next match. Guests who stay connected through a map rotation receive no extra commands.

On the second PC, if Plutonium reads a command but there is no game traffic for 12 seconds, PartyDeck tries P1’s address once more. Guests on the host PC do not use that bridge. If joining fails, enter `connect 192.168.247.11:1111` in the game console. If a guest terminal is unavailable, PartyDeck keeps the original console input method for that player. For BO1 Zombies on the second PC, it waits for P1’s map so the affected players can start with `+connect`.

**Black Ops Zombies controllers.** If the right trigger makes you jump instead of firing, exit BO1 and start it again. PartyDeck checks each player’s controls at launch. If the game saved the `buttons_zombietron` preset with its five original bindings, PartyDeck backs up the file alongside the original with the suffix `.partydeck-zombietron.bak` and restores the standard buttons. Custom layouts and stick settings are preserved.
