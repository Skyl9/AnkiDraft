# Catalogue Sur-Exhaustif des Vues, États & Captures Maquette

Ce document recense **l'intégralité des vues, sous-onglets, panneaux, overlays, modales et états visuels** d'AnkiDraft (`src/ankidraft/ui/`), ainsi que leur correspondance directe avec les écrans de **Maquette Studio** (`maquette_all/apps/ankidraft/`) et leur automatisation via `script/capture_catalog.py`.

> **Objectif** : fournir une référence unique et exploitable permettant de capturer automatiquement chaque état de l'application réelle en mode headless (`QT_QPA_PLATFORM=offscreen`), avec une nomenclature sémantique et des métadonnées (`_view.json`, `manifest.json`, `INDEX.md`) prêtes à piloter la refonte des maquettes.

---

## 1. Vue d'ensemble du périmètre UI

| Catégorie | Dossier de sortie | Volume recensé | Cible Maquette Studio |
| :--- | :--- | :--- | :--- |
| **A. Shell, 4 Layouts & Overlays globaux** | `00_shell/` | 4 layouts + 11 états d'overlays/popups | `views/layout.html` + chrome global |
| **B. 11 Vues Métier principales** | `01_dashboard/` à `11_ab-tests/` | 11 vues · 28+ sous-onglets · ~80 états | `views/*.html` (11 vues) |
| **C. Modale Paramètres (`SettingsModal`)** | `12_settings/` | 10 onglets (9 + 1 dev) + Recherche + Dirty | `views/settings.html` |
| **D. Modales, Dialogues, Sélecteurs & Wizards** | `13_modals/` | ~68 fenêtres secondaires & drawers | Modales et tiroirs par vue |

---

## 2. Catégorie A — Shell Global, 4 Layouts & Overlays (`00_shell/`)

### 2.1 Les 4 Dispositions (`src/ankidraft/ui/layouts/`)

| ID de capture | Classe & Fichier | Sens métier / États couverts |
| :--- | :--- | :--- |
| `shell__layout__ide-expanded` | `IdeLayout` (`ide_layout.py`) | Disposition par défaut : TopBar pleine largeur (`60px`), Sidebar dépliée (`260px`), fil d'Ariane, Token Tracker, cloche notifications. |
| `shell__layout__ide-collapsed` | `IdeLayout` (`ide_layout.py`) | Sidebar rétractée (`68px`), icônes et pastilles `NavBadge` visibles. |
| `shell__layout__ide-update-badge` | `IdeLayout` + `TopBar` (`components/topbar.py`) | Badge de mise à jour disponible activé dans la TopBar. |
| `shell__layout__macos` | `MacosLayout` (`macos_layout.py`) | Barre supérieure unifiée (`54px`), zéro sidebar, sélecteur segmenté horizontal `MacosSegmentButton`. |
| `shell__layout__dashboard` | `DashboardLayout` (`dashboard_layout.py`) | En-tête `AnkiDraft Portal` + rangée horizontale de cartes-onglets `DashboardTabButton`. |
| `shell__layout__glassmorphism` | `GlassmorphismLayout` (`glass_layout.py`) | En-tête flottant translucide, pilules `GlassTabButton`, surfaces verre givré. |

### 2.2 Overlays, Bandeaux & Popups globaux (`src/ankidraft/ui/widgets/`)

