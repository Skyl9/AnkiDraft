# Spécification Technique — Durcissement Progressif du Typage Strict `mypy` sur `ankidraft.ui.*`

> **Ticket source :** `ankidraft_obsidian/Tickets/ticket-actif/Qualite - Durcissement Progressif Mypy sur l UI.md`<br>
> **Portée :** `pyproject.toml`, `src/ankidraft/ui/**`, annotations de modèles Peewee dans `src/ankidraft/database/models/`, et tests UI associés (`tests/ui/`).  
> **État de référence mesuré le 2026-12-06 :** `mypy src/ankidraft` retourne `0` erreur avec l'override actuel ; sans l'override `ankidraft.ui.*`, `mypy` relève **636 erreurs** sur **97 des 318 fichiers** de `src/ankidraft/ui/` (**221 fichiers, soit 69,5 %, sont déjà conformes à 100 %**).

---

## Problématique (Problem Statement)

Le backend d'AnkiDraft (`src/ankidraft/` hors `ui/` et `database/migrations/`) applique le typage strict (`disallow_untyped_defs = true`, `check_untyped_defs = true`, `warn_redundant_casts = true`, `warn_unused_ignores = true`). En revanche, `pyproject.toml` (lignes 140–154) maintient un passe-droit global sur `ankidraft.ui.*` qui :

1. Désactive `disallow_untyped_defs` sur l'intégralité des 318 fichiers UI ;
2. Masque 8 codes d'erreur critiques (`attr-defined`, `assignment`, `method-assign`, `arg-type`, `union-attr`, `operator`, `call-arg`, `index`).

Cet override global entraîne trois risques concrets :
- **Bugs latents non détectés statiquement :** des défauts réels d'exécution sont actuellement masqués dans l'UI — par exemple un import inexistant dans un bloc `except` (`from ankidraft.ui.widgets.toast import log_and_notify_error` dans `views/documents_view/view.py:2125`), des appels à des méthodes inexistantes (`CardModelIO.duplicate` et `CardModelIO.delete_model` dans `components/model_select_window.py:305,333`), une écriture d'attribut non persisté (`doc.word_count` sur `DocumentModel` dans `views/documents_view/view.py:2336`), ou un appel invalide à `cls.tr("Erreur")` au lieu de `tr("Erreur")` (`dialogs/doc_reader_dialog.py:438`).
- **Érosion des modules déjà propres :** 221 fichiers UI (soit 69,5 % du périmètre, dont 100 % de `shortcuts/`, `style_engine/` et `viewmodels/`) respectent déjà le mode strict, mais ne bénéficient d'aucune protection contre les régressions de typage ni sur les fichiers existants ni sur les nouveaux fichiers créés.
- **Écrasement silencieux de méthodes Qt :** 11 classes UI écrasent la méthode native `QWidget.scroll(dx, dy)` par un attribut `self.scroll = QScrollArea(...)`, masqué par `method-assign` (9 onglets sous `widgets/settings_modal/tabs/`, plus `components/sidebar.py` et `views/documents_view/widgets/figures_gallery.py`).

Supprimer brutalement l'override `ankidraft.ui.*` déclencherait 636 erreurs d'un bloc et bloquerait la porte canonique `script/verify.py`.

---

## Solution proposée

Mettre en œuvre une stratégie de **cliquet granulaire et résorption par lots** en 3 axes :

1. **Verrouillage immédiat des acquis (Lot 0) :** remplacer dans `pyproject.toml` l'override générique `module = "ankidraft.ui.*"` par deux overrides nominatifs listant **exclusivement les modules non encore conformes** (27 modules pour `disallow_untyped_defs = false`, 79 modules pour `disable_error_code`). Tout fichier déjà propre (221 fichiers) et tout nouveau fichier créé sous `src/ankidraft/ui/` passent instantanément sous régime strict 100 %.
2. **Formalisation des conventions de typage Qt / PySide6 / Peewee / Bandit :** documenter des motifs sûrs, homogènes et compatibles avec `bandit` (`B101` actif) et l'ADR 0013 (i18n `tr()`), en proscrivant les `type: ignore` larges et les `assert` en code de production.
3. **Résorption incrémentale en 5 lots applicatifs (Lots 1 à 5) :** traiter chaque lot de façon autonome, avec correction des bugs latents découverts, exécution des tests headless Qt ciblés et retrait progressif des modules dans `pyproject.toml` jusqu'à disparition totale de tout override `ankidraft.ui.*`.

