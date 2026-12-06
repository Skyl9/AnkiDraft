# Référence — Checklist & Pipeline Release Multi-OS (`release.yml`)

## 1. Architecture du Pipeline `.github/workflows/release.yml`

- **Déclencheurs** :
  - `push` sur tag `v*.*.*`
  - `workflow_dispatch` avec inputs : `tag_name` (ex. `v1.3.0`), `is_prerelease` (`false`), `draft_release` (recommandé `true` par défaut)
- **Jobs exécutés** :
  1. `build` : matrice multi-OS (`ubuntu-latest` x86_64, `macos-latest` arm64, `windows-latest` x64)
  2. `arch-package` & `arch-package-smoke` : paquet Arch `.pkg.tar.zst` + test smoke isolé
  3. `publish` :
     - Consolidation `checksums.txt`
     - Signature Ed25519 via `script/sign_release.py` (secret `ANKIDRAFT_RELEASE_SIGNING_KEY_ED25519`) → `checksums.txt.sig`
     - Attestations SLSA Level 3 (`actions/attest-build-provenance@v2`)
     - Extraction des notes depuis `CHANGELOG.md` (`## [Unreleased]`) via `script/prepare_release_notes.py`
     - Publication via `softprops/action-gh-release@v2`

## 2. Artefacts Attendus en Release

- Linux : `AnkiDraft-x86_64.AppImage`, `ankidraft-linux-x86_64.tar.gz`, `*.pkg.tar.zst`
- macOS : `AnkiDraft-macos-arm64.dmg`, `ankidraft-macos-arm64.zip`
- Windows : `AnkiDraft-Setup-x64.exe`, `ankidraft-windows-x64.zip`
- Sécurité : `checksums.txt`, `checksums.txt.sig` (si clé Ed25519 configurée)

## 3. Commandes `gh` de Contrôle & Pilotage

### Lecture seule (autonome)
```bash
# Lister les releases et leur statut (Draft / Pre-release / Latest)
/opt/homebrew/bin/gh release list -R Skyl9/AnkiDraft --limit 10

# Inspecter une release précise et ses assets
/opt/homebrew/bin/gh release view v1.3.0 -R Skyl9/AnkiDraft

# Vérifier les derniers runs release.yml et extraire les logs d'échec
/opt/homebrew/bin/gh run list -R Skyl9/AnkiDraft --workflow release.yml --limit 5
/opt/homebrew/bin/gh run view <run_id> -R Skyl9/AnkiDraft --log-failed

# Contrôler l'existence du secret de signature (sans jamais lire sa valeur)
/opt/homebrew/bin/gh secret list -R Skyl9/AnkiDraft

# Tester localement l'extraction de notes de release sans modifier CHANGELOG.md
uv run python script/prepare_release_notes.py v1.3.0 /tmp/test-release-notes.md
```

### Mutation (confirmation utilisateur obligatoire)
```bash
# Lancer release.yml en brouillon (draft) via workflow_dispatch
/opt/homebrew/bin/gh workflow run release.yml -R Skyl9/AnkiDraft --ref master \
  -f tag_name=v1.3.0 -f is_prerelease=false -f draft_release=true

# Publier une release brouillon après validation des artefacts
/opt/homebrew/bin/gh release edit v1.3.0 -R Skyl9/AnkiDraft --draft=false
```