| ID de capture | Classe & Fichier | États visuels |
| :--- | :--- | :--- |
| `shell__command-palette__default` | `CommandPalette` (`command_palette.py`) | Palette `⌘K` / `Ctrl+K` ouverte (liste complète des vues & actions). |
| `shell__command-palette__filtered` | `CommandPalette` (`command_palette.py`) | Recherche active filtrée / aucun résultat. |
| `shell__omnibox__suggestions` | `Omnibox` (`omnibox.py`) | Popup recherche globale (cartes, documents, vues). |
| `shell__notifications__populated` | `NotificationMenuPopup` (`notification_menu.py`) | Liste d'alertes proactives sous la cloche TopBar. |
| `shell__notifications__empty` | `NotificationMenuPopup` (`notification_menu.py`) | État vide (aucune alerte). |
| `shell__reindex-banner__running` | `ReindexActivityBanner` (`reindex_activity_banner.py`) | Bandeau global persistant de réindexation RAG (progression + Annuler). |
| `shell__mcp-status__states` | `MCPStatusWidget` (`mcp_status_widget.py`) | 4 états : `stopped`, `running`, `mutating` (flash), `error` + mode replié. |
| `shell__toasts__all-levels` | `Toast` (`toast.py`) | 4 niveaux (`SUCCESS`, `INFO`, `WARNING`, `ERROR`) avec barre de décompte. |
| `shell__tour-guide__active` | `TourBubble` + `TourCompanionCard` (`tour_guide.py`) | Visite guidée interactive (bulle contextuelle + carte compagnon). |
| `shell__overlay__profile-switch` | `ProfileSwitchOverlay` (`profile_switch_overlay.py`) | Overlay semi-transparent avec spinner pendant un changement de profil. |
| `shell__overlay__theme-transition` | `ThemeTransitionOverlay` (`theme_transition_overlay.py`) | Overlay de transition lors d'un changement de thème à chaud. |

---

## 3. Catégorie B — Les 11 Vues Métier Principales (`_view_registry`)

### 3.1 `01_dashboard` — Tableau de bord (`DashboardView`) → `views/dashboard.html`
- **Source Qt** : `src/ankidraft/ui/views/dashboard_view.py`
- **Structure** : `QSplitter` horizontal 65/35 — Gauche : `IdePanel("Accueil")` (`HeroBanner`, `IntroSandboxBanner` ou `OnboardingChecklist`, 4 `ActionButtons`, `DropZone`, `ProactiveDiagnostics`). Droite : 3 `IdePanel` verticaux (`Supervision & Santé` 2×2 KPIs, `Rétention & Charge` courbe FSRS, `Activité Récente`).
- **États** :
  - `dashboard__default__populated` : Profil peuplé, KPIs verts/jaunes, courbe FSRS, activité récente, diagnostics conformes.
  - `dashboard__empty__fresh-profile` : Profil vierge (0 carte, 0 doc), `OnboardingChecklist` dépliée `0/4`, `ActivityEmptyState` pointillé.
  - `dashboard__onboarding__in-progress` : Checklist d'onboarding en cours (`2/4`) vs repliée (`4/4`).
  - `dashboard__sandbox__intro-example` : Mode Découverte (`intro-example`) avec `IntroSandboxBanner` + `TourHubWidget`.
  - `dashboard__diagnostics__alerts` : Cartes de diagnostics `info`, `warning` et `danger` + KPI Wozniak critique (`<70%`) et doublons (`>0`).

### 3.2 `02_creation` — Studio de Création (`CreationView`) → `views/creation.html`
- **Source Qt** : `src/ankidraft/ui/views/creation_view/view.py`
- **Structure** : `main_splitter` horizontal — Gauche `config_panel` (2 onglets : `Explorateur`, `Config IA`) ; Droite `center_splitter` vertical (Haut `source_panel` multi-onglets documents, Bas `results_panel` 3 onglets : `Cartes Générées`, `Journal d'Exécution`, `Journal des Erreurs`).
- **États** :
  - `creation__hub__initial-empty` : `CreationHubWidget` initial, 0 carte générée.
  - `creation__config-ia__default` : Onglet `Config IA` (`SegmentInspectorWidget`, moteur, pipeline, modèle, deck).
  - `creation__config-ia__advanced-vision-open` : `VisionCard` et paramètres avancés dépliés.
  - `creation__source__markdown-preview` : Document ouvert dans `DocumentEditorTab` en mode aperçu Markdown.
  - `creation__source__markdown-raw` : Document ouvert en mode Markdown brut (`raw_editor`).
  - `creation__source__pdf-viewer` : Document PDF ouvert dans `pdf_container`.
  - `creation__source__album-viewer` : Album visuel / document audio ouvert.
  - `creation__results__populated-preview` : Table des cartes générées + `FlashcardPreview` à droite.
  - `creation__results__running-logs` : Onglet `Journal d'Exécution` actif (logs streaming, bouton Annuler).
  - `creation__results__errors-tab` : Onglet `Journal des Erreurs` (`TAB_INDEX_ERRORS = 2`).

