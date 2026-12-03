# Football Odds Intelligence V1.1

Plateforme de collecte des cotes prématch **1X2** et **BTTS**, archivage SQLite, vérification des résultats quand le fournisseur retourne les scores et rapports descriptifs.

## Fournisseur actif : The Odds API v4

Le secret GitHub requis est exactement `THE_ODDS_API_KEY`. Le collecteur interroge `/sports` pour résoudre dynamiquement les clés de championnat. Il cible : Premier League, La Liga, Bundesliga, Serie A, Ligue 1 et Süper Lig. Une ligue non trouvée est signalée comme non résolue, sans inventer de clé.

- Région : `eu`.
- 1X2 : marché soccer `h2h` (domicile, nul, extérieur).
- BTTS : endpoint dédié à l'événement, une seule tentative après que le match a été archivé sans BTTS.
- Résultats : endpoint scores (`daysFrom=3`), synchronisé tous les 3 jours au maximum. Si une ligue échoue ou si le quota est insuffisant, le point de synchronisation n'avance pas : le prochain passage réessaie.
- Les en-têtes `x-requests-remaining`, `x-requests-used`, `x-requests-last` sont consignés.
- Le forfait gratuit annoncé comporte 500 crédits/mois. Les endpoints sports/events sont gratuits ; les cotes dépendent du nombre de marchés et régions ; les scores avec `daysFrom` coûtent 2 crédits par sport. Les réponses vides ne consomment pas de crédits.
- Le forfait gratuit ne donne pas accès à l'historique antérieur : l'archive commence à l'activation, sans faux backfill.

Le workflow est quotidien à 05:23 UTC, avec lancement manuel possible. Le rythme quotidien limite la consommation de crédits et permet de construire une archive durable. Le quota réel du fournisseur fait autorité.

## Préservation des données historiques

Les anciennes données API-Football ne sont pas supprimées. Les événements The Odds API utilisent des identifiants négatifs déterministes afin d'éviter les collisions avec les anciens identifiants positifs. La migration ajoute des colonnes fournisseur sans supprimer les tables ni les lignes historiques.

## Activation GitHub

1. Ouvrir **Settings → Secrets and variables → Actions**.
2. Vérifier que le secret `THE_ODDS_API_KEY` est enregistré (ne jamais communiquer sa valeur).
3. Ouvrir **Actions → Football Odds Intelligence - Collector → Run workflow**.
4. Examiner les logs : ligues résolues, événements, lignes de cotes, crédits restants et avertissements.
5. Vérifier le commit automatique de `data/football_odds.db`.

## Statistiques et qualité

- Une cote observée est conservée avec bookmaker, marché, sélection, prix et horodatage.
- Les statistiques ne sont interprétables qu'après **plus de 20 jours** de collecte réelle.
- Seuls les résultats finaux vérifiés entrent dans les taux observés.
- Les matchs reportés, annulés ou abandonnés sont exclus.
- Le taux observé n'est pas une probabilité prédictive calibrée et ne garantit aucun résultat futur.

## Limites de couverture

La disponibilité des six ligues, de BTTS et des bookmakers dépend de ce que The Odds API renvoie réellement sur la région Europe et le forfait. La présence de Betclic n'est pas présumée : elle doit être constatée dans les réponses réelles. Le workflow doit être audité après sa première exécution authentifiée.

## Exécution locale

```bash
pip install -r requirements.txt
export THE_ODDS_API_KEY="votre_cle"
python main.py
```
