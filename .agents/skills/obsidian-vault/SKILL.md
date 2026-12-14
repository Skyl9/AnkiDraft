---
name: obsidian-vault
description: Maintient les tickets et le Kanban du vault Obsidian AnkiDraft. Use when the user asks to create, qualify, move, close, archive, or audit an Obsidian ticket or the AnkiDraft Kanban.
---

# Suivi des tickets Obsidian — AnkiDraft

Ce skill maintient `ankidraft_obsidian/` comme suivi des idées et tickets. Les règles détaillées et les colonnes canoniques sont dans `references/regles-vault.md`.

## Règles de classement

- `Tickets/ticket-actif/` contient les tickets dont la mission reste à accomplir. Les idées brutes restent sur le Kanban jusqu'à leur qualification et n'ont pas de fiche ticket.
- `Tickets/Archives/` contient les tickets terminés ou abandonnés. La racine `Tickets/` ne contient aucun ticket Markdown.
- `/` sépare les dossiers dans les chemins et wikilinks. Elle est interdite dans le nom de fichier lui-même; `\` et `:` y sont aussi interdits.
- Toute documentation pérenne relève de `docs/` et Zensical. Obsidian sert au suivi de travail.
- `ankidraft_obsidian/` est un dépôt Git autonome. Ne jamais committer ni pousser sans autorisation explicite.

## Procédure

1. **Vérifier la racine du sous-dépôt** depuis AnkiDraft avec `git -C ankidraft_obsidian rev-parse --show-toplevel`. Lire le Kanban, la note concernée et ses prérequis; contrôler `git -C ankidraft_obsidian status --short` et son diff. Préserver les changements préexistants. Si ce chemin échoue, vérifier les instructions et l’arborescence du projet; ne pas réutiliser un ancien nom de dossier ni conclure à l’absence du vault avant cette vérification.
2. Choisir le statut selon la mission restante, les questions ouvertes et les prérequis. Pour plusieurs changements explicitement demandés, préparer un script ciblé avec une prévisualisation.
3. Modifier uniquement les lignes et notes visées. Préserver le bloc `kanban:settings`, l'ordre des autres cartes et les changements concurrents.
4. Après écriture, lancer `python3 .agents/skills/obsidian-vault/scripts/valider_vault.py`. Corriger les incohérences créées, puis restituer les contrôles et les exceptions historiques.
5. Pour une action unique, s'arrêter après ce contrôle. Pour un lot explicitement demandé, terminer le lot entier; ne pas enchaîner sur des tickets non concernés.

Une fiche active contient au minimum un titre, un statut, une priorité, un champ `Prérequis` et un lien vers le Kanban. Ajouter le contexte à mesure que le besoin se précise; les critères de fin deviennent obligatoires avant `ready-for-agent`. Difficulté, modules et fichiers cibles sont ajoutés quand ils sont connus et utiles.

Une idée brute reste une carte courte dans `Idées à qualifier`; sa fiche est créée quand elle devient un ticket. Avant `ready-for-agent`, vérifier que le besoin et les critères de fin sont clairs, que les choix bloquants sont tranchés, que les dépendances sont livrées et que les contrôles utiles sont indiqués. Vérifier les chemins et symboles de code quand le ticket porte sur du code. Ajouter les contraintes de projet qui s'appliquent au changement; un diff prêt à coller est facultatif.

Utiliser les statuts et exemples définis dans `references/regles-vault.md` et `docs/agents/triage-labels.md`. Exécuter le validateur avec `uv run python .agents/skills/obsidian-vault/scripts/valider_vault.py`.

## Vérification

Le validateur en lecture seule contrôle les liens, les doublons, la correspondance statut-colonne, l'emplacement des fichiers, les prérequis des tickets prêts pour agent et l'index complet des archives.

## ⛔ Ne PAS utiliser ce skill si...

- La tâche consiste à rédiger ou modifier une spécification ou documentation pérenne : utiliser `documentation-zensical` dans `docs/`.
- La tâche consiste à implémenter du code source sans rapport avec le suivi de projet : utiliser `implement` ou les compétences de dev spécifiques.
- La tâche consiste à auditer la conformité du code Python/Qt : utiliser `audit-qualite-code` ou `audit-ankidraft`.
