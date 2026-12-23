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

Avec une manette par PC, ouvrez le menu hors ligne sur les deux machines. J1 choisit **Campagne** puis **Reprendre l’histoire**. Le second PC ouvre automatiquement son salon de campagne. Il rejoint J1 une fois la mission active. Pendant la première cinématique, il est normal que l’invité reste au menu. La reprise du prologue a été testée avec un personnage déjà créé sur les deux profils.

PartyDeck sélectionne le mode manuel avant la création de GAME sur les deux PC, uniquement pour le salon de l’histoire en LAN 1+1. Avec le mode d’origine, BOIII 3.1.0 lit la valeur de mode avec un octet bas à `0xf8` et interrompt la lecture du salon. Le mode manuel permet de lire la liste complète. La modification utilise une copie temporaire de `lobby.lua`. Elle conserve les réglages de mission et ne nécessite aucune DLL supplémentaire.

Si la copie cliente de GAME est encore vide, le journal indique `PD-BO3 cp wait for client GAME`. PartyDeck suspend la connexion automatique et masque « Rejoindre J1 » pour préserver PRIVATE.

## LAN Campaign with one player per PC

With one controller per PC, open the offline menu on both machines. P1 selects **Campaign** and resumes the story. The second PC opens its own Campaign lobby automatically and joins P1 once the mission is live. The guest normally stays in the menu during the opening cinematic. The prologue was tested with an existing character on both profiles.

PartyDeck selects manual mode before GAME starts on both PCs, only for the 1+1 LAN story lobby. With the original setting BOIII 3.1.0 reads a mode whose low byte is `0xf8` and stops reading the lobby. Manual mode lets it read the full roster. The change uses a temporary view of `lobby.lua`, keeps the mission settings and requires no additional DLL.

If the GAME client roster is still empty the log shows `PD-BO3 cp wait for client GAME`. PartyDeck defers automatic connection and hides “Join P1” to protect PRIVATE.