### 3.3 `03_edition` — Édition & Navigateur (`EditionView`) → `views/edition.html`
- **Source Qt** : `src/ankidraft/ui/views/edition_view/view.py`
- **Structure** : Barre de filtres/outils (toggle `Notes`/`Cartes`, recherche, drapeau, statut, tri, tags, type de note, import/export) + `main_splitter` vertical (Haut `table_container` virtualisée repliable ; Bas `editor_stack` : placeholder ou `EditorToolbarWidget` + champs + `NoteTagsEditor` + `SourceBadge` + `preview_container` repliable).
- **États** :
  - `edition__notes__empty-collection` : Collection vide, placeholder éditeur (index 0).
  - `edition__notes__no-selection` : Table peuplée, aucune ligne sélectionnée.
  - `edition__notes__selected-editing` : Note sélectionnée, champs + tags + `SourceBadge` + prévisualisation Anki.
  - `edition__cards__mode-cards` : Mode `Cartes` (`_display_mode = cards`) avec colonnes drapeaux/statuts.
  - `edition__notes__multi-selection` : Sélection multiple (actions groupées actives).
  - `edition__notes__filtered-search` : Filtres actifs (recherche texte, tags, drapeau, statut).
  - `edition__layout__table-collapsed` : Table repliée (édition plein écran).
  - `edition__layout__preview-hidden` : Prévisualisation masquée.

### 3.4 `04_analysis` — Analyse & Audit IA (`AnalysisView`) → `views/analysis.html`
- **Source Qt** : `src/ankidraft/ui/views/analysis_view/view.py`
- **Structure** : `IdePanel` à 4 onglets (`wozniak_tab`, `sources_tab`, `tokens_srs_tab`, `duplicates_merge_tab`).
- **États** :
  - `analysis__wozniak__initial-empty` : Onglet 0 sans paquet analysé.
  - `analysis__wozniak__anomalies-list` : Anomalies Wozniak détectées + filtres catégories + actions Appliquer/Ignorer.
  - `analysis__wozniak__cloze-banner` : Bannière contextuelle `cloze_banner` active.
  - `analysis__wozniak__all-clean` : 0 anomalie (état conforme).
  - `analysis__documents__grid-overview` : Onglet 1 Page 0 : barre KPIs (couverture, orphelines) + grille/liste filtrable.
  - `analysis__documents__grid-empty` : Onglet 1 Page 0 vide.
  - `analysis__documents__inspector` : Onglet 1 Page 1 : `DocumentInspectorPanel` (chunks + cartes liées + exclusions/neutralisations).
  - `analysis__tokens-srs__populated` : Onglet 2 : coûts/jetons LLM + table des sangsues (`table_leeches`).
  - `analysis__tokens-srs__empty` : Onglet 2 vide.
  - `analysis__duplicates__empty` : Onglet 3 : 0 doublon (`empty_state`).
  - `analysis__duplicates__conflict-selected` : Onglet 3 : paires en conflit + `merge_inspector`.

