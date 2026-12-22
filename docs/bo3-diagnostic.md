# Diagnostic des manettes BO3 en LAN 3+1

Le script [partydeck_bo3_diagnostic.py](../scripts/partydeck_bo3_diagnostic.py) teste les relais existants pendant une session PartyDeck. Il fonctionne quand une manette déjà affectée s'éteint et que le relais reste présent. Il ne crée aucune manette et ne prépare pas de démarrage à froid.

## Mise en place facultative

Le script est indépendant du lanceur et de la collecte. Il faut le déployer séparément sur chaque Batocera dans `/userdata/system/windows-party/`. Vérifier sa provenance et son empreinte avant installation. Il utilise Python 3 et le module evdev de Batocera. Il n'y a aucun service à démarrer.

Depuis le terminal local de Batocera, la commande suivante donne l'état du dernier lancement.

```sh
python3 -I -B /userdata/system/windows-party/partydeck_bo3_diagnostic.py bo3 status
```

Le mode `ssh` est prévu pour une clé dédiée restreinte par une commande forcée. Il lit uniquement les arguments de `SSH_ORIGINAL_COMMAND` et renvoie des objets JSON, un par ligne. Désactiver le terminal et les redirections de ports, d'agent et X11 pour cette clé. Protéger le fichier Python, ses dossiers parents et le partage qui les expose contre les modifications non autorisées. Le programme s'exécute avec les droits du compte SSH. L'installation courante de PartyDeck n'ajoute ni clé ni accès distant.

## Commandes

Remplacer `TOKEN` par le champ `token` du dernier `bo3 status` sur le PC concerné. Une ligne ajoutée au journal invalide le jeton. Les indices sont ceux des contrôleurs de BO3. Par exemple, `2` cible L2 sur l'hôte. Vérifier `pad_to_relay` pour identifier la manette réelle.

| Commande | Effet |
| --- | --- |
| `bo3 status` | Affiche la session, la phase, les relais, la dernière connexion physique connue et le dernier état des salons. Un champ `pads` nul sur l'hôte interdit toute commande de jeu. |
| `bo3 events 700` | Renvoie au maximum les 100 derniers événements retenus après la ligne 700. Sans numéro, lit la fin du journal. Vérifier le nom du journal à chaque lecture. |
| `bo3 probe TOKEN 21` | Réinscrit L2 puis L1 si tous deux sont absents. Accepte aussi `12`, `1` et `2`. Observe sans autre appui pendant 65 secondes au maximum. S'arrête au premier changement de la ligne du salon. |
| `bo3 cycle TOKEN 21 12` | Dans Zombies avec le trio complet, envoie B sur 2 puis 1, puis A sur 1 puis 2. Chaque ordre peut être `12` ou `21`. |
| `bo3 tap TOKEN 1 A` | Appui unique. Un secondaire peut rejoindre avec A ou quitter avec B selon sa présence. Le chef 0 accepte A, B, UP, DOWN, LEFT et RIGHT. Dans Zombies, A sur 0 exige les trois locaux. Contrôler la sélection à l'écran avant chaque commande du chef. |
| `bo3 guest-nav TOKEN DOWN` | Test de navigation sur le PC invité avec J4 seul, quand l'hôte est encore au menu. Accepte UP et DOWN. |
| `bo3 stop` | Interrompt le scénario actif sur ce PC. Aucun réessai ni rétablissement automatique de la composition précédente. |

## Retour de Zombies en LAN 3+1

Après une partie, si PRIVATE et GAME hébergent toujours les trois joueurs locaux seuls, **B met la place en pause**. Le nom reste dans le salon. Une ligne « PAUSE P2 P3 [A] » indique les places en attente. Chaque joueur reprend avec A sur sa propre manette. Le chef peut aussi sélectionner cette ligne pour reprendre toutes les places si une manette est en veille. Une fois tout le monde prêt, le chef valide « Lancer partie » séparément. La jonction de J4 reste automatique.

Ce changement évite de détruire une inscription que BOIII peut ensuite refuser de rétablir. Après le retour d’une carte à quatre, une réinscription visible chez l’hôte peut rester absente de PRIVATE côté client, puis expirer environ 45 secondes plus tard avec un autre joueur local. Le délai du moteur reste inchangé. Le départ natif reste disponible avant la première partie et en 2+2. La pause ne répare pas un salon déjà incomplet.

Quand le retour au choix du mode a conservé le trio, un deuxième retour du chef ouvre la confirmation de fermeture du jeu. Choisir « Non » permet de revenir dans Zombies avec les trois joueurs.

Le champ `pads` décrit les places natives confirmées, `paused` celles en pause et `ready` celles prêtes. Par exemple, avec `pads=012`, `paused=2` et `ready=01`, le contrôleur 2 peut reprendre avec A. Les numéros suivent les indices BOIII, indépendamment des relais physiques. Pendant la pause, la phase annoncée est `menu`. Le diagnostic arrête le scénario si une inscription disparaît.

## Lecture des résultats

- L'hôte doit avoir trois relais. Le script recoupe les événements physiques et UI du même lancement pour les trois contrôleurs. Sans correspondance exploitable, il refuse les appuis. Le 2+2 reste exclu des commandes.
- Avant chaque appui sur un secondaire, le script vérifie les places actives, les deux salons locaux et le contrôleur principal. Il attend ensuite la composition demandée pendant au moins 1,3 seconde, avec un délai de confirmation de six secondes. `confirmed` décrit cette observation ponctuelle. L'écran peut encore montrer une ancienne liste.
- `sent-check-screen` confirme uniquement l'envoi d'une navigation. `roster-changed` indique une variation observée dans le journal. Les temps `ms` partent du début de la dernière étape A, environ 250 ms avant l'appui. La lecture a lieu toutes les 200 ms environ. Il faut tenir compte de la fréquence de publication des traces par le jeu.
- Un changement de session, un appui concurrent détecté, un dépassement de la file d'événements ou une erreur arrête le scénario. Relire l'état et les événements avant toute nouvelle décision. Aucun scénario ne valide une boîte de dialogue ni ne lance une carte automatiquement.
- Les tests hors jeu se lancent avec `python -B tests/check_bo3_diagnostic.py`. Ils simulent les journaux, les relais et le temps, sans connexion réseau.
