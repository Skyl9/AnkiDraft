# Triage Labels & Cycle de Vie des Tickets Obsidian

Les skills et agents d'AnkiForge s'articulent autour d'une machine à états de triage canonique. Ce document définit la correspondance entre les rôles de triage et la structure formelle des tickets dans le traqueur **Obsidian** (`ankiforge_obsidian/Tickets/` et `ankiforge_obsidian/Avancement du projet.md`).

Le traqueur n'utilise pas de labels natifs d'une forge distante (GitHub/GitLab) : l'état est matérialisé par l'en-tête `**Statut :**` de chaque fiche ticket et sa position dans le Kanban `Avancement du projet.md`. Les idées brutes restent des cartes du Kanban sans fiche ticket.

---

## 1. Les 11 Rôles de Triage Canoniques

| Rôle technique (`triage-role`) | Valeur d'en-tête recommandée (`Statut :`) | Colonne Kanban associée | Description & Usage |
| :--- | :--- | :--- | :--- |
| `needs-triage` | `📥 Idée à qualifier · needs-triage` | `## 📥 Idées à qualifier (needs-triage)` | Idée brute. Carte courte sans fiche de ticket jusqu'à sa qualification. |
| `needs-info` | `🔎 Informations à préciser · needs-info` | `## 🔎 Informations à préciser (needs-info)` | Une information, reproduction ou décision manque. |
| `ready-for-spec` | `🎯 À spécifier · ready-for-spec` | `## 🎯 À spécifier (ready-for-spec)` | Besoin cadré, spécification détaillée à rédiger. |
| `ready-for-tickets` | `🧩 À découper en tickets · ready-for-tickets` | `## 🧩 À découper en tickets (ready-for-tickets)` | Spécification prête; tickets enfants à créer. Après leur création, la mission de découpage du parent est terminée : le parent passe en `done` avec `#decoupage-tickets`. |
| `ready-for-agent` | `🚀 Prêt pour agent · ready-for-agent` | `## 🚀 Prêts pour agent (ready-for-agent)` | Ticket clair, critères de fin vérifiables, arbitrages résolus et aucun prérequis non livré. |
| `blocked` | `⛔ Bloqué par un prérequis · blocked` | `## ⛔ Bloqués par un prérequis (blocked)` | Besoin compris, mais un ticket prérequis doit être terminé avant que celui-ci avance. |
| `in-progress` | `🏃 En cours · in-progress` | `## 🏃 En cours (in-progress)` | Travail commencé par l'utilisateur ou un agent. |
| `ready-for-review` | `🔍 À relire · ready-for-review` | `## 🔍 À relire (ready-for-review)` | Travail réalisé et en attente de revue ou validation. |
| `ready-for-human` | `👤 En attente d'action humaine · ready-for-human` | `## 👤 En attente d'action humaine (ready-for-human)` | Une décision ou action humaine est nécessaire. |
| `done` | `✅ Terminé · done` | `## ✅ Terminés (done)` | Mission livrée; inclut un ticket parent dont les tickets enfants ont été créés. |
| `wontfix` | `🗑️ Abandonné · wontfix` | `## 🗑️ Abandonnés (wontfix)` | Travail abandonné, remplacé ou classé sans suite. |

---

## 2. Échelle de Difficulté (T-Shirt Sizing)

Quand une estimation est utile, indiquer le niveau d'effort dans `**Difficulté :**` selon l'échelle normalisée :

- `🟢 XS` : Trivial (modification de quelques lignes, renommage, fix CSS ponctuel, < 15 min).
- `🟢 S` : Court (tâche ciblée et bornée, test unitaire simple, < 1h).
- `🟡 M` : Moyen (tranche verticale standard, service + widget + tests, 1-2h).
- `🔴 L` : Lourd (refactoring transversal, nouveau sous-système, plusieurs composants interconnectés).
- `🟣 XL` : Épic à découper (trop vaste pour une seule session, doit être scindé via `/to-tickets`).

---

## 3. En-tête d'un ticket actif

Une fiche active contient au minimum les champs suivants. Difficulté, modules et fichiers cibles s'ajoutent lorsqu'ils sont connus et utiles au stade du ticket. Les critères de fin deviennent obligatoires avant `ready-for-agent` :

```markdown
# <Type> — <Titre du Ticket>

**Statut :** 🚀 Prêt pour agent · ready-for-agent
**Prérequis :** Aucun | [[Tickets/ticket-actif/Nom du ticket bloquant]]
**Priorité :** 🔴 P0 (bloquant) / 🟡 P1 (important) / 🟢 P2 (standard) / ⚪ P3 (confort)
**Lien Tableau :** [[Avancement du projet]]

---

## 🎯 Contexte
...

## 📋 Critères de fin
- [ ] Résultat vérifiable
```

Quand un skill mentionne un rôle, écrire le libellé et le code stable, par exemple `**Statut :** 🚀 Prêt pour agent · ready-for-agent`.

---

## 4. Cycle de vie

- Une idée ne devient un ticket actif qu'après qualification et création d'une fiche.
- Un besoin peut passer directement à `ready-for-agent` quand le résultat est clair et borné. Les chantiers qui demandent un cadrage passent par `ready-for-spec`.
- Une spécification prête à être divisée passe par `ready-for-tickets`. Après création des tickets enfants, fermer le parent en `done`, l'archiver et ajouter `#decoupage-tickets`.
- Si un ticket attend une dépendance non livrée, lui attribuer `blocked` et nommer le prérequis. Garder `needs-info` pour un manque de cadrage ou une question ouverte.
- Les tickets `ready-for-agent` n'ont aucun arbitrage ouvert et aucun prérequis non terminé. Décrire les éléments techniques utiles au ticket; un diff prêt à coller n'est pas obligatoire.
