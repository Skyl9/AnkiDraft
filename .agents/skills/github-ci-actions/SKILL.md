---
name: github-ci-actions
description: >-
  Surveille, diagnostique et relance les workflows GitHub Actions distants (ci.yml, docs.yml, nightly.yml) de Skyl9/AnkiDraft via gh.
  Use when the user asks to "verifier la CI github", "diagnostiquer un workflow", "logs github actions", "relancer un run", "declencher workflow_dispatch", or inspecter les executions distantes.
  When NOT to use: Do not use for multi-OS Nuitka releases (use github-release-ops), pull requests/issues/secrets (use github-repo-collab), or static CI config audits (use audit-tests-ci).
---

# ⚙️ GitHub CI & Actions — Surveillance et Diagnostic

Diagnostique en lecture seule les exécutions GitHub Actions de `Skyl9/AnkiDraft` (`ci.yml`, `docs.yml`, `nightly.yml`) via `gh` et oriente la remédiation locale sans mutation distante non approuvée (voir `docs/adr/0062-skills-operations-github-et-garde-fous-gh.md`).

> **Référence détaillée :** consulter `references/workflows_et_diagnostic.md` pour la matrice des jobs, déclencheurs et commandes `gh` complètes.

## 1. Prérequis d'Exécution `gh`
- **Binaire** : utiliser `gh` (ou `/opt/homebrew/bin/gh` si absent du `$PATH` sandboxé).
- **Accès réseau** : tenter d'abord en sandbox ; en cas d'erreur de résolution DNS (`api.github.com`), relancer avec `BypassSandbox: true` et le même `toolSummary`.
- **Autonomie** : lecture et diagnostic entièrement libres ; **confirmation utilisateur explicite obligatoire** avant tout `gh run rerun`, `gh run cancel` ou `gh workflow run`.

## 2. Procédure de Diagnostic CI
1. **Lister les runs récents** sur le dépôt cible (`-R Skyl9/AnkiDraft`) :
   ```bash
   /opt/homebrew/bin/gh run list -R Skyl9/AnkiDraft --limit 10 --json databaseId,displayTitle,workflowName,status,conclusion,headBranch,event,createdAt
   ```
2. **Isoler les jobs et logs d'échec** en lecture seule :
   ```bash
   /opt/homebrew/bin/gh run view <run_id> -R Skyl9/AnkiDraft
   /opt/homebrew/bin/gh run view <run_id> -R Skyl9/AnkiDraft --log-failed
   ```
3. **Classer la cause racine** avant toute action :
   - **Qualité / Tests (`ci.yml`)** : `secret-scan` (Gitleaks), `lint-ruff`, `mypy`, `pytest` headless, extension C ou `audit-dependencies` → corriger localement via `script/verify.py`, `diagnosing-bugs` ou `audit-dependances`.
   - **Documentation (`docs.yml`)** : erreur `zensical build --clean` ou déploiement GitHub Pages → utiliser `documentation-zensical`.
   - **Nightly (`nightly.yml`)** : compilation multi-OS Nuitka ou packaging nocturne → analyser le job OS en échec (`ubuntu`, `macos`, `windows`).
   - **Panne transitoire runner/réseau** : proposer une relance à l'utilisateur sans l'exécuter automatiquement.
4. **Mutation conditionnelle (après accord explicite)** :
   - Présenter le `run_id`, le workflow, le motif et la commande exacte (`gh run rerun <run_id> --failed` ou `gh workflow run <fichier.yml>`) et attendre la validation.

## 3. Restitution Attendue
- Statut synthétique du run (`databaseId`, workflow, branche, conclusion, horodatage).
- Job(s) en échec et extrait exact de l'erreur observée.
- Cause racine identifiée, skill ou commande locale recommandée (`script/verify.py`), et demande d'accord si une relance distante est pertinente.

## ⛔ Ne PAS utiliser ce skill si...
- L'objectif est de préparer, diagnostiquer ou publier une release multi-OS (`release.yml`) → utiliser `github-release-ops`.
- L'objectif concerne des Pull Requests, branches, GitHub Issues externes ou secrets/protections → utiliser `github-repo-collab`.
- L'objectif est d'auditer statiquement la suite de tests ou les workflows locaux sans interroger GitHub → utiliser `audit-tests-ci` ou `audit-dependances`.
