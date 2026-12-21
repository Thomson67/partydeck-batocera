# Windows Party Native Wide 0.1.1

## Français

PartyDeck installe ce module dans la vue privée du joueur quand l’option
Native Wide est active pour Hollow Knight. Il ajuste la caméra et le HUD
aux dimensions de chaque fenêtre avec l’API de HKMultiplayerMOD. Conservez
les bibliothèques MonoMod fournies par cette API. Native Wide est un projet
indépendant du mod ultrawide de p1xel8ted.

Consultez le [guide Hollow Knight](../../docs/HOLLOW_KNIGHT_HKMULTIPLAYER.md#français)
pour configurer le jeu. Pour compiler, remplacez le chemin ci-dessous par
celui du dossier Managed de votre installation avec son API.

## English

PartyDeck installs this module in each player’s private view when Native Wide
is enabled for Hollow Knight. It fits the camera and HUD to each window using
the HKMultiplayerMOD API. Keep the MonoMod libraries provided with that API.
Native Wide is independent of p1xel8ted’s ultrawide mod.

See the [Hollow Knight guide](../../docs/HOLLOW_KNIGHT_HKMULTIPLAYER.md#english)
for setup. To build, point GameManagedDir at the Managed directory of your
installation with the modding API installed.

```sh
dotnet build -c Release -p:GameManagedDir=/path/to/hollow_knight_Data/Managed
```