---

## État des lieux mesuré (`mypy` strict sur `src/ankidraft/ui`)

Mesure réalisée via `.venv/bin/mypy` avec la configuration stricte de `pyproject.toml` sans l'override `ankidraft.ui.*` :

- **Périmètre total :** 318 fichiers `.py` · 125 359 lignes · **221 fichiers propres (69,5 %)** · **97 fichiers en erreur (30,5 %)** · **636 erreurs** · **12** `# type: ignore` existants (dans 5 fichiers).

### Répartition par code d'erreur

| Code `mypy` | Occurrences | Part | Cause dominante observée |
| :--- | :---: | :---: | :--- |
| `no-untyped-def` | 165 | 25,9 % | Signatures de méthodes/slots sans annotations (concentré dans 27 fichiers) |
| `attr-defined` | 151 | 23,7 % | `peewee.Query` au lieu de `ModelSelect` (33), écrasement `self.scroll` (~40), attributs FK `_id` / backrefs Peewee manquants, `hasattr` sur `QWidget` |
| `union-attr` | 135 | 21,2 % | Retours optionnels Qt (`QLayoutItem \| None`, `QTreeWidgetItem \| None`, `QAbstractItemView \| None`, `QWidget \| None`) |
| `arg-type` | 86 | 13,5 % | Passage direct d'objets `... \| None`, `object` dans `eventFilter`, ou types `object` issus de `SettingsService` |
| `assignment` | 56 | 8,8 % | Réassignations de variables avec `None` ou sous-classes distinctes, `self.scroll = QScrollArea(...)`, fallbacks `QtMultimedia` |
| `method-assign` | 17 | 2,7 % | `self.scroll = QScrollArea(...)` (9 fichiers) et monkey-patching de `mousePressEvent` / `keyPressEvent` |
| `operator` | 13 | 2,0 % | Opérations arithmétiques/comparaisons sur valeurs `Any \| None` ou `object` |
| `index` | 11 | 1,7 % | Indexation de variables réutilisées entre modèle Peewee et `dict` (`segment_inspector_widget.py`, `layout_grid_selector.py`) |
| `call-arg` | 2 | 0,3 % | `cls.tr("Erreur")` sur `QObject` (`doc_reader_dialog.py:438`), `setCheckState(state)` à 1 argument (`delimitation_dialog.py:3906`) |

### Répartition par sous-package

| Sous-package | Fichiers (Propres / Total) | LOC | Erreurs | `type: ignore` existants | Priorité |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `shortcuts` | 4 / 4 | 1 486 | **0** | 0 | Déjà conforme (Lot 0) |
| `style_engine` | 6 / 6 | 3 371 | **0** | 0 | Déjà conforme (Lot 0) |
| `viewmodels` | 10 / 10 | 1 581 | **0** | 0 | Déjà conforme (Lot 0) |
| `layouts` | 5 / 7 | 1 149 | **2** | 0 | Lot 1 |
| `widget_gallery` | 9 / 12 | 2 550 | **4** | 0 | Lot 1 |
| `<racine>` (`main_window.py` + 4) | 4 / 5 | 2 070 | **19** | 0 | Lot 0 (4 fichiers) + Lot 2 (`main_window.py`) |
| `models` | 2 / 6 | 2 430 | **40** | 0 | Lot 1 |
| `dialogs` | 28 / 37 | 16 352 | **45** | 0 | Lot 2 (8 fichiers, 19 err) + Lot 5 (`document_scope_dialog.py`, 26 err) |
| `components` | 43 / 63 | 16 662 | **133** | 0 | Lot 3 (`sidebar.py`) + Lot 4 |
| `views` | 80 / 107 | 52 834 | **175** | 5 | Lot 3 (`method-assign`) + Lot 5 |
| `widgets` | 30 / 61 | 24 874 | **218** | 7 | Lot 3 (`settings_modal/*`) + Lot 4 |

