# Audit technique indépendant — Football Odds Intelligence

Dernière vérification réelle : 2026-12-04 20:00 UTC  
Branche : `main`  
Dernier commit d'archive vérifié : `179222e`

## État opérationnel confirmé

Le workflow GitHub Actions `Football Odds Intelligence - Three Independent Snapshots` est actif toutes les 15 minutes (UTC). Le secret `THE_ODDS_API_KEY` est accepté et les six compétitions configurées sont résolues dans le dernier run vérifié.

### Dernière collecte avec nouvelles cotes — run #55
- Run ID : `47402435373` — SUCCESS.
- 106 rencontres détectées.
- 3 rencontres dans une fenêtre de capture.
- 3 captures sauvegardées.
- 213 lignes de cotes ajoutées.
- 0 marché incomplet et 0 avertissement.
- 494 crédits restants ; 6 crédits consommés sur le mois selon les en-têtes fournisseur.
- Le endpoint réel de cotes événementielles a donc été validé, pas seulement les endpoints gratuits.

### Passage planifié suivant — run #56
- Run ID : `47413997447` — SUCCESS.
- 105 rencontres détectées ; aucune rencontre nouvelle n'était dans une fenêtre de capture.
- 0 capture nouvelle, 0 ligne ajoutée, 23 phases déjà capturées.
- 0 marché incomplet, 0 avertissement.
- 7 appels API ; 494 crédits restants ; coût du dernier appel : 0.
- Ce passage sans capture est normal : aucune rencontre n'était due à 20:00 UTC.

## État réel de l'archive au run #56

- SQLite `integrity_check=ok`.
- 118 rencontres archivées.
- 60 339 observations de cotes.
- Répartition des rencontres par phase : J-1 = 28, H-5 = 5, H-1 = 4.
- Couverture des deux marchés au niveau rencontre/phase : J-1 = 28, H-5 = 5, H-1 = 4 ; soit 37 paires rencontre-phase complètes.
- 0 rencontre possède encore les trois phases complètes.
- Les observations des trois phases sont toutes antérieures au coup d'envoi : aucun enregistrement post-kickoff dans ces phases.
- Couverture BTTS nettement plus faible en volume que 1X2 : J-1 164 lignes BTTS contre 1 908 lignes 1X2 ; H-5 28 contre 324 ; H-1 22 contre 258. La présence des deux marchés est constatée par rencontre/phase, mais la profondeur bookmaker BTTS reste limitée.
- 1 résultat final vérifié à ce stade.
- 0 groupe de doublons.

## Composants vérifiés

- Collecte The Odds API v4 des marchés 1X2 et BTTS.
- Fenêtres indépendantes J-1 (18–30 h), H-5 (4 h 30–5 h 30), H-1 (40–70 min).
- Reprise d'une phase incomplète tant que sa fenêtre est ouverte.
- Archivage SQLite conservé et poussé sur GitHub.
- Synchronisation des scores par ligue avec checkpoint de trois jours.
- Audit d'intégrité, de couverture des marchés, du timing des captures et des doublons.
- 33 tests unitaires réussis dans les runs vérifiés.
- Export CSV descriptif protégé par un seuil de plus de 20 jours de collecte réelle.

## Travaux restant avant validation statistique

1. Accumuler une période de collecte supérieure à 20 jours ; l'archive avait environ 1,2 jour au run #56.
2. Accumuler un échantillon suffisant de rencontres terminées et de résultats vérifiés. Un seul résultat vérifié ne permet aucune conclusion de performance.
3. Améliorer la profondeur de BTTS et la couverture bookmaker, sans augmenter inutilement la consommation des crédits.
4. Obtenir des rencontres ayant les trois phases J-1, H-5 et H-1, puis mesurer le taux de complétude réel.
5. Générer les rapports descriptifs après ouverture du seuil, puis ajouter une évaluation chronologique des probabilités implicites du marché : Brier, log-loss et courbes de calibration par marché/compétition/bookmaker, avec taille d'échantillon affichée.
6. N'activer aucune revendication de modèle calibré ni recommandation de pari avant une validation hors échantillon suffisamment fournie.

## Garde-fous

- Aucune cote, aucun résultat et aucune probabilité ne doivent être inventés.
- Les résultats non vérifiés sont exclus des métriques.
- Les captures postérieures au coup d'envoi sont exclues des évaluations pré-match.
- Les taux observés et probabilités implicites du bookmaker ne sont pas des prédictions indépendantes du modèle.
- Les tests hors ligne ne consomment aucun crédit API.
- Éviter les exécutions manuelles du collecteur : le cron de 15 minutes suffit et protège le quota.

