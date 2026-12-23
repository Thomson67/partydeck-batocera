# Vérification du LAN de Black Ops III

Le test [check_bo3_native.c](../../tests/check_bo3_native.c) couvre les changements d’identité, les places invalides et la restauration des deux liaisons.

Sur Shangri-La, conserver le même lancement pour cinq cartes. Alterner le trio, le duo J1/J3, le trio, le duo J1/J2 puis le trio. À chaque départ, vérifier les noms avant de choisir Lancer partie. Après le retour de chaque joueur, attendre au moins 50 secondes pour couvrir l’ancienne expiration. Vérifier également l’aller-retour par le menu principal quand un joueur est réservé.

Pour tester le changement de mode, terminer une partie sur Shangri-La et passer en multijoueur sans fermer les jeux. Les trois noms doivent rester visibles et la capacité doit passer de quatre à dix-huit sur l’hôte. Lancer Combine puis vérifier que J4 arrive au choix de classe. Après le retour au salon, refaire un essai à deux joueurs locaux et réintégrer le joueur absent. Revenir en Zombies et vérifier la carte, le nombre de places et les noms.

Le banc [check_bo3_trio.cpp](../../tests/check_bo3_trio.cpp) simule les reprises, l’inversion des places serveur, les refus et la conservation de PRIVATE. Les scénarios de salon, de carte et d’invité sont dans les tests Lua et Python BO3. En jeu, vérifier les trois vues locales et J4 encore présent après 30 secondes, puis le retour du salon à trois.