---

## User Stories (Extensives)

1. **En tant que** développeur ou agent intervenant sur un fichier UI déjà conforme (ou un nouveau widget), **je veux** que `mypy` m'empêche immédiatement d'introduire des fonctions non typées ou des erreurs de types, **afin de** bloquer toute nouvelle dette de typage dès l'exécution de `script/verify.py`.
2. **En tant que** mainteneur des modèles Qt/Peewee (`ankidraft.ui.models`), **je veux** que les requêtes passées aux modèles virtuels et au moteur de tri soient typées avec `peewee.ModelSelect`, **afin d'** éliminer les faux positifs `attr-defined` sur `.join()`, `.group_by()`, `.count()` et `.switch()`.
3. **En tant que** développeur travaillant sur les vues et dialogues PySide6, **je veux** disposer de conventions explicites et validées par `bandit` et `mypy` pour traiter les retours `| None`, `QLayoutItem`, `QTreeWidgetItem`, les `Protocol` de vues et les fallbacks `QtMultimedia`, **afin de** ne pas introduire de `# type: ignore` globaux ou de `assert` rejetés par la porte de sécurité.
4. **En tant que** responsable qualité AnkiDraft, **je veux** que le chantier soit découpé en lots atomiques et indépendants mettant au jour et corrigeant les bugs latents (imports cassés, appels de méthodes absentes, écrasement de `QWidget.scroll`), **afin de** sécuriser le runtime sans jamais paralyser le flux de livraison.

---

## Décisions d'Implémentation

### 1. Architecture du cliquet dans `pyproject.toml` (Lot 0)

- **Suppression de l'override large :** retirer `module = "ankidraft.ui.*"` de `pyproject.toml`.
- **Remplacement par deux overrides nominatifs transitoires :**
  1. Un bloc `[[tool.mypy.overrides]]` avec `disallow_untyped_defs = false` listant uniquement les 27 modules présentant encore `[no-untyped-def]`.
  2. Un bloc `[[tool.mypy.overrides]]` avec `disable_error_code = [...]` listant uniquement les 79 modules présentant encore des erreurs hors `no-untyped-def`.
- **Règle d'or :** il est strictement interdit d'ajouter un nouveau module dans ces deux listes lors des évolutions produit ; chaque lot retire ses modules traités jusqu'à suppression complète des deux blocs.
- **Validation empirique :** ce découpage a été testé en simulation contre les 570 fichiers source de `src/ankidraft` (`mypy` retourne `0` erreur).

### 2. Conventions canoniques de typage UI (PySide6, Peewee, Bandit, i18n)

#### A. Garde-fous `None` et `Bandit B101`
- **Interdiction de `assert` en production (`src/ankidraft/ui/`) :** le ticket initial mentionnait `assert ... is not None`, mais `bandit -c pyproject.toml -r src/` est actif dans `script/verify.py` et ne skippe pas `B101` (`assert_used`). Utiliser exclusivement :
  - **Clauses de garde :** `if item is None: continue` (ou `return`).
  - **Rétrécissement explicite :** `widget = item.widget() if item is not None else None; if widget is not None: widget.deleteLater()`.
  - **Variables locales typées** pour remplacer `hasattr`/`getattr` non narrés par `mypy` (ex. `raw_path = getattr(self.doc, "file_path", None); if isinstance(raw_path, str) and raw_path: ...`).

#### B. Contrats entre `MainWindow`, `BaseLayout` et vues (`Protocol`)
- Remplacer les appels dynamiques gardés par `hasattr(current_widget, "save")` dans `main_window.py` (13 `union-attr`) par des `Protocol` explicites (`@runtime_checkable` ou `getattr` typé avec `callable(...)`) définis dans `src/ankidraft/ui/protocols.py` ou localement :
  - Exemples : `_SavableView`, `_PrimaryActionView`, `_SearchableView`.
