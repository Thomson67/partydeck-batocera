# PartyDeck · Interface manette agrandie · 0.5.1

| Réglage | Choix | Valeur de départ |
| --- | --- | --- |
| Barre du bas | 100, 110, 120, 130 % | 120 % |
| Potions de la ceinture | 100, 105, 110, 115 % | 110 % |
| Touches d’action | 100, 115, 125, 135 % | 125 % |
| Remonter la barre du bas | 0, 6, 10, 14 px sur une vue de 540 px | 10 px |
| Panneaux manette | 100, 105, 108, 110 % | 105 % |
| Libellés des menus | D’origine, Ajustés, Compacts | Ajustés |
| Options et compétences | Large, D’origine | Large |

La marge sous la barre remonte ensemble les orbes, les compétences, la ceinture et les pictogrammes du D-pad. Les tailles de la barre et des flacons se règlent séparément.

Le réglage **Options et compétences** utilise les côtés du cadre existant. Les options ont une colonne de libellés plus large et des lignes plus hautes pour le texte sur deux lignes. La rangée des sous-onglets de compétences s’étend sur les côtés avec ses zones de sélection. Le fond gris suit la branche active et remplit son sous-onglet. Les icônes et les liaisons de l’arbre restent alignées à leurs positions d’origine.

Le réglage **Libellés des menus** adapte la typographie des boutons d’accueil, des sous-onglets de compétences, de la fiche de personnage, du groupe, du coffre et du marchand. Le niveau **Ajustés** agrandit les libellés des boutons d’accueil par rapport à la version précédente et conserve l’espacement serré sur une seule ligne. Le niveau **Compacts** donne davantage de place aux textes les plus longs.

Dans PartyDeck, ouvre **Diablo II → HUD**. **Automatique** applique **Grand** à deux en horizontal et à trois ou quatre joueurs. À deux en vertical ou en solo, il utilise l’interface d’origine. Le préréglage **Grand** met le texte à 125 %, la barre à 120 %, les potions à 110 %, les touches à 125 % et les panneaux à 108 %, avec une remontée de 6 px. Les libellés sont ajustés et les menus Options et Compétences sont larges. **Personnalisé** affiche les réglages détaillés. Place ce mod après les autres mods qui modifient l’interface dans D2RMM.

Dans l’onglet **Réseau**, **Musique uniquement pour J1** coupe par défaut la musique des autres joueurs. Désactive l’option et relance la session pour retrouver leurs volumes précédents.

## Mise à jour

1. Remplacer `PartyDeckLargerUI` dans le dossier **mods de D2RMM**. Le placer après **PartyDeck · Textes agrandis** si ce mod est installé.
2. Choisir les réglages puis cliquer sur **Install Mods**.
3. Si D2RMM est sur un autre PC, renommer l’ancien dossier `mods/D2RMM` sur Batocera, puis copier le nouveau dossier généré. Une copie par-dessus peut conserver les anciens fichiers de cadre de la v0.2.
4. Relancer Diablo II depuis PartyDeck, qui sélectionne automatiquement D2RMM s’il est installé.

Avec une vue de 540 px par joueur, essayer **10 px** de remontée et les libellés **Ajustés**. Choisir **14 px** si un pictogramme touche encore le bord.

## English

Replace the previous `PartyDeckLargerUI` folder and run **Install Mods**. When transferring output to a different PC, rename the old `mods/D2RMM` folder and copy the newly generated folder in full. The wide layout uses the sides of the existing frame for the options labels and the skill tabs. Raise the HUD by 10 px on a 540-pixel-high view to give the D-pad glyphs more room. Potion size is controlled separately.

**Fitted** now uses larger text for the front-end buttons and keeps the labels on one line. **Compact** is the smaller option for long labels.

The PartyDeck HUD tab applies the automatic preset to two-player horizontal split. The Network tab defaults to music on player 1 only.
