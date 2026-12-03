# Football Odds Intelligence V1.0

Plateforme de collecte historique des cotes prématch **1X2** et **BTTS** pour six championnats, avec stockage, synchronisation des résultats, statistiques et export CSV.

## Périmètre

- Premier League (Angleterre) — league ID `39`
- La Liga (Espagne) — `140`
- Bundesliga (Allemagne) — `78`
- Serie A (Italie) — `135`
- Ligue 1 (France) — `61`
- Süper Lig (Türkiye) — `203`

Les identifiants ne garantissent pas la disponibilité des cotes. Le système mesure la couverture réelle renvoyée par l'API pour chaque championnat, bookmaker et marché.

## Fonctionnement prévu

1. `main.py` collecte les cotes disponibles pour les six ligues.
2. Le workflow est planifié toutes les trois heures, en cohérence avec la fréquence de mise à jour annoncée pour les cotes prématch.
3. Une fois par jour, le même orchestrateur synchronise les calendriers et résultats des six ligues, sur une fenêtre de 7 jours passés à 14 jours futurs.
4. Un budget unique comptabilise toutes les requêtes effectuées par une exécution et le total journalier est conservé dans SQLite.
5. Le plafond local est de 90 requêtes/jour par défaut, afin de garder une réserve de 10 sur le quota annoncé de 100. Les en-têtes du fournisseur restent la référence du quota réellement disponible.
6. Les résultats non définitifs, annulés, reportés ou abandonnés ne sont pas comptés comme des succès/échecs statistiques.
7. Après **plus de 20 jours** depuis la première observation, le rapport calcule par ligue, bookmaker, marché et sélection le nombre de matchs, la cote moyenne et le taux de réussite observé.

La collecte des cotes est limitée à la page 1 par championnat afin de protéger le quota. Si l'API indique plusieurs pages, le journal enregistre un avertissement : les autres pages ne sont pas encore collectées. La quantité réelle de matchs dépend donc de la couverture et de la pagination disponibles.

## Saison actuelle uniquement (mode strict)

Le collecteur utilise la saison européenne courante (2026 en décembre 2026, correspondant à la saison 2026-2027) et **ne bascule jamais vers une saison antérieure**. Si le forfait API-Football refuse cette saison, la ligue est explicitement ignorée pour les cotes et un avertissement est journalisé. Cela évite de polluer la base avec des cotes historiques présentées à tort comme actuelles.

**Limitation du fournisseur :** le forfait gratuit API-Football limite les saisons accessibles. La documentation publique indique que les saisons disponibles dépendent du forfait. Tant que le fournisseur refuse la saison courante, aucune cote actuelle ne peut être collectée avec cette clé.

Une source alternative étudiée est The Odds API : elle annonce des cotes actuelles pour les championnats couverts, avec 500 crédits gratuits par mois. Son marché 1X2 est le marché « h2h »/3-way soccer ; BTTS est un marché additionnel qui peut nécessiter une requête par événement. Ce quota ne permet donc pas de promettre une collecte complète toutes les trois heures sur six ligues. Toute intégration doit d'abord mesurer la couverture, le coût en crédits et la correspondance des événements avant d'être activée.

## Installation locale

Python 3.12 recommandé.

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
export API_FOOTBALL_KEY="VOTRE_CLE_API_FOOTBALL"
python main.py
```

Pour lancer les tests sans clé API :

```bash
python -m unittest discover -s tests -v
```

Tableau de bord :

```bash
streamlit run dashboard.py
```

Audit local des résultats déjà stockés (sans appel API) :

```bash
python results.py
```

## Déploiement GitHub Actions

1. Créer un dépôt GitHub public `FOOTBALL-ODDS-INTELLIGENCE`.
2. Ajouter les fichiers du projet à la racine.
3. Dans **Settings → Secrets and variables → Actions**, créer le secret `API_FOOTBALL_KEY` avec la clé API.
4. Dans **Settings → Actions → General**, autoriser les workflows à lire et écrire dans le dépôt.
5. Ouvrir **Actions → Football Odds Intelligence - Collector** et lancer `Run workflow`.
6. Vérifier le journal d'exécution, `data/football_odds.db` et le nombre de requêtes comptabilisées.

Le workflow unique exécute `main.py`. Ne pas lancer séparément un second collecteur planifié : cela pourrait consommer le quota en dehors du budget centralisé. Le dépôt public expose le code et la base historique committée, mais pas le secret GitHub.

## Données et calculs

- Chaque observation conserve son horodatage, le bookmaker, l'identifiant bookmaker, le marché, la sélection et la cote.
- Les snapshots multiples d'un même match ne gonflent pas l'échantillon : une seule cote, la dernière disponible avant le coup d'envoi, est retenue par match/bookmaker/marché/sélection.
- Le taux de réussite est calculé uniquement sur les matchs terminés avec résultat vérifié et avec la sélection cotée disponible.
- Le dénominateur (`sample_size`) est affiché pour éviter d'interpréter un pourcentage sans connaître le volume.
- Le rapport est descriptif : un taux observé n'est pas une probabilité prédictive calibrée et ne garantit aucun résultat futur.

## Limites à connaître

- API-Football indique que les cotes prématch sont généralement proposées de 1 à 14 jours avant les matchs, conservées sur une fenêtre historique de 7 jours et actualisées environ toutes les 3 heures. La disponibilité varie selon ligue, match, bookmaker et marché.
- La pagination de l'endpoint odds est de 10 rencontres par page. La V1 lit uniquement la première page pour maîtriser le quota ; les pages suivantes constituent une amélioration ultérieure.
- Le parseur reconnaît les libellés courants `Match Winner` / `1X2` et `Both Teams Score` / `BTTS`. Les premières réponses réelles doivent être contrôlées pour confirmer les libellés exacts et la présence des marchés.
- Les statuts finaux `FT`, `AET`, `PEN` sont reconnus. Les six compétitions ciblées sont des championnats réguliers ; si des matchs à élimination directe sont ajoutés, la règle du score réglementaire pour BTTS devra être définie séparément.
- GitHub Actions est un ordonnanceur best-effort et SQLite committé dans Git est un stockage de démarrage, pas une base transactionnelle de production. PostgreSQL/Supabase pourra être ajouté après validation de la collecte.
- Ne jamais mettre la clé API dans le code, un fichier versionné, un rapport ou un journal.

## État de validation

Les tests unitaires locaux vérifient les fonctions de calcul 1X2/BTTS, le parsing d'un exemple synthétique de réponse de cotes et la règle de vérification des scores définitifs. **Aucune collecte réelle n'est déclarée tant qu'une exécution avec le secret API n'a pas réussi.** Voir `AUDIT_STATUS.md` pour le détail des contrôles locaux et des limites restantes.
