# Forza Horizon 2 avec Horizon Connect

[English](#english)

Branche expérimentale `test/fh2` basée sur la version 1.5.0. Les essais v48 ont porté sur deux joueurs en Split sur un PC Batocera avec GPU AMD. Les plafonds du lanceur ne garantissent pas la même stabilité sur d’autres configurations.

## Préparation

1. Vérifiez le lancement solo de **FH2 Xbox One 1.0.0.64 dans Azimuth 1.0.4**. Conservez une copie des sauvegardes. Placez les données du jeu et Azimuth dans le même dossier de jeu, par exemple `drive_c/game/Azimuth/azimuth.exe` et `drive_c/game/Forza Horizon 2/Mount/forza_durango_release_final.exe`. Dans `autorun.cmd`, `DIR` doit mener au dossier d’Azimuth. PartyDeck lit son fichier `data/azimuth.ini`. Avec un jeu `.pc`, placez les deux dossiers dans la même ROM.
2. Installez un **GE-Proton-UMU** qui gère `UMU_DIRECT_GAME` avec [UMU Runner Toolbox](https://github.com/Thomson67/umu-runner-toolbox). Si le runner Windows Party choisi est compatible, PartyDeck le garde. Sinon, il sélectionne le GE-Proton-UMU compatible le plus récent installé. Sans candidat, il arrête le lancement. Le profil impose `UMU_DIRECT_GAME=1` pour FH2.
3. Fermez les jeux et le configurateur. Installez cette branche directement sur chaque PC concerné, puis redémarrez EmulationStation. La commande conserve les profils et sauvegardes existants et règle les prochaines mises à jour sur `test/fh2`.

```bash
curl -fsSL https://raw.githubusercontent.com/Thomson67/partydeck-batocera/test/fh2/install.sh | PARTYDECK_REVISION=test/fh2 bash
```

4. Ajoutez **Forza Horizon 2 · Horizon Connect** et associez votre jeu. Au premier lancement sur chaque PC, laissez Internet disponible pour les téléchargements. PartyDeck vérifie la taille et le SHA-256 de chaque archive avant de lancer les instances. Le mod et son chargeur sont montés dans la vue privée de chaque joueur. La sélection des modes se fait dans **Session**. Le guide est accessible avec **R3** ou **F1**.

## Options de lancement et de son

Ces deux réglages sont activés par défaut, y compris pour un profil existant.

- **Lancer FH2 sans le menu Azimuth** cible Forza Horizon 2, même si vous avez joué à Fast & Furious en dernier. Les deux jeux peuvent partager Azimuth. PartyDeck vérifie la version de FH2 avant de lancer les instances. Si plusieurs copies de FH2 sont présentes, sélectionnez la bonne dans Azimuth en solo. Désactivez cette option pour afficher le menu avec FH2 présélectionné.
- **Musique uniquement pour J1** coupe le canal musical de J2 à J8 en Split et en LAN. En LAN, J1 est sur le PC hôte. Sur le second PC, désactivez cette option si vous souhaitez entendre la musique sur toutes ses instances. Les moteurs, les voix et les effets gardent leurs réglages. Le mode en ligne à un joueur conserve le son habituel.

Le réglage audio s’applique uniquement à la copie privée d’Extra Options 0.6.1 au lancement. Les volumes enregistrés et les fichiers du jeu solo restent intacts. Dans les journaux, cherchez `skip_launcher=1` et `music=original` pour J1 ou `music=muted` pour les autres joueurs.

## Lancer une course en Balade libre

1. Rejoignez la même Balade libre privée à deux et attendez que les deux joueurs puissent conduire. Repérez le chef de session avec l’étoile dans la liste des joueurs.
2. Sur son écran, ouvrez la carte. Dans **LB / L1 → Changer de filtre**, gardez **Épreuves de course** et **Playground Games**. Choisissez une épreuve visible. La piste d’accélération de l’aérodrome a été testée par un vote Road Trip dédié. Aucun départ en Balade libre n’a été observé pour cette piste. Le chef doit conduire jusqu’au départ pour choisir les règles et lancer l’épreuve. Les autres joueurs ont environ 15 secondes pour accepter l’invitation.
3. Les icônes vertes avec une voiture blanche indiquent des **Défis collector**. En Split, le défi coopératif n° 1 a validé le score cumulé des deux joueurs et conservé le résultat après redémarrage. Pour un **Road Trip**, l’hôte passe par **Pause → Social → Road Trip en ligne**. La commande **Rejoindre** du globe bleu sur la carte ne sélectionne pas le relais privé de PartyDeck.

En Split, en LAN et en ligne, PartyDeck conserve par défaut les noms des départs et la liste d’épreuves d’origine de FH2. Cela permet aux repères de réagir au passage du solo à la Balade libre. Chaque PC applique ce réglage localement. Pour vérifier la version chargée, cherchez `native_events=1` dans le journal de lancement de chaque PC. Le lancement solo hors PartyDeck reste inchangé.

## Joueur hôte et IA en partie privée

Dans **Joueurs → Joueur hôte**, sélectionnez le pilote qui choisira les épreuves. Si sa manette manque, J1 prend la relève pour cette session. Les positions à l’écran et les sauvegardes restent liées aux joueurs. En LAN, le PC hôte garde ce choix.

Sur le PC hôte, **Joueurs → Niveau des IA** est désactivé par défaut. Choisissez l’un des huit niveaux pour régler séparément les courses en balade libre, les courses Road Trip, Roi et Infecté. Activez **IA · Infecté** pour afficher **Nombre d’IA · Infecté**. Roi et Infecté acceptent chacun de 1 à 10 IA, dans la limite des places libres. Les valeurs par défaut sont de 6 pour Roi et de 10 pour Infecté. Ces réglages s’appliquent aussi en Road Trip. **Position de départ** permet de mélanger la grille ou de partir derrière les IA.

Pour jouer ensemble, choisissez **Équipe** dans les règles de la course en jeu. Avec deux humains et dix IA, J1 et J2 ont quatre coéquipiers IA et six adversaires. Le relais rééquilibre les équipes sur la grille si un pilote se retire pendant le chargement. Avec un nombre impair de pilotes, l’écart est d’une place. Si J1 et J2 sont les seuls partants, ils courent l’un contre l’autre.

1. Lancez une course classique en Balade libre privée. J2 peut ignorer l’invitation et rester sur la route. Le relais cherche le tracé dès la première course et réserve une place à chaque joueur connecté. Il peut ajouter dix IA si J1 et J2 sont connectés, même si seul J1 court, ou onze si seul J1 est connecté.
2. Dans le dernier journal du serveur de l’hôte, cherchez `PartyDeck rivals:`. Pour la piste 859 par exemple, `track 859 from Route414.owt` indique que le tracé est lu. À deux joueurs connectés, vérifiez ensuite `10 offline profiles`. La mention `green after` indique le délai avant le premier mouvement des IA. Le relais attend 4,5 secondes après le début du compte à rebours. Ce délai reste une estimation du moment où « Partez » apparaît.
3. En cas de tracé absent ou incompatible, `learning track` signale le passage à l’apprentissage. Terminez une course avec une voiture du jeu de base, sans téléportation ni longue interruption. Après `learned track`, rejouez-la dans la même session avec les mêmes règles et la même classe. Chaque activité garde jusqu’à six tracés appris en mémoire.

Le relais utilise les profils locaux de l’hôte et les tracés compatibles. Le paquet v48 ajoute 79 profils de course et 24 cartes de guidage pour les arènes. Les règles non reconnues peuvent conduire à une partie entre humains.

**Limites observées en Split** — Le classement affiché en course peut être décalé après l’arrivée des IA, même quand les résultats finaux par équipe sont corrects. Un pilote classé non arrivé à 0 % peut recevoir une récompense.

## Entrée au festival en Split

En Split, PartyDeck retire par défaut l’attente supplémentaire ajoutée par Extra Options 0.6.1 à l’entrée du garage du festival principal. Les étapes de chargement du jeu restent en place. Chaque joueur utilise une copie temporaire. Le LAN, le mode En ligne et le jeu solo restent inchangés.

La ligne `PartyDeck FH2` indique `festival_fix=1` quand ce correctif est actif. Les réglages techniques déjà enregistrés dans le profil restent valables.

## Circulation partagée en Split

Dans **Options → Circulation partagée**, choisissez un mode, enregistrez puis relancez FH2. Ce choix concerne les voitures civiles de la partie Split. Il ne modifie ni les voitures des joueurs ni les modes LAN et En ligne.

- **Désactivé** est le réglage recommandé. Le relais de l’hôte démarre avec `--no-traffic`. C’est le réglage des nouveaux profils et des profils sans valeur enregistrée.
- **Sur la route** est expérimental. La circulation reprend pour chaque joueur après deux secondes avec les commandes de conduite disponibles, même à l’arrêt. Elle se suspend pour ce joueur dans les menus, pendant un chargement ou en cas de perte de focus. Les participants à une course restent sans circulation jusqu’au retour sur la route. Un autre joueur peut continuer à rouler avec la circulation. En Road Trip, la circulation est limitée au trajet vers le départ.

Si la circulation était activée en permanence dans votre ancien profil, PartyDeck utilise désormais **Sur la route** pour éviter les blocages de chargement. Les profils avec circulation désactivée restent inchangés.

Pour tester **Sur la route**, entrez au garage depuis la route, faites un voyage rapide puis lancez une course à deux. Le journal de lancement affiche `road_traffic=1`. Recherchez `PartyDeck: road traffic` dans le journal du relais de J1 pour voir les suspensions et les reprises. Le signal indique si le jeu rend le contrôle de la voiture, sans identifier chaque écran de chargement. Si le blocage revient, sélectionnez **Désactivé** et relancez la partie.

## Voyage instantané depuis la carte en Split

Si le voyage reste bloqué en Balade libre, désactivez **Circulation partagée** et relancez le jeu. Les anciens profils avec chargement local activé utilisent toujours l’attente de chargement autour de la voiture pour les voyages depuis la carte.

Le journal indique `map_travel=1` si PartyDeck a préparé les deux fichiers privés. Les trajets automatiques du Road Trip et des courses conservent leur enchaînement.

## Graphismes

**Résolution de rendu → Automatique** utilise par défaut la zone de chaque joueur sur l’écran détecté. Sur un écran 1920 × 1080, FH2 demande ainsi 1080p en plein écran, même si Azimuth a mémorisé 2160p. En écran partagé, PartyDeck adapte la résolution à chaque zone et respecte le minimum de 720 lignes d’Azimuth.

Pour un joueur seul sur son écran, y compris en ligne, choisissez une hauteur fixe de **720p, 900p, 1080p, 1200p, 1440p, 1600p, 1800p ou 2160p** pour régler la charge graphique. La largeur suit les proportions de l’écran. **Réglage d’Azimuth** conserve le réglage habituel du jeu. Lorsque plusieurs joueurs partagent le même écran, le calcul automatique reste prioritaire pour préserver le cadrage et les menus.

Les quatre options ci-dessous utilisent par défaut **Réglage d’Azimuth**. Les autres choix s’appliquent à tous les joueurs du PC, y compris en plein écran. Chaque PC du LAN peut choisir ses valeurs. PartyDeck utilise un fichier temporaire pour préserver les réglages solo et ceux de Fast & Furious.

| Option | Choix |
| --- | --- |
| Préréglage graphique | Bas, Par défaut, Élevé, Ultra, Personnalisé |
| Limite de FPS | 30, 60, 90, 120, 144, 165, 240 |
| VSync | Désactivé, Activé |
| Anticrénelage | Désactivé, MSAA 2×, MSAA 4× |

**Bas**, **Par défaut**, **Élevé** et **Ultra** laissent Azimuth appliquer tous les détails du niveau choisi, même si le profil solo utilise d’autres réglages pour les ombres ou les reflets. **Personnalisé** réutilise les détails configurés dans Azimuth pour FH2. Pour une fréquence particulière déjà choisie dans le lanceur, gardez **Réglage d’Azimuth**. Si vous affichez le lanceur, ses modifications ultérieures peuvent remplacer ces valeurs pendant la session.

À deux joueurs en **Split vertical**, les trois réglages de caméra dans **Graphismes** s’appliquent aux deux écrans au prochain lancement.

- **Champ de vision (FOV) · vertical** conserve les cinq vues réglables. Le cadrage par défaut utilise 67° en vue extérieure basse et 76° en vue haute. Chaque vue est limitée à 90°.
- **Distance caméra · vertical** est sur **Automatique** par défaut. Quand vous augmentez le FOV au-dessus de 0°, PartyDeck rapproche et abaisse légèrement les deux caméras extérieures pour conserver la taille apparente de la voiture. La compensation tient compte de l’angle réellement obtenu. **Original FH2** garde la distance d’origine. Un décalage manuel de −150 à +100 cm remplace la compensation, avec des valeurs négatives pour rapprocher la caméra.
- **Hauteur caméra · vertical** ajuste le cadrage choisi de −40 à +60 cm. **Par défaut** conserve le cadrage automatique ou manuel sans décalage supplémentaire.

La distance et la hauteur laissent les vues conducteur, capot et pare-chocs intactes. Le calibrage a été effectué sur une Ferrari 360 CS à l’arrêt à 960 × 1080 par joueur. Le résultat varie avec le véhicule et les mouvements de la caméra.

Sur une version compatible, PartyDeck utilise une copie privée temporaire d’Azimuth 1.0.4 pour adapter les proportions et l’interface. L’exécutable solo reste intact.

### Stabilité AMD en Split et en ligne · v48

En ligne, **Graphismes → Protection AMD en ligne · v48** est activée par défaut pour l’hôte et l’invité. Quand PartyDeck identifie un GPU AMD, il prépare les réglages VKD3D décrits ci-dessous et la couche v48. La couche vérifie à nouveau le GPU Vulkan et sa compatibilité. Si le choix est ambigu sur un PC avec des GPU de marques différentes, sélectionnez le GPU AMD dans les paramètres de Windows Party. Le LAN et le Split gardent leurs propres réglages.

Le journal de lancement indique `online_amd=1` et `v48_requested=1` lorsque le lanceur demande la couche vérifiée. Le journal d’erreurs `partydeck-vkd3d-j1-*.log` est distinct à chaque lancement dans `data/logs`. Ces indicateurs décrivent le lancement. La stabilité en Road Trip via Internet reste à confirmer en jeu.

À partir de deux joueurs en Split, PartyDeck complète les options VKD3D avec `pipeline_library_app_cache`, `single_queue`, `no_descriptor_heap` et `fault`, désactive `VK_EXT_descriptor_buffer` et conserve des journaux séparés. Le réglage existant `single_queue=false` désactive ces ajustements.

La couche Vulkan locale `VK_LAYER_FH2_measure47` (version 48) diffère la destruction de certaines textures 2D à allocation éparse sans mémoire associée sur les GPU AMD compatibles. La réservation d’adresse reste bornée et prend fin à la destruction du périphérique. Le test de 16 manches alternées de Roi et d’Infection sans relancer FH2 s’est terminé sans crash. Cet essai ne permet pas d’attribuer la cause initiale à un composant précis.

Sur Batocera 43apuv.1, MangoHud peut demander `vkCreateDevice` à la couche v48 sans fournir d’instance Vulkan. La couche accepte désormais cette requête. En écran partagé, les deux compteurs de FPS peuvent fonctionner avec la protection AMD active. Au premier lancement après la mise à jour, PartyDeck récupère le paquet corrigé si la couche compatible manque. Les réglages de caméra et de MangoHud sont conservés.

## DualSense et DualSense Edge

Le profil FH2 donne à chaque joueur un accès direct à sa propre DualSense ou DualSense Edge, en USB ou en Bluetooth. Allumez les manettes avant de lancer le jeu. Si vous utilisez le mod FH2-DualSense, laissez-le dans le dossier du jeu et cochez **Activer HIDRAW** pour ce jeu dans Windows Party.

PartyDeck ne gère pas la reconnexion automatique de ces deux modèles dans FH2. Si une manette se déconnecte, vous devrez peut-être relancer la session. Les autres manettes conservent leur fonctionnement habituel.

## Split et LAN

Quand plusieurs joueurs partagent un écran, PartyDeck adapte automatiquement le format de FH2 à la zone de chacun. Sur un écran 1920 × 1080, le partage horizontal affiche deux images de 1920 × 540. Azimuth calcule chaque image en 2560 × 720, puis Gamescope la réduit en conservant ses proportions. En vertical, chaque joueur a une image de 960 × 1080. Les menus et les vidéos peuvent garder leur cadrage 16:9.

Le journal de chaque joueur indique la taille à l’écran (`tile`) et la résolution demandée à Azimuth (`render`). En plein écran, `display=original` indique que vous avez choisi **Réglage d’Azimuth**. Les changements de résolution dans `azimuth.ini` sont temporaires.

- **Split** lance une instance par joueur sur le même PC. Essayez d’abord deux manettes en horizontal. Le lanceur permet jusqu’à quatre joueurs locaux.
- **LAN** relie deux PC. Choisissez **Héberger la partie** d’un côté et **Rejoindre la partie** de l’autre. Essayez 1 + 1 puis 2 + 1 pour l’hybride. Le plafond est de quatre joueurs par PC et huit au total. L’hôte peut choisir **Démarrer sans attendre**.
- Dans **Joueurs**, les numéros sont ceux de la session entière. En 2 + 1, le joueur du second PC utilise J3. Gardez cette répartition pour retrouver les mêmes profils. Choisissez des noms distincts de 1 à 15 caractères, sans tiret.

### Créer et rejoindre à la manette

1. Dans **Options → Partie au démarrage**, laissez **Choisir à la manette** pour décider en jeu. Sur la route, relâchez les boutons environ deux secondes. L’hôte choisit **Balade libre** ou **Road Trip**. PartyDeck sélectionne son relais privé. Retour annule la demande. Pour passer directement à une activité, réglez-la dans Options. **Manuel** désactive cette ouverture automatique.
2. Laissez **Rejoindre l’hôte automatiquement** activé sur le PC des invités. Quand l’hôte a rejoint le relais privé, les autres pilotes suivent son choix dès qu’ils sont sur la route et que les boutons sont relâchés. Le suivi reste actif pour les changements d’activité. Si un pilote est encore au garage ou en chargement, attendez son retour sur la route.
3. Pour rejoindre manuellement, y compris après une déconnexion, ouvrez **Pause → View → même activité → Server List → PartyDeck LAN**. Sur DualSense, essayez la touche Créer à gauche du pavé tactile. Au clavier, utilisez **F12**. Passez les pages de présentation au premier lancement. Tous les joueurs, y compris J1, choisissent le même serveur. **My server** sert à héberger sur Internet.

Pour changer d’activité, **l’hôte** ouvre **Pause → Social → Road Trip en ligne** ou **Balade libre en ligne**. Les invités suivent le changement après confirmation du relais. Évitez **X → Rejoindre** sur la carte. Si la tuile Social est verrouillée, utilisez la méthode manuelle ci-dessus sur l’hôte.

En Split et en LAN privés, `handoff=1` dans la ligne `PartyDeck FH2` indique que PartyDeck a reconnu les étapes de changement de session du jeu. Lors du premier départ depuis le solo, la connexion reste directe. Pour passer d’une session active à l’autre, PartyDeck essaie la confirmation automatique du jeu, qui signale la jonction puis attend que FH2 soit prêt. Si la structure du jeu diffère, `handoff=0` indique que le comportement précédent est conservé. Si la recherche tourne en boucle, annulez-la et choisissez directement **Road Trip** sur l’hôte au prochain lancement.

En Split avec **Choisir à la manette**, si le jeu déconnecte l’hôte pendant une course inachevée, PartyDeck propose de nouveau les deux activités une fois les commandes de conduite disponibles en Balade libre hors ligne. Relâchez les boutons. **Retour** annule cette proposition pour cette sortie. Quitter volontairement en pleine course peut déclencher la même proposition. Le délai d’inactivité du jeu reste inchangé.

Si les courses disparaissent après une déconnexion, vérifiez la liste des joueurs. Pour relancer la session manuellement, l’hôte ouvre **Pause → Social → Balade libre en ligne**. Avec **Rejoindre l’hôte automatiquement**, l’invité suit aussi une nouvelle connexion à la même activité. Si seul l’invité a quitté, utilisez la jonction manuelle.

Par défaut, PartyDeck confirme automatiquement les sessions privées en Balade libre et en Road Trip. La ligne `PartyDeck FH2` indique `confirm=native` pour la méthode intégrée au jeu ou `confirm=button` pour un appui automatique. Si le bandeau reste affiché, confirmez avec X ou Carré. Le choix de l’hôte, les votes et les voitures restent sous votre contrôle.

La commande automatique de Pause utilise la manette de chaque instance. PartyDeck tente jusqu’à cinq appuis pour l’hôte en Split, trois pour l’hôte en LAN et deux pour les invités. Si le premier appui de l’hôte en Split reste sans réponse, PartyDeck essaie aussi la manette détectée par Wine, à condition qu’une seule soit visible dans cette instance. Ouvrez Pause avec Start ou Options si besoin. La prise en charge directe de **FH2-DualSense test20** exige la version reconnue du module local. Le fichier d’origine reste intact. Le mode **Manuel** de l’hôte et les invités avec jonction désactivée gardent les commandes manuelles.

En **Road Trip**, votez puis conduisez chaque voiture jusqu’au point de départ. Le vote garde sa durée normale si un joueur attendu manque. L’arrivée du premier pilote ne réduit plus le trajet des autres à 30 secondes. Le compteur se prolonge tant qu’un pilote connecté est en route. S’il est en pause, reprenez le trajet ou quittez la session sur cet écran. Après l’arrivée, si une confirmation de disponibilité manque encore au bout de deux minutes, le relais propose un nouveau vote. Vérifiez dans le journal du serveur de J1 que la ligne `participants` inclut les deux pilotes.

Chaque pilote dispose de son serveur local. Seul l’hôte ouvre le relais sur le réseau privé, sans accès Internet, sur UDP 5101. L’entrée temporaire **PartyDeck LAN** reprend l’adresse de l’hôte. Si cette adresse est déjà enregistrée, utilisez son nom existant. Une liste pleine de 12 serveurs reste intacte. En LAN, mettez les deux PC à jour et réglez l’option sur chaque PC qui accueille des invités.

## En ligne

Dans les options avancées d’EmulationStation, choisissez **Session → Mode de jeu → Online** pour FH2 ou pour tout le système Windows Party. Le lancement de FH2 ouvre alors directement son onglet dans PartyDeck Online, même si une adresse est déjà enregistrée. Le réglage du jeu passe avant celui du système, puis vient le profil PartyDeck. Pour un jeu incompatible, le message de lancement rappelle comment choisir **Split** ou **LAN** pour ce jeu uniquement.

### PartyDeck Online

**Guide en ligne** — Dans le configurateur, choisissez le mode **En ligne** et appuyez sur **R3** ou **F1**. Dans le lanceur, utilisez **RT/R2** ou **F6**. Le guide ouvre la page correspondant à l’écran en cours, pour rejoindre une partie, héberger avec [playit.gg](https://playit.gg/) ou choisir les options du serveur. Naviguez avec gauche/droite ou les boutons de tranche. **B/Rond** revient à l’écran précédent.

**Pseudo en ligne** est commun au configurateur et au lanceur sur ce PC. Dans PartyDeck Online, appuyez sur **L3** ou **F4** depuis la liste ou la création d’un salon. Le même champ figure dans **Paramètres → Pseudo en ligne** et dans **FH2 → En ligne → Joueurs**. Saisissez jusqu’à 15 caractères puis validez avec **X/Carré** ou Entrée. Videz le champ pour reprendre le nom de J1. Le pseudo est enregistré dès validation et s’applique au prochain lancement, comme hôte ou invité. Les noms en Split et LAN, l’identifiant du joueur et ses sauvegardes restent inchangés.

Après la mise à jour et le redémarrage d’EmulationStation, ouvrez **Windows Party → PartyDeck Online**. Si FH2 n’est pas encore associé, **A/Croix** ouvre le configurateur. FH2 est le premier jeu disponible.

| Manette Xbox / PlayStation | Action |
|---|---|
| LB/RB ou L1/R1 | Parcourir Tous les jeux, les jeux, les favoris et Créer un salon |
| R3 (clic sur le stick droit) ou F1 au clavier | Ouvrir directement Créer un salon |
| Haut / bas | Choisir le salon et consulter ses joueurs et sa latence |
| Gauche / droite | Choisir Balade libre ou Road Trip si nécessaire |
| A/Croix ou START/Options | Lancer le jeu et demander la connexion au salon |
| X/Carré | Ajouter ou retirer un favori immédiatement |
| Y/Triangle | Actualiser la liste |
| SELECT/Share | Saisir une adresse à la manette |
| B/Cercle | Revenir en arrière |

Cette entrée démarre une session Internet à un joueur sur ce PC. Elle conserve le profil habituel, même s’il est réglé sur Split ou LAN. Les onglets partagent une seule liste. Changer d’onglet ne sollicite pas l’annuaire.

#### PartyDeck Voice

Ouvrez **Paramètres → PartyDeck Voice** dans le configurateur ou appuyez sur **LT/L2** ou **F7** depuis la liste des salons ou la création d’un salon. Les deux menus partagent un profil vocal par PC. Voice fonctionne sans compte vocal ni NAS.

1. Réglez séparément **Vocal en ligne** et **Vocal en LAN**. Les deux sont désactivés au départ. **Écoute seule** garde le micro fermé en partie. **Micro actif** utilise votre réglage de transmission, en continu par défaut.
2. Choisissez le micro, la sortie et le volume des voix avec les flèches. Voice utilise le serveur audio partagé de Batocera. Vous pouvez utiliser le même casque USB pour le jeu, les voix et le micro. **Y/Triangle** ou **F3** actualise les périphériques. Si plusieurs appareils correspondent à un ancien réglage, sélectionnez à nouveau le bon micro et la bonne sortie.
3. En **LAN**, Voice suit automatiquement les deux PC associés. En **Online**, l’hôte et les invités choisissent **Connexion vocale en ligne → Salon automatique**. Ce choix est déjà sélectionné sur les nouveaux profils. Les anciens groupes privés conservent leur réglage jusqu’à ce que vous le changiez.
4. Validez avec **START/Options** ou **F5** sur chaque PC. Le premier enregistrement avec Voice activé télécharge le [module Linux x86-64](https://github.com/Thomson67/partydeck-dependencies/releases/tag/PartyDeck-Voice-v1) d’environ 5,7 Mo. **B/Rond** ou Échap annule les modifications.
5. Créez un salon ou rejoignez-en un portant la mention **Voice**. Dès que FH2 confirme votre entrée dans la même activité que l’hôte, Voice utilise le tunnel UDP du jeu. Vous n’avez ni code ni adresse à saisir et aucun port supplémentaire à ouvrir. Les participants de la même activité peuvent vous entendre en mode Micro actif. Quitter cette activité coupe le vocal. Sans hôte compatible, la partie continue sans voix.

Pour parler entre amis indépendamment du salon, choisissez **Groupe privé**. Partagez alors le code en privé et saisissez-le avec **A/Croix** ou Entrée. Le champ IPv4 reste vide sur le même réseau. À distance, ce mode demande l’IPv4 de l’hôte et une connexion directe sur les ports UDP 48437 et 48438. **X/Carré** ou **F2** sur le code permet de le renouveler. Le mode Split seul n’active pas Voice.

##### Régler le salon vocal en jeu

Avec Voice activé en LAN ou en ligne, maintenez **HK + Haut de la croix directionnelle** pendant environ un tiers de seconde, puis relâchez les deux touches. Au clavier, utilisez **Ctrl + F8**. Si votre configuration affecte déjà ce raccourci à une autre action, utilisez le clavier. Le panneau s’ouvre sur l’écran de J1 lorsque la session vocale est lancée. Il ne met pas le jeu en pause.

- **Haut / Bas** parcourt les participants Voice et les réglages. Chaque PC connecté à Voice a une entrée, même si plusieurs personnes partagent ce PC. Les barres indiquent qui parle.
- Sur une personne, **A / Croix** ou **Entrée** coupe ou rétablit sa voix uniquement chez vous. **Gauche / Droite** règle son volume. Les choix individuels disparaissent au départ du participant ou à la fermeture du salon.
- **Y / Triangle** ou **M** coupe ou rétablit votre micro. **Gain du micro** règle le niveau envoyé. En **Écoute seule**, le micro reste fermé.
- **Volume des voix** et le volume de chaque personne vont de 0 à 200 % par pas de 5 %. À 100 %, le niveau reste identique aux versions précédentes. Pour une voix faible, augmentez d’abord son volume individuel. Un limiteur atténue les pics à la sortie.
- Sur **Microphone** ou **Sortie vocale**, utilisez **Gauche / Droite**, puis **A / Croix** pour basculer. La liste s’actualise automatiquement tant que le panneau est ouvert. Si le micro USB disparaît, Voice attend son retour sans choisir un autre micro. Pour utiliser un autre casque, sélectionnez ses deux périphériques. Le son du jeu garde sa sortie.
- **START** ou **F5** enregistre les réglages audio de ce PC pour les prochaines parties. Les mises en sourdine restent temporaires. **B / Rond** ou **Échap** ferme le panneau et conserve vos réglages pour la partie en cours.
- **Indicateur vocal** affiche le nom des personnes qui parlent en haut de l’écran. Choisissez avec **Gauche / Droite** du texte blanc ou noir sans fond, du blanc sur fond sombre, du noir sur fond clair ou **Masqué**. Le blanc sans fond est le réglage initial. Dans le panneau, **X / Carré** ou **I** masque ou réaffiche le dernier style.

##### Tester et régler le micro

Ouvrez **Test et réglages du micro** avec **X/Carré** ou **F2** depuis le menu Voice. Le micro s’ouvre uniquement lorsque vous lancez le test ou le calibrage.

- **Y/Triangle** ou **F3** mesure le bruit ambiant pendant deux secondes. Restez silencieux. Le calibrage active la transmission **À la voix** et ajuste le seuil.
- **X/Carré** ou **F2** lance quatre secondes de test avec une jauge de niveau. Le micro se ferme avant la réécoute sur la sortie choisie. Le test reste en mémoire sur ce PC, sans fichier ni envoi au salon. **B/Cercle** ou Échap interrompt le test.
- Pour isoler la sortie, sélectionnez **Tester la sortie** et appuyez sur **A/Croix** ou Entrée. Un bip doux doit rester continu pendant deux secondes. Le micro reste fermé. Si le bip grésille ou si **Coupures détectées** apparaît, vérifiez la sortie vocale avant de changer le gain du micro.
- Baissez le seuil pour capter une voix faible, augmentez-le si le bruit de fond déclenche le micro. Diminuez le gain en cas de saturation. Allongez le délai si les fins de mots sont coupées.
- Si le micro se ferme entre deux mots, essayez un délai de coupure de **1 000 ms**. En mode **À la voix**, chaque PC maintient la sortie active avec du silence produit localement entre les phrases. Le micro distant reste soumis à son seuil. Le débit cible Opus est de 40 kbit/s par voix active.
- **START/Options** ou **F5** enregistre les réglages sur ce PC pour les sessions Online et LAN.

#### Créer un salon depuis PartyDeck Online

1. Appuyez sur **R3** ou ouvrez le dernier onglet, même si la liste des salons est vide.
2. Choisissez **Balade libre** ou **Road Trip** et la visibilité **Public** ou **Non répertorié**. Le salon public apparaît dans l’annuaire une fois le tunnel joignable. Le mode non répertorié reste accessible à toute personne qui connaît son adresse.
3. Dans **Options du serveur**, choisissez un niveau d’IA pour afficher les modes. Activez séparément les courses en Balade libre, les courses Road Trip, Roi et Infecté. Pour chacun des deux jeux d’arène, choisissez de 1 à 10 IA selon les places disponibles. La position de départ peut être aléatoire ou en fond de grille. **B** revient à la création du salon.
4. Si le PC n’est pas associé, validez **Associer playit.gg** ou appuyez sur **START/Options** pour afficher le QR code. Autorisez ce PC sur votre téléphone avec un compte vérifié, puis revenez au salon. L’association est conservée. **X** permet de changer de compte. Les invités rejoignent sans compte.
5. Appuyez sur **START/Options** ou validez **Lancer FH2 en hôte**. Horizon Connect démarre le tunnel et rejoint l’activité une fois sur la route. Le lanceur Online retient alors l’activité, la visibilité et les réglages des IA pour ce jeu sur ce PC. Il conserve séparément l’adresse à rejoindre et les réglages du configurateur. Si vous annulez avant le lancement, vos derniers choix restent intacts.

Pour enregistrer les valeurs par défaut, sélectionnez **En ligne → Options → Options du serveur** dans le configurateur, puis **X**. Ces réglages se trouvent aussi dans **Joueurs**. Les IA en ligne sont désactivées au départ et indépendantes du LAN et du Split. Seul le PC qui crée le salon via PartyDeck gère les IA. Les invités suivent les choix de l’hôte. L’annuaire compte les joueurs humains. Les départs, les règles de course et les votes restent dans FH2.

### Trouver une partie depuis le configurateur FH2

Dans le configurateur, choisissez **En ligne · 1 joueur** puis **Options → Serveurs Horizon Connect**. PartyDeck rassemble les salons annoncés, vos favoris et les serveurs enregistrés dans le jeu sur J1. Le nombre de joueurs en balade libre et en Road Trip et le temps de réponse viennent directement du serveur. « Sans réponse » peut être temporaire.

| Manette Xbox | Action |
|---|---|
| Haut / bas, LB/RB | Sélectionner un serveur ou changer de page |
| Gauche / droite | Régler l’activité à rejoindre |
| A | Choisir le serveur pour le prochain lancement |
| START | Enregistrer et lancer FH2 avec cette adresse |
| X | Ajouter aux favoris ou retirer des favoris |
| Y | Actualiser |
| SELECT | Saisir une adresse fournie par un hôte |

Sans annuaire, demandez à l’hôte l’adresse publique affichée dans **My server**, port compris. Dans **Options → Serveur Horizon Connect**, entrez par exemple `ami.tun.ply.gg:12345` puis appuyez sur **START/Options**. L’adresse choisie a priorité sur l’hébergement automatique. Les invités n’ont besoin ni d’un compte playit.gg ni d’un tunnel.

Pour rejoindre automatiquement un salon playit.gg, PartyDeck transmet au jeu l’IPv4 publique et le port du salon. Le lanceur réutilise la réponse du salon pendant moins d’une minute ou résout son nom sur Batocera. Les favoris conservent le nom du serveur. La ligne `internet_relay=ipv4` confirme la préparation de l’adresse. L’entrée effective dans la partie se vérifie dans le salon.

Gardez **Annuaire communautaire** sur **PartyDeck · Automatique** (champ vide) pour consulter les salons publics du [service commun](../servers/fh2/README.md). Enregistrez le profil pour conserver les favoris du configurateur. Les favoris et la saisie manuelle restent disponibles si le service est indisponible. Un groupe peut aussi indiquer son propre service sur workers.dev.

### Connexion de l’invité

Depuis les deux menus, attendez que la voiture soit sur la route et relâchez les commandes quelques secondes. Horizon Connect tente de rejoindre l’activité du serveur choisi. Le choix automatique propose **Road Trip** quand seuls ses joueurs sont présents. Si les deux activités sont occupées ou si le serveur ne précise pas les effectifs, il propose **Balade libre**. Utilisez gauche/droite avant le lancement pour imposer l’autre activité.

Dans le configurateur, **Options → Activité à rejoindre → Manuel** laisse le choix en jeu. Si la connexion automatique ne démarre pas, ouvrez **Pause → Social** et choisissez la même activité que l’hôte. Le journal de démarrage indique la demande avec `internet_join=1` (Balade libre), `2` (Road Trip) ou `0` (aucune). Pour héberger à nouveau sur ce PC, effacez l’adresse enregistrée dans **Options → Serveur Horizon Connect**.

### Héberger

1. Dans **Options → Associer playit.gg**, affichez le QR code. Scannez-le ou recopiez le lien sur un téléphone, connectez-vous sur le site officiel avec un compte vérifié et autorisez ce PC. Gardez ce code privé. L’association est enregistrée localement pour J1 et ce jeu, indépendamment de la sauvegarde du profil. Les invités n’ont pas besoin de compte.
2. **Visibilité du salon** est réglée sur **Public** par défaut. Les profils qui ont déjà enregistré **Non répertorié** conservent ce choix. Pour masquer votre salon, choisissez **Non répertorié** avant de lancer FH2. Choisir un serveur à rejoindre ou changer d’annuaire désactive aussi la publication. Pour la réactiver, choisissez **Public** et confirmez.
3. Dans **Options → Activité à héberger**, choisissez **Balade libre** (par défaut) ou **Road Trip**. Laissez **Serveur Horizon Connect** vide. Avec **Hébergement automatique** activé par défaut, le configurateur affiche **Lancer en hôte**. Appuyez sur **START/Options** ou validez ce bouton. Horizon Connect démarre le tunnel existant ou en crée un, attend le relais local puis rejoint l’activité dès que la conduite est disponible en balade libre. Laissez la manette au repos pendant cette transition. Une confirmation peut rester nécessaire selon la version du jeu.
4. Pour inviter des amis, partagez l’adresse affichée par **My server**. **Non répertorié** masque uniquement l’annonce. Sans mot de passe, toute personne qui connaît cette adresse peut rejoindre.

##### Protéger le salon

Dans **Créer un salon** ou dans **Options**, choisissez **Mot de passe du salon**. Saisissez de 4 à 64 caractères puis appuyez sur **START/Options** pour valider directement. L’hôte revient aux réglages du salon. Chez l’invité, la connexion se poursuit si le mot de passe est correct. **X/Carré**, **Entrée** et la touche **Valider** du clavier virtuel fonctionnent aussi.

Le mot de passe vaut pour cette partie uniquement. Pour le retirer avant de lancer, validez un champ vide. Si vous utilisez moins de 8 caractères, mettez aussi à jour les invités. Choisissez un mot de passe spécifique à ce salon et transmettez-le en privé.

Un salon public protégé reste visible avec un cadenas. Pour entrer, sélectionnez-le dans PartyDeck, dans les favoris ou par son adresse. Saisissez le mot de passe à la demande. Les invités doivent eux aussi avoir une version de PartyDeck compatible. L’entrée directe dans le menu Social de FH2 ne permet pas de saisir le mot de passe. Le tunnel playit.gg de l’hôte doit viser le port UDP 5101 sur 127.0.0.1. Le mot de passe contrôle l’accès à la session et ne chiffre pas le trafic du jeu.

**Options → Hébergement automatique** mémorise votre préférence pour les lancements depuis le configurateur. Depuis EmulationStation, le mode **Online** ouvre toujours les salons de FH2 avant de lancer une partie. Même si vous désactivez l’hébergement automatique, vous pouvez valider **Héberger une partie** dans le configurateur ou choisir **Créer un salon** dans PartyDeck Online. Le journal de lancement indique `internet_host=1` pour la Balade libre, `2` pour le Road Trip ou `0` sans demande d’hébergement automatique.

En cas d’échec, ouvrez **Pause → View ou F12 → activité → My server → Set up** ou **Join**. Si playit.gg signale `RequiresVerifiedAccount`, vérifiez le compte associé avant de réessayer. Vous n’avez pas besoin de créer un second tunnel. Si FH2 parle de privilèges après la création du tunnel, vérifiez la version de PartyDeck. Le mode en ligne conserve désormais les réglages de compatibilité du profil local Azimuth fournis par Extra Options, comme le Split et le LAN. Cela ne change aucun compte Xbox.

Une annonce exige un relais local actif et une adresse playit.gg joignable. Sur le service commun, PartyDeck renouvelle l’annonce toutes les deux minutes. Elle expire après 4 min 30 s sans renouvellement. Si l’annuaire atteint son plafond quotidien, les favoris et les adresses directes restent utilisables. La partie en cours continue tant que le serveur fonctionne. Pour révoquer l’association du PC, retirez l’agent sur playit.gg puis associez-le à nouveau si nécessaire. Gardez les dossiers privés de PartyDeck et les préfixes Wine hors des partages publics.

## Diagnostic

Si les activités de l’onglet Social sont verrouillées en Split ou en LAN, vérifiez que le journal `FH2_ExtraOptions.log` de chaque joueur indique `EnableSocial=1` et `DisableParentalLocks=1`. Le premier réglage affiche l’onglet. Le second reprend le réglage fourni par Extra Options 0.6.1 pour les autorisations locales du multijoueur et du contenu créé par les joueurs dans Azimuth. Ce changement est limité aux sessions privées. Il ne modifie aucun compte Xbox.

Vérifiez dans le journal Gamescope de chaque joueur la ligne `PartyDeck FH2`, le nom du runner, `UMU_DIRECT_GAME=1` et la destination. Pour le jeu à plusieurs en privé, elle doit être `192.168.247.11`. Si Social ne répond pas, vérifiez les journaux du mod dans `/userdata/system/windows-party/runtime/<id>/jN/fh2/mods/Forza Horizon 2/Horizon Connect/`. Ne partagez pas les fichiers de configuration ou les secrets playit.gg.

Si les deux écrans signalent une perte de connexion à Xbox Live en Split, gardez le mode **Split**. Dans le dossier d’Azimuth, la mention `loader disabled` avec `Windows error=267` dans `FH2_ExtraOptions.log` indique qu’Extra Options a refusé le dossier des mods. Mettez à jour la branche et relancez les deux joueurs. Après avoir choisi Road Trip dans Social, cherchez `PartyDeck: Social -> 192.168.247.11:5101 (2)` dans le fichier `plugins/HorizonConnect.log` de J1. Chez les invités, cherchez `PartyDeck: autojoin` avec `(2)` pour Road Trip ou `(1)` pour Balade libre. En mode `confirm=button`, la ligne `PartyDeck: confirm private session` indique une tentative de confirmation.

## Retour à la stable

La version 1.5.0 ne connaît pas le profil FH2. Si vous l’avez ajouté, retirez son entrée depuis le configurateur de la branche de test en conservant vos sauvegardes. Fermez les jeux et le configurateur, puis [réinstallez la stable](../README.md#installation) sur chaque PC. Les mises à jour suivront de nouveau `main`.

## English

This experimental branch builds on version 1.5.0. The v48 tests covered two local players in Split on one AMD Batocera PC. The launcher limits do not guarantee the same stability on other configurations.

1. Run your own **Xbox One FH2 1.0.0.64 with Azimuth 1.0.4** once in solo and back up your saves. Keep Azimuth and the game in the same game tree, e.g. `drive_c/game/Azimuth` and `drive_c/game/Forza Horizon 2` or inside the same `.pc` folder. Point the launcher’s `DIR` to the directory containing `azimuth.exe` and `data/azimuth.ini`.
2. Install a **GE-Proton-UMU** runner supporting `UMU_DIRECT_GAME` via UMU Runner Toolbox. PartyDeck uses the Windows Party runner if compatible, otherwise the newest compatible installed GE build. It requires direct mode and refuses to launch without a suitable runner.
3. Close games and the configurator. Run the command above on both PCs and restart EmulationStation. You can install over 1.5.0. Updates will follow `test/fh2`. Link the FH2 profile. Internet access is needed for the initial verified downloads on each machine. Press **R3** or **F1** for the guide.
4. Choose **Split** for up to four local seats or **LAN** with one host and one guest PC, up to 4 + 4. Try 1 + 1 before hybrid play. Choose distinct names without hyphens, up to 15 characters. Keep the same global player numbers to reuse saves.
5. Leave **Options → Startup activity → Choose with controller** selected. Once on the road, release the buttons for about two seconds. The host selects **Free Roam** or **Road Trip** in game. PartyDeck selects the private relay. Back cancels the prompt. You can also pick a fixed activity in Options or use **Manual**. With **Auto-join the host** enabled, guests follow the initial choice and later activity changes. Wait for driving controls and release the buttons on each screen. If automatic Pause fails, press Start or Options. PartyDeck makes up to five attempts for the host in Split, three for the host in LAN and two for guests. After a missed Start in Split, The host can also use Wine’s Gamepad interface if the instance sees exactly one gamepad. Update both LAN PCs. Game instances have no Internet access in these modes.
6. In EmulationStation, **Session → Game mode → Online** opens the selected game’s server tab directly. Set this per game or for the whole system. Games without PartyDeck Online support prompt you to choose **Split** or **LAN** in their own options.
   **Windows Party → PartyDeck Online** opens the full directory without changing the saved Split or LAN profile. FH2 is the first supported game. Use **LB/RB** to browse tabs, **Up/Down** to select, **Left/Right** to change activity and **A/Cross** or **START/Options** to launch and join. **X** saves a favorite, **Y** refreshes and **SELECT** enters an address. Favorites and direct connections work during directory outages.
   Press **R3** or **F1** to **Create a lobby** even with an empty list. Select activity and visibility. Under **Server options**, choose an AI difficulty to enable Free Roam races, Road Trip races, King and Infected separately. Set 1–10 AI drivers for each arena mode, subject to available slots, and choose a random or back-of-grid start. Press **B** to return. Select **Link playit.gg** or press **START/Options** for a QR code if needed. The link persists. **X** lets you link another account. Guests can join without an account. Press **START/Options** to host.

   When you launch as host, PartyDeck Online remembers the activity, visibility and AI settings for this game on this PC. Cancelling leaves the last settings intact. Your saved join address and configurator defaults remain separate. Set initial defaults in **Online → Options → Server options** or **Players** in the configurator. Online AI is off by default and independent of LAN and Split. Only the PartyDeck lobby host runs AI. Directory counts include human players only. Race rules, starts and voting remain in FH2.
   When joining a playit.gg lobby automatically, PartyDeck passes the public IPv4 address and port to the game. It uses a lobby response less than one minute old or resolves the name on Batocera. Favorites retain the server name. The log entry `internet_relay=ipv4` confirms address preparation. Check the lobby to confirm that the player joined.
   The existing configurator also supports joining. Choose **Online**, leave **Community directory** blank and press **START/Options** on a session under **Options → Horizon Connect servers**. A join address takes priority over automatic hosting. Release the controls for a few seconds once on the road. Automatic selection picks Road Trip when it is the only populated activity, otherwise Free Roam. Override this in **Activity to join**. For **Manual** or if the automatic attempt fails, select the host’s activity under **Pause → Social**.
7. To host, choose **Link playit.gg**, scan the private QR code and approve this PC on your phone once. Verify the associated account. Guests need no account. Pick **Session visibility** and **Activity to host** (Free Roam by default, or Road Trip). With no join address, **START/Options** or **Launch as host** in the configurator starts the tunnel and joins the activity when driving controls are ready. Leave the controller idle during the transition. Some game builds may still require confirmation. **Options → Automatic hosting** is on by default. When disabled, **Host a session** still clears the join address and hosts once. Direct EmulationStation launches that skip the configurator stay manual. For manual fallback, press **View** or **F12** in Pause, select an activity and open **My server → Set up** or **Join**.
8. **Public** is the default and advertises your reachable tunnel while hosting with an active directory. Saved **Unlisted** settings are preserved. Select **Unlisted** before launching FH2 to hide the session. Choosing a server to join or changing directories also disables listing. To re-enable it, select **Public** and confirm. The shared directory renews listings every two minutes and expires them after 270 seconds without renewal. Favorites, direct connections and ongoing games still work if the daily directory limit is reached. Without a password, anyone who knows your address can join even after unlisting. Revoke the agent on playit.gg to unlink the PC.
9. In **Create a lobby** or **Options**, choose **Lobby password**. Enter 4–64 characters and press **START/Options** to confirm. Hosts return to lobby settings. Guests continue joining after a successful check. **X/Square**, **Enter** and **Done** on the virtual keyboard also work. The password only applies to this session. Confirm an empty field to remove it before hosting. For passwords under 8 characters, update guest devices too.

   Choose a unique password and share it privately. Public protected lobbies show a lock. Guests must use a compatible PartyDeck version and enter the password when prompted, including for favorites and direct addresses. FH2’s Social menu cannot enter a password. Keep the playit.gg origin on 127.0.0.1 UDP 5101. This controls admission and does not encrypt game traffic.
9. For troubleshooting, look for `PartyDeck FH2`, the runner, direct mode and destination in each player's Gamescope log. The guest request is logged as `internet_join=1` for Free Roam, `2` for Road Trip or `0` for none. Keep playit.gg credentials private. Before [returning to stable](../README.en.md#installation), remove the FH2 entry in the test configurator and keep your saves. The stable installer switches updates back to `main`.

### Launch and audio options

Both settings default to on, including for existing profiles.

- **Skip the Azimuth menu and launch FH2** starts the base game even if Fast & Furious was played last. Both can share one Azimuth installation. PartyDeck checks the FH2 build before launch. If you have multiple FH2 copies, select the right one in solo Azimuth first. Turn the option off to show the menu with FH2 preselected.
- **Music on player 1 only** mutes the music channel for P2–P8 in Split and LAN. P1 is on the host PC. Turn the option off on the second PC to hear music on all its instances. Engine sounds, voices, effects and single-player online audio keep their usual settings.

Only the private Extra Options 0.6.1 copy is adjusted at startup. Saved volumes and solo files stay intact. Check the log for `skip_launcher=1` and `music=original` on P1 or `music=muted` on the other players.

### Starting a race in Free Roam

Join the same private Free Roam session with at least two players. Once both cars can drive, the leader (star in the player list) can use **LB / L1** on the map to show races and Playground Games. Choose a visible event. The airfield drag race was tested with a dedicated Road Trip vote. No start marker was observed for it in Free Roam. Drive to the starting point, choose the rules and start the event. Other players have about 15 seconds to accept the invite. Green car icons mark Bucket List challenges. Co-op challenge #1 in Split combined both scores and kept the result after restarting. To switch to a Road Trip, the host uses **Pause → Social → Online Road Trip**. The blue globe’s Join action does not select the PartyDeck relay.

In Split, LAN and Online, PartyDeck keeps the original race markers and event list by default so they respond to session changes. Look for `native_events=1` in each PC’s launch log. Launching solo outside PartyDeck is unchanged.

### Private session host and AI

Choose the driver who selects events in **Players → Host player**. If their controller is missing, P1 hosts this session. Screen positions and saves stay with each player. In LAN, the host PC makes this choice.

On the host PC, **Players → AI difficulty** defaults to disabled. Choose one of eight levels to configure Free Roam races, Road Trip races, King and Infected separately. Enable **AI · Infected** to show **AI count · Infected**. King and Infected each allow 1 to 10 AI drivers, limited by free slots. King defaults to 6 and Infected to 10. Both settings also apply during a Road Trip. **Starting position** lets you shuffle the field or start behind the AI.

Choose team racing in the in-game event rules to play together. With two humans and ten AI drivers, P1 and P2 get four AI teammates and six opponents. The relay balances the grid again if a driver leaves during loading. With an odd number of entrants, team sizes differ by one. If P1 and P2 are the only entrants, they race head to head.

1. Start a standard private Free Roam race. P2 can ignore the invite and keep driving. The relay looks up the racing line before the first start and reserves a slot for each connected player. It can add ten opponents with two connected players, even when only P1 races, or eleven when only P1 is connected.
2. In the host’s latest server log look for `PartyDeck rivals:`. For example, `track 859 from Route414.owt` indicates a successful read. With two connected players, check for `10 offline profiles`. The `green after` entry shows how long the AI waited before moving. The relay waits 4.5 seconds after the countdown starts. This is an estimate of when GO appears.
3. A missing or incompatible route triggers `learning track`. Finish in a base game car without teleporting or prolonged packet gaps. After `learned track`, replay the same event with the same rules and class during this session. Each activity keeps up to six learned lines in memory.

The relay uses the host’s local profiles and compatible racing lines. The v48 package adds 79 race profiles and 24 arena navigation grids. Unrecognized rules can result in a human-only event.

**Known issues in Split** — Live positions may be wrong after AI drivers finish even when final team scores are correct. A player with a DNF at 0% may receive a reward.

### Festival entry in Split mode

In Split mode, PartyDeck skips the extra wait introduced by Extra Options 0.6.1 at the main festival garage by default. The game’s own loading steps remain in place. Each player uses a temporary copy. LAN, Online and single-player sessions are unchanged.

The `PartyDeck FH2` log line shows `festival_fix=1` when the fix is active. Technical settings saved in existing profiles still apply.

### Graphics

**Render resolution → Automatic** uses each player’s area on the detected display by default. On a 1920 × 1080 screen, full-screen FH2 requests 1080p even when Azimuth previously used 2160p. Shared screens always use automatic sizing for each viewport, with Azimuth’s minimum render height of 720 pixels.

For one player per screen, including online play, choose **720p, 900p, 1080p, 1200p, 1440p, 1600p, 1800p or 2160p** to set a fixed render height. Width follows the display’s aspect ratio. **Use Azimuth setting** keeps the game’s original display settings.

The four settings below default to **Use Azimuth setting**. Overrides apply to everyone on this PC, including full-screen sessions. Each LAN PC has its own settings. The temporary file preserves both single-player settings and the Fast & Furious section.

| Option | Choices |
| --- | --- |
| Graphics preset | Low, Default, High, Ultra, Custom |
| FPS limit | 30, 60, 90, 120, 144, 165, 240 |
| VSync | Disabled, Enabled |
| Anti-aliasing | Disabled, MSAA 2×, MSAA 4× |

**Low**, **Default**, **High** and **Ultra** let Azimuth apply all the details of the selected preset, even if your single-player profile uses different settings for shadows or reflections. **Custom** reuses the FH2 detail settings from Azimuth. Keep **Use Azimuth setting** for a specific monitor refresh rate already stored in the launcher. Changes in the launcher can override these settings for the current session.

For two players in **vertical Split**, the three camera settings in **Graphics** apply to both screens at the next launch.

- **Field of view (FOV) · vertical** adjusts all five views. The default low and high chase cameras use 67° and 76°. Each view is capped at 90°.
- **Camera distance · vertical** defaults to **Automatic**. Above a 0° FOV offset, PartyDeck moves both chase cameras closer and lowers them slightly to preserve the apparent size of the car. It uses the actual capped angle. Choose **FH2 original** to keep the original distance or set a manual offset from −150 to +100 cm to replace automatic compensation. Negative offsets move the camera closer.
- **Camera height · vertical** adjusts the chosen framing by −40 to +60 cm. **Default** adds no further offset.

Distance and height leave the driver, hood and bumper views untouched. Calibration used a stationary Ferrari 360 CS at 960 × 1080 per player. Results vary with the car and camera movement.

On a compatible build, PartyDeck adapts the aspect ratio and HUD in a temporary private copy of Azimuth 1.0.4. The solo executable stays intact.

### Online guide and player name

In the configurator, select **Online** and press **R3** or **F1**. In the launcher, press **RT/R2** or **F6**. Use left/right or the shoulder buttons to read about joining, hosting with [playit.gg](https://playit.gg/) and server options. Press **B/Circle** to return.

Press **L3** or **F4** in the launcher to edit your **Online name**. You can also use **Settings → Online name** or **FH2 → Online → Players**. Confirm up to 15 characters to save the name on this PC for hosting and joining. Clear it to use P1’s name again. Split and LAN names, player IDs and saves remain unchanged.

### PartyDeck Voice

Open **Settings → PartyDeck Voice** or press **LT/L2** or **F7** from the Online room list or host screen. Both menus use the same voice profile on this PC. No voice account or NAS is required.

1. Enable voice separately for Online and LAN. Both start off. **Listen only** keeps the microphone closed during games. **Open mic** uses the transmission setting, continuous by default.
2. Use left/right to select the microphone, playback device and voice volume. Voice uses Batocera’s shared audio server so one USB headset can handle game sound, chat and the microphone. **Y/Triangle** or **F3** refreshes the list. If several devices match an older selection, select the intended microphone and output again.
3. **LAN** follows the paired PCs automatically. In **Online**, the host and guests select **Online voice connection → Automatic room**. This is the default for new profiles. Existing private groups retain their settings until you change them.
4. Press **START/Options** or **F5** on each PC to save. The first save with voice enabled downloads the [Linux x86-64 module](https://github.com/Thomson67/partydeck-dependencies/releases/tag/PartyDeck-Voice-v1), about 5.7 MB. **B/Circle** or Escape cancels changes.
5. Host or join a room marked **Voice**. When FH2 confirms you have joined the host’s activity, voice uses the existing game UDP tunnel. No code, address or extra port is required. Players in that activity can hear you in Open mic mode. Leaving the activity disconnects voice. Games with an incompatible host still work without room voice.

For a separate conversation among friends, choose **Private group**. Share the group code privately and enter it with **A/Cross** or Enter. Leave the address blank on the same network. Remote private groups require the host’s IPv4 address and direct access to UDP 48437 and 48438. **X/Square** or **F2** generates a new code on that row. Voice remains off in Split mode.

#### In-game voice room

With LAN or Online Voice enabled, hold **Hotkey + D-pad Up** for about a third of a second and release both buttons. On a keyboard use **Ctrl + F8**. Use the keyboard if another action already uses the controller shortcut. The panel opens on player one's screen once the voice session starts. The game keeps running.

- **Up / Down** moves between Voice participants and settings. There is one entry per connected PC, including PCs shared by several players. The bars show who is speaking.
- On a participant, **A / Cross** or **Enter** toggles a local mute. **Left / Right** adjusts their volume. Individual preferences reset when the participant leaves or the room closes.
- **Y / Triangle** or **M** toggles your microphone. **Microphone gain** adjusts what you send. **Listen only** keeps the microphone closed.
- **Voice volume** and individual levels range from 0 to 200% in 5% steps. At 100% the level is unchanged. For one quiet speaker, try raising their individual volume first. A limiter controls output peaks.
- On the microphone or voice output row, choose with **Left / Right** and confirm with **A / Cross**. Device lists refresh while the panel is open. If a USB microphone disappears, Voice waits for it to return. To switch headsets, select both the new input and output. Game audio keeps its own output.
- **START** or **F5** saves this PC's audio preferences for future games. Mutes stay temporary. **B / Circle** or **Escape** closes the panel and keeps your changes for this game.
- **Speaker indicator** shows the names of people speaking near the top of the screen. Use **Left / Right** to select white or black text with no background, white on dark, black on light or **Hidden**. The default is white with no background. Press **X / Square** or **I** in the panel to hide or restore the last style.

#### Testing and tuning the microphone

Choose **Microphone settings and test** in Voice or press **X/Square** or **F2**. The microphone only opens when you explicitly start a test or calibration.

- **Y/Triangle** or **F3** measures room noise for two seconds. Stay quiet. Calibration enables **Voice activated** transmission and sets the threshold.
- **X/Square** or **F2** starts a four-second test with a level meter. The microphone closes before playback on the selected output. Audio stays in memory on this PC and is never saved or sent to a room. Press **B/Circle** or Escape to cancel.
- Choose **Test output** and press **A/Cross** or Enter to check the output separately. A soft tone should play continuously for two seconds. The microphone stays off. If the tone crackles or **Audio gaps detected** appears, check the selected voice output before changing microphone gain.
- Lower the threshold for quiet speech or raise it to ignore background noise. Reduce gain if you see clipping. Increase release delay if the ends of words are cut off.
- If the microphone closes between words, try a **1,000 ms** release delay. With **Voice activated**, each PC keeps playback running by generating silence locally between phrases. The remote microphone still follows its own threshold. Opus targets 40 kbit/s per active voice.
- **START/Options** or **F5** saves your preferences on this PC for Online and LAN sessions.

### AMD stability in Split and Online · v48

**Graphics → Online AMD protection · v48** is enabled by default for online hosts and guests. When PartyDeck identifies an AMD GPU it prepares the VKD3D flags below and the verified v48 layer. The layer checks the actual Vulkan GPU and sparse residency support. If mixed GPUs make selection ambiguous, choose the AMD GPU in Windows Party settings. The launch log reports `online_amd=1` and `v48_requested=1` when requested. Each protected session gets a separate `partydeck-vkd3d-j1-*.log` in `data/logs`. Online Road Trip stability still needs in-game confirmation. LAN and Split retain their own settings.

With at least two local players in Split, PartyDeck appends `pipeline_library_app_cache`, `single_queue`, `no_descriptor_heap` and `fault` to VKD3D settings, disables `VK_EXT_descriptor_buffer` and keeps separate logs. The existing `single_queue=false` opt-out disables these adjustments.

On compatible AMD GPUs the local Vulkan layer `VK_LAYER_FH2_measure47` (version 48) defers the destruction of certain unbound sparse 2D textures. It keeps a bounded address reservation until device teardown. The 16-round alternating King and Infected run finished without restarting FH2 or crashing. This does not identify which component caused the original crash.

On Batocera 43apuv.1, MangoHud can request `vkCreateDevice` from the v48 layer without passing a Vulkan instance. The layer now accepts this lookup. Both split-screen FPS counters can run with the AMD fix active. On the first launch after updating, PartyDeck fetches the new package if the compatible layer is missing. Camera and MangoHud settings are preserved.

### Shared traffic in Split

Choose a mode in **Options → Shared traffic**, save and restart FH2. This only affects civilian cars in Split. Player cars, LAN and Online remain unchanged.

- **Disabled** is recommended. the host’s relay starts with `--no-traffic`. This is the default for new profiles and profiles without a saved value.
- **On the road** is experimental. Traffic resumes independently for each player after two seconds with driving controls available, even when parked. Menus, loading or loss of focus suspend that player’s traffic. Participants have no civilian traffic during races. Other drivers can keep their traffic. On Road Trips traffic is limited to the drive to the event.

Profiles with continuous traffic enabled now use **On the road** to reduce loading stalls. Profiles with traffic disabled keep that setting.

To try **On the road**, enter the garage from the road, fast travel and start a race together. The startup log shows `road_traffic=1`. Look for `PartyDeck: road traffic` in P1's relay log for suspend and resume messages. The signal reflects driving controls and cannot identify every loading screen. If a loading screen hangs, choose **Disabled** and restart.

### Fast travel from the map in Split

If travel hangs in Free Roam, disable **Shared traffic** and restart the game. Existing profiles with local streaming enabled still wait for the area around the car to load during map travel.

The startup log shows `map_travel=1` when PartyDeck has prepared the two private files. Automatic Road Trip and race travel keep their original sequence.

### Road Trip

To switch activities, **the host** opens **Pause → Social → Online Road Trip** or **Online Free Roam**. Guests follow once the private relay confirms the change. Avoid **X → Join** on the map. If the Social tile is locked, use **Pause → View (Create on DualSense) or F12 → activity → Server List → PartyDeck LAN** on the host. Guests can also use this path to rejoin manually.

In private Split and LAN sessions, `handoff=1` in the `PartyDeck FH2` log line means PartyDeck recognized the game's session switch steps. The first connection from solo stays direct. When changing an active session, PartyDeck tries the game's automatic confirmation, which signals the join and waits until FH2 is ready. If the game structure differs, `handoff=0` means the previous behavior is preserved. If the search keeps looping, cancel it and select **Road Trip** directly on the host at the next launch.

In Split with **Choose with controller**, if FH2 disconnects the host during an unfinished race, PartyDeck offers the two activities again once driving controls return in offline Free Roam. Release the buttons. **Back** dismisses this offer for that exit. Leaving voluntarily mid-race can trigger the same prompt. The game’s inactivity timer is unchanged.

If races disappear after a disconnect, check the player list. The host can restart manually via **Pause → Social → Online Free Roam**. With auto-join enabled, the guest also follows a new connection by the host to the same activity. If only the guest left, rejoin manually.

PartyDeck automatically confirms private Free Roam and Road Trip sessions by default. The `PartyDeck FH2` line shows `confirm=native` for direct confirmation or `confirm=button` for an automatic button press. If the banner stays up, confirm with X or Square. The driver still chooses the activity, votes and selects a car.

Vote and drive each car to the destination. The normal voting window remains open for expected guests. The first arrival no longer gives others only 30 seconds. The drive timer extends while a connected driver is still on the way. Resume driving or leave the session if someone is paused. After arrival, a missing Ready message after two minutes triggers a new vote. Check the host server log for both drivers on the `participants` line.

### DualSense and DualSense Edge

The FH2 profile gives each player direct access to their own DualSense or DualSense Edge over USB or Bluetooth. Turn on the controllers before launching the game. If you use the FH2-DualSense mod, leave **Enable HIDRAW** on for this game in Windows Party. Keep the mod in your game installation.

PartyDeck does not automatically reconnect these two models in FH2. If a controller disconnects, you may need to restart the session. Other controllers work as usual.

### Split resolution

When players share a display, PartyDeck matches FH2 to each player's area. On a 1920 × 1080 screen, horizontal split gives each player 1920 × 540. Azimuth renders at 2560 × 720 and Gamescope scales down while preserving the aspect ratio. Vertical split gives each player 960 × 1080. Menus and videos may keep their 16:9 framing.

Each log shows the output size (`tile`) and requested Azimuth resolution (`render`). Full-screen players who select **Use Azimuth setting** see `display=original`. Resolution changes in `azimuth.ini` are temporary.

### Split-screen troubleshooting

If Social is locked or you need to rejoin, use **Pause → View or F12 → same activity → Server List → PartyDeck LAN** on each screen, including P1. Finish the introduction on first use. A matching saved address retains its name. Full lists of 12 servers are preserved. **My server** is for Internet hosting.

If the Social activities are locked in Split or LAN, check each player's `FH2_ExtraOptions.log` for `EnableSocial=1` and `DisableParentalLocks=1`. The first setting shows the tab. The second keeps the Extra Options 0.6.1 default for Azimuth's local multiplayer and user-created content permissions in private sessions. It does not change any Xbox account settings.

If both screens report a lost Xbox Live connection, keep PartyDeck in **Split** mode. In Azimuth’s `FH2_ExtraOptions.log`, `loader disabled` with `Windows error=267` means Extra Options rejected the mods folder. Update the branch and restart both players. After selecting Road Trip under Social, check P1’s `plugins/HorizonConnect.log` for `PartyDeck: Social -> 192.168.247.11:5101 (2)`. Look for `PartyDeck: autojoin` in the guest logs, with `(2)` for Road Trip or `(1)` for Free Roam. In `confirm=button` mode, the line `PartyDeck: confirm private session` records a confirmation attempt.

## Sources

- [Horizon Connect 1.4.2 activities and limitations](https://github.com/Xyjio/horizon-connect/blob/v1.4.2/ROADMAP.md)
- [FH2MP analysis of Extra Options and online event markers](https://github.com/Charelene/FH2MP/blob/a1e87f79fcb8a2b4ce748abe70d9b9c5f77ea4ab/shim/src/eo_routes.inc)
- [Horizon Connect 1.4.2 by Xyjio](https://github.com/Xyjio/horizon-connect/tree/v1.4.2) · [Installation](https://github.com/Xyjio/horizon-connect/blob/v1.4.2/docs/INSTALL.md)
- [Forza XB1 Extra Options 0.6.1 by RokkuDayo](https://github.com/RokkuDayo/ForzaHorizon2_ExtraOptions)
- [PartyDeck FH2 v48 mirror, sources, notices and SHA-256](https://github.com/Thomson67/partydeck-dependencies/tree/023317b43a693d43d17394ccc66f3d6893d3d0f6/fh2/v48)
