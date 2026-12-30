# Annuaire Horizon Connect pour PartyDeck

Un seul administrateur déploie le service pour toute la communauté. Les joueurs gardent le réglage automatique dans PartyDeck. Le Worker ne fait transiter aucune course. Les PC qui hébergent utilisent Horizon Connect et playit.gg comme d’habitude.

Sur `test/fh2`, le [service commun](https://partydeck-fh2.thomson67.workers.dev/v1/fh2) utilise le Worker `partydeck-fh2` et sa base D1 dédiée `partydeck-fh2-db`. Le fichier [directory.json](directory.json) indique au navigateur et aux hôtes quel service utiliser. Une réponse `{"servers":[]}` indique que l’annuaire répond et qu’aucun salon n’est annoncé.

## Mise en service

1. Choisissez un compte Cloudflare sur Workers Free avec un sous-domaine workers.dev. Depuis une copie de la branche `test/fh2`, avec Node.js 24 et npm, exécutez les commandes suivantes.

```sh
cd servers/fh2
npx wrangler@4 login
npx wrangler@4 deploy
```

2. Acceptez la création de la base D1 pour la liaison `DB`. Wrangler provisionne les ressources manquantes. La première requête crée la table. Gardez le fichier Wrangler avec son identifiant de base pour les mises à jour de votre instance. Le service utilise aussi une limite de 20 requêtes par minute par adresse cliente et une tâche périodique de nettoyage.
3. Vérifiez que `https://<nom>.<compte>.workers.dev/v1/fh2` renvoie `{"servers":[]}` avant la première annonce. Testez le domaine sur deux clients avec **Options → Annuaire communautaire**.
4. Pour changer le service commun, le responsable de PartyDeck publie le nouveau domaine dans `endpoint` sur `test/fh2`, par exemple `{"endpoint":"partydeck-fh2.exemple.workers.dev"}`. Vérifiez les droits sur ce domaine avant la publication. Ne mettez aucune clé dans le dépôt. Tous les clients configurés sur Automatique récupèrent ce domaine à l’ouverture du navigateur et lors d’un lancement public. Les caches GitHub peuvent retarder une modification de quelques minutes.
5. Pour suspendre les nouvelles publications et les consultations automatiques, remettez la valeur vide et désactivez le Worker une fois les sessions en cours terminées.

Un groupe indépendant peut s’arrêter à l’étape 3. Son service est alors sélectionné par les joueurs qui ont indiqué explicitement son adresse.

## Fonctionnement et limites

- Le service accepte jusqu’à 32 annonces simultanées. La liste publique donne uniquement les adresses de tunnels en `*.ply.gg:port`. Le jeu et les favoris fonctionnent également sans ce service.
- Chaque session publique utilise un identifiant aléatoire temporaire pour renouveler ou retirer son annonce. La base garde l’empreinte de cet identifiant, l’adresse publique et l’heure d’expiration. Le Worker ne reçoit ni les noms de joueurs ni les accès playit.gg. Comme pour tout service HTTPS, le fournisseur réseau voit l’adresse IP du client.
- Le serveur HTTP accepte les annonces sans compte PartyDeck. Il ne prouve ni l’identité de l’hôte ni la propriété du tunnel. Une annonce peut être erronée. PartyDeck mesure la disponibilité directement avec la requête d’état d’Horizon Connect. Ne rejoignez que des hôtes de confiance.
- Une annonce est renouvelée toutes les 60 secondes. Après une coupure, elle disparaît des résultats au bout de 150 secondes au maximum. Le nettoyage physique a lieu au prochain enregistrement ou toutes les cinq minutes. Un jeu arrêté n’accepte plus les connexions.
- Le service ne restreint pas les connexions directes. Communiquer l’adresse à quelqu’un lui permet de la réutiliser. Le mode Non répertorié ne remet pas cette adresse à zéro.
- Le coût dépend de la fréquentation. Un hôte en continu envoie environ 1 440 renouvellements par jour. Les consultations sont déclenchées par les joueurs. Consultez les [limites Workers Free](https://developers.cloudflare.com/workers/platform/limits/), les [quotas D1](https://developers.cloudflare.com/d1/platform/pricing/) et le [provisionnement Wrangler](https://developers.cloudflare.com/workers/wrangler/configuration/#automatic-provisioning) avant ouverture publique. Surveillez aussi les tentatives de saturation et les erreurs 409 et 429.

## Essai local sans compte

Dans une copie temporaire de ce dossier, installez les outils de développement et lancez la simulation D1 avec Node.js 24. Ces outils ne font pas partie de l’installation Batocera.

```sh
npm install --no-save --ignore-scripts wrangler@4.177.0
npx wrangler deploy --dry-run
node test-worker.mjs
```