## Verdict

**COLLECTEUR OPÉRATIONNEL — VALIDATION STATISTIQUE EN ATTENTE.**

La collecte automatisée réelle, l'archivage, le contrôle d'intégrité et la publication GitHub fonctionnent. Le projet n'est pas encore un modèle prédictif calibré : l'historique de résultats vérifiés et la durée de collecte sont insuffisants. La suite doit prioriser la qualité et l'accumulation de données, puis le backtesting chronologique.


## Changement de périmètre bookmaker — 2026-12-05

- Décision : isoler Betclic pour toutes les nouvelles captures du scheduler J-1/H-5/H-1.
- Clé The Odds API configurée par défaut : betclic_fr (Betclic France), répertoriée par le fournisseur dans EU/FR.
- Paramètre d'appel : bookmakers=betclic_fr ; un filtre local empêche l'insertion d'un bookmaker non autorisé même si une réponse contient des extras.
- Les prochaines exécutions afficheront bookmaker_filter et bookmakers_seen. Seule une réponse réelle comportant la clé betclic_fr prouvera la couverture effective.
- Les observations historiques sont conservées : elles peuvent contenir plusieurs bookmakers. Les nouvelles lignes sont filtrées à Betclic; les analyses dédiées doivent isoler Betclic des anciennes observations multi-bookmakers.
- Tests hors ligne ajoutés pour le filtre strict et le refus d'une configuration vide. Aucune requête API manuelle n'est lancée afin de préserver les crédits.
- État : CODE CONFIGURÉ — COUVERTURE RÉELLE BETCLIC EN ATTENTE DU PROCHAIN RUN PLANIFIÉ.


## Correctifs de qualité de données — 2026-12-06 (branche de correction)

Les défauts suivants ont été corrigés dans une branche dédiée, sans altérer l'historique SQLite existant :

- Ajout des colonnes nullable `bookmaker_key` et `source_provider` à `odds_snapshots`, avec migration additive et index. Les anciennes lignes restent présentes et non classifiées ; aucune attribution rétroactive arbitraire de Betclic.
- Les nouvelles lignes issues de The Odds API conservent la clé canonique du bookmaker et le fournisseur.
- La complétude d'une capture est maintenant définie par les cinq issues requises, au même bookmaker : 1X2 = 1/X/2 et BTTS = YES/NO. Deux noms de marchés seuls ne suffisent plus.
- L'audit distingue le volume global historique du sous-ensemble Betclic identifié canoniquement et mesure la complétude sur un même timestamp de capture.
- Les statistiques descriptives sont isolées sur `bookmaker_key=betclic_fr` et `source_provider=the_odds_api`, imposent plus de 20 jours et au moins 30 résultats Betclic vérifiés, ainsi que des snapshots complets et des timestamps source non périmés (24 h maximum). Sinon : `INSUFFICIENT_SAMPLE`.
- La synchronisation des scores utilise désormais un backoff par ligue lorsque des scores terminés sont incomplets ou que l'API échoue ; l'état global ne peut plus annoncer COMPLETED si des résultats manquent.

### Limites qui restent ouvertes

- Les lignes historiques multi-bookmakers ne peuvent pas être réattribuées à Betclic sans preuve de leur clé bookmaker. Elles restent volontairement exclues des statistiques Betclic.
- La cadence GitHub Actions reste susceptible de retard ou de suppression par GitHub. Aucun ordonnanceur externe n'a été configuré : cela nécessite un service/secret externe et ne doit pas être prétendu actif.
- Le code reste un collecteur et un moteur de statistiques descriptives, pas un modèle prédictif calibré. Brier, log-loss, calibration, CLV et validation chronologique ne sont pas encore implémentés/validés.
- Les modifications sont en cours de revue et doivent passer les tests CI avant fusion. Aucun nouveau run de collecte payant n'a été déclenché manuellement.

## Vérification post-correctifs — 2026-12-06 05:26 UTC (run collecteur #94)

Cette section remplace les chiffres antérieurs lorsqu'ils sont contradictoires.

