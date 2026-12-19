# Black Ops II dans Windows Party

Vous pouvez utiliser une seule archive `.wsquashfs` avec `t6sp.exe` dans
l’autorun de la campagne. Conservez `t6mp.exe`, `t6zm.exe` et les données du jeu
dans le même dossier. Le profil **COD Black Ops II · LAN** accepte
également les jeux `.wine` et `.pc`.

## Plutonium T6 en LAN

Le réseau privé de Windows Party relie les joueurs en Split sur un seul PC
ou en [LAN et en hybride sur deux PC](LAN.md).
Utilisez le client Plutonium en mode LAN pour jouer quand le menu
« Online » du client d’origine reste bloqué sur la connexion.

1. Dans **Configurer Windows Party**, liez le jeu et enregistrez son
   profil **Black Ops II**. Windows Party récupère le client T6 depuis le
   serveur officiel de Plutonium en arrière-plan si l’installation est
   nécessaire. Si le téléchargement a échoué, Windows Party réessaie au
   lancement. L’archive du jeu est fournie séparément par l’utilisateur.
2. Au lancement, choisissez **Multijoueur · Plutonium LAN** ou
   **Zombies · Plutonium LAN**. Pour le premier essai, choisissez deux joueurs.
   Sur deux PC, J1 choisit le mode pour tous.
   Une fois la liaison vérifiée, chaque PC lance BO2 à son rythme.
   J2 peut passer l’intro et rester au menu pendant que J1 prépare la carte.
3. Sur **J1**, ouvrez le salon de partie personnalisée si nécessaire et lancez la carte.
   Laissez **J2** et les autres invités au menu. Windows Party envoie
   `connect 192.168.247.11:1111` au terminal Plutonium de chaque invité
   dès que la partie et le joueur sont prêts. En Zombies, J1 peut attendre
   les invités pendant le chargement.
4. Pour changer de carte, quittez la partie sur **J1** et lancez la suivante
   sans fermer le jeu. Les invités qui avaient rejoint J1 se reconnectent
   avec `reconnect`. Ceux qui ont manqué la première carte utilisent
   `connect`. Une rotation de carte conserve les joueurs déjà connectés.

**Options → Rejoindre automatiquement la partie de J1** est activé par
défaut. Si la connexion échoue, ouvrez la
[console de jeu](https://plutonium.pw/docs/opening-console/) sur le joueur
invité et saisissez `connect 192.168.247.11:1111`. Dans le journal du second PC,
« Jeu détecté sur ce PC » indique que PartyDeck a repéré le démarrage de BO2
avant de recevoir le signal de J1. La confirmation de connexion apparaît
quand J1 a accepté l’invité.

Une installation manuelle existante dans
`/userdata/system/windows-party/plutonium/` garde la priorité. Le détail
du premier téléchargement figure dans `logs/plutonium-t6.log`.
L’installateur ne met pas automatiquement à jour un client déjà disponible.

Les fichiers du client sont préparés dans la vue privée de chaque joueur.
La campagne garde sa commande d’origine dans EmulationStation. Si vous
utilisez UMU, lancez d’abord le jeu en solo avec le même runner pour initialiser
son Steam Runtime.

À deux joueurs en partage horizontal, **Rendu en partage horizontal**
utilise par défaut la résolution de chaque moitié. Sur un écran 1920×1080,
Windows Party demande un rendu de 1920×540 (32:9) pour chaque joueur.
T6 vérifie qu’un mode d’écran d’au moins 800×600 est disponible au démarrage.
Windows Party expose donc un écran virtuel de 2560×720 à T6 et lui demande de
créer une fenêtre de jeu de 1920×540 via `r_customMode`.
**Ultrawide · hauteur minimale 720p** utilise aussi 2560×720 pour le rendu
du jeu si le mode personnalisé échoue. **Format 16:9** garde le mode
standard. Le journal indique le rendu demandé, le mode d’écran virtuel et
la taille de la fenêtre de chaque joueur.

## Modes et bots

Retrouvez les cartes et modes dans le menu du client. Les bots standard sont
disponibles dans les modes multijoueur qui les proposent. Pour tester à deux,
commencez par un Match à mort par équipe, puis essayez Zombies en Survie.
[Bot Warfare](https://github.com/ineedbots/t6_bot_warfare) est un mod distinct
pour le multijoueur Plutonium.

## Client fourni avec le jeu

**Lancement d’origine** reprend l’`autorun.cmd` pour les installations qui
ont déjà leur propre lanceur LAN. Les anciens réglages **Multijoueur** et
**Zombies** sont convertis vers leurs équivalents Plutonium LAN.

Si Plutonium signale une erreur sur `binkw32.dll`, consultez le journal de
session dans `/userdata/system/windows-party/logs/`. Il indique le dossier
Windows transmis au client, par exemple `C:\game`, et signale une DLL absente
ou sans le symbole attendu. Dans ce cas, vérifiez les fichiers de
l’installation Black Ops II dans Steam.

## Références

- [Plutonium en LAN](https://plutonium.pw/docs/custom-games/#lan-play)
- [Plutonium LAN sous Linux](https://forum.plutonium.pw/topic/40011/setting-up-plutonium-on-the-steam-deck-and-linux-lan-only)
- [Handler Nucleus Zombies Plutonium LAN](https://github.com/peykc/plutonium-handler/tree/main/LAN)
- [Handler Nucleus Project Nova Multijoueur](https://hub.splitscreen.me/api/v1/handler/2W4NKZCTYmLqpwxrY)
- [Handler Nucleus Project Nova Zombies](https://hub.splitscreen.me/api/v1/handler/8ojcrL79RrFdpiaHD)
