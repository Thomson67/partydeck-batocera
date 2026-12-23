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

Sur BOIII 3.1.0, les deux PC peuvent ouvrir le menu Campagne alors que la copie de GAME côté client est vide. J1 retrouve les commandes de reprise si le moteur le confirme comme hôte des deux salons locaux. Le second PC prépare son salon et attend que son joueur apparaisse aussi côté client. Pendant cette attente, PartyDeck masque « Rejoindre J1 » et suspend la connexion automatique pour éviter de vider PRIVATE. Le journal indique `PD-BO3 cp wait for client GAME`.

La coopération en mission reste en échec sur le prologue. Deux noms dans le salon de J1 ne suffisent pas à confirmer la connexion.

## LAN Campaign with one player per PC

On BOIII 3.1.0 both PCs can open Campaign while the client copy of GAME is empty. The host regains the resume controls once the engine confirms ownership of both local lobbies. The guest prepares its local lobby and waits for the client roster to appear. During this wait PartyDeck hides “Join P1” and defers the connection to protect PRIVATE. The log shows `PD-BO3 cp wait for client GAME`.

Co-op still fails in the prologue. Two names on the host screen alone do not confirm a working connection.
