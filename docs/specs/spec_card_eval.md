# Spécification Technique — Banc d'Essai et Évaluation de Régression des Générations (`Card Eval`)

> **Ticket source :** `ankidraft_obsidian/Tickets/ticket-actif/IA - Banc d Essai et Evaluation de Regression des Generations.md`<br>
> **Portée :** `src/ankidraft/database/models/`, `src/ankidraft/database/migrations/`, `src/ankidraft/services/ai/`, `src/ankidraft/services/audit/`, `src/ankidraft/ui/views/ab_tests_view/`, `tests/`.

---

## Problématique (Problem Statement)

`ABTestsView` (`src/ankidraft/ui/views/ab_tests_view/view.py`) permet actuellement de comparer deux configurations (moteurs, personas ou pipelines DAG) sur **un seul texte source éphémère**, sans sauvegarde des cas de test ni mesure objective répétable entre versions. Lorsqu'un utilisateur modifie le prompt d'une persona, change d'étape dans un pipeline ou bascule vers un nouveau modèle LLM, il ne dispose d'aucun moyen intégré dans AnkiDraft pour :

1. Rejouer automatiquement une même batterie représentative d'extraits enregistrés (3 à 10 cas témoins) ;
2. Mesurer objectivement la qualité structurelle sans recourir à un second appel LLM payant et non déterministe ;
3. Comparer dans le temps deux exécutions (avant / après modification) et exporter le bilan en Markdown ou JSON.

---

## Solution proposée

Ajouter dans `ABTestsView` un second onglet dans son `IdePanel` existant (`self.ab_panel`), intitulé **« Jeu témoin / Régression »**, adossé à :

1. **Un modèle de données dédié dans la SQLite du profil actif (migration `055_card_eval_tables.py`) :** stockage des jeux témoins (`EvalBenchmarkModel`), de leurs 3 à 10 extraits (`EvalCaseModel`), des campagnes d'évaluation (`EvalRunModel`) et des résultats par extrait (`EvalCaseResultModel`).
2. **Un moteur d'évaluation 100 % déterministe (`CardEvalService`, zéro juge LLM) :** réutilisation directe des briques du dépôt (`PipelineOrchestrator`, `AIReponseParser`, `GeneratedCardsContainerSchema`, `normalize_card_fields`, `WozniakLinterEngine` en mode mémoire pure, `strip_html` + `get_similarity` en C/Levenshtein, `estimate_run_cost` et `SettingRepository.get_usage_for_ab_run`).
3. **Un comparateur historique et exportable (`CardEvalTabWidget`) :** gestion CRUD des jeux témoins et extraits, lancement asynchrone avec progression et annulation, comparaison côte à côte de deux exécutions (`Baseline` vs `Candidat`) avec calcul des deltas et alerte visuelle de régression, et export en Markdown (`.md`) ou JSON (`.json`).

---

## User Stories (Extensives)

1. **En tant que** concepteur de personas ou pipelines DAG, **je veux** constituer et enregistrer dans mon profil des jeux témoins contenant de 3 à 10 extraits représentatifs (saisis manuellement ou importés depuis un document de ma bibliothèque), **afin de** tester mes prompts sur un corpus réaliste et stable.
2. **En tant qu'** utilisateur du laboratoire A/B, **je veux** lancer un jeu témoin complet sur une persona ou un pipeline cible (avec choix du moteur LLM, du type de note cible et des hyperparamètres température / `max_tokens`), **afin d'** obtenir en un clic la qualité moyenne, le coût réel et le détail par extrait.
3. **En tant que** mainteneur exigeant sur la qualité Wozniak, **je veux** que chaque extrait soit évalué par des métriques 100 % déterministes (validité JSON/schéma, respect de la fourchette de cartes, score Wozniak structurel, taux de doublons intra-lot, tokens et coût USD), **afin de** disposer d'un signal reproductible sans coût ni biais d'un juge LLM.
4. **En tant qu'** utilisateur itérant sur plusieurs versions d'un prompt, **je veux** comparer deux exécutions persistées dans l'historique (`Baseline` vs `Candidat`) et exporter le rapport en Markdown ou JSON, **afin de** prouver l'absence de régression avant d'adopter une nouvelle configuration.

---

## Décisions d'Implémentation

### 1. Schéma de base de données & Migration `055`

