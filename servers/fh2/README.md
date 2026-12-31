# Annuaire PartyDeck pour FH2 et BOIII

Un seul administrateur déploie le service pour toute la communauté. Les joueurs gardent le réglage automatique dans PartyDeck. Le Worker ne fait transiter aucune partie. FH2 utilise Horizon Connect et playit.gg. Pour BOIII, Ezz établit la connexion au groupe.

Sur `main`, le [service commun](https://partydeck-fh2.thomson67.workers.dev/v1/fh2) utilise le Worker `partydeck-fh2` et sa base D1 dédiée `partydeck-fh2-db`. Le fichier [directory.json](directory.json) indique au navigateur et aux hôtes quel service utiliser. Une réponse `{"servers":[]}` indique que l’annuaire répond et qu’aucun salon n’est annoncé.

La version stable lit `directory.json` sur `main`. Les installations qui suivent explicitement `test/fh2` lisent la copie de cette branche. Les deux fichiers peuvent désigner le même service.

## Mise en service

1. Choisissez un compte Cloudflare sur Workers Free avec un sous-domaine workers.dev. Utilisez le Worker de `test/bo3-online` pour les deux jeux. Avec Node.js 24 et npm, exécutez les commandes suivantes.

```sh
cd servers/fh2
npx wrangler@4 login
npx wrangler@4 deploy
```

2. Acceptez la création de la base D1 pour la liaison `DB`. Wrangler provisionne les ressources manquantes. La première requête crée la table. Gardez le fichier Wrangler avec son identifiant de base pour les mises à jour de votre instance. Le service utilise aussi une limite de 20 requêtes par minute par adresse cliente et une tâche périodique de nettoyage.
3. Vérifiez que `https://<nom>.<compte>.workers.dev/v1/fh2` renvoie `{"servers":[]}` avant la première annonce. Testez le domaine sur deux clients avec **Options → Annuaire communautaire**.
4. Pour changer le service commun, le responsable de PartyDeck publie le nouveau domaine dans `endpoint` sur `main`, par exemple `{"endpoint":"partydeck-fh2.exemple.workers.dev"}`. Vérifiez les droits sur ce domaine avant la publication. Ne mettez aucune clé dans le dépôt. Tous les clients configurés sur Automatique récupèrent ce domaine à l’ouverture du navigateur et lors d’un lancement public. Les caches GitHub peuvent retarder une modification de quelques minutes.
5. Pour suspendre les nouvelles publications et les consultations automatiques, remettez la valeur vide et désactivez le Worker une fois les sessions en cours terminées.

Un groupe indépendant peut s’arrêter à l’étape 3. Son service est alors sélectionné par les joueurs qui ont indiqué explicitement son adresse.

## Fonctionnement et limites

- Le service accepte jusqu’à 32 annonces simultanées, tous jeux confondus. La liste FH2 donne uniquement les adresses de tunnels en `*.ply.gg:port`. Le jeu et les favoris fonctionnent également sans ce service.
- Chaque session publique utilise un identifiant aléatoire temporaire pour renouveler ou retirer son annonce. La base garde l’empreinte de cet identifiant, les données annoncées et l’heure d’expiration. Le Worker ne reçoit aucun accès playit.gg. Comme pour tout service HTTPS, le fournisseur réseau voit l’adresse IP du client.
- **BOIII** utilise la même base D1 avec une table distincte `bo3_rooms`. Le mode par défaut est Non répertorié. L’hôte confirme le partage à chaque lancement public. L’annonce contient le code ami BOIII permanent, le nom choisi, le mode et un indicateur de mod. `GET /v1/bo3` renvoie les noms, modes, indicateurs de mod et identifiants temporaires. `GET /v1/bo3/join/<id>` communique le code ami d’un salon encore actif. Toute personne pouvant consulter la liste peut effectuer cette demande et conserver le code. L’identifiant temporaire change après retrait ou expiration.
- Le client BOIII surveille uniquement le salon local sur le port de jeu par défaut. Il retire l’annonce dès que le groupe se ferme ou quitte le menu pour une carte. Les groupes non répertoriés, la partie rapide, le LAN et les serveurs Ezz ne déclenchent aucune publication BOIII.
- Le serveur HTTP accepte les annonces sans compte PartyDeck. Il ne prouve ni l’identité de l’hôte ni la propriété du tunnel. Une annonce peut être erronée. PartyDeck mesure la disponibilité directement avec la requête d’état d’Horizon Connect. Ne rejoignez que des hôtes de confiance.
- Les clients à jour renouvellent toutes les 120 secondes, les anciens toutes les 60 secondes. Après une coupure, l’annonce disparaît des résultats au bout de 270 secondes au maximum. Le nettoyage physique a lieu au prochain enregistrement ou toutes les cinq minutes. Un jeu arrêté n’accepte plus les connexions.
- Le service ne restreint pas les connexions directes. Communiquer l’adresse à quelqu’un lui permet de la réutiliser. Le mode Non répertorié ne remet pas cette adresse à zéro.

## Plafonds quotidiens et offre gratuite

Le Worker réserve dans D1 un maximum de **24 000 tentatives de publication ou renouvellement** et **12 000 consultations** par jour UTC, toutes régions confondues. Une annonce déjà prise ou un annuaire complet consomme également une tentative. Le retrait reste possible après épuisement des deux compteurs, sous réserve de la limite par adresse et de la disponibilité de Cloudflare. La réponse HTTP 429 indique dans `Retry-After` le délai avant réouverture. PartyDeck suspend les appels correspondants pendant ce délai dans le processus en cours.

À 32 salons ouverts toute la journée, la cadence actuelle représente environ 23 040 annonces par jour. Le plafond de 24 000 laisse de la place aux relances. Les anciens clients consomment ce budget deux fois plus vite. Les deux jeux partagent les mêmes compteurs. Afficher les deux listes consomme deux consultations. Rejoindre un groupe BOIII en consomme une supplémentaire. Pour contrôler le jour en cours dans la console D1 de `partydeck-fh2-db`, utilisez cette requête.

```sql
SELECT method, used FROM daily_budget WHERE day = unixepoch() / 86400;
```

Le budget représente au plus 36 000 mises à jour de compteur et 24 000 insertions ou renouvellements par jour. Les retraits et purges peuvent supprimer au plus les 32 salons initiaux et 24 000 nouvelles entrées. Ce calcul porte sur les lignes applicatives. Les mesures de la plateforme font foi.

Gardez l’offre **Workers Free** pour un fonctionnement sans dépassement payant. Les [limites Workers](https://developers.cloudflare.com/workers/platform/limits/) et les [quotas D1](https://developers.cloudflare.com/d1/platform/pricing/) sont partagés avec les autres services du compte. Chaque requête reçue invoque le Worker avant son éventuel refus. Les compteurs de FH2 ne garantissent donc ni la disponibilité des autres services ni un plafond de facturation sur un forfait payant. Sur l’offre gratuite, un quota journalier épuisé bloque les opérations concernées jusqu’à minuit UTC.