### 3.5 `05_consultant` — Serveur MCP & Agents (`MCPServerView`) → `views/consultant.html`
- **Source Qt** : `src/ankidraft/ui/views/consultant_view/view.py` + `widgets/mcp_dashboard_widget.py`
- **Structure** : `SegmentedTabBar` à 5 sous-onglets (`supervision`, `garde_fou`, `catalogue`, `telemetrie`, `workspaces`).
- **États** :
  - `consultant__supervision__stopped` / `consultant__supervision__running` / `consultant__supervision__context-banner` (Sous-onglet 0, 6 sous-onglets clients : `claude`, `agy`, `cursor`, `curl`, `claude_code`, `windsurf`).
  - `consultant__garde-fou__empty` (Sous-onglet 1, aucune proposition).
  - `consultant__garde-fou__diff-card` (Page 0 `CardSemanticDiffWidget`).
  - `consultant__garde-fou__deck-op` (Page 1 `DeckOperationWidget`).
  - `consultant__garde-fou__tag-diff` (Page 2 `TagDiffWidget`).
  - `consultant__garde-fou__deletion-impact` (Page 3 `DeletionImpactWidget`).
  - `consultant__garde-fou__card-create` (Page 4 `CardCreateViewWidget`).
  - `consultant__garde-fou__notetype-patch` (Page 5 `NoteTypePatchWidget`).
  - `consultant__garde-fou__aborted-list` (File `Abandonnés` + `abort_banner`).
  - `consultant__garde-fou__left-collapsed` (Panneau gauche replié).
  - `consultant__catalogue__tool-selected` / `consultant__catalogue__empty-search` (Sous-onglet 2).
  - `consultant__telemetrie__populated` / `consultant__telemetrie__empty` (Sous-onglet 3).
  - `consultant__workspaces__explanation` / `consultant__workspaces__diff` / `consultant__workspaces__markdown` (Sous-onglet 4, 3 modes inspecteur).

### 3.6 `06_batch` — Batch Factory (`BatchView`) → `views/batch_view/view.py`
- **Source Qt** : `src/ankidraft/ui/views/batch_view/view.py`
- **Structure** : `BatchMetricsBar` + `main_splitter` vertical (Haut : `Paramètres du Build` + `File d'attente détaillée` ; Bas `terminal_panel` : onglet `pipeline_logs` + onglet `Revue` / `BatchStagingPanel`).
- **États** :
  - `batch__queue__empty` : File vide, métriques à 0.
  - `batch__queue__populated-idle` : Tâches en attente / terminées / en erreur dans `BatchQueueTable`.
  - `batch__queue__running` : Exécution en cours (`ProgressCellWidget`, bouton Arrêter).
  - `batch__review__staging-populated` : Onglet `Revue` avec cartes en staging + `CardPreviewWidget`.
  - `batch__review__staging-empty` : Onglet `Revue` vide.

