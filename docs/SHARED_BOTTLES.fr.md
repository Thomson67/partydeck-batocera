# Windows partagé, sauvegardes privées

Les anciennes bottles complètes étaient stockées dans
`/userdata/saves/windows-party/<jeu>/jN/prefixes`. PartyDeck déplace les
bottles et les modifications du contenu vers :

`/userdata/system/wine-bottles/windows-party/players/<nom-du-jeu>/jN/`

Le dossier physique reprend le nom du fichier de jeu ou du dossier `.wine`.
Si le nom est déjà occupé, PartyDeck ajoute l’identifiant en suffixe. La mise à
jour renomme les anciennes bottles dont le jeu peut être identifié et met à
jour les liens liés à leurs préfixes. Les nouveaux dossiers sont nommés au
premier lancement. `seeds/` utilise aussi le nom du jeu avec l’identifiant de
la génération de la base Windows, qui peut varier après une mise à jour de
l’archive.

Les sauvegardes externalisées par Batocera restent sous
`/userdata/saves/windows-party/<jeu>/jN/windows/`.
Les utilisateurs Wine, registres, réglages et éventuelles sauvegardes internes
au préfixe restent individuels et conservés dans la bottle technique : le
programme ne devine pas qu'un fichier inconnu est jetable.

## Mutualisation

- Une base Windows en lecture seule est extraite par génération de WSquashFS,
  uniquement lorsqu'un préfixe existe. Pour `.wine`, le dossier Windows de la
  source sert directement de base en lecture seule.
- Les fichiers Windows réguliers strictement identiques (contenu, droits,
  propriétaire, date de modification et attributs) sont mutualisés entre
  joueurs, jeux et runners lorsque le disque permet les liens physiques.
- Si la vérification d’une nouvelle copie échoue et que la source est stable,
  PartyDeck supprime la copie temporaire et réessaie une fois sans reflink.
  Le journal indique « Copie sans reflink vérifiée » en cas de réussite.
  Si la seconde copie diffère aussi, PartyDeck conserve le fichier privé et
  interrompt la mutualisation. Le chemin du fichier figure dans le journal.
- Chaque joueur conserve sa propre vue OverlayFS et ses modifications. Les
  objets partagés ne sont jamais ouverts en écriture par les jeux. Les fichiers
  utilisateurs, registres, données de jeu et sauvegardes ne sont pas mutualisés.
- Le dossier racine du préfixe reste physique, pour rester compatible avec le
  montage WSquashFS natif. Seul son sous-dossier Windows pointe vers la vue du
  joueur. Les copies temporaires UMU conservent ce lien au lieu de recopier
  Windows intégralement.
- L'autorisation de cette vue est ajoutée au contrôleur d'isolation dans les
  vues temporaires des runners UMU. Seuls les chemins Windows de ce joueur
  sont autorisés ; les autres sorties du préfixe restent refusées. L'intégrité
  du script d'origine est vérifiée avant l'adaptation et le manifeste privé est
  actualisé. Aucun runner installé n'est modifié sur l'hôte.
- Les nouvelles installations ne créent pas de `prefixes` dans `saves`. Pour
  les données migrées, un lien de compatibilité conserve les anciens chemins
  absolus. Un explorateur suivant les liens peut afficher une taille cumulée
  supérieure à l'occupation physique réelle. Le bilan Stockage compte les
  blocs alloués et les inodes partagés une seule fois.

## Migration et compatibilité

La migration a lieu au lancement du jeu, hors session active. Le disque est
vérifié dans un espace de montage jetable **avant** les déplacements. Une
fusion ambiguë ou un déplacement entre systèmes de fichiers est refusé sans
supprimer les dossiers. Les étapes interrompues sont reprises au lancement
suivant. La mutualisation s'effectue avant le lancement et après la fermeture.
Un premier lancement doit parfois créer le préfixe avant que Windows puisse
être mutualisé.

Les fichiers Windows de plus de 512 Mio, les liens symboliques et les attributs
OverlayFS particuliers sont conservés tels quels. Les sources `.pc` sans
`drive_c/windows` reconnu sont déplacées mais ne reçoivent pas de base Windows
devinée. Les anciennes bases sont conservées ; seuls les objets sans aucun
manifeste ni base les référençant peuvent être nettoyés automatiquement.

## Vérifier l’occupation et retrouver ses données

Le menu **Stockage** compte séparément les bottles et les sauvegardes.
Les tailles indiquées par un explorateur peuvent inclure plusieurs fois les
données partagées lorsqu’il suit les liens. Les journaux des joueurs permettent
de diagnostiquer une migration interrompue.

## English

PartyDeck moves technical prefixes/content uppers out of the saves tree into
`/userdata/system/wine-bottles/windows-party`. Externalized saves stay under
`saves/windows-party`; registry, users, settings and non-externalized saves stay
private in each player's technical bottle. Only identical Windows system files
are shared through immutable lower layers with per-player copy-on-write views.
If a new copy fails verification and the source is unchanged, PartyDeck discards
that copy and retries once without reflink. If verification fails again, it
keeps the original private file, stops compaction and logs the affected path.
The physical directories in `players/` use the game file or folder name.
PartyDeck adds an ID when the name is already in use. Windows bases in `seeds/`
use the game name and a generation ID.
UMU materialized prefixes retain the Windows view link. Installed runners are
unchanged; their temporary private isolation helper accepts only that player's
Windows view, with a verified and updated private integrity manifest.

Filesystem support is checked before migration. Existing absolute paths retain
compatibility links. Migration refuses conflicts/cross-filesystem moves and
recovers interrupted renames. Storage counts shared inodes once. Unrecognized
`.pc` Windows layouts remain private; special/oversized Windows files are kept.
