# Football Odds Intelligence V1.1

Plateforme de collecte des cotes prématch **1X2** et **BTTS**, avec trois captures indépendantes par rencontre, archivage SQLite, vérification des résultats et rapports descriptifs.

## Fournisseur actif : The Odds API v4 — Betclic uniquement

Le scheduler actif demande explicitement Betclic France avec la clé bookmaker betclic_fr (paramètre bookmakers). Un filtre local strict empêche aussi l'insertion des cotes d'un autre bookmaker.

- Filtre par défaut : ODDS_BOOKMAKERS=betclic_fr.
- La documentation officielle de The Odds API répertorie betclic_fr dans les régions EU et FR.
- Les données archivées avant ce changement sont conservées : elles peuvent contenir plusieurs bookmakers et ne sont ni supprimées ni réétiquetées.
- À partir de la mise en production, les nouvelles captures J-1/H-5/H-1 du scheduler ne doivent contenir que Betclic.
- Chaque exécution consigne les clés bookmaker demandées et réellement reçues.
- L'absence de Betclic sur un match ou un marché est signalée comme absence de couverture, jamais remplacée par un autre bookmaker.

## Fournisseur actif : The Odds API v4

Le secret GitHub requis est exactement `THE_ODDS_API_KEY`. Le collecteur résout dynamiquement les clés des six compétitions ciblées : Premier League, La Liga, Bundesliga, Serie A, Ligue 1 et Süper Lig. Une ligue non trouvée est signalée comme non résolue, sans inventer de clé.

- Bookmaker : betclic_fr uniquement dans le scheduler actif. Le collecteur historique main.py est distinct et n’est pas le workflow planifié actif.
- 1X2 : marché soccer `h2h` (domicile, nul, extérieur).
- BTTS : marché `btts`.
- Les cotes sont demandées par événement, avec les deux marchés dans la même requête lorsque la phase est due.
- Les événements et horaires sont récupérés depuis les endpoints gratuits de calendrier.
- Les en-têtes `x-requests-remaining`, `x-requests-used`, `x-requests-last` sont consignés.

## Trois captures indépendantes

Le workflow planifié s'exécute toutes les **15 minutes** (cron `*/15 * * * *`, UTC). Pour chaque rencontre, le collecteur recherche séparément les fenêtres suivantes :

| Phase | Fenêtre avant le coup d'envoi |
|---|---:|
| J-1 | 18 h à 30 h |
| H-5 | 4 h 30 à 5 h 30 |
| H-1 | 40 à 70 min (tolérance aux retards du cron) |

Chaque phase possède son propre état d'archivage. Une capture n'est complète que si des lignes des marchés **1X2 et BTTS** sont présentes. Si un marché manque, la phase reste en attente et peut être retentée tant que sa fenêtre est ouverte. Une phase manquée ou incomplète ne bloque pas les phases ultérieures. Les données historiques existantes ne sont pas supprimées.

Le calendrier des matchs est contrôlé à chaque passage. Les captures de cotes ne sont demandées que pour les rencontres dans une fenêtre active et qui ne possèdent pas déjà les deux marchés pour cette phase.

## Résultats et consommation du quota

- Les scores finaux sont synchronisés au maximum tous les **3 jours par ligue**, via l'endpoint scores avec `daysFrom=3`.
- La synchronisation ne marque un résultat comme vérifié que lorsque le fournisseur retourne une rencontre terminée et les deux scores.
- Chaque ligue possède son propre horodatage : une erreur ou une ligue non résolue ne provoque pas de nouveaux appels répétés pour les ligues déjà synchronisées.
- Les endpoints sports/events sont gratuits ; les coûts des cotes et des scores dépendent des paramètres et du forfait. Les en-têtes du fournisseur font autorité.
- Le forfait gratuit annoncé comporte 500 crédits/mois, mais le quota réel affiché par The Odds API fait foi.
- Le forfait gratuit ne donne pas accès à l'historique antérieur : l'archive commence à l'activation, sans faux backfill.

## Préservation des données historiques

Les anciennes données API-Football ne sont pas supprimées. Les événements The Odds API utilisent des identifiants négatifs déterministes afin d'éviter les collisions avec les anciens identifiants positifs. La migration ajoute des colonnes fournisseur sans supprimer les tables ni les lignes historiques.

## Activation GitHub

1. Ouvrir **Settings → Secrets and variables → Actions**.
2. Vérifier que le secret `THE_ODDS_API_KEY` est enregistré (ne jamais communiquer sa valeur).
3. Ouvrir **Actions → Football Odds Intelligence - Three Independent Snapshots**.
4. Examiner les logs : ligues résolues, fenêtres actives, captures par phase, lignes de cotes, crédits restants et avertissements.
5. Vérifier le commit automatique de `data/football_odds.db`.

## Statistiques et qualité

- Une cote observée est conservée avec bookmaker, marché, sélection, prix, phase et horodatage.
- Les statistiques ne sont exportées qu'après **plus de 20 jours** de collecte réelle.
- Seuls les résultats finaux vérifiés entrent dans les taux observés.
- Les statistiques descriptives utilisent la dernière cote disponible avant le coup d'envoi pour chaque rencontre, bookmaker, marché et sélection.
- Les taux observés ne sont pas des probabilités prédictives calibrées et ne garantissent aucun résultat futur.
- L'audit contrôle l'intégrité SQLite, les marchés présents par phase, les captures avant coup d'envoi et les doublons.

## Limites de couverture

La disponibilité des six ligues, de BTTS et des bookmakers dépend de ce que The Odds API renvoie réellement sur la région Europe et le forfait. La présence de Betclic n'est pas présumée : elle doit être constatée dans les réponses réelles. Une phase ne peut être déclarée validée qu'après des captures réelles des deux marchés.

## Exécution locale

```bash
pip install -r requirements.txt
export THE_ODDS_API_KEY="votre_cle"
python snapshot_scheduler.py
python audit_database.py
python export.py
```