Créer `src/ankidraft/database/models/eval.py` (réexporté dans `src/ankidraft/database/models/__init__.py` et ajouté à `tests/conftest.py` dans `test_db.create_tables(models)`) :

- **`EvalBenchmarkModel`** (`table_name = "eval_benchmarks"`) :
  - `name = CharField(unique=True, max_length=255)`
  - `description = TextField(default="")`
  - `note_type = ForeignKeyField(NoteTypeModel, null=True, on_delete="SET NULL")` *(type de note cible par défaut pour la validation de schéma)*
  - `created_at = DateTimeField(default=datetime.datetime.now)`
  - `updated_at = DateTimeField(default=datetime.datetime.now)`
  - Annotations mypy : `note_type_id: Any`, `cases: Any`, `runs: Any`.

- **`EvalCaseModel`** (`table_name = "eval_cases"`) :
  - `benchmark = ForeignKeyField(EvalBenchmarkModel, backref="cases", on_delete="CASCADE")`
  - `order_index = IntegerField(default=1)`
  - `title = CharField(max_length=255)`
  - `source_text = TextField()`
  - `document = ForeignKeyField(DocumentModel, null=True, on_delete="SET NULL")` *(traçabilité optionnelle si extrait depuis un document)*
  - `expected_min_cards = IntegerField(default=1)`
  - `expected_max_cards = IntegerField(null=True)`
  - `created_at = DateTimeField(default=datetime.datetime.now)`
  - Contrainte applicative : un jeu témoin exécutable comporte **entre 3 et 10 extraits** (`MIN_BENCHMARK_CASES = 3`, `MAX_BENCHMARK_CASES = 10`).

- **`EvalRunModel`** (`table_name = "eval_runs"`) :
  - `benchmark = ForeignKeyField(EvalBenchmarkModel, backref="runs", on_delete="CASCADE")`
  - `target_kind = CharField(max_length=32)` (`"persona"` | `"pipeline"`)
  - `persona = ForeignKeyField(PersonaModel, null=True, on_delete="SET NULL")`
  - `pipeline = ForeignKeyField(PipelineModel, null=True, on_delete="SET NULL")`
  - `llm_config = ForeignKeyField(LLMConfigModel, null=True, on_delete="SET NULL")`
  - `target_label = CharField(max_length=255)` *(instantané lisible conservé même après renommage/suppression)*
  - `config_snapshot_json = TextField(default="{}")` *(moteur `provider`/`model_id`, température, `max_tokens`, `prompt_sha256` ; **aucune clé API**)*
  - `status = CharField(default="running", index=True)` (`"running"` | `"completed"` | `"cancelled"` | `"failed"`)
  - Agrégats : `cases_total`, `cases_passed`, `json_valid_rate`, `schema_valid_rate`, `total_cards`, `wozniak_avg_score`, `intra_duplicate_rate`, `total_tokens`, `total_cost_usd`, `duration_seconds`
  - `created_at`, `completed_at`.

- **`EvalCaseResultModel`** (`table_name = "eval_case_results"`) :
  - `eval_run = ForeignKeyField(EvalRunModel, backref="case_results", on_delete="CASCADE")`
  - `eval_case = ForeignKeyField(EvalCaseModel, backref="results", null=True, on_delete="SET NULL")`
  - `case_title_snapshot = CharField(max_length=255)`
  - `ab_run_id = CharField(max_length=64, index=True)` *(relié à `TokenUsageModel.ab_run_id`)*
  - `json_valid = BooleanField(default=False)`
  - `schema_valid = BooleanField(default=False)`
  - `cards_count = IntegerField(default=0)`
  - `wozniak_score = IntegerField(default=100)`
  - `duplicate_pairs = IntegerField(default=0)`
  - `intra_duplicate_rate = FloatField(default=0.0)`
  - `tokens = IntegerField(default=0)`
  - `cost_usd = FloatField(default=0.0)`
  - `duration_seconds = FloatField(default=0.0)`
  - `cards_json = TextField(default="[]")`
  - `diagnostics_json = TextField(default="{}")`
  - `error_message = TextField(default="")`.

- **Migration Peewee :** `src/ankidraft/database/migrations/055_card_eval_tables.py` créant les 4 tables de manière idempotente (`@migrator.create_model` / `if not database.table_exists(...)`) avec `rollback()` complet.

---

### 2. Refactoring mineur dans `WozniakLinterEngine` (`services/ai/linter.py`)

