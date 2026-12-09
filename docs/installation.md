# Guide d'Installation 📦

Ce guide détaille l'installation complète d'AnkiDraft, la compilation des extensions natives en C, la configuration des modèles d'intelligence artificielle (locaux ou cloud) et le paramétrage du sous-système audio.

---

## 💻 Prérequis Système

Avant de commencer, assurez-vous de disposer des éléments suivants :

- **Système d'exploitation** — macOS sur Apple Silicon, Arch Linux x86_64 ou Windows 10/11 x64.
- **Python 3.12+** : Requis pour la syntaxe moderne (PEP 695 generics, unions `X | Y`).
- **uv** : Le gestionnaire de packages et de projets Python ultra-rapide recommandé par le projet.
- **Compilateur C** : `clang` (Xcode Command Line Tools sur macOS), `gcc` (Linux) ou `MSVC` (Windows) pour la compilation native de l'extension Levenshtein.
- **Git** : Pour cloner le dépôt.

---

## 📥 1. Cloner et Installer les Dépendances

### Installation de `uv` (si nécessaire)
```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows (PowerShell)
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### Cloner le dépôt AnkiDraft
```bash
git clone https://github.com/Skyl9/AnkiForge.git
cd AnkiDraft
```

### Créer l'environnement virtuel et synchroniser
Grâce à `uv`, toutes les dépendances (PySide6, Peewee, KaTeX renderer, Edge-TTS, Zensical, etc.) sont installées en quelques secondes :

```bash
uv sync
```

---

## ⚡ 2. Compilation de l'Extension C Native (Levenshtein)

AnkiDraft intègre un module C natif (`c_ext/levenshtein_distance.c`) qui accélère considérablement l'algorithme de détection des cartes similaires et doublons.

Pour compiler la bibliothèque partagée (`.so` sur macOS/Linux, `.pyd` sur Windows) :

```bash
uv run python setup_c.py build_ext --inplace
```

!!! tip "Fallback Automatique"
    Si vous ne disposez pas d'un compilateur C ou si la compilation échoue, AnkiDraft bascule automatiquement et de manière transparente sur une implémentation pure Python (`ankidraft.utils.c_bridge`). Aucune interruption de service n'a lieu !

---

## 🧠 3. Configuration des Fournisseurs d'Intelligence Artificielle

AnkiDraft est **100% agnostique** vis-à-vis des modèles de langage (LLM). Vous pouvez travailler de manière totalement hors-ligne et confidentielle, ou exploiter des modèles cloud de pointe.

=== "Option 1 : 100% Local & Hors-ligne (Ollama - Recommandé)"

    Pour garantir une confidentialité absolue de vos données d'apprentissage :
    1. Installez **Ollama** depuis [ollama.com](https://ollama.com).
    2. Téléchargez un modèle performant pour la structuration de flashcards :
       ```bash
       ollama run llama3.2:latest
       # ou pour des capacités de raisonnement accrues :
       ollama run mistral:latest
       ```
    3. AnkiDraft se connecte automatiquement à l'API Ollama locale sur `http://localhost:11434`.

=== "Option 2 : APIs Cloud (Gemini, OpenAI, Anthropic, Groq)"

    Vous pouvez configurer vos clés d'API directement dans l'interface graphique (**Paramètres ➔ Fournisseurs IA**) ou via un fichier `.env` à la racine du projet :

    ```env
    # Google Gemini
    GEMINI_API_KEY="AIzaSy..."

    # OpenAI
    OPENAI_API_KEY="sk-proj-..."

    # Anthropic Claude
    ANTHROPIC_API_KEY="sk-ant-..."

    # Groq (Inférence ultra-rapide)
    GROQ_API_KEY="gsk_..."
    ```

    !!! warning "Sécurité des secrets"
        AnkiDraft intègre un filtre de masquage asynchrone (`SecretRedactionFilter`). Vos clés d'API ne seront jamais enregistrées en clair dans les logs ou les traces d'erreurs. De plus, le stockage préféré des clés est le **trousseau de l'OS** (Keychain macOS, Credential Manager Windows, Secret Service Linux) via `ankidraft.utils.secret_store` : consultez la section [Stockage sécurisé des clés API](#stockage-securise-des-cles-api) ci-dessous.

---

## 🔐 4. Stockage Sécurisé des Clés API (Trousseau OS) {#stockage-securise-des-cles-api}

AnkiDraft considère vos clés d'API comme de **vrais secrets** : les conserver en clair dans un fichier `.env` ou dans la base SQLite les rend récupérables par tout processus ayant accès à votre profil utilisateur. C'est pourquoi le module `ankidraft.utils.secret_store` confie automatiquement vos clés au **trousseau natif de la plateforme** :