- Commit de code audité : `aa2e9438afc20bfc51dfa72a8436b6c4ae58d271`.
- Commit de données publié après collecte : `306538f01936e7f246345354c643a8a3f88d86eb`.
- Run GitHub Actions : `47613062226`, job `collect` terminé avec succès au niveau du workflow.
- Tests hors ligne : **38 tests réussis**.
- Le filtre effectif a bien retourné `betclic_fr` / « Betclic (FR) ».
- Collecte : 82 rencontres examinées, 1 rencontre dans une fenêtre H-5, 3 lignes ajoutées. La capture est restée partielle et le scheduler l'a signalée comme telle.
- Audit SQLite après collecte : `integrity_check=ok`; 118 rencontres au total ; 61 344 lignes toutes sources ; **3 lignes Betclic identifiées** ; 61 341 lignes historiques non classifiées préservées.
- Lignes Betclic par phase : H-5 = 3 ; J-1 = 0 ; H-1 = 0.
- Rencontres avec les cinq issues simultanément au même timestamp Betclic : **0 en J-1, 0 en H-5, 0 en H-1**.
- Rencontres avec les trois phases complètes : **0**.
- Résultats finaux vérifiés disposant d'un historique Betclic identifié : **0**.
- Groupes de doublons Betclic détectés : 0.
- Quota indiqué par le fournisseur dans ce run : 186 crédits restants, 314 utilisés ce mois ; dernier appel facturé 2 crédits.
- L'étape d'export a correctement refusé de produire des statistiques : ancienneté Betclic 0,0 jour et 0 résultat vérifié, sous les seuils (>20 jours et >=30 résultats).

### Interprétation opérationnelle

Les 61 344 lignes ne représentent pas 61 344 cotes Betclic : seules 3 lignes ont une identité Betclic prouvée après migration. Les 61 341 lignes historiques restent volontairement non attribuées. Il n'existe donc encore **aucune rencontre Betclic avec les cinq issues complètes**, et aucun échantillon exploitable pour des statistiques ou un calibrage.

Le run est techniquement réussi (tests, collecte, audit, publication), mais le résultat métier de collecte est **PARTIAL** : une capture H-5 n'a ramené que trois issues. Le workflow GitHub affiche néanmoins SUCCESS car le script signale une collecte partielle dans son rapport sans faire échouer le job. Cette différence entre succès technique et complétude métier doit rester visible dans les rapports.

Aucune nouvelle collecte manuelle n'a été déclenchée pour préserver le quota. Le cron de 15 minutes reste le mécanisme de collecte ; les prochains runs doivent augmenter la couverture réelle avant toute analyse statistique.

## Correctif supplémentaire du moteur statistique — 2026-12-06 05:34 UTC

Un audit du SQL de `stats_engine.py` a révélé un défaut subtil : les cinq issues pouvaient être considérées comme exploitables alors que 1X2 et BTTS provenaient de timestamps différents, voire de phases différentes. Le moteur pouvait donc mélanger des captures qui ne formaient pas une photographie unique du marché.

Correction publiée sur `main` :
- Le seuil des résultats vérifiés exige désormais une capture complète contenant les cinq issues au même timestamp et dans la même phase Betclic.
- La sélection des observations statistiques ne conserve que les captures complètes réunissant 1/X/2 et YES/NO au même timestamp, pour le même bookmaker et la même phase.
- Les anciennes lignes ne sont ni supprimées ni réattribuées.
- Vérification SQL sur une base SQLite synthétique : une capture complète unique est acceptée (5 issues) ; la logique est scindée par phase et timestamp.

Validation GitHub sur le HEAD `53d6276c2c5d034b0a59df62a773b7c38e62f8da` :
- Workflow `Validate football odds data integrity` run `47613673761` : SUCCESS.
- Workflow `Football Odds Intelligence - Tests` run `47613673760` : SUCCESS.
- Les tests sont hors ligne et ne consomment pas de crédits The Odds API.

Cette correction améliore la fiabilité du futur échantillon statistique ; elle ne change pas le constat de couverture réel du run #94 : 3 lignes Betclic, zéro capture complète. Le moteur reste en attente de données suffisantes.


## Diagnostic API et récupération ciblée des marchés — 2026-12-06

Le run #98 (ID `47614625122`) a révélé la cause précise de la capture partielle :
- Rencontre : Erzurum BB – Kocaelispor, Süper Lig, fenêtre H-5.
- Bookmaker retourné : `betclic_fr`.
- Réponse combinée : marché `h2h` uniquement.
- Issues 1X2 : 1, X, 2 présentes.
- Marché BTTS : absent ; YES et NO manquants.
- 183 crédits restants après ce run.