### 3.7 `07_documents` — My Documents (`DocumentsView`) → `views/documents_view/view.py`
- **Source Qt** : `src/ankidraft/ui/views/documents_view/view.py`
- **Structure** : `main_splitter` 3 panneaux : `explorer_panel` (`Documents`), `editor_panel` (`Éditeur`, `editor_stack` 3 pages : vide / document [PDF, Markdown, Terminal] / `AlbumViewerWidget`), `coverage_panel` (`Inspecteur` repliable : `Couverture`, `RAG`).
- **États** :
  - `documents__empty__no-selection` : Aucun document sélectionné.
  - `documents__editor__markdown-coverage` : Mode Markdown + onglet inspecteur `Couverture`.
  - `documents__editor__pdf-rag` : Mode PDF + onglet inspecteur `RAG`.
  - `documents__editor__terminal-logs` : Mode Terminal (logs d'extraction).
  - `documents__album__grid` / `documents__album__page-inspector` : Album visuel (grille de planches / inspecteur de planche).
  - `documents__layout__inspector-collapsed` : Panneau inspecteur droit replié.
  - `documents__import__batch-progress` : Barre de progression d'import par lot visible.

### 3.8 `08_card-models` — Types de note (`CardModelsView`) → `views/card-models.html`
- **Source Qt** : `src/ankidraft/ui/views/card_models_view/view.py`
- **Structure** : Gauche `left_panel` (`Types de note` / `Snippets`) ; Droite `editor_panel` (champs + aides repliables + 4 sous-onglets `Style CSS` / `HTML Recto` / `HTML Verso` / `LaTeX` + `preview_container` repliable).
- **États** :
  - `card-models__list__empty` : Liste vide (`empty_models_widget`).
  - `card-models__editor__css` : Sous-onglet 0 `Style CSS` + aperçu live.
  - `card-models__editor__html-front` : Sous-onglet 1 `HTML Recto`.
  - `card-models__editor__html-back` : Sous-onglet 2 `HTML Verso`.
  - `card-models__editor__latex` : Sous-onglet 3 `LaTeX`.
  - `card-models__left__snippets-tab` : Onglet gauche `Snippets`.
  - `card-models__layout__preview-hidden` : Aperçu masqué + aides repliées.

### 3.9 `09_agents` — Éditeur d'Agents (`AgentsView`) → `views/agents.html`
- **Source Qt** : `src/ankidraft/ui/views/agents_view/view.py`
- **Structure** : Gauche `list_panel` (dossiers, personas, tags) ; Droite `editor_panel` (`PersonaEmptyStateWidget` ou 3 sous-onglets `Identité & Moteur IA`, `Instructions & Prompt`, `Permissions d'Outils`).
- **États** :
  - `agents__empty__no-selection` : Aucune persona sélectionnée.
  - `agents__editor__identity-engine` : Sous-onglet 0 `Identité & Moteur IA`.
  - `agents__editor__prompt-instructions` : Sous-onglet 1 `Instructions & Prompt`.
  - `agents__editor__tools-permissions` : Sous-onglet 2 `Permissions d'Outils` (`ToolCard`).
  - `agents__list__filtered-tags` : Filtres par tags actifs.

### 3.10 `10_pipelines` — Pipelines (`PipelinesView`) → `views/pipelines.html`
- **Source Qt** : `src/ankidraft/ui/views/pipelines_view/view.py`
- **Structure** : Barre supérieure (sélecteur pipeline + actions) + `splitter` horizontal (liste ordonnée `StepItem` + `StepInspector` à 2 sous-onglets : `Paramètres & Prompt` polymorphe 6 types / `Transitions DAG & Erreurs`).
- **États** :
  - `pipelines__empty__no-steps` : Pipeline sans étape (`EmptyStateWidget`).
  - `pipelines__step__llm-prompt` : Étape `LLM_PROMPT` (+ `PromptOverrideIndicator`).
  - `pipelines__step__rag-retrieval` : Étape `RAG_RETRIEVAL`.
  - `pipelines__step__map-reduce` : Étape `MAP_REDUCE`.
  - `pipelines__step__human-validation` : Étape `HUMAN_VALIDATION`.
  - `pipelines__step__python-tool` : Étape `PYTHON_TOOL`.
  - `pipelines__step__audio-tts` : Étape `AUDIO_TTS`.
  - `pipelines__step__transitions-dag` : Sous-onglet 1 `Transitions DAG & Erreurs`.
  - `pipelines__validation__errors` : Erreurs de validation DAG visibles.

### 3.11 `11_ab-tests` — Tests A/B (`ABTestsView`) → `views/ab-tests.html`
- **Source Qt** : `src/ankidraft/ui/views/ab_tests_view/view.py`
- **Structure** : `phase_stack` 2 phases : Phase 0 `config_page` (source + config Branche A / Branche B) ; Phase 1 `results_page` (4 sous-onglets synchronisés + `compare_splitter` A vs B).
- **États** :
  - `ab-tests__phase0__config` : Phase 0 Configuration.
  - `ab-tests__phase1__running` : Exécution parallèle en cours.
  - `ab-tests__phase1__visual-render` : Phase 1 Sous-onglet 0 `Rendu Visuel`.
  - `ab-tests__phase1__fields-table` : Phase 1 Sous-onglet 1 `Tableau des Champs`.
  - `ab-tests__phase1__raw-json` : Phase 1 Sous-onglet 2 `JSON Brut`.
  - `ab-tests__phase1__diff-ab` : Phase 1 Sous-onglet 3 `Diff A↔B`.
  - `ab-tests__phase1__branch-error` : Une branche en erreur.

---

## 4. Catégorie C — Modale Paramètres (`12_settings/` · `SettingsModal`) → `views/settings.html`

- **Source Qt** : `src/ankidraft/ui/widgets/settings_modal/modal.py` + `tabs/*.py` + `components/search_view.py`
- **Onglets & états** :
  - `settings__tab0__general` : `GeneralTab` (12 familles de thèmes, `LayoutGridSelector` 2×2, langue, mises à jour, LaTeX).
  - `settings__tab1__ai-engines` : `AIEnginesTab` (clés cloud, Ollama, section avancée RAG).
  - `settings__tab2__anki-sync` : `AnkiSyncTab` (formats Anki, conflits, médias).
  - `settings__tab3__audio-tts` : `TTSSettingsTab` (cartes Piper & Kokoro-82M).
  - `settings__tab4__storage-maintenance` : `StorageMaintenanceTab` (`StorageMetricCard`, SQLite, médias orphelins, backups).
  - `settings__tab5__extensions` : `AddonManagerWidget` (Réglages / Documentation / Diagnostic Erreur).
  - `settings__tab6__support` : `SupportTab` (Ko-fi & rappel).
  - `settings__tab7__keyboard` : `KeyboardTab` (raccourcis personnalisables).
  - `settings__tab8__help` : `HelpTab` (guides & visite guidée).
  - `settings__tab9__developer` : `DeveloperTab` (outils dev, galeries).
  - `settings__search__results` / `settings__search__empty` : Mode Recherche `Ctrl+F` (`SettingsSearchView`).
  - `settings__state__dirty-unsaved` : Footer avec modifications en attente (`btn_save_all` actif).

---

## 5. Catégorie D — Modales, Dialogues, Sélecteurs & Wizards (`13_modals/`)

### D.1 Cycle de vie, Profils & Modales Globales
- `FirstLaunchWelcomeDialog` (3 portes d'entrée) & `LeaveDemoProfileDialog` (`dialogs/first_launch_welcome_dialog.py`)
- `ProfileSelectorDialog` (`widgets/profile_selector.py`) & `ProfileTransferDialog` (4 onglets : Paquets, Tags, Modèles, Albums — `dialogs/profile_transfer_dialog.py`)
- `ImportDialog` (`dialogs/import_dialog.py`), `SmartMergeDialog` / `MergeView` (`dialogs/smart_merge_dialog.py`), `ExportDialog` (`dialogs/export_dialog.py`)
- `FeedbackDialog` (Bug / Idée), `SupportDialog`, `CrashReportDialog`, `UpdateDialog`, `DocReaderDialog`
- `ModelConfigDialog`, `ShortcutCaptureDialog`, `ModelDiscoveryDialog` (Configuré / Catalogue / Comparer)

### D.2 Sélecteurs hiérarchiques partagés (`ui/components/`)
- `DeckSelectWindow` (+ `CreateDeckDialog`), `DocumentSelectWindow`, `ModelSelectWindow`, `PersonaSelectWindow`, `PipelineSelectWindow`, `TagSelectWindow` (+ `TaxonomyAuditDialog`)
- `SelectionDialog`, `MultiSelectionDialog`

### D.3 Modales rattachées aux vues métier
| Vue parente | Modales / Dialogues / Drawers |
| :--- | :--- |
| **`creation`** | `DocumentScopeDialog`, `CardEditDialog`, `ReasoningViewerDialog`, `HumanValidationDialog` |
| **`edition`** | `CardExportDialog`, `ChangeNoteTypeDialog`, `TimeMachineDialog`, `GroupEditDialog`, `BatchEditDialog`, `AutoTagDialog`, `DuplicateResolverDialog`, `LinterDialog`, `TagHygieneDialog`, `ToolbarCustomizeDialog` |
| **`analysis`** | `LeechWozniakSplitDialog`, `LinterRulesManagerDialog` |
| **`consultant`** | `MCPActivityDetailDialog` |
| **`batch`** | `BatchSliceComposerDialog` (Wizard 3 étapes : Document → Parties [Direct vs Auto] → Récapitulatif) |
| **`documents`** | `DocumentDelimitationDialog`, `AIDocumentStructureDialog`, `UrlImportDialog`, `AlbumImportDialog`, `AlbumTranscriptionDialog`, `ImageOcclusionDialog`, `FolderCreateDialog`, `RAGTestDialog`, `RepairHeadingsDialog`, `MarkerInstallDialog` |
| **`card-models`** | `StarterPackDialog`, `ModelImportDialog`, `ModelExportDialog`, `NoteTypeRoleGuideDialog`, `CSSConflictDialog`, `SnippetLibraryDrawer` |
| **`agents`** | `PersonaCreationWizardDialog` (Galerie vs Vierge), `AgentTestDialog`, `AgentPromptPreviewDialog`, `VariableHelperDialog`, `PersonaHistoryDialog` |
| **`pipelines`** | `StepPickerDialog`, `PersonaSelectorDialog`, `PersonaPromptOverrideDialog`, `ToolEditorDialog`, `StepTestDialog`, `PipelineRunDialog`, `DagHelpDialog`, `PromptPreviewDialog`, *Bibliothèque de Modèles Prédéfinis* (inline) |
| **`dev`** | `DialogGalleryDialog`, `WidgetGalleryWindow`, `ShellPreviewWindow` |

---

## 6. Utilisation du Script de Capture (`script/capture_catalog.py`)

Le script `script/capture_catalog.py` exécute ces scénarios dans un **environnement totalement isolé** (profils temporaires dans `/tmp`, zéro modification du profil utilisateur réel).

### Commandes canoniques

```bash
# Lister tous les scénarios disponibles (sans lancer Qt)
uv run python script/capture_catalog.py --list

# Capturer les états essentiels de toutes les vues (niveau core)
uv run python script/capture_catalog.py --tier core --output temp/mockup_captures/

# Capturer toutes les vues + tous leurs sous-onglets & états (niveau extended)
uv run python script/capture_catalog.py --tier extended --output temp/mockup_captures/

# Capturer l'intégralité du catalogue incluant les modales/dialogues (niveau full)
uv run python script/capture_catalog.py --tier full --output temp/mockup_captures/

# Itérer rapidement sur une seule vue (tous ses états) pour refaire sa maquette
uv run python script/capture_catalog.py --view edition --tier extended --output temp/mockup_captures/

# Capturer un scénario précis avec un thème et un preset écran donnés
uv run python script/capture_catalog.py --only edition__notes__selected-editing --theme catppuccin_mocha --preset macbook14

# Exporter uniquement manifest.json, _view.json et INDEX.md sans capturer d'images
uv run python script/capture_catalog.py --tier full --manifest-only --output temp/mockup_captures/
```

### Structure des fichiers générés (exploitable pour Maquette Studio)

```text
temp/mockup_captures/
├── manifest.json                         # Index maître machine-readable
├── INDEX.md                              # Sommaire Markdown cliquable par vue
├── 00_shell/
│   ├── _view.json                        # Mapping vers views/layout.html + description de chaque capture
│   ├── shell__layout__ide-expanded.png
│   └── ...
├── 01_dashboard/
│   ├── _view.json                        # Mapping vers views/dashboard.html
│   ├── dashboard__default__populated.png
│   └── ...
├── ... (02_creation/ à 12_settings/)
└── 13_modals/
    ├── _view.json
    └── ...
```

Chaque `_view.json` associe directement :
- `view_id` et `mockup_target` (ex. `views/edition.html`),
- `qt_source` (fichier et classe Python réelle),
- `layout_structure` (les zones fonctionnelles à reproduire),
- `captures[]` : pour chaque PNG, son `subtab`, `data_state`, `ui_state`, `purpose` et `mockup_notes`.
