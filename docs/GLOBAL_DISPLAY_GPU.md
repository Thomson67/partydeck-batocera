# Écran et GPU globaux / Global display and GPU

Dans **Configurer Windows Party**, choisissez **Paramètres** en bas de la
bibliothèque. Tout est accessible à la manette et au clavier. Les changements
sont enregistrés immédiatement dans `/userdata/system/windows-party/desktop.json`.

- **Écrans des joueurs → Écran des jeux** : Automatique ou une sortie détectée, par exemple DP-4.
  Les positions réelles sont utilisées, même si aucun écran n’occupe 0,0.
  Une sortie désactivée n’est pas activée par PartyDeck. Si l’écran demandé est
  absent/désactivé, un écran actif est utilisé et le choix reste enregistré.
- Le sous-menu **Écrans des joueurs** permet de choisir une sortie par joueur. Par défaut, chaque joueur utilise **Écran des jeux**. Un joueur seul occupe son écran entier. Deux joueurs sur le même écran utilisent le partage horizontal ou vertical de la session. Trois ou quatre joueurs y utilisent une grille. Si un écran est débranché, ses joueurs rejoignent l’écran des jeux et retrouvent leur place à la reconnexion.
- **GPU par défaut** s’applique à Gamescope et Wine au prochain lancement.
  **Automatique** privilégie le GPU dédié, même si l’écran est relié au GPU
  intégré. Sur une configuration hybride NVIDIA, le pilote propriétaire
  conserve la priorité. Avec Mesa, PartyDeck utilise le type de GPU indiqué
  par Vulkan. Entre plusieurs cartes dédiées, la sortie active, puis le
  caractère amovible et enfin l’adresse PCI départagent les cartes.
  **Configuration système** conserve les sélecteurs GPU de Batocera.
  Pour imposer une carte Mesa, sélectionnez son modèle et son adresse PCI.
  Si elle est absente, la sélection automatique s’applique à cette session
  et le réglage reste enregistré pour la reconnexion.
- **Écrans des joueurs → Actualiser les écrans** : relire la liste après branchement d’une station.

Dans **Session → GPU de rendu**, **Automatique** reprend le réglage global.
Un choix manuel dans le profil est prioritaire pour ce jeu.

Pendant une partie, la zone de l’écran choisi est vérifiée toutes les deux
secondes. Après débranchement/reconnexion, les fenêtres Gamescope détenues par
la session sont replacées si la zone change. Il n’y a ni changement des sorties
Batocera, ni arrêt/redémarrage du jeu. La résolution interne configurée au
démarrage du jeu reste identique jusqu’au lancement suivant ; redimensionner
la fenêtre externe peut donc produire une mise à l’échelle après un changement
de résolution d’écran.

Sous Wayland, `wlr-randr` fournit les sorties actives et leurs positions,
transformations et échelles. Les coordonnées Xwayland sont utilisées pour
les connecteurs correspondants si son origine diffère. Sous Xorg, les moniteurs actifs de `xrandr` sont
utilisés, avec priorité à la sortie primaire. En automatique sous Wayland, la
sortie active la plus à gauche est choisie en l’absence de primaire déclaré.

Tests automatisés : station avec DP-4 à 1920,0, DP-7 à 3840,0 et eDP-1 désactivé,
repli/reconnexion, rotation/échelle, primaire Xorg, héritage GPU, boucle de
replacement sans relancement et interface FR/EN clavier/manette. Le branchement
physique réel reste à valider sur Batocera.

## English

Open **Configure Windows Party**, then **Settings** below the library.
Controller and keyboard navigation are supported. Changes save immediately to
`/userdata/system/windows-party/desktop.json`.

Under **Player displays**, **Game display** selects Automatic or a detected connector. Actual output
positions are used, including layouts with no active output at 0,0. Missing or
disabled selected outputs fall back to an active output while retaining the
preference. **Refresh displays** rescans after docking.

**Default GPU** applies to Gamescope and Wine on the next launch. **Automatic**
prefers a dedicated GPU even when the display is connected to the integrated
GPU. Hybrid systems with the proprietary NVIDIA driver retain NVIDIA priority.
On Mesa systems, PartyDeck uses the Vulkan device type. With multiple dedicated
GPUs, it prefers an active display, then a removable card, then PCI address order.
**System configuration** keeps Batocera’s GPU selectors. To force a Mesa card,
choose its model and PCI address. When unplugged, it falls back to automatic
selection for the session and remembers the preference for reconnection.
Under **Session → Rendering GPU**, **Automatic** inherits the global choice.
An explicit choice in a game profile takes priority for that game.

In that submenu, **Player 1–4 display** selects an output for each player. Each defaults to **Game display**. A lone player fills the display, two share it horizontally or vertically, and three or four share a grid. If an assigned display disconnects, its players share the game display until it reconnects.

Running sessions check output geometry every two seconds and reposition only
their owned Gamescope windows after geometry changes, without restarting games.
Internal game resolution stays at its launch value, so a different display
resolution may scale the image until the next launch. Wayland discovery uses
wlr-randr active outputs, aligned to matching Xwayland connector coordinates;
Xorg uses xrandr active monitors with primary
preference. Automatic Wayland selection uses the leftmost active output when
no primary is declared.

Automated tests cover the reported dock layout, fallback/reconnection,
rotation/scaling, Xorg, GPU inheritance, live session repositioning and FR/EN
controller/keyboard UI. Physical hotplug still requires testing on Batocera.