Un mécanisme de récupération ciblée est maintenant ajouté : si un marché manque, le collecteur demande uniquement ce marché supplémentaire, fusionne la réponse uniquement avec le même bookmaker Betclic et applique un délai minimal de 30 minutes par rencontre/phase. Les deux réponses sont enregistrées comme un seul lot de capture logique. Ce mécanisme doit être confirmé par un run réel avant de conclure à une amélioration de couverture.


## Résultat du test de récupération BTTS et protection du quota — 2026-12-06

Le run #100 (ID `47614905192`) a bien exécuté la récupération ciblée de `btts`, mais l'API n'a retourné aucun marché complémentaire pour Erzurum BB – Kocaelispor. Le run #101 (ID `47614917253`) a respecté le délai anti-répétition et n'a pas relancé cette récupération. Les cinq issues restent donc incomplètes pour cette rencontre. Le quota observé après ces passages était de 181 crédits restants.

Le comportement est cohérent avec la documentation The Odds API : les marchés additionnels comme BTTS ne sont disponibles que pour une sélection de bookmakers et de sports, et le endpoint événementiel ne renvoie que les marchés effectivement disponibles. Une absence de BTTS dans la réponse ne doit donc jamais être compensée par une cote d'un autre bookmaker.

Un second garde-fou limite désormais les nouvelles captures partielles :
- J-1 : nouvelle tentative au plus tôt après 6 heures.
- H-5 et H-1 : nouvelle tentative au plus tôt après 30 minutes.
- Une capture complète arrête immédiatement les tentatives pour cette phase.
Ce réglage protège le quota tout en conservant une nouvelle tentative dans les fenêtres courtes.


## Résultats terminés : deuxième source d'archive, avec garde-fou anti-retard — 2026-12-06

Une source publique complémentaire a été sélectionnée pour le **backfill historique seulement** : `oladeeayo/open-matchday`. Elle publie des CSV pour les six compétitions ciblées et indique la date de génération, la date du dernier résultat par ligue et la source de chaque ligne. Son actualisation est quotidienne, pas en direct.

Règles d'intégration :
- Les résultats de moins de 48 heures sont exclus de cette source ; ils restent du ressort de The Odds API Scores, qui couvre une fenêtre glissante de trois jours et met à jour les scores en direct.
- Le build externe doit dater de moins de 36 heures et chaque ligue doit avoir un dernier résultat récent et aucune erreur signalée.
- L'appariement exige les équipes et la date, avec seuils de similarité et rejet des cas ambigus.
- Un résultat importé depuis open-matchday est marqué **provisoire**, avec son fournisseur, l'heure de génération et la source de ligne ; il n'obtient jamais `result_verified_at` et n'entre donc pas dans les métriques du modèle.
- Si un score existe déjà, la source sert uniquement à le confirmer ou à signaler un conflit ; aucune valeur existante n'est écrasée.
- Le flux est vérifié au maximum toutes les six heures et ne télécharge les CSV qu'à la publication d'un nouveau build.

Cette source n'est pas utilisée pour les résultats du jour ni pour les évaluations pré-match : elle sert à récupérer des scores anciens sans les faire passer pour des résultats vérifiés.


### Ajustement du rapprochement résultats — 2026-12-06

Le premier passage du backfill a téléchargé les six fichiers mais n'a apparié aucun match : le filtre utilisait le libellé de ligue affiché, qui varie selon les fournisseurs. Aucun score n'a été importé ni modifié. Le rapprochement est corrigé pour utiliser la clé sport canonique `provider_sport_key` de The Odds API, puis les noms d'équipes normalisés avec quelques alias explicites et un rejet des correspondances ambiguës. Le test réel de couverture sera le prochain run ; aucun résultat n'est comptabilisé avant cette vérification.


## Récupération ponctuelle des 34 résultats existants — plan d'exécution

Le dernier audit montre 34 rencontres terminées avec un score et un horodatage de vérification, mais sans attribution historique de source (`UNSPECIFIED`). Les lignes sont conservées, mais leur provenance ancienne ne peut pas être reconstruite avec certitude.

Pour les réattribuer proprement, une seule synchronisation forcée de l'endpoint Scores The Odds API est programmée sur le run collecteur #114. Elle contournera le checkpoint normal de trois jours une seule fois, puis rétablira un checkpoint de trois jours. Coût maximal attendu : 12 crédits pour six ligues ; aucun autre run ne sera forcé. Les résultats ne seront réattribués que si l'identifiant événement du fournisseur correspond à une fixture archivée. Le rapport indiquera le nombre réellement mis à jour et les événements non appariés.


## Résultats de la synchronisation forcée — run collecteur #114, 2026-12-06 05:59 UTC

