---
name: github-repo-collab
description: >-
  Gere les Pull Requests, branches distantes, GitHub Issues externes et l'administration du depot Skyl9/AnkiDraft (protections, variables, secrets en mode Zero-Secret-Echo) via gh.
  Use when the user asks to "creer une PR", "revoir une pull request", "merger une PR", "lister les issues github", "gerer les secrets github", "proteger une branche", or administer repository settings.
  When NOT to use: Do not use for internal backlog tickets (use obsidian-vault/triage), CI workflow logs (use github-ci-actions), or releases (use github-release-ops).
---

# 🤝 GitHub Repo & Collab — PR, Issues Externes et Administration

Pilote la collaboration distante et la configuration de `Skyl9/AnkiDraft` via `gh`, en respectant la séparation avec Obsidian et le mode **Zero-Secret-Echo** (`docs/adr/0062-skills-operations-github-et-garde-fous-gh.md`).

> **Référence détaillée :** consulter `references/commandes_pr_issues_admin.md` pour l'ensemble des commandes `gh pr`, `gh issue`, `gh secret`, `gh variable` et `gh api`.

## 1. Garde-Fous Fondamentaux
- **Binaire & Réseau** : invoquer `gh` (ou `/opt/homebrew/bin/gh` si hors `$PATH`), avec `BypassSandbox: true` lorsque l'accès réseau est requis.
- **Frontière Obsidian vs GitHub Issues** : le vault `ankiforge_obsidian/` reste l'unique source de vérité du backlog interne (`obsidian-vault`, `triage`). Les GitHub Issues ne servent qu'aux **retours externes et publics** ; ne jamais créer de doublon d'un ticket Obsidian.
- **Confirmation explicite obligatoire** : lecture libre, mais validation humaine requise avant toute écriture (`pr create/merge/close/review`, `issue create/edit/close`, modification de branche, secret, variable ou protection).
- **Mode Zero-Secret-Echo** : ne jamais lire, afficher, journaliser ou copier en clair la valeur d'un secret Actions.

## 2. Procédure par Flux
1. **Pull Requests & Branches** :
   - Inspecter en lecture seule (`gh pr list`, `gh pr view <num>`, `gh pr diff <num>`, `gh pr checks <num>`).
   - Vérifier que la CI (`ci.yml`) est verte avant de proposer un merge.
   - Avant `gh pr create` ou `gh pr merge`, soumettre titre, base/head, stratégie (`squash`/`merge`/`rebase`) et attendre l'accord.
2. **GitHub Issues Externes** :
   - Lister/analyser (`gh issue list`, `gh issue view <num>`).
   - Si un retour externe justifie un suivi interne d'ingénierie, proposer de créer un ticket Obsidian dédié via `obsidian-vault` / `triage` avec lien vers l'issue GitHub.
3. **Administration (Secrets, Variables, Protections)** :
   - Toujours lire l'état actuel en premier (`gh secret list`, `gh variable list`, `gh api repos/Skyl9/AnkiDraft/branches/master/protection`).
   - Présenter un récapitulatif **avant/après** exact (noms et cibles uniquement, jamais de valeur secrète) avant toute mutation.

## ⛔ Ne PAS utiliser ce skill si...
- L'objectif concerne les tickets ou le Kanban interne du projet → utiliser `obsidian-vault` ou `triage`.
- L'objectif est de diagnostiquer `ci.yml`, `docs.yml` ou `nightly.yml` → utiliser `github-ci-actions`.
- L'objectif est de préparer ou publier une release multi-OS → utiliser `github-release-ops`.
- L'objectif est de préparer des commits locaux ou résoudre un conflit Git local → utiliser `proposer-commits` ou `resolving-merge-conflicts`.
