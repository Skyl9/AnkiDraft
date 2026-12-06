# Référence — Commandes `gh` PR, Issues Externes & Administration

Dépôt cible : `Skyl9/AnkiDraft`. Toutes les commandes de lecture sont autonomes ; toutes les commandes de mutation exigent une confirmation préalable explicite de l'utilisateur.

## 1. Pull Requests & Branches

### Lecture seule (autonome)
```bash
/opt/homebrew/bin/gh pr list -R Skyl9/AnkiDraft --state open
/opt/homebrew/bin/gh pr view <num> -R Skyl9/AnkiDraft --json title,state,baseRefName,headRefName,mergeable,reviewDecision,url
/opt/homebrew/bin/gh pr diff <num> -R Skyl9/AnkiDraft
/opt/homebrew/bin/gh pr checks <num> -R Skyl9/AnkiDraft
/opt/homebrew/bin/gh api repos/Skyl9/AnkiDraft/branches --jq '.[].name'
```

### Mutation (confirmation obligatoire)
```bash
# Créer une PR (toujours préciser base, head, titre et corps)
/opt/homebrew/bin/gh pr create -R Skyl9/AnkiDraft --base master --head <branche> --title "<titre>" --body "<corps>"

# Publier une review (commentaire ou approbation)
/opt/homebrew/bin/gh pr review <num> -R Skyl9/AnkiDraft --approve --body "<synthèse>"

# Fusionner après CI verte et validation explicite
/opt/homebrew/bin/gh pr merge <num> -R Skyl9/AnkiDraft --squash --delete-branch
```

## 2. GitHub Issues Externes (Hors Backlog Obsidian)

### Lecture seule (autonome)
```bash
/opt/homebrew/bin/gh issue list -R Skyl9/AnkiDraft --state open --limit 20
/opt/homebrew/bin/gh issue view <num> -R Skyl9/AnkiDraft --comments
```

### Mutation (confirmation obligatoire)
```bash
/opt/homebrew/bin/gh issue comment <num> -R Skyl9/AnkiDraft --body "<réponse>"
/opt/homebrew/bin/gh issue edit <num> -R Skyl9/AnkiDraft --add-label "<label>"
/opt/homebrew/bin/gh issue close <num> -R Skyl9/AnkiDraft --comment "<résolution>"
```

## 3. Administration du Dépôt (Mode Zero-Secret-Echo)

### Lecture seule de l'état actuel (autonome)
```bash
# Noms des secrets (les valeurs ne sont jamais exposées par l'API GitHub)
/opt/homebrew/bin/gh secret list -R Skyl9/AnkiDraft

# Variables d'environnement Actions (non secrètes)
/opt/homebrew/bin/gh variable list -R Skyl9/AnkiDraft

# Règles de protection de la branche master et paramètres du dépôt
/opt/homebrew/bin/gh api repos/Skyl9/AnkiDraft/branches/master/protection
/opt/homebrew/bin/gh repo view Skyl9/AnkiDraft --json defaultBranchRef,visibility,mergeCommitAllowed,squashMergeAllowed,rebaseMergeAllowed,deleteBranchOnMerge
```

### Mutation (confirmation explicite avec diff avant/après obligatoire)
- **Variables** : `gh variable set <NOM> -R Skyl9/AnkiDraft --body "<valeur>"`
- **Secrets** : ne jamais transmettre la valeur brute dans un fichier suivi par Git ni l'imprimer dans les logs ; utiliser `--body` uniquement sur saisie explicite fournie en session sécurisée ou privilégier la saisie directe via stdin (`gh secret set <NOM> -R Skyl9/AnkiDraft`).
- **Paramètres / Protections** : `gh repo edit Skyl9/AnkiDraft ...` ou `gh api -X PUT repos/Skyl9/AnkiDraft/branches/master/protection ...` après présentation exacte des champs modifiés.