La synchronisation ponctuelle a réussi :
- `force_score_sync=true` uniquement pour le run #114.
- 6 ligues interrogées ; état `COMPLETED`.
- 116 événements reçus par les endpoints Scores.
- 34 événements terminés avec score valide.
- **34 résultats enregistrés/actualisés** dans les fixtures archivées.
- **0 événement terminé sans score valide**.
- **0 événement non apparié** à une fixture archivée.
- Les 34 résultats sont maintenant attribués à `the_odds_api` avec `result_source_updated_at` et `result_verified_at`.
- Le rapport d'audit confirme `verified_final_results_by_source = {"the_odds_api": 34}`.
- Les tests hors ligne et la validation de données du même commit sont SUCCESS.
- Coût observé : 12 crédits ; solde restant **169** (331 utilisés ce mois).

Le checkpoint normal de trois jours a été rétabli après cette exécution. La variable de forçage ponctuel a été retirée du workflow : les exécutions suivantes ne forceront pas une nouvelle synchronisation.

### État des cotes Betclic après cette récupération

- 18 lignes Betclic identifiées au total, toutes en H-5.
- Elles couvrent toujours uniquement 1X2 (1/X/2) pour la rencontre détectée.
- BTTS (YES/NO) n'a pas été fourni par The Odds API, même après une requête ciblée.
- Captures complètes des cinq issues : 0.
- Rencontres avec les trois phases complètes : 0.
- Le moteur statistique reste correctement en `INSUFFICIENT_SAMPLE`.


## Test d'une source directe Betclic — run collecteur #116

La réponse The Odds API ne fournit pas BTTS pour l'événement testé. Une sonde ponctuelle, en lecture seule, est donc ajoutée pour vérifier le backend public Betclic lui-même (`offering.begmedia.com`) via le client open source `TapsHTS/betclic-api`, épinglé sur le commit `5989c093`.

La sonde ne place aucun pari. Elle recherche uniquement Erzurum BB – Kocaelispor, lit les marchés 1X2 et buts/BTTS, puis publie un rapport JSON. Si l'accès est bloqué, si le match est introuvable ou si BTTS n'est pas retourné, la collecte principale continue sans modifier les données. L'intégration permanente ne sera faite qu'après preuve d'accès et validation des sélections.


### Correction du probe Betclic — run #116

Le client `betclic-api` a été installé correctement depuis son commit épinglé, mais la sonde n'a pas démarré : `MARKET_CODES` n'est pas exporté à la racine du paquet. L'import est corrigé vers `betclic_api.client` et une nouvelle exécution ponctuelle est programmée sur le run #117. Aucun résultat de marché n'a encore été obtenu par cette source ; aucune intégration permanente n'est autorisée avant le test réussi.


### Résultat du premier accès Betclic direct — run #117

Le package officiel du probe (commit épinglé) s'est installé correctement. L'endpoint public a répondu aux recherches sans erreur réseau : 9 résultats de recherche ont été retournés. Toutefois, aucun résultat n'a été reconnu comme Erzurum BB – Kocaelispor, et le rapport ne contenait donc pas de détail de marché.

Le diagnostic est élargi au run #118 : il conservera les noms des événements retournés, acceptera les variantes de noms d'équipes et, si le match cible n'est pas proposé, testera un autre événement présent dans l'une des six compétitions suivies. Aucun prix ne sera stocké avant que les marchés et sélections soient validés.

## Couverture Betclic confirmée — run collecteur #132, 2026-12-06 06:13 UTC

Le run `47616779712` a fourni une première progression mesurable de la collecte directe :
- 82 événements consultés sur les six ligues ; aucune capture The Odds API n'était due dans les fenêtres au moment du passage.
- Le collecteur direct Betclic a examiné 80 fixtures et trouvé 2 captures H-5 déjà complètes ; une capture supplémentaire a été complétée lors du run précédent.
- Audit après collecte : `integrity_check=ok`, 118 fixtures, 61 372 lignes toutes sources.
- 31 lignes sont identifiées Betclic : 21 issues de The Odds API et 10 de l'API publique Betclic.
- Les 61 341 lignes historiques non classifiées restent préservées et ne sont pas attribuées à Betclic.
- **2 rencontres-phase possèdent maintenant les cinq issues** (1/X/2 + YES/NO) dans la même capture H-5, source `betclic_public_api`.
- J-1 : 0 ; H-5 : 2 ; H-1 : 0 ; trois phases complètes pour une même rencontre : 0.
- Résultats finaux vérifiés avec capture Betclic complète : 0. Les 34 résultats déjà vérifiés proviennent de The Odds API mais ne correspondent pas encore à des captures Betclic complètes.
- Backfill Open Matchday : `CHECK_COOLDOWN`, aucun résultat supplémentaire importé.
- Quota The Odds API : 168 crédits restants ; 7 appels de collecte, dernier appel facturé 0 crédit.

