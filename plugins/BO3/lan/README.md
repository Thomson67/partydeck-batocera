# Zombies LAN avec J3 en réserve

Cette expérience vise l’hôte à trois locaux et un invité natif. Elle nécessite la compilation privée du mod identifiée par `TRIO_SHA256` dans [partydeck_bo3.py](../../../scripts/partydeck_bo3.py). La branche contient la correction en source. La DLL modifiée reste hors du dépôt. Le ZIP Nexus original reste intact.

Après une première carte à quatre, attendre le salon Zombies. Sur la manette du troisième joueur local, appuyer sur **B**. Le nom reste dans PRIVATE. Vérifier la ligne **2+1 [A] + P3** avant de lancer avec le chef. Si seul un effacement de touche a été reçu, relâcher B puis appuyer de nouveau. Au retour du 2+1, fermer le rapport de bataille s’il masque le salon, puis appuyer sur **A** avec J3 et attendre le retour des trois joueurs. Le chef peut aussi relancer en duo sans demander le retour de J3. J4 conserve la même place dans PartyDeck et rejoint automatiquement.

## Ce que vérifie la correction

Un salon peut indiquer trois joueurs locaux dans ses quatre listes tout en associant une connexion réseau à J3 dans GAME. Sur Shangri-La, ce client restait en confirmation de chargement. Les deux autres devenaient actifs, cessaient d’émettre puis expiraient. Le délai du moteur reste inchangé.

* Le bouton B réserve J3. Au lancement, LobbyVM retire uniquement J3 de GAME après vérification des deux copies de chaque salon. PRIVATE conserve le trio. Le plafond de GAME passe à deux pendant cette carte et revient à quatre au salon.
* Une pression sur A demande l’ajout de J3. Un ajout suivi d’un retrait immédiat, confirmé par LobbyVM puis six observations du même duo, permet un second essai unique. Une manette inactive, un groupe vide ou des listes incompatibles interdisent cet ajout. Le retour des trois joueurs exige trois contrôles concordants.
* [reprise.inl](reprise.inl) conserve la liaison locale du troisième joueur au lancement d’un trio valide. Après le duo, il vérifie les identités, les contrôleurs logiques, les places, le rôle de l’hôte et le type de liaison dans les deux salons. Si le même J3 est local dans PRIVATE et RAWIP dans GAME, il restaure sa propre liaison dans GAME. Il intervient sur le fil du jeu, au retour au salon et avant l’activation des clients. Aucun pointeur de joueur n’est conservé entre cartes.
* Le mod privé est monté à la place du plugin d’origine pour le seul processus hôte vérifié. Le 2+2 reste natif. Avec le mod standard, B garde son rôle de pause après une carte et le trio reste fixe. Le retrait de J2 seul et le retour d’une manette qui a perdu son inscription native ne sont pas pris en charge.

## Intégration du code

Base de test [LocalPlayer123, Local Splitscreen 2.8.0](https://github.com/LocalPlayer123/BO3-4-Player-Local-Splitscreen-on-PC/tree/b763e8ad83f5e54854dff853eca7a8997d26f8d4) et [ezz BOIII 3.1.0](https://github.com/Ezz-lol/boiii-free/releases/tag/v3.1.0). Les dispositions mémoire sont propres à ces versions. Voir les [crédits du mod](../README.md).

1. Dans `src/component/splitscreen/13_lobby_join.inl`, inclure le contenu de `reprise.inl` avant la définition de `set_active_stub`. Appeler `pd_trio::prepare(true)` après `drop_seats_outside_lobby()` et avant l’appel d’origine.
2. Dans `14_player4_fixes.inl`, juste après `per_controller_update_hook.invoke<void>(controller)`, ajouter `if (controller == 0) pd_trio::prepare(false);`.
3. La compilation privée utilise MinHook 1.3.4, Zig 0.14.1, C++20, cible Windows x86-64 de base, `SS_NO_UPDATE_CHECK` et aucune sonde. Vérifier le chargement avec le test autonome du mod. Une reconstruction différente n’active pas le montage sans validation explicite de son empreinte et de sa taille.

Le banc [check_bo3_trio.cpp](../../../tests/check_bo3_trio.cpp) simule deux reprises, les refus et la conservation de PRIVATE. Les scénarios de salon, de carte et d’invité sont dans les tests Lua et Python BO3. En jeu, vérifier les trois vues locales et J4 encore présent après 30 secondes, puis le retour du salon à trois. Le premier relevé `snapshot local=0/3` peut aussi apparaître sur une carte réussie.
