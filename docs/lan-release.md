# Windows Party 1.5.0

## Français

**Jouez en LAN sur deux PC Batocera**, jusqu’à quatre joueurs par PC et huit au total selon le jeu et le mode. Dans **Session**, choisissez **Héberger la partie** sur un PC et **Rejoindre la partie** sur l’autre. Ouvrez le guide du profil avec **R3** ou **F1**.

Fermez les jeux et le configurateur, puis exécutez cette commande sur chaque PC. Elle installe la version stable. Si vous utilisiez une préversion, les prochaines mises à jour suivront désormais `main`. Redémarrez ensuite EmulationStation sur les deux PC.

```bash
curl -fsSL https://raw.githubusercontent.com/Thomson67/partydeck-batocera/main/install.sh | bash
```

[Guide LAN](https://github.com/Thomson67/partydeck-batocera/blob/v1.5.0/docs/LAN.md) · [Guide Black Ops III](https://github.com/Thomson67/partydeck-batocera/blob/v1.5.0/docs/BLACK_OPS_III.md)

- **Left 4 Dead 2** adapte le champ de vision à la disposition des écrans. Les invités LAN démarrent avec J1 par défaut. Si la connexion expire, choisissez **Attendre la carte** sur le PC invité.

- **Black Ops III** installe automatiquement les modules pour le 3 + 1 et le 2 + 2. Le guide LAN détaille la jonction en Zombies et en Multijoueur, les départs et retours au salon, et la campagne à un joueur par PC. Pour reprendre l’histoire, attendez que les deux noms apparaissent sur chaque écran, puis lancez la mission depuis J1.
- **Borderlands 2** applique la résolution horizontale dès le premier lancement et accélère la recherche des DLC avec la connexion automatique. L’image peut rester fixe quelques secondes. En écran partagé, les invités reconnaissent le salon local même si le nom de J1 est vide dans le profil.
- **Need for Speed** sépare les courses LAN de la campagne Together dans Most Wanted (2005). Underground 2 répartit la charge entre les cœurs pour deux à quatre joueurs par PC.
- **Diablo II Resurrected** active Ultrawide et des réglages de lisibilité dédiés au partage horizontal à deux. **Fable III** réserve la musique à J1 par défaut dans les nouveaux profils.
- Les guides des 17 jeux et du profil standard ont été revus en français et en anglais. Les outils de test et le pilote SSH sont exclus de l’archive. Le lancement normal ne mesure plus les étapes de démarrage de Borderlands 2 et ne journalise plus les appuis de manette de BO3.

**Limites connues de BO3** — Après « Quitter partie » en Multijoueur, si `EXE_CONFIGSTRINGMISMATCH3` apparaît, validez **OK**, vérifiez les noms locaux puis attendez la carte suivante de J1. Le complément audio de J2 concerne le prologue de campagne et a été testé en français. Si les pistes locales manquent, gardez le son de J1.

## English

**Play over LAN on two Batocera PCs** with up to four players per PC and eight in total depending on the game and mode. Under **Session**, select **Host game** on one PC and **Join game** on the other. Press **R3** or **F1** to open the profile guide.

Close all games and the configurator, then run this command on each PC. It installs the stable version and switches preview installations to future updates from `main`. Restart EmulationStation on both PCs.

```bash
curl -fsSL https://raw.githubusercontent.com/Thomson67/partydeck-batocera/main/install.sh | bash
```

[LAN guide](https://github.com/Thomson67/partydeck-batocera/blob/v1.5.0/docs/LAN.md#english) · [Black Ops III guide](https://github.com/Thomson67/partydeck-batocera/blob/v1.5.0/docs/BLACK_OPS_III.md#english)

- **Left 4 Dead 2** adjusts the field of view to the screen layout. LAN guests start with P1 by default. If joining times out, select **Wait for the map** on the guest PC.

- **Black Ops III** automatically installs the modules for 3 + 1 and 2 + 2. The LAN guide covers joining Zombies and Multiplayer, leaving and returning to the lobby, and playing Campaign with one player per PC. To resume the story, wait for both names on each screen, then start the mission on P1.
- **Borderlands 2** sets the horizontal split resolution on first launch and speeds up the DLC check with auto-join enabled. The screen may pause for a few seconds. In split screen, guests can identify the local lobby even when P1's profile name is blank.
- **Need for Speed** keeps LAN races separate from the Together campaign in Most Wanted (2005). Underground 2 distributes work across CPU cores for two to four players per PC.
- **Diablo II Resurrected** enables Ultrawide and dedicated readability settings for two-player horizontal split. **Fable III** defaults to music on P1 only for new profiles.
- The French and English guides for all 17 games and the standard profile have been reviewed. The archive excludes the test tools and SSH driver. Normal launches no longer record Borderlands 2 startup timings or BO3 controller button presses.

**Known BO3 limitations** — If `EXE_CONFIGSTRINGMISMATCH3` appears after leaving a Multiplayer match, select **OK**, check the local names and wait for P1's next map. The extra audio on P2 covers the Campaign prologue and was tested in French. If local tracks are missing, use P1's audio.
