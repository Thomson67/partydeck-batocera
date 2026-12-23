# BO3 Local Splitscreen 2.8.0

**[LocalPlayer123](https://github.com/LocalPlayer123/BO3-4-Player-Local-Splitscreen-on-PC)** — BO3 4-Player Local Splitscreen on PC.

- [Nexus Mods #53](https://www.nexusmods.com/callofdutyblackops3/mods/53) · MaxiMods11
- Contributions · MarshmallowBoy (2.8.0), Dodell-2007, rdevathu
- [ezz BOIII](https://github.com/Ezz-lol/boiii-free) · Ezz-lol

L’archive Nexus originale est redistribuée avec autorisation. Seul le nom du ZIP
a changé. Le fichier `README.txt` inclus contient les instructions, les crédits
et les licences de MinHook et de Hacker Disassembler Engine.

The original Nexus archive is redistributed with permission. Only the ZIP
filename has changed. Its `README.txt` includes instructions, credits and
the MinHook and Hacker Disassembler Engine licenses.

Build `92272f3582` · SHA-256 `db7fc37e564332c3e7b55bcbe23d93c2b7cb7db0c03cd501e873e45a30dd1376`

Le [guide LAN de BO3](../../docs/BLACK_OPS_III.md) présente la référence `bo3-lan-1d02f1b` et les problèmes connus. Les [correctifs de retour au salon en 3+1 et 2+2](lan/README.md) utilisent deux modules distincts de [PartyDeck BO3 LAN 1.0.0](https://github.com/Thomson67/partydeck-dependencies/releases/tag/PartyDeck-BO3-LAN-v1.0.0), installés automatiquement sur les deux PC. La version dérivée du mod 3+1 est distribuée avec autorisation. Voir `BO3-LAN-NOTICES.txt` dans le paquet pour les crédits et les licences.

See the [BO3 LAN guide](../../docs/BLACK_OPS_III.md#english) for reference version `bo3-lan-1d02f1b` and known issues. The [3+1 and 2+2 lobby fixes](lan/README.md) use separate plugins from [PartyDeck BO3 LAN 1.0.0](https://github.com/Thomson67/partydeck-dependencies/releases/tag/PartyDeck-BO3-LAN-v1.0.0), installed automatically on both PCs. The modified 3+1 build is distributed with permission. See `BO3-LAN-NOTICES.txt` in the package for credits and licenses.

## Campagne LAN en 1+1

Avec une manette par PC et un personnage déjà créé sur chaque profil, ouvrez le menu hors ligne sur les deux machines.

1. J1 choisit **Campagne**. J2 reste sur le sélecteur de mode. PartyDeck ouvre la campagne chez J2 et le fait rejoindre automatiquement.
2. Attendez que les deux salons indiquent **2 joueurs**. J1 voit **Vous êtes chef de groupe** et J2 voit **Aperçu mission**.
3. J1 choisit **Reprendre l’histoire**. Les deux PC lancent ensemble le chargement de la mission. J2 n’a rien à valider.

Quittez la mission avant de fermer BO3. Si J1 ferme le jeu en pleine mission, J2 peut revenir à un salon vide après validation du message de déconnexion.

Pour les missions compatibles, si les deux PC annoncent la même cinématique, PartyDeck affiche sur J2 la vidéo du jeu avec le lecteur `mpv` de Batocera. Elle reste visible quand BO3 ferme son écran de chargement en avance. La lecture s’arrête à la fin de la vidéo ou quand J1 entre en mission. Le prologue a été vérifié en 1+1 avec BOIII 3.1.0, X11 et mpv 0.41.

**Son du prologue sur J2.** Le fichier vidéo est muet. Quand BO3 termine le chargement sur J2 et coupe son propre son, PartyDeck reprend les voix, la musique et les effets à la position estimée dans la vidéo. Il lit les pistes du jeu en mémoire sur J2, dans la langue du jeu. Aucun son ne passe d’un PC à l’autre. Le volume de cette partie dépend du lecteur de Batocera et peut différer du volume du jeu.

Ce complément concerne uniquement le prologue de l’histoire en 1+1. Il a été testé en français. Si les trois pistes locales sont absentes ou incompatibles, ou sur les autres missions, gardez le son de J1 pour écouter l’intégralité de la cinématique.

Si le lecteur ou le fichier manque, BO3 conserve son chargement habituel. Si J1 lance trop tôt, un invité déjà dans le menu Campagne peut encore rejoindre la mission en cours.

PartyDeck sélectionne le mode manuel avant la création de GAME sur les deux PC, uniquement pour le salon de l’histoire en LAN 1+1. Avec le mode d’origine, BOIII 3.1.0 lit la valeur de mode avec un octet bas à `0xf8` et interrompt la lecture du salon. Le mode manuel permet de lire la liste complète. La modification utilise une copie temporaire de `lobby.lua`. Elle conserve les réglages de mission et ne nécessite aucune DLL supplémentaire.

Si la copie cliente de GAME est encore vide, le journal indique `PD-BO3 cp wait for client GAME`. PartyDeck suspend la connexion automatique et masque « Rejoindre J1 » pour préserver PRIVATE.

## LAN Campaign with one player per PC

With one controller per PC and a character already created on each profile, open the offline menu on both machines.

1. P1 selects **Campaign**. P2 stays on the mode selector. PartyDeck opens Campaign on P2's PC and joins the host automatically.
2. Wait until both lobbies show **2 players**. P1 is the party leader and P2 sees **Mission Overview**.
3. P1 selects **Resume Story**. Both PCs start loading the mission together. P2 does not need to confirm.

Leave the mission before closing BO3. If P1 closes the game during a mission, P2 may return to an empty lobby after dismissing the disconnect message.

For supported missions, when both PCs report the same cinematic, PartyDeck plays the game's local video on P2's screen with Batocera's `mpv`. The picture stays visible when BO3 closes its loading screen early. Playback ends when the video finishes or P1 enters the mission. The prologue was tested with one player per PC, BOIII 3.1.0, X11 and mpv 0.41.

**Prologue sound for P2.** The video file has no audio track. When BO3 finishes loading on P2 and stops its own sound, PartyDeck resumes the voices, music and effects at the estimated position in the video. It reads the local game's tracks into memory on P2 in the game's language. No audio travels between PCs. The player's volume may differ from the game's volume.

This feature covers the 1+1 story prologue only and was tested in French. If the three local tracks are missing or incompatible, or for other missions, keep P1's sound on for the full cinematic.

If the player or video file is missing, BO3 keeps its usual loading behavior. If P1 starts too early, a guest already in the Campaign menu can still join the active mission.

PartyDeck selects manual mode before GAME starts on both PCs, only for the 1+1 LAN story lobby. With the original setting BOIII 3.1.0 reads a mode whose low byte is `0xf8` and stops reading the lobby. Manual mode lets it read the full roster. The change uses a temporary view of `lobby.lua`, keeps the mission settings and requires no additional DLL.

If the GAME client roster is still empty the log shows `PD-BO3 cp wait for client GAME`. PartyDeck defers automatic connection and hides “Join P1” to protect PRIVATE.
