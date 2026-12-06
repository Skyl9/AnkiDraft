# ADR 0062 — Architecture des Skills d'Opérations GitHub (`gh`) et Garde-Fous Distants

**Statut** : Accepté  
**Date** : 2026-12-06  
**Décideurs** : Tristan Rigaud-Humbert, Agent Antigravity  
**Contexte** : Cadrage `/grill-with-docs` pour la création des compétences de gestion du dépôt distant `Skyl9/AnkiDraft` via GitHub CLI (`gh`)

---

## Contexte & Problématique

Jusqu'ici, les compétences agentiques d'AnkiForge couvraient exclusivement les opérations Git locales (`proposer-commits`, `resolving-merge-conflicts`), l'audit statique des workflows (`.github/workflows/` via `audit-tests-ci` et `audit-dependances`) et le suivi interne dans Obsidian (`obsidian-vault`, `triage`).

Avec l'installation et l'authentification de GitHub CLI (`gh` sous `/opt/homebrew/bin/gh`, compte `Skyl9`), il devient possible d'observer et de piloter le dépôt distant `Skyl9/AnkiDraft` (workflows CI/CD, releases multi-OS Nuitka, Pull Requests, GitHub Issues externes, secrets et protections de branches). Toutefois, ouvrir des opérations distantes sans cadrage expose à quatre risques :
1. **Dérive du backlog** : création de tickets internes en double entre `ankiforge_obsidian/` et GitHub Issues.
2. **Releases incohérentes ou prématurées** : déclenchement de `release.yml` sans alignement entre `pyproject.toml`, `CHANGELOG.md` (`script/prepare_release_notes.py`) et la CI sur `master`.
3. **Mutations distantes non approuvées** : fusion de PR, relance ou annulation de runs, modification de secrets/protections sans validation explicite.
4. **Inflation de contexte et collisions de triggers** : un skill monolithique dépasserait le plafond de 150 lignes (`gouvernance-skills`) et entrerait en conflit avec les skills Git/CI locaux.

---

## Décisions d'Architecture

```mermaid
flowchart LR
    User["Utilisateur (Validation explicite)"] -->|Mutations approuvées| Skills
    subgraph Skills["3 Skills GitHub Modulaires (.agents/skills/)"]
        CI["github-ci-actions<br>(ci.yml, docs.yml, nightly.yml)"]
        REL["github-release-ops<br>(release.yml, tags, Ed25519, SLSA)"]
        COL["github-repo-collab<br>(PR, branches, Issues externes, Admin)"]
    end
    CI -->|Logs échec| Diag["diagnosing-bugs / audit-dependances / documentation-zensical"]
    REL -->|Checklist bloquante| Local["pyproject.toml + CHANGELOG.md + CI master"]
    COL -->|Backlog interne exclu| Obs["obsidian-vault / triage"]
    Skills -->|BypassSandbox: true| GH["/opt/homebrew/bin/gh (Skyl9/AnkiDraft)"]
```

### 1. Découpage Modulaire en 3 Compétences Complémentaires
Plutôt qu'un monolithe `github-ops` ou quatre micro-skills émiettés, le périmètre distant est découpé en **3 flux métier distincts** (< 150 lignes chacun, guides détaillés dans `references/`) :
- `github-ci-actions` : surveillance et diagnostic en lecture seule des workflows `ci.yml`, `docs.yml`, `nightly.yml` (extraction `--log-failed`, identification de la cause racine, routage vers les skills de correction), plus relances et `workflow_dispatch` après accord.
- `github-release-ops` : orchestration complète du cycle de release multi-OS Nuitka (`release.yml`), vérifiant l'alignement sémantique, la préparation du changelog et la signature/attestation (`checksums.txt.sig`, SLSA Level 3).
- `github-repo-collab` : cycle des Pull Requests et branches, gestion des GitHub Issues externes et administration du dépôt (secrets, variables, protections de branches).

### 2. Séparation Stricte Obsidian vs GitHub Issues Externes
- Le vault `ankiforge_obsidian/` demeure l'**unique source de vérité** du backlog interne (`obsidian-vault`, `triage`).
- Les GitHub Issues manipulées par `github-repo-collab` sont strictement réservées aux **retours externes et publics** sur `Skyl9/AnkiDraft`, sans jamais dupliquer ni remplacer les tickets internes.

### 3. Politique d'Autonomie : Lecture Libre, Mutation Confirmée
- **Lecture & diagnostic libres** (après autorisation réseau hors sandbox pour `gh`) : consultation de statut, diff, logs, listes de PR/Issues/releases/variables.
- **Confirmation explicite obligatoire avant toute mutation distante** : création/fermeture/fusion de PR ou d'Issue, `workflow_dispatch`, `run rerun`, création/publication de release, modification de protection de branche, écriture de variable ou de secret, `git push`.

### 4. Checklist Bloquante Pré-Release (`github-release-ops`)
Avant de déclencher `release.yml` (par tag `v*.*.*` ou `workflow_dispatch`), le skill impose une checklist bloquante :
1. Cohérence entre `pyproject.toml` (`version`), le tag visé `vX.Y.Z` et l'absence de collision de tag/release existant.
2. Validation de `CHANGELOG.md` : présence d'une section `## [Unreleased]` non vide et absence de section déjà publiée pour `X.Y.Z` (contrat exact de `script/prepare_release_notes.py`).
3. Dernier run de `CI - Quality & Tests` et `Documentation` au vert sur `master`.
4. Valeur par défaut `draft_release=true` lors d'un lancement via `workflow_dispatch`, afin de valider les artefacts multi-OS (Linux AppImage/Arch, macOS DMG/ZIP, Windows Setup/ZIP) avant publication publique.

### 5. Mode Zero-Secret-Echo pour l'Administration (`github-repo-collab`)
- **Interdiction absolue** d'afficher, logger ou copier en clair la valeur d'un secret GitHub Actions (ex. `ANKIDRAFT_RELEASE_SIGNING_KEY_ED25519`).
- Toute écriture administrative (secrets, variables, protections de `master`, règles de merge) doit d'abord lire l'état existant puis présenter un récapitulatif **avant/après** exact pour obtenir la validation de l'utilisateur.
