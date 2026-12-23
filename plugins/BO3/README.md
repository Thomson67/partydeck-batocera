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

Le [correctif expérimental des salons Zombies et multijoueur en 3+1](lan/README.md) requiert une compilation privée distincte. La branche ne distribue pas de DLL modifiée.

The [experimental fix for Zombies and Multiplayer lobbies in 3+1](lan/README.md) requires a separate private build. This branch ships the original archive and the source of the fix.

## Campagne LAN en 1+1

Avec une manette par PC et un personnage déjà créé sur chaque profil, ouvrez le menu hors ligne sur les deux machines.

1. J1 choisit **Campagne**. J2 reste sur le sélecteur de mode. PartyDeck ouvre la campagne chez J2 et le fait rejoindre automatiquement.
2. Attendez que les deux salons indiquent **2 joueurs**. J1 voit **Vous êtes chef de groupe** et J2 voit **Aperçu mission**.
3. J1 choisit **Reprendre l’histoire**. Les deux PC lancent ensemble le chargement de la mission. J2 n’a rien à valider.

Sur le prologue testé avec BOIII 3.1.0, les deux PC commencent la cinématique. Elle peut s’interrompre chez J2 quand sa machine finit de charger. J2 attend alors la fin de la vidéo de J1 avant de pouvoir jouer. Si J1 lance trop tôt, un invité déjà dans le menu Campagne peut encore rejoindre la mission en cours.

PartyDeck sélectionne le mode manuel avant la création de GAME sur les deux PC, uniquement pour le salon de l’histoire en LAN 1+1. Avec le mode d’origine, BOIII 3.1.0 lit la valeur de mode avec un octet bas à `0xf8` et interrompt la lecture du salon. Le mode manuel permet de lire la liste complète. La modification utilise une copie temporaire de `lobby.lua`. Elle conserve les réglages de mission et ne nécessite aucune DLL supplémentaire.

Si la copie cliente de GAME est encore vide, le journal indique `PD-BO3 cp wait for client GAME`. PartyDeck suspend la connexion automatique et masque « Rejoindre J1 » pour préserver PRIVATE.

## LAN Campaign with one player per PC

With one controller per PC and a character already created on each profile, open the offline menu on both machines.

1. P1 selects **Campaign**. P2 stays on the mode selector. PartyDeck opens Campaign on P2's PC and joins the host automatically.
2. Wait until both lobbies show **2 players**. P1 is the party leader and P2 sees **Mission Overview**.
3. P1 selects **Resume Story**. Both PCs start loading the mission together. P2 does not need to confirm.

In the prologue tested with BOIII 3.1.0, the cinematic starts on both PCs. It can stop early for P2 when the guest finishes loading. P2 then waits for P1's video to finish before playing. If P1 starts too early, a guest already in the Campaign menu can still join the active mission.

PartyDeck selects manual mode before GAME starts on both PCs, only for the 1+1 LAN story lobby. With the original setting BOIII 3.1.0 reads a mode whose low byte is `0xf8` and stops reading the lobby. Manual mode lets it read the full roster. The change uses a temporary view of `lobby.lua`, keeps the mission settings and requires no additional DLL.

If the GAME client roster is still empty the log shows `PD-BO3 cp wait for client GAME`. PartyDeck defers automatic connection and hides “Join P1” to protect PRIVATE.
