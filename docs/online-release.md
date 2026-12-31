# Windows Party 1.6.0

## Français

**Forza Horizon 2 arrive dans Windows Party** avec Horizon Connect. Jouez en écran partagé, en LAN sur deux PC, en combinant les deux ou en ligne à un joueur par PC. Utilisez votre propre copie Xbox One 1.0.0.64, Azimuth 1.0.4 et un GE-Proton-UMU qui prend en charge `UMU_DIRECT_GAME`.

### Rejoindre ou créer un salon

Ouvrez **PartyDeck Online** ou choisissez **Session → Mode de jeu → Online** dans EmulationStation. FH2 est le premier jeu compatible. **A/Croix** rejoint le salon sélectionné et **R3** ouvre la création. Sélectionnez votre pseudo et retrouvez vos favoris, les salons publics et les guides à la manette.

- L’hôte associe une fois son compte playit.gg vérifié par QR code. Les invités peuvent rejoindre sans compte playit.gg. PartyDeck prépare le tunnel et automatise la connexion dans le jeu.
- Choisissez Balade libre ou Road Trip, la visibilité publique ou non répertoriée et un mot de passe facultatif de 4 à 64 caractères. **START/Options** valide la saisie. Le lanceur mémorise les préférences d’hébergement.
- Les IA sont désactivées au départ. L’hôte choisit le niveau et les activités, avec des effectifs distincts pour Roi et Infecté. Les améliorations concernent aussi les départs, les classements et le suivi de l’hôte.

### PartyDeck Voice

Dans **Paramètres**, activez l’écoute seule ou le micro pour le LAN ou le jeu en ligne. Le module facultatif se télécharge à la première activation, sans compte vocal ni NAS. En mode automatique, Voice suit le salon FH2 et utilise le tunnel du jeu.

- **HK + Haut** ou **Ctrl + F8** ouvre le panneau. Choisissez le micro, la sortie, le volume de chacun et les personnes à couper chez vous. L’indicateur de parole peut être masqué ou affiché avec ou sans fond.
- Le test micro, le gain, le seuil de déclenchement et le volume des voix jusqu’à 200 % facilitent le réglage. La sortie audio partagée garde une réserve de lecture entre les phrases.

### Affichage, manettes et installation

Les outils de simulation et de mesure restent hors de l’installation. PartyDeck n’active plus les traces de développement de FH2 et Voice. Le test micro et le test de sortie restent disponibles dans les paramètres.

- Résolution automatique adaptée à chaque zone de jeu, choix manuel, réglages graphiques et compensation de la caméra en Split vertical. Prise en charge directe des DualSense et DualSense Edge dans FH2.
- Correctif de stabilité v48 pour les GPU AMD compatibles en Split et en ligne, compatibilité MangoHud et corrections du lancement sous UMU pour FH2 et Borderlands 2.
- Lors du partage des fichiers Wine entre joueurs, PartyDeck vérifie la copie et réessaie sans reflink en cas de différence. Les fichiers d’origine sont conservés si la vérification échoue.
- Pour Diablo II Resurrected, PartyDeck compare le contenu des archives privées avant nettoyage si les horodatages du disque ne permettent pas de distinguer deux écritures rapprochées.
- **HK + START** conserve la sortie native. En cas d’indisponibilité de hotkeygen, PartyDeck utilise les boutons configurés d’une même manette affectée au jeu. Les réglages du clavier et de la souris virtuels restent ceux de la Toolbox.
- Le configurateur et le lanceur Online reçoivent leurs fiches et illustrations dans EmulationStation, avec le boîtier 3D en miniature.

Fermez les jeux et le configurateur. Sur chaque PC Batocera x86_64, exécutez la commande ci-dessous puis redémarrez EmulationStation. Elle conserve les profils et sauvegardes. Si vous utilisiez `test/fh2`, gardez votre profil FH2. Les mises à jour suivront désormais `main`.

```bash
curl -fsSL https://raw.githubusercontent.com/Thomson67/partydeck-batocera/main/install.sh | bash
```

[Guide FH2 et Online](https://github.com/Thomson67/partydeck-batocera/blob/v1.6.0/docs/FH2.md) · [Guide Voice](https://github.com/Thomson67/partydeck-batocera/blob/v1.6.0/docs/FH2.md#partydeck-voice) · [Guide LAN](https://github.com/Thomson67/partydeck-batocera/blob/v1.6.0/docs/LAN.md)

## English

**Forza Horizon 2 joins Windows Party** with Horizon Connect. Play split screen, connect two PCs over LAN, combine both or play online with one player per PC. Bring your own Xbox One 1.0.0.64 game files, Azimuth 1.0.4 and a GE-Proton-UMU build with `UMU_DIRECT_GAME` support.

### Join or host a lobby

Open **PartyDeck Online** or select **Session → Game mode → Online** in EmulationStation. FH2 is the first supported title. Press **A/Cross** to join or **R3** to host. Set a nickname, browse public rooms and favorites, and read the controller-friendly guides.

- Hosts pair a verified playit.gg account once using a QR code. Guests can join without a playit.gg account. PartyDeck prepares the tunnel and automates joining in game.
- Choose Free Roam or Road Trip, public or unlisted visibility and an optional 4–64 character password. Press **START/Options** to confirm. The launcher remembers host preferences.
- AI is off by default. Hosts choose difficulty and activities, with separate counts for King and Infected. Race starts, standings and following the host have also been improved.

### PartyDeck Voice

In **Settings**, enable listening or microphone use separately for LAN and online play. The optional module downloads on first activation. No voice account or NAS is required. Automatic mode follows the FH2 room through the game tunnel.

- Press **HK + Up** or **Ctrl + F8** for device selection, local mutes and individual volume. Speaker indicators support transparent or solid backgrounds and can be hidden.
- A mic test, gain, activation threshold and voice volume up to 200% help tune the mix. Shared audio playback stays buffered between phrases.

### Display, controllers and installation

Simulation and measurement tools stay outside the installation. PartyDeck no longer enables FH2 and Voice development traces. Microphone and speaker checks remain available in Settings.

- Automatic per-viewport resolution, manual rendering options and compensated chase cameras for vertical split. Direct DualSense and DualSense Edge support in FH2.
- The v48 stability fix covers compatible AMD GPUs in split screen and online play. Also includes MangoHud compatibility and UMU launch fixes for FH2 and Borderlands 2.
- When sharing Wine files across players, PartyDeck verifies each new copy and retries without reflinks if the contents differ. Originals are kept if verification fails.
- For Diablo II Resurrected, PartyDeck compares private archive contents before cleanup if filesystem timestamps cannot distinguish closely spaced writes.
- **HK + START** uses native exit handling. If hotkeygen becomes unavailable, PartyDeck checks the configured buttons on the same assigned controller. Virtual keyboard and mouse settings remain under Toolbox control.
- The configurator and Online launcher now include EmulationStation artwork and descriptions, with 3D cases as thumbnails.

Close games and the configurator. Run the installation command above on each Batocera x86_64 PC, then restart EmulationStation. Profiles and saves are preserved. Keep your FH2 entry when upgrading from `test/fh2`. Future updates will follow `main`.

[FH2, Online and Voice guide](https://github.com/Thomson67/partydeck-batocera/blob/v1.6.0/docs/FH2.md#english) · [LAN guide](https://github.com/Thomson67/partydeck-batocera/blob/v1.6.0/docs/LAN.md#english) · [Changes since 1.5.0](https://github.com/Thomson67/partydeck-batocera/compare/v1.5.0...v1.6.0)