Actuellement, `WozniakLinterEngine.audit_deck()` lit les notes en base Peewee avant d'appeler les 4 détecteurs purs (`_detect_atomicite_issues`, `_detect_katex_issues`, `_detect_cloze_issues`, `_detect_interference_issues`).

- Extraire la méthode statique pure **`WozniakLinterEngine.audit_in_memory_cards(cards: list[dict[str, Any]], note_type: NoteTypeModel | None = None, enable_cloze_audit: bool = True) -> dict[str, Any]`** qui normalise chaque carte candidate via `resolve_audit_front(content, note_type)` (et résout le verso via `"Verso"`, `"Back"`, `"Réponse"` ou le second champ non technique du schéma) puis calcule les 4 catégories + `score_global` via `category_score` et `score_global_from_categories`.
- `audit_deck()` et les 4 détecteurs privés `_detect_*` conservent leurs signatures et comportements existants (`test_linter_refactor.py`).

---

### 3. Service d'évaluation déterministe (`src/ankidraft/services/ai/card_eval_service.py`)

Responsabilités pures et transactionnelles :

1. **Gestion des jeux témoins (`CardEvalRepository` / méthodes de service) :**
   - CRUD des `EvalBenchmarkModel` et `EvalCaseModel` avec validation stricte des bornes **3 à 10 extraits** à l'exécution (`ValueError` explicite si `< 3` ou `> 10`), réordonnancement (`order_index`) et gestion atomique (`db.atomic()`).
2. **Calcul des 5 familles de métriques déterministes sur une sortie d'extrait :**
   - **Validité JSON (`json_valid`) :** la sortie brute (`generated_cards`, `map_reduce_results` ou `last_output`) se parse en structure JSON valide (`list` ou `dict`) sans erreur.
   - **Validité schéma (`schema_valid`) :** `SelfHealingValidator.parse_and_validate(raw, GeneratedCardsContainerSchema)` produit au moins une carte non vide, chaque carte normalisée par `normalize_card_fields(cards, expected_fields)` possède un premier champ (`Recto`/`Front`/champ 0) non vide, et `cards_count` respecte `[expected_min_cards, expected_max_cards]` (si défini).
   - **Score Wozniak structurel (`wozniak_score`) :** appel à `WozniakLinterEngine.audit_in_memory_cards(...)`, retournant `score_global` (0–100) et le détail par catégorie (`atomicite`, `katex`, `cloze`, `interference`) dans `diagnostics_json`.
   - **Taux de doublons intra-lot (`intra_duplicate_rate`, `duplicate_pairs`) :** comparaison par paires sur les cartes générées de l'extrait après `strip_html(...).lower()` via `get_similarity(...)` (`utils/c_bridge.py`, seuil `>= 0.85`). Si `N` cartes ont `D` cartes impliquées dans au moins une paire similaire (`D / max(1, N)`), on stocke `duplicate_pairs` et `intra_duplicate_rate` (0.0 à 1.0).
   - **Tokens & Coût (`tokens`, `cost_usd`) :** résolution prioritaire via `SettingRepository().get_usage_for_ab_run(ab_run_id)` ; repli sur `estimate_run_cost(prompt_tokens_est, completion_tokens_est, llm_config)`.
3. **Comparaison historique & Détection de régression :**
   - `compare_runs(baseline_run_id: int, candidate_run_id: int) -> dict[str, Any]` calcule les deltas (`delta_wozniak`, `delta_json_valid_rate`, `delta_schema_valid_rate`, `delta_duplicate_rate`, `delta_cards`, `delta_tokens`, `delta_cost_usd`, `delta_duration`) et marque `has_regression = True` si `delta_wozniak < 0` ou `delta_json_valid_rate < 0` ou `delta_schema_valid_rate < 0`.
4. **Export Markdown & JSON :**
   - `export_run_to_json(run_id: int) -> str` : export complet structuré (métadonnées benchmark/cible, snapshot sans secret, agrégats, résultats par extrait, diff optionnel vs baseline).
   - `export_run_to_markdown(run_id: int, baseline_run_id: int | None = None) -> str` : rapport lisible avec tableau récapitulatif des KPIs, tableau par extrait, diagnostics Wozniak et table de deltas si une baseline est sélectionnée (cellules échappées pour protéger la syntaxe Markdown).

---

### 4. Exécution asynchrone & Intégration UI dans `ABTestsView`

