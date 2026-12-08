# Fable III en coop sur Batocera

L’adaptateur expérimental **Fable III · coop LAN** utilise
[Fable III Co-op v2.5.1](https://github.com/LunalFresh/Fable3-Coop/releases/tag/v2.5.1).
Le jeu doit déjà fonctionner dans Batocera avec son lanceur d’origine
`FableLauncher.exe`. Le mod requiert **Fable3.exe 1.1.1.3 (Patch 2)** avec
l’empreinte SHA-256 suivante.

```text
aac98798e77ca32282d663af54fc185c3b5256b5317ed8568d7f12a0ef42da42
```

1. Sélectionnez **Fable III · coop LAN** dans les profils communs et associez
   votre installation `.wine`, `.pc` ou `.wsquashfs`. Choisissez deux joueurs.
2. Lancez le jeu. PartyDeck télécharge le mod officiel au premier lancement
   à deux et vérifie l’empreinte de l’archive. Chaque instance reçoit le mod,
   une identité distincte et l’adresse du partenaire dans son LAN privé.
3. Dans **Options**, choisissez le **Joueur hôte** (J1 par défaut). Vous pouvez aussi
   passer les logos au démarrage et activer ou désactiver la jonction automatique.
4. Chargez un héros dans chaque instance. Avec la jonction automatique, l’autre joueur
   rejoint le monde de l’hôte. En mode manuel, ouvrez **Friends and Invitations**
   depuis le Sanctuaire de l’invité, sélectionnez l’hôte, puis **Join**.

Les identités **PartyDeck J1** et **PartyDeck J2** ont leurs propres
sauvegardes. Une partie solo existante peut nécessiter l’import de sauvegarde
décrit dans la [documentation du mod](https://github.com/LunalFresh/Fable3-Coop/blob/v2.5.1/docs/INSTALLATION.md).
Les tests en jeu publiés par l’auteur ont été effectués sous Windows 11.

En coop, PartyDeck règle la résolution du jeu sur la taille de chaque fenêtre.
Sur un écran Full HD, cela donne **1920 × 540** en partage horizontal et
**960 × 1080** en vertical. Au premier lancement, PartyDeck crée le fichier vidéo de chaque joueur
à partir des valeurs initiales de l’utilitaire du jeu. Aux lancements suivants, il
actualise la largeur et la hauteur dans le fichier existant. En vertical, **Image & son → Taille des menus et du HUD (vertical)** propose 100 %, 120 % (valeur par défaut) et 140 %. Les textes des menus et du HUD
suivent cette taille. PartyDeck limite la largeur des cadres et des zones de texte à la place disponible
dans la fenêtre de chaque joueur. Le réglage **Taille des textes de l’interface** permet un agrandissement
supplémentaire, avec un maximum combiné de 150 % en vertical.

En partage vertical ou horizontal, les vidéos plein écran conservent leurs proportions. PartyDeck centre chaque vidéo dans la fenêtre du joueur.

Dans **Image & son**, activez **Atténuer les voix de J2 près de J1** si vous jouez sur les mêmes enceintes. J1 diffuse seul les voix quand les héros sont à 12 unités de distance ou moins. Entre 12 et 18 unités, le volume des voix de J2 remonte progressivement. Si le jeu signale que les deux héros participent à une scène au premier plan, J1 en diffuse seul les voix, quelle que soit la distance. Pour une vidéo préenregistrée, J2 garde sa bande-son jusqu’à ce que J1 lise simultanément la même vidéo avec le son activé. Si J1 la passe, la met en pause ou cesse de la lire, J2 reprend le son. Ce réglage fonctionne quel que soit le joueur hôte.

## English

Select **Fable III · LAN co-op** in the common profiles, link your existing
installation and select two players. Use the original **FableLauncher.exe**
and the exact Patch 2 game executable checked above. PartyDeck downloads the
verified v2.5.1 mod for two-player sessions and gives each player a private
network address, a separate identity and a preconfigured friend.

In **Options**, choose the **Host player** (P1 by default). You can also skip the
startup logos and toggle automatic joining. Load a hero on each instance. With
automatic joining enabled, the guest enters the host’s world. To join manually,
open **Friends and Invitations** in the guest’s Sanctuary, select the host and
choose **Join**. Each slot keeps its own hero when you switch hosts.

In co-op, PartyDeck sets the game resolution to each player's window size.
On a Full HD display this is **1920 × 540** for top/bottom and **960 × 1080**
for side-by-side. On first launch, PartyDeck creates each player's video settings with the
game utility's initial values. On subsequent launches it updates the width
and height in the existing file. For side-by-side play, **Graphics & audio → Menu and HUD size (vertical)** offers 100%, 120% (default) and 140%. Menu and HUD text follows the selected size.
PartyDeck limits frames and text boxes to the space available in each player's viewport.
**Interface text size** offers additional magnification up to a combined 150% in portrait.

In either split orientation, fullscreen videos retain their aspect ratio and are centered in each player's viewport.

For shared speakers, enable **Lower P2 voices near P1** in **Graphics & audio**. Only P1 plays dialogue when the heroes are within 12 game units. P2 voice volume returns gradually to full between 12 and 18 units. If the game marks both heroes as participating in a foreground cutscene, only P1 plays its dialogue regardless of distance. For prerecorded movies, P2 keeps the soundtrack unless P1 is playing the same movie with sound enabled. If P1 skips, pauses or stops the movie, P2 resumes audio. Either player can host.
