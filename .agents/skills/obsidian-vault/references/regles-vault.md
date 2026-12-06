# Règles du vault Obsidian

## Colonnes et statuts

| Colonne | Statut | Usage |
| --- | --- | --- |
| 📥 Idées à qualifier | `needs-triage` | Idée brute; carte courte sans fiche de ticket. |
| 🔎 Informations à préciser | `needs-info` | Une information ou décision manque. |
| 🎯 À spécifier | `ready-for-spec` | Besoin cadré, spécification détaillée à rédiger. |
| 🧩 À découper en tickets | `ready-for-tickets` | Spécification prête, tickets enfants à créer. |
| 🚀 Prêts pour agent | `ready-for-agent` | Ticket clair, exécutable et sans prérequis non livré. |
| ⛔ Bloqués par un prérequis | `blocked` | Un ticket identifié doit être terminé avant que celui-ci avance. |
| 🏃 En cours | `in-progress` | Travail commencé. |
| 🔍 À relire | `ready-for-review` | Travail réalisé, en attente de revue ou validation. |
| 👤 En attente d'action humaine | `ready-for-human` | Une décision ou action humaine est nécessaire. |
| ✅ Terminés | `done` | Mission livrée ou mission de découpage accomplie. |
| 🗑️ Abandonnés | `wontfix` | Travail abandonné, remplacé ou classé sans suite. |

`epic-split` n'est pas un statut. Quand un ticket global ou une spécification a produit ses tickets enfants, sa mission de cadrage est terminée : archiver la fiche parent en `done`, ajouter `#decoupage-tickets` et suivre les enfants séparément.

## Fiches et prérequis

- Une idée brute est une carte courte dans `Idées à qualifier`; créer sa fiche lorsqu'elle devient un ticket.
- Toute fiche active comporte au minimum `Statut`, `Priorité`, `Prérequis`, `Lien Tableau`, un contexte compréhensible et des critères de fin vérifiables. Ajouter difficulté, modules et fichiers cibles dès qu'ils sont connus et utiles.
- `needs-info` signifie qu'une question de cadrage reste ouverte. `blocked` signifie que le besoin est compris mais attend la livraison d'un ticket prérequis. Le champ `Prérequis` nomme les dépendances; indiquer `Aucun` s'il n'y en a pas.
- `ready-for-agent` exige un périmètre et des critères de fin clairs, aucun arbitrage ouvert et aucun prérequis non terminé. Pour une modification de code, ancrer les zones à toucher et donner le contrôle ciblé à exécuter. Ne demander un diff prêt à coller que s'il simplifie réellement le changement. Ajouter uniquement les contraintes de projet pertinentes au ticket.
- Le passage à `done` ou `wontfix` archive la fiche dans `Tickets/Archives/` et déplace sa carte dans la colonne terminale. Le passage d'une tâche parent à `done` après découpage porte le tag `#decoupage-tickets`.

## Liens, éditions et archives

- Dans un nom de fichier, remplacer `/`, `\` et `:` par des tirets. Les `/` de séparation de dossier sont autorisés dans les cibles de wikilinks, par exemple `[[Tickets/ticket-actif/Nom]]`.
- Chaque fiche de `ticket-actif/` apparaît une seule fois dans une colonne active. Chaque fiche archivée est reliée au registre `Archives - Tickets Terminés.md`.
- Le registre est exhaustif. Ajouter les nouveaux liens au début de la liste, juste sous son titre de registre; actualiser son compteur sans réécrire ni déplacer les anciennes entrées.
- Le Kanban conserve au plus 15 cartes dans `Terminés`, plus le lien vers le registre. Il reste sous 120 lignes. Déplacer les anciennes cartes au registre lorsque le plafond est atteint.
- Pour un lot demandé, le script de migration ne modifie que les lignes ciblées et affiche un aperçu avant écriture. Après écriture, lancer le validateur; il vérifie qu'aucun lien, statut, emplacement ou lien de dépendance n'est devenu incohérent.
- Avant toute modification, préserver les changements déjà présents dans le dépôt et le bloc `%% kanban:settings`.

## Fermeture des archives historiques

La présence dans `Tickets/Archives/` fait foi qu'une fiche n'est plus active. Lors d'une normalisation historique, choisir `wontfix` si la fiche indique explicitement un abandon, un remplacement ou un classement sans suite; sinon normaliser en `done`. Conserver les critères cochés ou non comme historique, sans les réinterpréter automatiquement comme une réouverture.
