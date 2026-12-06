---
name: github-release-ops
description: >-
  Orchestre le cycle complet de release multi-OS Nuitka d'AnkiDraft (release.yml, tags SemVer, CHANGELOG.md, signatures Ed25519, attestations SLSA et publication GitHub).
  Use when the user asks to "preparer une release", "publier une version", "diagnostiquer release.yml", "verifier les artefacts release", "creer un tag v", or manage GitHub Releases.
  When NOT to use: Do not use for ci.yml/docs.yml/nightly.yml diagnostics (use github-ci-actions), PRs/issues/secrets (use github-repo-collab), or local git commits (use proposer-commits).
---

# 🚀 GitHub Release Ops — Livraison Multi-OS & Signatures

Pilote le cycle de publication de `Skyl9/AnkiDraft` via `.github/workflows/release.yml` et `gh`, en appliquant la **Checklist bloquante pré-release** (voir `docs/adr/0062-skills-operations-github-et-garde-fous-gh.md`).

> **Référence détaillée :** consulter `references/checklist_release_multios.md` pour la matrice des artefacts multi-OS, les scripts locaux (`prepare_release_notes.py`, `sign_release.py`) et les commandes `gh release`.

## 1. Prérequis & Garde-Fous Non Négociables
- **Binaire** : utiliser `gh` (ou `/opt/homebrew/bin/gh` si absent du `$PATH` sandboxé) ; relancer avec `BypassSandbox: true` si l'accès réseau est bloqué.
- **Confirmation obligatoire** : aucune création de tag, lancement de `release.yml`, publication de brouillon ni suppression de release sans validation humaine explicite.
- **Brouillon par défaut** : lors d'un déclenchement par `workflow_dispatch`, proposer `draft_release=true` par défaut jusqu'à validation complète des binaires multi-OS.

## 2. Checklist Bloquante Pré-Release (Avant Toute Publication)
Vérifier **tous** ces points localement et sur GitHub avant de proposer le lancement de `release.yml` :
1. **Cohérence de version** : comparer `version` dans `pyproject.toml` avec le tag cible `vX.Y.Z` et vérifier que le tag/release n'existe pas déjà (`gh release view vX.Y.Z` / `git tag -l`).
2. **Contrat Changelog (`script/prepare_release_notes.py`)** :
   - Présence d'une section `## [Unreleased]` non vide dans `CHANGELOG.md`.
   - Absence de section `## [X.Y.Z]` déjà existante.
3. **Santé CI sur `master`** : vérifier que les derniers runs `CI - Quality & Tests` (`ci.yml`) et `Documentation` (`docs.yml`) sur `master` sont en `success`.
4. **Capacité de signature** : vérifier la présence du secret `ANKIDRAFT_RELEASE_SIGNING_KEY_ED25519` (sans jamais lire ni afficher sa valeur) via `gh secret list`.

Si un des 4 contrôles échoue, **bloquer le déclenchement** et exposer l'écart exact à corriger.

## 3. Procédure de Pilotage & Diagnostic
1. **Inspecter l'état des releases et du dernier run `release.yml`** :
   ```bash
   /opt/homebrew/bin/gh release list -R Skyl9/AnkiDraft --limit 10
   /opt/homebrew/bin/gh run list -R Skyl9/AnkiDraft --workflow release.yml --limit 5
   ```
2. **En cas d'échec de `release.yml`** : inspecter les logs (`gh run view <run_id> --log-failed`) sur les jobs `build` (Linux/macOS/Windows), `arch-package`, `arch-package-smoke` ou `publish` (SHA-256, Ed25519, SLSA, `prepare_release_notes.py`).
3. **Déclencher ou finaliser (après accord explicite)** :
   - Soumettre les paramètres exacts (`tag_name`, `is_prerelease`, `draft_release=true`) et attendre la confirmation.
   - Après validation du brouillon et de ses artefacts (`checksums.txt`, `checksums.txt.sig`, installeurs), proposer la publication finale (`gh release edit <tag> --draft=false`).

## ⛔ Ne PAS utiliser ce skill si...
- L'objectif est de diagnostiquer `ci.yml`, `docs.yml` ou `nightly.yml` → utiliser `github-ci-actions`.
- L'objectif concerne des Pull Requests, GitHub Issues externes ou secrets/protections hors release → utiliser `github-repo-collab`.
- L'objectif est de découper des commits locaux avant release → utiliser `proposer-commits`.