#### Architecture d'exécution asynchrone (`CardEvalRunner(QRunnable)`)
- **Séparation Thread Worker / Main Thread (critique pour `TokenUsageModel` et SQLite) :**
  - Avant lancement, le Main Thread crée `EvalRunModel(status="running")` et sérialise un instantané immuable des `EvalCaseModel`, des étapes de pipeline/persona et des champs du `NoteTypeModel`.
  - Le `CardEvalRunner` itère sur les 3 à 10 extraits dans un thread pool (`QThreadPool.globalInstance()`), en vérifiant `is_cancelled()` avant chaque extrait, et exécute de façon synchrone dans le worker une instance dédiée de `PipelineOrchestrator(persist_state=False, ab_run_id=f"eval:{run.id}:{case.id}")` via `run()` (qui encapsule `_execute_dag()` dans `telemetry_context`), puis inspecte `orchestrator.state.errors` et l'état d'annulation (puisque `_execute_dag()` capture les exceptions sans les re-lever).
  - **Point de vigilance (`utils.py:150`) :** en mode UI, `log_token_usage()` poste l'insertion `TokenUsageModel` sur le Main Thread via `QTimer.singleShot(0, app, ...)`. Le `CardEvalRunner` émet donc ses résultats bruts par signal Qt (`case_finished`, `run_finished`) vers le Main Thread, qui **seul** écrit `EvalCaseResultModel` / `EvalRunModel` et relit `SettingRepository().get_usage_for_ab_run(ab_run_id)` dans le slot Qt (ou après un cycle d'event loop).

