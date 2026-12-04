# Audit technique indépendant — Football Odds Intelligence

Dernière vérification : 2026-12-04

## Corrections et contrôles appliqués

- Collecteur actif : The Odds API v4, six ligues ciblées, région Europe.
- Trois phases indépendantes : J-1, H-5 et H-1.
- Les phases restent indépendantes et ne sont déclarées complètes qu'avec les marchés 1X2 et BTTS.
- Fenêtre H-1 élargie à 40–70 minutes avant le coup d'envoi afin de mieux tolérer les retards du déclenchement GitHub Actions toutes les 15 minutes.
- Horodatage de capture posé après réception de la réponse de cotes du fournisseur.
- Synchronisation des scores indépendante par ligue, avec checkpoint de trois jours par compétition.
- Publication de l'archive : nouvelle tentative avec fetch/rebase en cas de push concurrent.
- Comparaisons temporelles SQLite normalisées avec datetime() pour éviter les comparaisons lexicales entre formats ISO.

## Dernière validation GitHub Actions

Run collector : 47289171393 — SUCCESS  
Commit testé : 8e1398136b9e84f83e934fd7801a494cf17250dc

- 32 tests unitaires : OK.
- Collecteur The Odds API : SUCCESS.
- Six synchronisations de scores tentées, aucune ligue en échec.
- Audit SQLite : integrity_check = ok.
- 118 rencontres dans l'archive.
- 57 965 lignes de cotes.
- 1 résultat final vérifié.
- 0 groupe de doublons.
- 4 rencontres avec J-1 complet (1X2 + BTTS).
- Aucune rencontre avec les trois phases complètes à ce stade.
- H-5 et H-1 : captures réelles encore à accumuler.
- Export statistique bloqué volontairement jusqu'à plus de 20 jours de collecte.

## Quota API observé après cette exécution

- Crédits restants : 69.
- Crédits consommés ce mois : 431.
- Dernière synchronisation de scores : six ligues contrôlées avec succès.

## Limites restantes — ne pas présenter comme terminé

- La validation réelle des trois phases exige que des mêmes rencontres accumulent J-1, H-5 et H-1.
- La couverture bookmaker et BTTS dépend de la disponibilité réellement renvoyée par The Odds API.
- Les résultats finaux doivent continuer à être rapprochés au fil des jours.
- Les statistiques ne seront exportables qu'après plus de 20 jours de collecte réelle et avec des résultats vérifiés suffisants.
- Aucun taux de performance prédictive ni calibrage n'est revendiqué : les rapports futurs sont descriptifs et fondés sur les données observées.

## Exécution

Le workflow collector se déclenche toutes les 15 minutes (UTC). Les contrôles unitaires sont hors ligne et ne consomment aucun crédit API. Éviter les déclenchements manuels du collecteur sauf nécessité réelle.
