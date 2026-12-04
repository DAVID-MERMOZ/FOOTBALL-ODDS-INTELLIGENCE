# Audit technique indépendant — Football Odds Intelligence

Dernière vérification : 2026-12-04 17:39 UTC

## Validation après remplacement de THE_ODDS_API_KEY

- Run GitHub Actions #53 : SUCCESS (run ID 47389294224).
- Le contrôle du secret non vide a réussi.
- The Odds API a répondu avec succès aux appels de découverte des sports, calendriers d'événements et synchronisation des scores.
- 7 appels API effectués ; en-têtes fournisseur observés : 500 crédits restants, 0 crédit consommé sur cette exécution.
- Aucun appel au endpoint de cotes d'un événement n'a été nécessaire pendant cette exécution, car aucun match n'était dans une fenêtre de capture. La validation d'une réponse de marché payante reste donc à confirmer lors d'une prochaine fenêtre J-1, H-5 ou H-1.
- Le run précédent #52 avait échoué au contrôle du secret ; le run #53, postérieur, confirme que le secret est désormais présent et accepté par les endpoints interrogés.

## Contrôles logiciels et archive

- 33 tests unitaires : OK.
- Collecte : 106 événements détectés, 0 fixture due, 0 capture nouvelle, 0 ligne de cote ajoutée.
- 0 marché incomplet et 0 avertissement.
- Synchronisation des scores : complète, aucune ligue en échec.
- SQLite integrity_check : ok.
- 118 rencontres archivées.
- 60 126 lignes de cotes archivées.
- 34 paires rencontre-phase avec les deux marchés 1X2 et BTTS.
- 0 rencontre avec les trois phases complètes à ce stade.
- 1 résultat final vérifié.
- 0 groupe de doublons.
- Archive SQLite conservée ; le fichier suivi reste data/football_odds.db.

## Architecture et garde-fous conservés

- Collecteur The Odds API v4, six ligues ciblées, région Europe.
- Trois phases indépendantes : J-1, H-5 et H-1.
- Une phase n'est complète que si 1X2 et BTTS sont tous deux archivés.
- Fenêtre H-1 élargie à 40–70 minutes avant le coup d'envoi.
- Horodatage de capture posé après réception de la réponse de cotes du fournisseur.
- Synchronisation des scores indépendante par ligue, avec checkpoint de trois jours par compétition.
- Publication de l'archive avec fetch/rebase et nouvelles tentatives en cas de push concurrent.
- Les tests hors ligne ne consomment aucun crédit API.
- Workflow planifié toutes les 15 minutes (UTC).

## Limites restantes — ne pas présenter comme terminé

- Le remplacement de la clé est confirmé pour les endpoints testés, mais une réponse réelle du endpoint de cotes événementielles doit encore être observée dans une fenêtre de capture.
- La validation réelle des trois phases exige que des mêmes rencontres accumulent J-1, H-5 et H-1.
- La couverture bookmaker et BTTS dépend de la disponibilité réellement renvoyée par The Odds API.
- Les résultats finaux doivent continuer à être rapprochés au fil des jours.
- L'export statistique reste bloqué volontairement jusqu'à plus de 20 jours de collecte réelle.
- Aucun taux de performance prédictive ni calibrage n'est revendiqué : les rapports futurs seront descriptifs et fondés sur les données observées.

## Exécution

Le workflow collector se déclenche toutes les 15 minutes (UTC). Éviter les déclenchements manuels inutiles : attendre la prochaine fenêtre de capture permet de valider l'endpoint de cotes sans gaspiller de crédits.
