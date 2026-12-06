# Référence — Workflows GitHub Actions & Commandes de Diagnostic

Dépôt cible : `Skyl9/AnkiDraft` (`git@github.com:Skyl9/AnkiDraft.git`).

## 1. Cartographie des Workflows Surveillés

| Fichier | Nom Workflow | Déclencheurs | Rôle Principal |
|---|---|---|---|
| `.github/workflows/ci.yml` | `CI - Quality & Tests` | `push` (`main`, `master`, `refonte`), `pull_request`, `workflow_dispatch` | Smart path filter (`dorny/paths-filter`), `secret-scan` (Gitleaks), Ruff lint/format, Mypy, Pytest headless, `audit-dependencies` |
| `.github/workflows/docs.yml` | `Documentation` | `push` (`main`, `master`), `workflow_dispatch` | Build Zensical/MkDocs (`site/`) et déploiement GitHub Pages |
| `.github/workflows/nightly.yml` | `Nightly - Continuous Multi-OS Build & Edge Distribution` | `schedule` (`0 2 * * *`), `workflow_dispatch` | Build Nuitka nocturne sur Linux (`x86_64`), macOS (`arm64`), Windows (`x64`) |

> Pour `.github/workflows/release.yml`, utiliser le skill `github-release-ops`.

## 2. Commandes `gh` de Lecture (Autonomes)

```bash
# Lister les workflows enregistrés
/opt/homebrew/bin/gh workflow list -R Skyl9/AnkiDraft

# Derniers runs filtrés par workflow ou branche
/opt/homebrew/bin/gh run list -R Skyl9/AnkiDraft --workflow ci.yml --branch master --limit 10
/opt/homebrew/bin/gh run list -R Skyl9/AnkiDraft --workflow docs.yml --limit 5
/opt/homebrew/bin/gh run list -R Skyl9/AnkiDraft --workflow nightly.yml --limit 5

# Détails d'un run et logs ciblés sur les étapes en échec
/opt/homebrew/bin/gh run view <run_id> -R Skyl9/AnkiDraft --json jobs,status,conclusion,url
/opt/homebrew/bin/gh run view <run_id> -R Skyl9/AnkiDraft --log-failed

# Télécharger les artefacts d'un run pour inspection locale
/opt/homebrew/bin/gh run download <run_id> -R Skyl9/AnkiDraft --dir /tmp/gh-run-<run_id>
```

## 3. Commandes `gh` de Mutation (Confirmation Obligatoire)

Toujours présenter la commande exacte, le `run_id` / workflow et l'impact avant exécution :

```bash
# Relancer uniquement les jobs en échec
/opt/homebrew/bin/gh run rerun <run_id> -R Skyl9/AnkiDraft --failed

# Annuler un run bloqué ou obsolète
/opt/homebrew/bin/gh run cancel <run_id> -R Skyl9/AnkiDraft

# Déclencher manuellement un workflow sur une branche précise
/opt/homebrew/bin/gh workflow run ci.yml -R Skyl9/AnkiDraft --ref master
/opt/homebrew/bin/gh workflow run docs.yml -R Skyl9/AnkiDraft --ref master
```

## 4. Correspondance Rapide Erreur CI → Remédiation Locale

- Échec `lint-ruff` / `mypy` / `pytest` → reproduire localement via `uv run python script/verify.py --step <nom>`.
- Échec `secret-scan` (Gitleaks) → vérifier les commits récents ; ne jamais contourner ni exposer de secret dans les logs.
- Échec `Documentation` → compiler localement avec `uv run zensical build --clean` (`documentation-zensical`).
- Échec `Nightly` spécifique à un OS → inspecter le job `build` de l'OS concerné et les scripts dans `build_script/`.
