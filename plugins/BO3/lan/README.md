# Zombies et multijoueur en LAN à deux PC

[PartyDeck BO3 LAN 1.0.0](https://github.com/Thomson67/partydeck-dependencies/releases/tag/PartyDeck-BO3-LAN-v1.0.0) fournit les deux modules et la notice MinHook/HDE. L’installateur de `test/lan` les vérifie avant de remplacer les fichiers dans `plugins/BO3/`. Les modules déjà conformes restent en place. Le ZIP de 213 625 octets a pour SHA-256 `854a89557624f0cf278ae143fc22468f9d014025418383195cce9bfa36427cce`. Le cache se trouve sous `dependencies/bo3/lan/1.0.0/`. Le paquet inclut les sources PartyDeck et les instructions de compilation dans `src/`.

The `test/lan` installer verifies both plugins and their notices from [PartyDeck BO3 LAN 1.0.0](https://github.com/Thomson67/partydeck-dependencies/releases/tag/PartyDeck-BO3-LAN-v1.0.0). Valid files remain in place. The package includes PartyDeck sources and build instructions in `src/`.

## Deux duos natifs en LAN

En 2+2, former les deux duos avant la première carte. Au retour, le deuxième joueur de chaque PC peut quitter avec **B** et revenir avec **A**. Si BO3 refuse le retour du second joueur invité dans le groupe distant, son PC revient au choix des modes. Attendre les deux noms sur chaque écran, puis lancer depuis le PC hôte. Le duo invité rejoint automatiquement pendant le chargement. Le départ du chef de groupe et la fermeture du serveur sont des opérations distinctes.

Cette prise en charge utilise le module LAN `plugins/BO3/bo3-pd-native.dll` sur les deux PC, avec BOIII 3.1.0. [native.c](native.c) et [native_routes.h](native_routes.h) mémorisent la liaison locale de chaque membre de PRIVATE. Quand BOIII lui attribue une liaison RAWIP pendant un ajout, ils restaurent la liaison déjà observée pour le même identifiant et la même manette. Dans GAME, ils exigent aussi le même objet client que dans PRIVATE. Le module ne crée aucun joueur.

Compilation x86-64 Windows avec Zig 0.14.1 et MinHook 1.3.4 (Tsuda Kageyu et contributeurs), en C avec `-O2 -s -shared -fms-extensions -DWIN32`, répertoire d’en-têtes `include` et sources `src/buffer.c`, `src/hook.c`, `src/trampoline.c` et `src/hde/hde64.c` de MinHook. Conserver la [licence et les mentions de MinHook](https://github.com/TsudaKageyu/minhook/blob/v1.3.4/LICENSE.txt) avec toute copie binaire. Seule la version dont la taille et l’empreinte sont validées dans PartyDeck est montée dans la session. Sans cette version, la gestion native reste inchangée. Le test [check_bo3_native.c](../../../tests/check_bo3_native.c) couvre les changements d’identité, les places invalides et la restauration des deux liaisons.

## Two native LAN pairs

In 2+2, seat both pairs before the first map. Back in the lobby, the second player on each PC can press **B** to leave and **A** to return. If BO3 rejects the second guest's return to the remote group, the guest PC goes back to mode selection. Wait for two names on each screen and launch from the host. The guests join automatically during loading. Leaving as the group leader and closing the server are separate actions.

The installed `plugins/BO3/bo3-pd-native.dll` is checked for size and SHA-256 on both PCs. It restores only previously observed local routes for the same identity and controller in BOIII 3.1.0. The regular 2+2 path remains available without the DLL. The 3+1 plugin is separate. Build [native.c](native.c) for Windows x86-64 with Zig 0.14.1 and MinHook 1.3.4 using the files and flags above. Include the MinHook license and notices with any binary copy.

## Sortie du PC invité en 1+1 et 2+2

En Zombies et en multijoueur, **Quitter partie** depuis le chef invité fait sortir le groupe de ce PC. J1 peut continuer. En multijoueur, BOIII peut afficher `EXE_CONFIGSTRINGMISMATCH3` après la sortie. Valider **OK** et vérifier les noms au choix des modes. En cas de fermeture du serveur, valider le message de déconnexion. Après une sortie normale du PC invité, attendre que J1 lance une nouvelle carte pour le rejoindre automatiquement.

[partydeck_guest_lobby.lua](../partydeck_guest_lobby.lua) demande à BOIII de quitter GAME avec le groupe. Si le message ci-dessus arrive après le retour au choix des modes, la récupération qui détruirait une seconde fois le groupe est évitée uniquement pendant 30 secondes et pour les mêmes identités locales. Les messages du jeu et les autres traitements d’erreur sont conservés. En match à mort par équipe 1+1, un invité bloqué dans l’équipe des spectateurs avant sa première apparition reçoit une demande d’affectation automatique. Il choisit ensuite sa classe.

## Leaving from the guest PC in 1+1 and 2+2

In Zombies and Multiplayer, the guest leader's **Leave Game** takes the local group out of the match. The host can keep playing. In Multiplayer BOIII may display `EXE_CONFIGSTRINGMISMATCH3` after leaving. Press **OK** and check the names at mode selection. The next host map starts a new automatic join. The guest script keeps the original error dialog and avoids a second recovery only for the same local players, within 30 seconds of leaving GAME. In 1+1 Team Deathmatch a guest stuck on the spectator team before the first spawn gets one auto-assign request and can then pick a class.

## Trio local avec un invité

La configuration 3+1 utilise un seul invité natif sur le second PC. La DLL adaptée est distribuée avec autorisation. Le ZIP original de Local Splitscreen reste intact. Le montage est limité au processus hôte et vérifie la taille et l’empreinte de la DLL.

## À la manette

Après une carte à quatre, attendre le salon du mode choisi et fermer le rapport de bataille s’il le recouvre. Les numéros ci-dessous correspondent aux joueurs affichés dans BO3. Ils peuvent différer des numéros des manettes dans PartyDeck.

* **B sur J2** laisse J1 et J3 dans la liste. **B sur J3** laisse J1 et J2. Vérifier les deux noms et le compteur avant de lancer avec le chef. Si la liste ne change pas, relâcher B puis appuyer de nouveau. Après une carte, le premier appui peut n’envoyer qu’un effacement de touche à l’interface.
* **A sur la même manette** remet le joueur dans la liste, avant de lancer ou au retour de la carte en duo. Attendre les trois noms avant de lancer à quatre.
* Un second départ simultané met le joueur restant en pause et bloque le lancement. Faire revenir un des deux joueurs avec A avant de lancer. J1 reste chef de groupe. Son bouton **B** ouvre la sortie du salon. J4 continue à rejoindre automatiquement sur le second PC.

Le comportement dépend de la DLL reconnue par [partydeck_bo3.py](../../../scripts/partydeck_bo3.py). La version `FLEX_SHA256` permet le choix de J2 ou J3 dans les deux modes. La version antérieure `TRIO_SHA256` réserve uniquement J3 et attend le lancement pour modifier la liste. Avec le mod standard, B garde son rôle de pause après une carte et le trio reste fixe.

## Fonctionnement

1. LobbyVM retire de GAME uniquement le joueur qui a appuyé sur B. PRIVATE conserve les trois profils. La vérification compare les identités par manette dans les deux copies de chaque salon. J1 doit rester présent. La capacité du salon est de quatre en Zombies et de dix-huit en multijoueur LAN. Elle passe à deux au lancement du duo puis reprend la valeur du mode au retour.
2. Au départ de J2, les manettes 0 et 2 restent utilisées. BO3 ne crée que les écrans 0 et 1. [reprise.inl](reprise.inl) affecte temporairement la manette de J3 au deuxième écran et à sa liaison locale dans GAME. À chaque retour de carte, le nettoyage du mod peut confondre la réinitialisation des places avec un départ. Il attend au maximum 180 mises à jour de la manette principale dans le menu. Le mod réactive les places manquantes uniquement si les trois identités sont encore dans PRIVATE et si les locaux de GAME sont ceux de la carte qui vient de se terminer.
3. Quand A réinscrit un joueur dans GAME, BOIII peut lui attribuer une liaison RAWIP malgré sa liaison locale dans PRIVATE. Le mod rétablit uniquement les liaisons locales observées pour les mêmes identités dans le dernier trio valide. La place attribuée par le serveur peut changer. Le délai réseau du jeu reste inchangé.
4. Si BOIII annule immédiatement un ajout, LobbyVM le signale. Après six observations concordantes du duo, une seule nouvelle demande est permise. La validation du trio demande trois observations concordantes. Une manette inactive, un groupe vide ou des identités incompatibles bloquent l’ajout.

## Changer de mode après une carte

Le chef revient au choix des modes avec **B** puis sélectionne Zombies ou Multijoueur. La liste locale doit garder les mêmes joueurs. Le salon multijoueur peut contenir des bots. Ils ne comptent pas dans le nombre de manettes attendu.

Après une carte, BOIII peut perdre la copie cliente de GAME si on détruit le salon local pour le recréer. Avec la version `FLEX_SHA256`, LobbyVM garde GAME et PRIVATE, applique les réglages et le compte à rebours du mode de destination et remet sa capacité. Le dernier couple carte et règles de chaque mode est gardé en mémoire pendant les changements. Au premier passage sans carte mémorisée, les choix sont Combine en match à mort par équipe ou Shadows of Evil en Zombies. Le chef peut changer la carte avant le lancement.

Le second PC ne change de mode automatiquement que si J4 est seul dans ses deux salons locaux. Son aperçu de carte reste local et peut différer de celui du chef. La connexion suit la carte lancée par J1. En multijoueur, J4 attend que l’hôte soit en jeu et que la carte soit confirmée. En match à mort par équipe, s’il est encore dans l’équipe des spectateurs sans aucun menu au premier affichage, PartyDeck demande une seule affectation automatique avant sa première apparition. J4 choisit sa classe avec **A**. En Zombies, la jonction se fait toujours pendant le chargement. La campagne et le 2+2 natif ne passent pas par la gestion du trio.

## Intégration du code

Base de test [LocalPlayer123, Local Splitscreen 2.8.0](https://github.com/LocalPlayer123/BO3-4-Player-Local-Splitscreen-on-PC/tree/b763e8ad83f5e54854dff853eca7a8997d26f8d4) et [ezz BOIII 3.1.0](https://github.com/Ezz-lol/boiii-free/releases/tag/v3.1.0). Les dispositions mémoire sont propres à ces versions. Voir les [crédits du mod](../README.md).

1. Dans `src/component/splitscreen/03_signin_seats.inl`, déclarer `std::atomic<bool> pd_compact{false};` avant `maintain_signin_seats`. Dans cette fonction, remplacer le test de réparation `have != i` par `have != i && !(i == 2 && have == 1 && pd_compact.load())`. Seule l’affectation temporaire du duo échappe à la réinitialisation.
2. Dans `13_lobby_join.inl`, déclarer `namespace pd_trio { bool unpacking(); }` avant `guest2_input_frame`. Dans celle-ci, préfixer le test `guest2_lobby_enrolled && guest2_listed_in_game_lobby()` par `!pd_trio::unpacking() &&`. Conserver le traitement de B.
3. Inclure le contenu de `reprise.inl` avant la définition de `set_active_stub`. Dans cette fonction, appeler `pd_trio::before_activation()` juste avant `drop_seats_outside_lobby()`, puis `pd_trio::prepare(true)` juste après et avant l’appel d’origine.
4. Dans `14_player4_fixes.inl`, juste après `per_controller_update_hook.invoke<void>(controller)`, ajouter `if (controller == 0) pd_trio::prepare(false);`.
5. La compilation utilise MinHook 1.3.4, Zig 0.14.1, C++20, cible Windows x86-64 de base, `SS_NO_UPDATE_CHECK` et aucune sonde. Vérifier le chargement avec le test autonome du mod. Une reconstruction différente n’active pas le montage sans validation explicite de son empreinte et de sa taille.

## Vérification

Sur Shangri-La, conserver le même lancement pour cinq cartes. Alterner le trio, le duo J1/J3, le trio, le duo J1/J2 puis le trio. À chaque départ, vérifier les noms avant de choisir Lancer partie. Après le retour de chaque joueur, attendre au moins 50 secondes pour couvrir l’ancienne expiration. Vérifier également l’aller-retour par le menu principal quand un joueur est réservé.

Pour tester le changement de mode, terminer une partie sur Shangri-La et passer en multijoueur sans fermer les jeux. Les trois noms doivent rester visibles et la capacité doit passer de quatre à dix-huit sur l’hôte. Lancer Combine puis vérifier que J4 arrive au choix de classe. Après le retour au salon, refaire un essai à deux joueurs locaux et réintégrer le joueur absent. Revenir en Zombies et vérifier la carte, le nombre de places et les noms.

Le banc [check_bo3_trio.cpp](../../../tests/check_bo3_trio.cpp) simule les reprises, l’inversion des places serveur, les refus et la conservation de PRIVATE. Les scénarios de salon, de carte et d’invité sont dans les tests Lua et Python BO3. En jeu, vérifier les trois vues locales et J4 encore présent après 30 secondes, puis le retour du salon à trois. Le premier relevé `snapshot local=0/3` peut aussi apparaître sur une carte réussie.