- Unifier les classes dupliquées incompatibles (ex. `ClickableLabel` défini séparément dans `components/sidebar.py` et `components/topbar.py`, causant l'erreur dans `layouts/ide_layout.py:78`), en gardant la compatibilité avec `widget_gallery/families/components.py` (`_CLASS_ID_OVERRIDES`) et `tests/ui/test_widget_gallery.py` (ou en typant `logo_icon: QLabel` sur `Sidebar`).

#### C. Méthodes Qt, événements et écrasement de `QWidget.scroll`
- **Interdiction d'écraser `QWidget.scroll(dx, dy)` :** renommer `self.scroll` en `self.scroll_area` dans les 11 classes concernées (`components/sidebar.py`, `views/documents_view/widgets/figures_gallery.py`, et les 9 onglets sous `widgets/settings_modal/tabs/`), et mettre à jour les tests (`tests/ui/test_settings_modal.py:732`).
- **Interdiction d'écraser `QWidget.layout()` :** corriger `self.layout = QVBoxLayout(self)` dans `dialogs/addon_manager_dialog.py:197`.
- **Interdiction du monkey-patching d'événements (`method-assign`) :** remplacer `widget.mousePressEvent = ...` et `widget.keyPressEvent = ...` (`layouts/dashboard_layout.py:134`, `components/inputs.py:537`, `batch_queue_table.py:164`, `batch_activity_log.py:232`, `album_viewer.py:141`, `addon_manager_dialog.py`) par une sous-classe dédiée (ex. `ClickableLabel`) ou un `eventFilter(watched: QObject, event: QEvent) -> bool` conforme aux signatures PySide6.
- **LSP sur widgets dérivés :** dans `DocumentStructureTreeWidget` / `SectionTreeWidgetItem` (`delimitation_dialog.py`), conserver la signature canonique `setCheckState(self, column: int, state: Qt.CheckState) -> None` (ou appeler explicitement `item.setCheckState(0, state)` et `self.sections_list.itemWidget(item, 0)`).

#### D. Modèles et requêtes Peewee (`types-peewee`)
- **Type des requêtes :** utiliser `peewee.ModelSelect[Any]` (et non `peewee.Query`) pour toute requête passée à `apply_query_sorting`, `BasePaginatedPeeweeModel`, `VirtualChunkListModel` et `NoteTableModel`.
- **Attributs de clés étrangères `_id` et backrefs :** déclarer explicitement les annotations de type (sans valeur par défaut, à l'image de `NoteModel` et `CardModel` dans `database/models/cards.py`) sur les modèles Peewee qui en sont dépourvus (`NoteVersionModel.note_id`, `DeckModel.parent_deck_id`, `PersonaModel.folder_id`/`llm_config_id`, `PipelineStepModel.pipeline_id`, `PipelineRunModel.pipeline_id`, `DocumentModel.folder_id`/`chunks`/`pages`, `StagedBundleModel.patches`).
- **Requêtes agrégées avec `.alias(...)` :** ne jamais ajouter de pseudo-champ sur le modèle Peewee pour un alias SQL (`fn.COUNT(...).alias("card_count")` dans `documents_view/view.py:2525`) ; consommer via `.tuples()` ou `.namedtuples()` (ou `cast(Any, row)`).
- **Champs inexistants :** toute référence à un attribut absent du schéma réel (ex. `doc.word_count` dans `documents_view/view.py:2336`) doit être corrigée/supprimée plutôt que masquée.

#### E. Fallbacks optionnels (`QtMultimedia`, `QtPdf`) et `type: ignore`
- Pour les imports optionnels (`QAudioOutput`, `QMediaPlayer`, `QMediaDevices`, `QPdfView`), préférer une déclaration explicite `QAudioOutput: type[Any] | None` (ou `if TYPE_CHECKING:`) au motif `QAudioOutput = None # type: ignore[misc]`, qui devient invalide dès que `assignment` est réactivé.
- Tout `# type: ignore[code]` résiduel doit être ciblé sur un code précis et justifié en commentaire inline (zéro `# type: ignore` générique sans code).

#### F. Internationalisation (`ADR 0013`)
- Dans les méthodes de classe (`@classmethod`) ou fonctions hors `QObject`, ne jamais appeler `cls.tr(...)` (`doc_reader_dialog.py:438`) ; utiliser la fonction `tr(...)` du module d'i18n.

### 3. Plan de découpage en lots incrémentaux

| Lot | Périmètre cible | Fichiers / Erreurs résorbées | Sous-packages libérés à 100 % |
| :--- | :--- | :---: | :--- |
| **Lot 0** | `pyproject.toml` : bascule granulaire (retrait de `ankidraft.ui.*`) | 0 modifié (221 propres protégés) | `shortcuts`, `style_engine`, `viewmodels`, 4/5 `<racine>` |
| **Lot 1** | `layouts/` (2), `widget_gallery/` (3), `models/` (4) + annotations FK/backref Peewee (`cards.py`, `ai.py`, `pipelines.py`, `rag.py`) | 9 fichiers · **46** | `layouts`, `widget_gallery`, `models` |
| **Lot 2** | `main_window.py` (`Protocol`) + `dialogs/` (8 fichiers hors `document_scope_dialog.py`) | 9 fichiers · **38** | `<racine>` (complet) |
| **Lot 3** | Éradication des `method-assign` (`self.scroll` → `self.scroll_area`, `eventFilter`) + `settings_modal/` (11 fichiers) + 6 autres fichiers UI | 17 fichiers · **135** | `settings_modal/*` |
| **Lot 4A** | Résorption du reste de `components/` (18 fichiers hors `sidebar.py` et `inputs.py` traités en Lot 3) | 18 fichiers · **121** | `components` |
| **Lot 4B** | Résorption du reste de `widgets/` (20 fichiers hors `settings_modal/*`) | 20 fichiers · **115** | `widgets` |
| **Lot 5A** | `dialogs/document_scope_dialog.py` + `views/documents_view/` (`delimitation_dialog.py`, `view.py`, `tree_widget.py`, `audio_player.py`) | 5 fichiers · **65** | `dialogs` |
| **Lot 5B** | Reste de `views/` (19 fichiers) + suppression finale des overrides `ankidraft.ui` dans `pyproject.toml` | 19 fichiers · **116** | `views` (100 % `ankidraft.ui` strict) |

---

## Revue Contradictoire (5 Piliers d'Adversité)

| # | Pilier / Point critiqué | Risque identifié | Décision / Garde-fou retenu |
| :--- | :--- | :--- | :--- |
| 1 | **Réalité BDD Peewee** | Ajouter `word_count` ou `card_count` sur `DocumentModel`/`NoteChunkLinkModel` pour calmer mypy masquerait des bugs réels (attribut non persisté / alias SQL). | Interdiction de déclarer des faux attributs sur les modèles ; distinction stricte entre vraies FK/backrefs Peewee (`_id`, `backref`) et alias SQL (`.tuples()`/`.namedtuples()`) ou bugs à corriger. |
| 2 | **Sécurité / Bandit `B101`** | Le ticket suggérait `assert ... is not None`, or `bandit` échoue sur `B101` dans `src/` via `script/verify.py`. | Proscription formelle de `assert` dans `src/ankidraft/ui/` ; usage obligatoire de clauses de garde `if x is None:`. |
| 3 | **Effet de bord `self.scroll`** | Renommer `self.scroll` en `self.scroll_area` dans `settings_modal/tabs/` casse `tests/ui/test_settings_modal.py:732`. | Le Lot 3 inclut obligatoirement la recherche et la migration de tous les appelants et tests (`tests/ui/`) accédant à `.scroll`. |
| 4 | **Performance `verify.py`** | Une longue liste de modules dans `pyproject.toml` pourrait dégrader le temps d'exécution sous le timeout de 120 s. | Mesuré expérimentalement : `mypy` avec les deux listes granulaires s'exécute sans régression de temps notable et retourne `EXIT: 0` sur les 570 fichiers. |
| 5 | **Bugs latents cachés** | `CardModelIO.duplicate`/`delete_model` (`model_select_window.py`) et `toast.log_and_notify_error` (`documents_view/view.py`) sont de vrais bugs runtime. | Chaque bug réel découvert est corrigé (ou documenté avec test unitaire/UI) dans son lot plutôt que contourné par `getattr`/`type: ignore`. |

---

## Décisions de Test

À chaque lot (du Lot 0 au Lot 5), la validation suit le principe de parcimonie de `script/verify.py` :
1. **Contrôle statique obligatoire après chaque modification :**
   - `uv run python script/verify.py --no-tests` (inclut `ruff-check`, `ruff-format`, `mypy src/ankidraft`, `bandit -c pyproject.toml -r src/`).
   - Vérification qu'aucun `# type: ignore` non justifié ni aucun `assert` n'a été introduit dans `src/ankidraft/ui/`.
2. **Tests unitaires et headless Qt ciblés par lot** (`QT_QPA_PLATFORM=offscreen`, `ANKIDRAFT_MOCK_WEBENGINE=1`) :
   - **Lot 1 :** `uv run pytest tests/ui/test_virtualization.py tests/ui/test_sorting_engine.py tests/ui/test_dual_mode_table.py tests/ui/test_layouts.py tests/ui/test_widget_gallery.py`
   - **Lot 2 :** `uv run pytest tests/ui/test_main_window.py tests/ui/test_doc_reader_dialog.py tests/ui/test_card_export_dialog.py tests/ui/test_change_note_type_dialog.py tests/ui/test_leech_wozniak_split_dialog.py tests/ui/test_smart_merge_dialog.py tests/ui/dialogs/test_tag_hygiene_dialog.py tests/ui/test_addon_settings.py`
   - **Lot 3 :** `uv run pytest tests/ui/test_settings_modal.py tests/ui/test_batch_views.py tests/ui/test_figures_gallery.py tests/ui/test_album_viewer_zoom_pan.py` (et suite `test_album_*.py`, `test_sidebar_crap_coverage.py`)
   - **Lot 4A & Lot 4B :** tests ciblés sur `components/` et `widgets/` (`tests/ui/components/`, `tests/ui/widgets/`, `tests/ui/test_model_select_window.py`, `tests/ui/test_deck_select_window.py`, etc.)
   - **Lot 5A & Lot 5B :** tests ciblés sur `document_scope_dialog` / `views/` (`tests/ui/test_scope_mode_exclusivity_ui.py`, `tests/ui/test_documents_view.py`, `tests/ui/test_dashboard_view.py`, `tests/ui/test_analysis_view.py`, etc.), suivis en clôture du Lot 5B de la porte complète `uv run python script/verify.py`.
3. **Tests de non-régression pour bugs réels corrigés :** ajouter un test unitaire ou headless Qt ciblé pour chaque bug réel découvert et corrigé (`documents_view` sauvegarde/renommage dossier, `model_select_window` duplication/suppression, `doc_reader_dialog` guide introuvable).

---

## Hors Périmètre (Out of Scope)

- Refactoring architectural massif des vues monolithiques (ex. découpage complet de `delimitation_dialog.py` ou `document_scope_dialog.py` en sous-widgets MVVM, qui relève de l'ADR 0003 et non du typage strict).
- Activation de `disallow_untyped_defs = true` sur `ankidraft.database.migrations.*` (override distinct et intentionnel dans `pyproject.toml:137-138`).
- Typage des fichiers de tests sous `tests/` (`pyproject.toml` limite la cible `mypy` à `src/ankidraft`).
- Ajout de règles `disable_error_code` globales ou de nouveaux stubs tiers non justifiés.
