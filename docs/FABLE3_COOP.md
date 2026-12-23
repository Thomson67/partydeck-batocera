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

Avec Wine comme avec UMU, cherchez les héros dans
`/userdata/saves/windows-party/<jeu [identifiant]>/j1/windows/Fable 3/<identifiant du profil>/`
et dans le dossier équivalent de `j2`. Le nom du profil coop détermine
l’identifiant du dossier. Conservez le dossier complet de chaque joueur.
Si le jeu propose de choisir un prince ou une princesse malgré la présence des
sauvegardes, quittez sans créer de héros et vérifiez que le mod coop est chargé.
Évitez de copier les sauvegardes dans les préfixes temporaires d’UMU.

En coop, PartyDeck règle la résolution du jeu sur la taille de chaque fenêtre.
Sur un écran Full HD, cela donne **1920 × 540** en partage horizontal et
**960 × 1080** en vertical. Au premier lancement, PartyDeck crée le fichier vidéo de chaque joueur
à partir des valeurs initiales de l’utilitaire du jeu. Aux lancements suivants, il
actualise la largeur et la hauteur dans le fichier existant. En vertical, **Image & son → Taille des menus et du HUD (vertical)** propose 100 %, 120 % (valeur par défaut) et 140 %. Les textes des menus et du HUD
suivent cette taille. PartyDeck limite la largeur des cadres et des zones de texte à la place disponible
dans la fenêtre de chaque joueur. Le réglage **Taille des textes de l’interface** permet un agrandissement
supplémentaire, avec un maximum combiné de 150 % en vertical.

En partage vertical ou horizontal, les vidéos plein écran conservent leurs proportions. PartyDeck centre chaque vidéo dans la fenêtre du joueur.

**Image & son → Musique uniquement pour J1** est activé par défaut, même si J2 héberge la partie. Désactivez cette option pour entendre aussi la musique chez J2. Les profils qui ont déjà enregistré un choix le conservent.

Sur des enceintes communes, activez **Image & son → Atténuer les voix en double chez l’invité**. L’hôte choisi garde ses voix au volume du jeu. Lorsque les héros sont proches, les voix de l’invité restent coupées jusqu’à 16 unités de jeu, puis retrouvent progressivement leur volume entre 16 et 24 unités. Une scène partagée, une consigne identique du Sceau de la Guilde ou la lecture simultanée de la même vidéo peuvent atténuer la copie de l’invité même à grande distance. Pour un marchand en boutique ou à un étal, PartyDeck compare le vendeur et la réplique jouée sur chaque instance. Si seul l’invité entend le marchand ou reçoit une consigne du Sceau, il garde ses voix. Si l’hôte passe ou met en pause la vidéo, l’invité en reprend le son.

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

With either Wine or UMU, look for heroes under
`/userdata/saves/windows-party/<game [id]>/j1/windows/Fable 3/<profile id>/`
and the equivalent `j2` folder. The co-op profile name determines the folder ID.
Keep each player's entire folder. If the game asks you to choose a prince or
princess despite existing saves, quit without creating a hero and check that
the co-op mod loaded. Keep saves outside UMU’s temporary prefixes.

In co-op, PartyDeck sets the game resolution to each player's window size.
On a Full HD display this is **1920 × 540** for top/bottom and **960 × 1080**
for side-by-side. On first launch, PartyDeck creates each player's video settings with the
game utility's initial values. On subsequent launches it updates the width
and height in the existing file. For side-by-side play, **Graphics & audio → Menu and HUD size (vertical)** offers 100%, 120% (default) and 140%. Menu and HUD text follows the selected size.
PartyDeck limits frames and text boxes to the space available in each player's viewport.
**Interface text size** offers additional magnification up to a combined 150% in portrait.

In either split orientation, fullscreen videos retain their aspect ratio and are centered in each player's viewport.

**Graphics & audio → Music on player 1 only** is on by default, even when P2 hosts. Turn it off to hear music on P2 as well. Existing profiles keep their saved preference.

For shared speakers, enable **Graphics & audio → Reduce duplicate dialogue on the guest**. The selected host keeps the game’s voice volume. The guest’s voices stay muted within 16 game units and gradually return to full volume between 16 and 24 units. Shared foreground scenes, matching Guild Seal lines and simultaneous playback of the same movie can suppress the guest’s copy even at a distance. For merchants in shops and at stalls, PartyDeck matches both the seller and the spoken line across instances at any distance. A merchant or Guild Seal line heard only by the guest remains audible. If the host skips or pauses a movie, the guest resumes its soundtrack.