### Migration de provenance des horodatages — PR #2

La PR #2 a été fusionnée dans `main` (commit `9d15508390126fc89182456972a4a869dbce8bf3`).
Elle remplit `source_timestamp_kind` uniquement lorsque `source_provider` était déjà explicite :
- `the_odds_api` → `provider_updated_at` ;
- `betclic_public_api` → `observed_at` ;
- lignes sans fournisseur explicite : laissées inchangées, sans attribution inventée.

Validation :
- test de migration dédié réussi ; il vérifie aussi que les lignes non classifiées restent non classifiées ;
- 55 tests hors ligne réussis sur le workflow post-merge ;
- workflow de validation de l'intégrité et compilation : SUCCESS ;
- run collecteur post-migration `47617069178` : SUCCESS, aucun nouveau snapshot nécessaire car les deux captures H-5 étaient déjà complètes ;
- l'audit post-migration confirme 10 lignes `observed_at` et 21 lignes `provider_updated_at`.

### État opérationnel

La couverture est passée de zéro à **deux captures complètes H-5**, mais la collecte ne couvre toujours pas J-1 et H-1. Le modèle reste en `INSUFFICIENT_SAMPLE` : il n'a ni 20 jours d'historique Betclic ni 30 résultats vérifiés liés à des captures Betclic complètes. Ne pas produire de statistiques prédictives ou de calibrage à ce stade.

## Fiabilité des statuts du collecteur direct — PR #3

PR #3 fusionnée dans `main` (commit `d2a8071cc77c263b8390cddaeaa208922d3924b3`).

Correction :
- Si toutes les fixtures dues possèdent déjà les cinq issues complètes, le collecteur affiche désormais `ALREADY_COMPLETE` au lieu de `NO_COMPLETE_CAPTURE`.
- Les tentatives temporairement différées sont distinguées sous `RETRY_DEFERRED`.
- Les marchés partiels, erreurs et matchs introuvables restent `PARTIAL`.
- Les tests couvrent ces états pour éviter les faux diagnostics.

Validation PR #3 :
- 60 tests hors ligne réussis.
- Workflow de compilation et intégrité : SUCCESS.
- Aucun appel de fournisseur ni crédit de cotes consommé par ces tests.

Le collecteur post-fusion `47617263280` a été lancé automatiquement par GitHub Actions ; son résultat final doit être consulté avant de déclarer cette exécution terminée. Le dernier audit de données confirmé reste celui du run #132 : 2 captures complètes H-5, 0 J-1, 0 H-1.

### Vérification post-fusion du statut collecteur — run #? (6 décembre 2026, 06:19 UTC)