| Plateforme | Backend de Trousseau |
| :--- | :--- |
| macOS | **Keychain** |
| Windows | **Credential Manager** |
| Linux | **Secret Service** (libsecret) |

- **Précédence de lecture** : trousseau OS → variable d'environnement / `.env` → base SQLite (stockage historique).
- **Comportement dégradé** : si aucun backend de trousseau n'est disponible (CI headless, machine sans service *secrets*), AnkiDraft retombe silencieusement sur le stockage historique **sans jamais faire planter l'application**.
- **Masquage dans les logs** : même si une clé transite par les logs, le `SecretRedactionFilter` asynchrone la remplace par `***` avant écriture.

> 💡 **Astuce** : Vous pouvez fournir vos clés via l'interface graphique (**Paramètres ➔ Fournisseurs IA**) ; AnkiDraft les chiffrera dans le trousseau à la première utilisation.

---

## 🎙️ 5. Configuration de la Synthèse Vocale (TTS)

AnkiDraft propose deux moteurs de synthèse vocale pour oraliser vos flashcards :

1. **Edge-TTS (Par défaut)** : Synthèse vocale neuronale haute qualité de Microsoft. Fonctionne immédiatement via Internet sans nécessiter de clé d'API.
2. **Piper TTS (Local & Hors-ligne)** : Moteur ONNX ultra-léger et rapide. Le binaire et les voix sont téléchargés automatiquement dans `~/.ankiforge/sidecars/piper/` lors du premier choix de Piper dans les paramètres.

!!! note "Routage audio"
    Dans **Paramètres ➔ Audio & TTS**, vous pouvez sélectionner précisément votre périphérique de sortie audio (ex. *Haut-parleurs MacBook Pro* ou *AirPods*) afin d'éviter tout conflit de routage audio avec le système d'exploitation.

---

## 🚀 6. Lancement de l'Application

Une fois l'installation terminée, lancez AnkiDraft d'une simple commande :

```bash
uv run ankidraft
```

### Arch Linux x86_64 : paquet local

Le workflow GitHub Release construit le paquet signé sur une image Arch Linux x86_64 à partir du bundle Nuitka produit dans le même run. Le secret de dépôt `ANKIDRAFT_ARCH_PGP_PRIVATE_KEY` doit contenir la clé privée OpenPGP dédiée à la signature du paquet ; si elle est chiffrée, fournissez aussi le secret `ANKIDRAFT_ARCH_PGP_PASSPHRASE`. Ces secrets sont requis pour publier une release : sans clé privée, le job Arch échoue et bloque la publication complète. Avant la première release, publiez l'empreinte de la clé par un canal indépendant. Le workflow publie aussi la clé publique `ankidraft-arch-signing-key.asc` avec les artefacts de release.

Téléchargez le paquet `.pkg.tar.zst`, sa signature `.sig` et la clé publique depuis la [page des releases](https://github.com/Skyl9/AnkiForge/releases). Comparez son empreinte avec celle publiée par un canal indépendant, puis vérifiez et installez le paquet :

```bash
gpg --import ankidraft-arch-signing-key.asc
sudo pacman-key --add ankidraft-arch-signing-key.asc
sudo pacman-key --lsign-key EMPREINTE_PUBLIEE_HORS_BANDE
PACKAGE=./ankidraft-VERSION-PKGREL-x86_64.pkg.tar.zst # Remplacer par le nom exact téléchargé
gpg --verify "$PACKAGE.sig" "$PACKAGE"
sudo pacman -U "$PACKAGE"
ankidraft --smoke-test
```

Pacman possède les fichiers applicatifs. Fermez AnkiDraft avant une mise à jour, téléchargez le nouveau paquet, mettez `PACKAGE` à son nom puis répétez la vérification de signature et `sudo pacman -U "$PACKAGE"`. Pour le retirer, utilisez `sudo pacman -R ankidraft` ; les profils et médias du dossier personnel restent conservés. Une installation depuis un fichier local ne reçoit pas automatiquement de mise à jour par `pacman -Syu`. Le paquet ne doit être annoncé comme pris en charge qu'après validation sur une installation Arch graphique, sous Wayland et X11.

Pour consulter la présente documentation localement avec rechargement à chaud :

```bash
uv run zensical serve
```

L'interface de documentation sera accessible à l'adresse `http://127.0.0.1:8000`.

---

## 🌍 7. Dépôt & Versions

AnkiDraft est un projet open-source hébergé sur GitHub :

- **[Code source & tickets](https://github.com/Skyl9/AnkiForge)** : issues, discussions et gestion de projet.
- **[Binaires & releases](https://github.com/Skyl9/AnkiForge/releases)** : exécutables natifs Nuitka (Windows `.exe`, macOS `.app`, Linux `.AppImage` et paquet Arch `.pkg.tar.zst`).