#### Intégration UI (`src/ankidraft/ui/views/ab_tests_view/`)
- Conserver intact l'onglet 0 (`"Laboratoire A/B"`) de `self.ab_panel` (`IdePanel`) et tous les attributs testés par `tests/ui/test_ab_tests_view.py`.
- Ajouter un second onglet non fermable dans `self.ab_panel` : **`"Jeu témoin / Régression"`** hébergeant **`CardEvalTabWidget`** (`src/ankidraft/ui/views/ab_tests_view/widgets/card_eval_widget.py`), puis appeler explicitement **`self.ab_panel.set_active_tab(0)`** (`IdePanel.add_tab()` basculant sinon l'onglet actif sur le dernier ajouté). Le routage `run_primary_action()` lit `self.ab_panel.tabs_bar.current_index`.
- Agencement en deux zones principales :
  1. **Colonne gauche — Jeux témoins & Extraits :** sélecteur/création/suppression de benchmark, liste des 3 à 10 extraits avec ajout manuel ou import depuis un document (`DocumentPickerButton`), édition du titre, texte source et fourchette de cartes attendue, compteur visible (`X / 10 extraits`, avertissement si `< 3`).
  2. **Colonne droite — Cible, Exécution & Comparateur historique :**
     - Sélecteur de cible (`Persona` ou `Pipeline DAG`), moteur LLM (`LLMConfigModel`), type de note cible (`NoteTypeModel`), température / `max_tokens` ;
     - Bouton primaire `Lancer le Jeu Témoin` (aussi routé par `ABTestsView.run_primary_action()` quand l'onglet 1 est actif) + barre de progression `i / N` + bouton `Annuler` ;
     - Tableau d'historique des exécutions (`EvalRunModel`) avec sélecteurs **Baseline** / **Candidat**, bandeau de synthèse des deltas (`Δ Wozniak`, `Δ JSON`, `Δ Doublons`, `Δ Coût`) avec alerte si régression, inspecteur détaillé par extrait, et boutons **Exporter JSON** / **Exporter Markdown**.
- Conformité stricte : `DesignTokens` (thème dynamique via `refresh_theme()`), `self.tr(...)` / `tr(...)` (ADR 0013), typage `mypy` strict 100 % sans `assert` (Bandit B101).

---

## Revue Contradictoire (5 Piliers d'Adversité)

| # | Pilier / Point critiqué | Risque identifié | Décision / Garde-fou retenu |
| :--- | :--- | :--- | :--- |
| 1 | **Réalité BDD Peewee** | Supprimer ou modifier un extrait (`EvalCaseModel`) supprimerait en cascade les anciens résultats historiques (`EvalCaseResultModel`) si `on_delete="CASCADE"` était utilisé partout. | `EvalCaseResultModel.eval_case` utilise `null=True, on_delete="SET NULL"` avec `case_title_snapshot` figé ; seuls `EvalCaseModel -> EvalBenchmarkModel` et `EvalCaseResultModel -> EvalRunModel` sont en `CASCADE`. |
| 2 | **Concurrence Threading / Télémétrie** | `log_token_usage()` utilise `QTimer.singleShot(0, app, ...)` : lire `TokenUsageModel` depuis le thread worker donne `0` token ou une race condition SQLite. | Le calcul pur reste en RAM côté worker ; toute écriture BDD et la lecture `get_usage_for_ab_run` s'exécutent uniquement sur le Main Thread dans les slots Qt (et repli `estimate_run_cost` si aucun appel réel enregistré). |
| 3 | **Duplication Wozniak** | Recoder les règles Wozniak dans `CardEvalService` créerait une dérive avec `WozniakLinterEngine.audit_deck()`. | Extraction de `WozniakLinterEngine.audit_in_memory_cards()` comme source unique de vérité partagée par `audit_deck()` et `CardEvalService`. |
| 4 | **Sécurité / Secrets & Exports** | `config_snapshot_json` ou l'export JSON pourrait sérialiser un champ `api_key` de `LLMConfigModel`. | Liste blanche explicite des champs sérialisés (`provider`, `model_id`, `display_name`, `temperature`, `max_tokens`, `prompt_sha256`) ; aucune clé API ni secret exporté. |
| 5 | **Stabilité `ABTestsView`** | Alourdir `ab_tests_view/view.py` (1 828 lignes) ou casser les attributs inspectés par `test_ab_tests_view.py`. | Isolation du nouvel onglet dans `ab_tests_view/widgets/card_eval_widget.py` ; onglet 0 et signaux/attributs existants inchangés. |

---

## Décisions de Test

Tous les appels LLM seront intégralement mockés de manière déterministe (`LLMProvider` factice retournant des payloads JSON contrôlés valides, invalides, dupliqués ou violant Wozniak).

1. **Tests unitaires services & BDD (`tests/services/ai/test_card_eval_service.py`) :**
   - Migration `055_card_eval_tables.py` (`migrate` + `rollback`) et cascades Peewee (`EvalBenchmarkModel` → `EvalCaseModel` / `EvalRunModel` → `EvalCaseResultModel`, préservation `SET NULL` sur suppression d'un `EvalCaseModel` ou `PersonaModel`).
   - Validation des bornes **3 à 10 extraits** (refus `< 3`, refus `> 10`, succès entre 3 et 10).
   - Calcul déterministe des 5 métriques sur cas limites : JSON cassé (`json_valid=False`), JSON valide mais champs manquants (`schema_valid=False`), cartes non atomiques / KaTeX déséquilibré (`wozniak_score < 100` via `audit_in_memory_cards`), cartes quasi-identiques intra-lot (`intra_duplicate_rate > 0`), calcul coût via `estimate_run_cost` et `get_usage_for_ab_run`.
   - `compare_runs()` (détection `has_regression=True/False` et calcul exact des deltas).
   - `export_run_to_json()` et `export_run_to_markdown()` (structure, absence de secrets, échappement Markdown).
2. **Tests headless Qt (`tests/ui/test_card_eval_ui.py` + `tests/ui/test_ab_tests_view.py`) :**
   - Non-régression de `test_ab_tests_view.py` (onglet 0 intact).
   - Création/ajout/suppression d'extraits dans l'onglet `"Jeu témoin / Régression"`, blocage du lancement sous 3 extraits.
   - Exécution complète sur un benchmark de 3 extraits avec un `LLMProvider` mocké via `QThreadPool`, annulation en cours de lot, affichage du tableau d'historique et comparaison `Baseline` vs `Candidat`.
3. **Validation globale :** `uv run python script/verify.py --no-tests` puis `uv run pytest tests/services/ai/test_card_eval_service.py tests/ui/test_card_eval_ui.py tests/ui/test_ab_tests_view.py`.

---

## Hors Périmètre (Out of Scope)

- Évaluation par « LLM-as-a-Judge » (explicitement exclue pour garantir déterminisme, rapidité et coût nul d'évaluation).
- Exposition d'outils MCP FastMCP dédiés au `Card Eval` (pourra faire l'objet d'un ticket ultérieur distinct une fois le service stabilisé).
- Découpage MVVM complet de l'onglet 0 existant de `ABTestsView` (ADR 0003).
- Import/export de jeux témoins en formats externes tiers (CSV/HuggingFace datasets).