Le collecteur post-PR #3 `47617263280` s'est terminé avec SUCCESS :
- Les 2 fixtures H-5 dues étaient déjà complètes ; 0 nouvel appel de marché Betclic, 0 ligne ajoutée.
- Le rapport direct affiche correctement `ALREADY_COMPLETE` (au lieu de l'ancien faux statut `NO_COMPLETE_CAPTURE`).
- Audit confirmé inchangé : 31 lignes Betclic, 2 captures complètes H-5, 0 J-1, 0 H-1, 0 rencontre complète sur les trois phases.
- Provenance des timestamps : 10 `observed_at` et 21 `provider_updated_at`.
- Intégrité SQLite : `ok` ; doublons Betclic : 0.
- 168 crédits The Odds API restants ; 7 appels, dernier coût 0.
- Backfill historique toujours en `CHECK_COOLDOWN`, sans résultat importé durant ce run.
- Tests, audit, export protégé et publication des rapports : étapes terminées avec succès.

Le succès de ce run confirme que les deux captures complètes restent archivées et que le collecteur ne les duplique pas. La collecte de J-1 et H-1 doit encore se produire dans leurs fenêtres respectives ; aucun résultat Betclic complet n'est encore disponible pour le backtesting.


## Audit opérationnel actualisé — 2026-12-07 12:39 UTC

Run GitHub Actions : [47822233888](https://github.com/DAVID-MERMOZ/FOOTBALL-ODDS-INTELLIGENCE/actions/runs/47822233888), job `collect`, terminé SUCCESS. Les étapes de collecte, backfill, audit, export protégé et publication de l'archive ont toutes abouti. Le succès du workflow ne signifie pas que chaque fixture est complète : les statuts métier sont détaillés ci-dessous.

### Collecte directe Betclic

- Fournisseur : `betclic_public_api`; bookmaker : `betclic_fr`; mode lecture seule.
- 53 fixtures examinées, 3 dues, 2 événements retrouvés.
- 1 capture complète, 1 capture partielle, 1 match introuvable.
- 7 lignes sauvegardées : 5 pour Venezia–Sassuolo (H-5, capture complète) et 2 pour Kasimpasa–Goztepe (H-5, BTTS seulement, capture partielle).
- Viborg FF–SonderjyskE n'a pas été retrouvé sur Betclic.
- 0 erreur technique du collecteur.

### Archive SQLite après le run

- `integrity_check=ok` ; 118 fixtures.
- 61 687 lignes toutes sources, dont 346 lignes Betclic identifiées et 61 341 lignes historiques non classifiées préservées.
- Lignes Betclic par source : 205 `betclic_public_api`, 141 `the_odds_api`.
- Lignes Betclic par phase : J-1 72, H-5 187, H-1 87.
- Captures complètes fixture/phase (mêmes 5 sélections, même bookmaker, source, phase et timestamp) : J-1 2 ; H-5 14 ; H-1 9 ; total 25.
- 0 fixture avec les trois phases complètes ; 0 résultat final vérifié associé à une capture Betclic complète.
- 34 résultats finaux vérifiés par The Odds API ; ils ne sont pas encore liés à une capture Betclic complète.
- 5 rapprochements de contrôle marqués MATCHED ; 0 groupe de doublons Betclic.

### Résultats historiques et limites

Le backfill `open-matchday` était en `CHECK_COOLDOWN` : aucun nouveau résultat provisoire ni rapprochement n'a été traité lors de ce run. Ce statut signifie que la vérification périodique n'était pas encore due ; il ne prouve pas que l'archive externe est vide ou que la récupération est terminée.

L'export statistique a correctement refusé de produire des métriques : ancienneté de collecte Betclic 1,3 jour (seuil >20 jours) et 0 résultat Betclic vérifié (minimum 30). Le moteur reste donc en `INSUFFICIENT_SAMPLE`. Aucun Brier, log-loss, calibration ou CLV ne peut être revendiqué.

### Quota et prochaine priorité

La collecte The Odds API a effectué 11 appels ; le rapport du fournisseur indique 128 crédits restants et 372 utilisés ce mois. Une capture H-5 Kasimpasa–Goztepe est restée partielle côté The Odds API car les marchés cumulés étaient insuffisants ; le prochain passage planifié pourra réessayer selon les garde-fous existants. Ne pas forcer de collecte manuelle payante.

Priorités : (1) laisser le cron compléter les fenêtres J-1/H-5/H-1 sans dupliquer les captures ; (2) diagnostiquer au prochain passage éligible pourquoi le backfill Open Matchday reste sans résultats importés ; (3) suivre les 34 résultats The Odds API et les futures captures complètes Betclic sans mélanger les sources ; (4) n'ouvrir les statistiques qu'après les seuils réels. Les données historiques non classifiées ne doivent pas être réattribuées sans preuve.

**Verdict actualisé : COLLECTE AUTOMATISÉE ACTIVE, COUVERTURE BETCLIC EN PROGRESSION, BACKFILL HISTORIQUE NON TERMINÉ, VALIDATION STATISTIQUE BLOQUÉE PAR INSUFFISANCE D'ÉCHANTILLON.**


## Correctif parser Betclic 1X2 — 2026-12-07 13:42 UTC

Analyse du diagnostic réel du run #163 (ID `47812370280`) : pour Kasimpasa–Goztepe, le flux Betclic listait bien le marché `Résultat du match (t. rég)`, mais le parseur n'avait retenu que le marché BTTS et n'avait sauvegardé que 2 sélections. Le diagnostic historique ne contenait pas les libellés des sélections, donc la cause exacte n'était pas prouvable ; l'une des causes plausibles était un format de sélections `1/N/2` non reconnu.

Correctif livré et fusionné après tests :
- PR #4 fusionnée dans `main` : https://github.com/DAVID-MERMOZ/FOOTBALL-ODDS-INTELLIGENCE/pull/4
- Commit de merge : `68af2c02ce9ebe556c3aa0609672120be66431cd`.
- Le parseur reconnaît maintenant les libellés compacts `1`, `N`, `2`, ainsi que `Domicile`, `Extérieur`, `Home`, `Away`, en conservant les contrôles de cote, de doublon, de trois issues et de marché suspendu.
- Le diagnostic expose maintenant le nombre de sélections et les libellés des marchés 1X2, pour identifier la cause d'un rejet si le problème persiste.
- Test de régression dédié aux libellés `1/N/2` ajouté.
- CI hors ligne : les trois checks observés sur le commit de tête ont terminé SUCCESS. Aucun crédit The Odds API n'a été consommé par ces tests.
- Aucune base SQLite, archive de données ni cadence de workflow n'a été modifiée.

Le correctif est déployé dans le code de `main`, mais son efficacité sur un flux Betclic réel reste à confirmer par une prochaine collecte planifiée. Ne pas annoncer la capture 1X2 réparée avant d'observer un nouveau diagnostic complet.

## Clarification du backfill historique — 2026-12-07

L'audit du code montre que `result_backfill.py` ne crée pas de nouvelles fixtures historiques : il télécharge les résultats Open Matchday puis cherche une correspondance parmi les fixtures déjà présentes dans la base. Il peut donc compléter ou recouper les scores de rencontres déjà archivées, mais ne peut pas augmenter à lui seul le nombre de rencontres historiques qui possèdent des cotes pré-match. Cette limite est structurelle et explique pourquoi une source de résultats historique ne suffit pas à créer un jeu de données de backtesting Betclic.

Le statut `CHECK_COOLDOWN` constaté au run #164 signifie seulement que le contrôle de cette source avait déjà été effectué dans les six heures précédentes. Le build public observé pendant l'audit indiquait `generated_utc=2026-12-07T07:11:58Z`, avec 140 résultats Premier League, 150 La Liga, 108 Bundesliga, 138 Serie A et 117 Ligue 1, et les métadonnées des six compétitions sans erreur bloquante. Cela confirme que le dépôt source publie des résultats historiques, mais ne prouve pas qu'ils correspondent aux 118 fixtures déjà stockées.

Conséquence pour la suite : garder ce backfill comme mécanisme de cross-check des fixtures existantes ; pour augmenter le volume de backtesting, il faudra une source historique de cotes pré-match avec identité bookmaker Betclic et timestamps de capture vérifiables. Des résultats seuls ne peuvent pas reconstituer des cotes J-1/H-5/H-1.

**Statut du correctif : FUSIONNÉ ET TESTÉ ; VALIDATION EN PRODUCTION EN ATTENTE DU PROCHAIN FLUX RÉEL.**


## Premier run après fusion du correctif — 2026-12-07 13:41 UTC

Run #165 : `47833221277`, commit de code audité `68af2c02ce9ebe556c3aa0609672120be66431cd`, workflow SUCCESS.

- Tests hors ligne, collecte, audit, publication des diagnostics et archivage terminés sans erreur technique.
- The Odds API : 7 appels, 128 crédits restants, 372 crédits utilisés ce mois, 0 capture enregistrée dans ce passage. Le quota restant est inchangé par rapport au précédent audit.
- Collecteur direct Betclic : 53 fixtures vérifiées, 1 fixture due, match Viborg FF–SonderjyskE introuvable sur Betclic ; 0 capture complète ou partielle, 0 ligne ajoutée. Le parseur corrigé n'a donc pas reçu de nouveau match à analyser : son comportement sur des libellés réels `1/N/2` reste non confirmé en production.
- Backfill : `NO_NEW_BUILD`, build déjà traité `2026-12-07T07:11:58Z`, aucune nouvelle donnée provisoire.
- Archive : 118 fixtures ; 61 687 lignes totales ; 346 lignes Betclic identifiées ; 61 341 anciennes lignes non classifiées conservées ; 25 captures fixture/phase complètes (J-1 2, H-5 14, H-1 9) ; 0 fixture avec les trois phases ; 0 résultat final vérifié lié à une capture Betclic complète ; 34 résultats vérifiés The Odds API ; doublons Betclic 0 ; intégrité SQLite OK.

Interprétation : le code correctif est en place et les tests passent, mais le run post-fusion n'a pas validé le parseur en conditions réelles car le match dû n'a pas été trouvé. La collecte The Odds API n'a pas augmenté la couverture au cours de ce passage. Garder le prochain contrôle sur une rencontre Betclic effectivement retrouvée, puis vérifier dans `market_selection_diagnostics` les libellés et la complétude des cinq issues avant de conclure.
