# Spécification — Architecture : modularisation du registre (`mcp_tool_registry`) et du serveur MCP

**Ticket source :** [[Tickets/ticket-actif/Architecture - Modularisation du Registre et Serveur MCP|Architecture : modularisation du registre (mcp_tool_registry) et serveur MCP]]
**Statut :** proposition prête pour revue (`ready-for-spec` ➔ spécifiée)
**Priorité :** 🟢 P2
**ADRs de référence :** ADR 0024, ADR 0026, ADR 0043, ADR 0050, ADR 0054, ADR 0059

---

## Problématique (Problem Statement)

Le sous-système FastMCP in-process d'AnkiForge repose aujourd'hui sur deux fichiers monolithiques dont la croissance organique dégrade la maintenabilité, les revues de code et la maîtrise du risque CRAP :

1. `src/ankidraft/services/ai/mcp_tool_registry.py` atteint **6 895 lignes** et agrège en un seul module :
   - des utilitaires transverses (`robust_json_loads`, `_wrap_tool_observation`, `_DelegateWaiter`, protection LaTeX, moteur SQL read-only, heuristiques de doublons) ;
   - la classe `MCPToolRegistry` (**5 160 lignes**, **79 méthodes** couvrant 10 domaines métier disjoints) ;
   - le catalogue de schémas JSON OpenAI `DEFAULT_CONSULTANT_TOOLS` (**1 218 lignes**, **74 définitions**).
2. `src/ankidraft/services/ai/mcp_server.py` atteint **2 397 lignes** et mêle quatre responsabilités :
   - le bus d'écouteurs et le routage des domaines de mutation (`_notify_mcp_mutation`, `_notify_mcp_patch_staged`, `_notify_mcp_bundle_staged`, `resolve_mcp_mutation_domain`) ;
   - l'environnement Jinja2 des guides d'amorçage (`_TEMPLATES_DIR`, `_GUIDE_VERSION_HASH`, `_render_guide`) ;
   - l'exposition FastMCP de **94 outils** (`@mcp.tool()`), **7 ressources** (`@mcp.resource()`) et **3 prompts** (`@mcp.prompt()`) ;
   - de la logique métier lourde implémentée directement dans les wrappers de endpoints (notamment `change_note_type` sur 208 lignes, `create_notes_batch` sur 100 lignes, `create_deck` sur 96 lignes, `create_note_type` sur 79 lignes, `create_note` sur 63 lignes, `check_guide_version` sur 60 lignes, `create_or_update_mcp_agent` sur 52 lignes, ainsi que la gestion des *Staged Bundles*).

Cette concentration engendre trois risques techniques directs :
- **Import circulaire latent** : `mcp_server.py` importe `MCPToolRegistry` en tête de module tandis que `mcp_tool_registry.py` exécute **10 imports paresseux locaux** `from ankidraft.services.ai.mcp_server import _notify_mcp_mutation` (et `staged_patch_registry.py` en exécute 3 autres).
- **Dette CRAP et blocage de la porte `script/verify.py`** : déplacer telle quelle une méthode monolithique (`apply_patch` 292 L, `ingest_authority_source` 300 L, `change_note_type` 208 L, `trigger_pipeline_run` 198 L, `propose_cards_batch_refactor` 182 L, `generate_cards_batch_audio` 165 L, `diagnose_deck_weaknesses` 164 L) dans un nouveau fichier expose tout le diff à l'échec du garde-fou `crap.py --changed --threshold 25` (ADR 0054).
- **Couplage fragile des tests** : plus de 30 fichiers de tests et plusieurs services UI/métier importent ou patchent directement des symboles sur `ankidraft.services.ai.mcp_tool_registry` (dont `patch("...mcp_tool_registry.get_active_profile", ...)` et `MCPToolRegistry._get_table_schema_data`) ou sur `ankidraft.services.ai.mcp_server` (`mcp`, `_GUIDE_VERSION_HASH`, `get_*_resource`, `register_*_listener`, `_notify_mcp_*`).

---

## Solution proposée

Scinder `mcp_tool_registry.py` et `mcp_server.py` en une architecture en couches **strictement acyclique (DAG)** structurée autour de trois ensembles cohérents, tout en préservant des **façades historiques 100 % rétrocompatibles** :

1. **`src/ankidraft/services/ai/mcp_events.py`** : module feuille sans dépendance vers le registre ni vers le serveur, propriétaire du bus d'écouteurs MCP (`_mutation_listeners`, `_staged_patch_listeners`, `_staged_bundle_listeners`), des notificateurs et de `resolve_mcp_mutation_domain`.
2. **`src/ankidraft/services/ai/mcp_tools/`** : sous-package métier regroupant les mixins thématiques hérités par `MCPToolRegistry` (15 modules spécialisés + 1 module socle `common.py`), ainsi qu'un sous-package `mcp_tools/schemas/` découpant `DEFAULT_CONSULTANT_TOOLS` par domaine. La logique métier actuellement *inline* dans `mcp_server.py` (`create_deck`, `create_note`, `create_notes_batch`, `create_note_type`, `change_note_type`, gestion des *Staged Bundles*, guides workspace) est extraite vers ces modules métier.
3. **`src/ankidraft/services/ai/mcp_endpoints/`** : sous-package de transport FastMCP contenant uniquement les wrappers `@tool` / `@resource` / `@prompt` groupés en 7 modules thématiques enregistrés de façon idempotente sur l'instance `mcp` via `register_all_endpoints(mcp: MCPServer) -> None`.

Les modules historiques `mcp_tool_registry.py` (< 150 lignes) et `mcp_server.py` (< 200 lignes) deviennent des **façades minces** ré-exportant l'intégralité des symboles publics et testés, sans modifier la sémantique métier, les contrats JSON, ni les signatures exposées aux clients MCP.

---

## User Stories (Extensives)

1. **En tant que** développeur AnkiForge, **je veux** localiser immédiatement l'implémentation et le wrapper FastMCP d'un outil par domaine (`cards_audit`, `note_types`, `documents_rag`, `pipelines`, etc.) dans des fichiers de moins de 650 lignes, **afin d'** accélérer les revues de code et réduire le risque d'effets de bord croisés.
2. **En tant que** mainteneur de la suite de tests, **je veux** que tous les imports et `monkeypatch` / `unittest.mock.patch` existants sur `MCPToolRegistry`, `ConsultantToolRegistry`, `MCP_TOOLS`, `DEFAULT_CONSULTANT_TOOLS` et `mcp_server` continuent de fonctionner sans modification des tests existants, **afin de** garantir zéro régression silencieuse.
3. **En tant qu'** intégrateur ou agent externe FastMCP, **je veux** que les 94 outils, 7 ressources, 3 prompts, leurs schémas Pydantic/`Annotated` et les 74 schémas OpenAI `DEFAULT_CONSULTANT_TOOLS` soient strictement identiques avant et après découpage, **afin de** ne perturber aucun client connecté.
4. **En tant que** responsable qualité CI (`script/verify.py`), **je veux** que les méthodes monolithiques déplacées vers de nouveaux fichiers soient décomposées en helpers cohésifs à complexité cyclomatique maîtrisée ($CC \le 15$) et typées strictement (`mypy`), **afin que** la vérification `crap.py --changed --threshold 25`, `ruff`, `mypy` et `bandit` passe intégralement.

---

## Décisions d'Implémentation

### 1. Graphe de Dépendances Cible (DAG Strict, Zéro Cycle)

```mermaid
flowchart TB
    events["mcp_events.py<br/>(Bus mutations & domaines)"]
    common["mcp_tools/common.py<br/>(JSON, LaTeX, observation, profil compat)"]
    domain["mcp_tools/*.py<br/>(14 modules métier en Mixins)"]
    schemas["mcp_tools/schemas/*.py<br/>(4 modules OpenAI JSON)"]
    registry["mcp_tool_registry.py<br/>(Façade MCPToolRegistry & exports)"]
    endpoints["mcp_endpoints/*.py<br/>(7 modules transport FastMCP)"]
    server["mcp_server.py<br/>(Façade mcp, run_server & ré-exports)"]

    events --> common
    common --> domain
    events --> domain
    domain --> registry
    schemas --> registry
    registry --> endpoints
    domain --> endpoints
    endpoints --> server
    events --> server
```

**Invariants architecturaux :**
- Aucun module sous `mcp_tools/` ou `mcp_events.py` ne doit importer `mcp_server` ou `mcp_endpoints`.
- `staged_patch_registry.py` et `bulk_hygiene_service.py` importent `_notify_mcp_*` depuis `mcp_events.py` (zéro import circulaire vers `mcp_server.py`).
- Chaque fichier Python créé ou conservé dans ce périmètre doit rester **strictement inférieur à 800 lignes** (cible opérationnelle : **$\le 650$ lignes**).
- Le répertoire de templates Jinja2 des guides (`src/ankidraft/services/ai/templates/`) reste à son emplacement actuel ; tout module déplacé dans un sous-package ancre `_TEMPLATES_DIR` sur `Path(__file__).resolve().parent.parent / "templates"` (et vérifie son existence).

### 2. Cartographie Exacte de `mcp_tools/` (Remplacement de `mcp_tool_registry.py`)

#### 2.1. Socle et Mixins Métier (`src/ankidraft/services/ai/mcp_tools/`)

| Module cible | Taille est. | Méthodes `MCPToolRegistry` & logique extraite | Helpers / Constantes inclus |
| :--- | :---: | :--- | :--- |
| `common.py` | ~180 L | Utilitaires partagés et résolveur de profil compatible `patch` | `robust_json_loads`, `_wrap_tool_observation`, `_protect_latex_blocks`, `_restore_latex_blocks`, `resolve_active_profile()`, `resolve_artifacts_dir()` |
| `cards_audit.py` | ~540 L | `audit_deck_wozniak`, `audit_card_wozniak`, `find_duplicate_cards`, `check_card_exists`, `inspect_deck_deep_scan`, `diagnose_deck_weaknesses` *(décomposée)* | `_is_image_occlusion_note`, `duplicate_comparison_text`, `_image_occlusion_group_id`, `_duplicate_candidate_front`, `_DuplicateNote`, `_duplicate_faces`, `_qualify_duplicate_notes`, `_audit_deck_scope`, `_active_audit_version_id` |
| `cards_query.py` | ~520 L | `find_cards_by_content`, `get_deck_stats`, `get_collection_panorama_360`, `get_note_full_profile_360`, `get_cards_by_deck_or_tag`, `get_flagged_cards`, `set_card_flag`, `suspend_card`, `unsuspend_card` | Normalisation drapeaux, formatage payloads lecture 360° |
| `cards_proposals.py` | ~580 L | `propose_card_refactor`, `propose_cards_batch_refactor` *(décomposée)*, `propose_card_split`, `propose_card_deletion`, `propose_batch_card_deletion`, `refactor_cards_by_criteria` *(décomposée)* | Builders de payloads Two-Phase Commit et validation lots |
| `cards_creation.py` | ~440 L | Logique extraite de `mcp_server.py` : `list_decks`, `create_deck`, `create_note`, `create_notes_batch`, `get_notes_by_model` | `_check_first_field_duplicate`, `_validate_note_creation_data` |
| `decks_and_hygiene.py` | ~390 L | `propose_deck_rename`, `propose_deck_deletion`, `sanitize_fields_html`, `set_tags_bulk`, `audit_tag_hygiene`, `merge_tag_clusters`, `move_cards_to_deck`, `list_empty_cards`, `delete_empty_cards` | Délégation `BulkHygieneService` & notifications via `mcp_events` |
| `staged_patches.py` | ~450 L | `preview_and_apply_patch`, `abort_staged_patch`, `apply_patch` *(décomposée)* + logique *bundles* extraite de `mcp_server.py` (`begin_staged_bundle`, `commit_staged_bundle`, `abort_staged_bundle`, `get_staged_pending_operations`) | Dispatch `apply_patch` découpé par type de patch pour $CC \le 15$ |
| `note_types.py` | ~440 L | `list_note_types`, `get_note_type_details`, `propose_note_type_refactor` *(décomposée)*, `propose_css_tune`, `list_card_models_manifest`, `delete_unused_note_type`, `render_anki_html` + `audit_note_type_conformity` et `preview_card_render` extraits de `mcp_server.py` | Validation schémas champs/templates et rendu Jinja2 |
| `note_type_migration.py` | ~320 L | Logique extraite de `mcp_server.py` : `create_note_type`, `change_note_type` *(décomposée)* | Helpers de remapping de gabarits/champs et migration transactionnelle |
| `database_sql.py` | ~340 L | `query_peewee`, `_get_table_schema_data` *(décomposée)* | `_ALLOWED_SCHEMA_TABLES`, `_SQL_*`, `_prepare_peewee_sql_query`, `_sql_authorizer`, `_open_readonly_sqlite` |
| `documents_rag.py` | ~580 L | `search_attached_documents`, `search_knowledge_context` *(décomposée)*, `analyze_coverage_gaps`, `exclude_document_region`, `neutralize_document_region`, `update_document_content`, `reindex_document`, `diagnose_domain_knowledge_gaps` + `search_document` extrait de `mcp_server.py` | Normalisation recherche RAG & régions `ADR 0010` |
| `documents_ingestion.py` | ~480 L | `format_markdown_document`, `get_document_outline`, `structure_document_sections`, `structure_transcript_for_ai`, `ingest_authority_source` *(décomposée par transport)* | Helpers dédiés `url` (anti-SSRF), `file_staging` (anti-traversal) et `inline_markdown` |
| `albums.py` | ~320 L | `list_albums`, `get_album_plates`, `correct_plate_ocr`, `get_album_ocr_context`, `set_album_page_ocr` | Résolution planches/images & OCR |
| `audio_tts.py` | ~310 L | `generate_card_audio` *(décomposée)*, `generate_cards_batch_audio` *(décomposée)* | Helpers TTS par moteur et injection `[sound:...]` |
| `pipelines.py` | ~490 L | `list_pipelines`, `get_pipeline_run`, `trigger_pipeline_run` *(décomposée)*, `provide_pipeline_step_content`, `abort_pipeline_run`, `execute_python_tool` | `_ACTIVE_RUNS`, `_ACTIVE_RUNS_LOCK`, `_DelegateWaiter` |
| `agents_and_artifacts.py` | ~250 L | `list_mcp_agents`, `get_mcp_agent_details`, `invoke_mcp_agent`, `write_mcp_artifact`, `read_mcp_artifact` + `create_or_update_mcp_agent` extrait de `mcp_server.py` | Validation noms de fichiers artefacts |
| `system_and_workspace.py` | ~360 L | `search_app_documentation`, `read_app_doc_page`, `list_app_doc_topics`, `get_feature_quick_help`, `export_deck_apkg`, `trigger_manual_backup` + logique workspace/guide extraite de `mcp_server.py` (`init_agent_workspace`, `check_guide_version`, `audit_workspace_drift`, `sync_agent_workspace`) | `_TEMPLATES_DIR` (`parent.parent / "templates"`), `_GUIDE_AGENT_FILENAMES`, `_GUIDE_ENV`, `_compute_guide_version_hash`, `_GUIDE_VERSION_HASH`, `_PROMPT_ENV`, `_normalise_agent_type`, `_build_tool_catalogue`, `_build_agents_list`, `_render_guide` |

> **Couverture totale vérifiée :** l'ensemble des **79 méthodes** de `MCPToolRegistry` et des **19 unités de logique *inline*** identifiées dans `mcp_server.py` sont explicitement affectées, sans reliquat.

#### 2.2. Découpage des Schémas OpenAI (`src/ankidraft/services/ai/mcp_tools/schemas/`)

Les **74 entrées** de `DEFAULT_CONSULTANT_TOOLS` (actuellement 1 218 lignes) sont réparties en quatre listes typées `list[dict[str, Any]]` :
- `cards_schemas.py` (~350 L) : audit Wozniak, doublons, lecture/profils, propositions cartes, hygiène, drapeaux/suspension.
- `note_types_and_decks_schemas.py` (~250 L) : types de note, CSS, paquets, SQL, tags, patchs.
- `documents_rag_schemas.py` (~300 L) : RAG, recherche documentaire, formatage Markdown, régions, lacunes domaine, ingestion autorité.
- `pipelines_workspace_audio_schemas.py` (~350 L) : documentation app, agents MCP, pipelines DAG, albums/OCR, sauvegarde, export APKG, TTS audio.
- `__init__.py` (~40 L) : assemble `DEFAULT_CONSULTANT_TOOLS` dans l'ordre canonique, puis définit `MCP_TOOLS` et `TOOL_MAP`.

### 3. Cartographie Exacte de `mcp_endpoints/` (Remplacement des Déclarations dans `mcp_server.py`)

Pour maintenir `mcp_server.py` sous 200 lignes tout en conservant une API de transport propre :
- Chaque module sous `src/ankidraft/services/ai/mcp_endpoints/` définit des fonctions Python de haut niveau (conservant **exactement** les mêmes noms, paramètres, valeurs par défaut, annotations `Annotated[..., Field(...)]`, types de retour et docstrings que dans `mcp_server.py` actuel) ainsi qu'une fonction `register_<domaine>_endpoints(mcp: MCPServer) -> None` qui enregistre les fonctions via `mcp.add_tool(...)`, `mcp.resource(...)(...)` et `mcp.prompt(...)(...)`.
- **Attention introspection FastMCP :** ne **pas** activer `from __future__ import annotations` dans les modules `mcp_endpoints/*.py` contenant des `Annotated[...]` ou des types évalués au runtime par FastMCP/Pydantic lors de l'enregistrement, sauf vérification explicite des types résolus dans l'espace de noms global.

| Module endpoint (`mcp_endpoints/`) | Taille est. | Endpoints FastMCP portés (`94 tools`, `7 resources`, `3 prompts`) |
| :--- | :---: | :--- |
| `cards_endpoints.py` | ~320 L | **Tools (24) :** `audit_deck_wozniak`, `audit_card_wozniak`, `find_duplicate_cards`, `check_card_exists`, `find_cards_by_content`, `propose_card_refactor`, `propose_cards_batch_refactor`, `propose_card_split`, `propose_card_deletion`, `propose_batch_card_deletion`, `get_deck_stats`, `get_collection_panorama_360`, `inspect_deck_deep_scan`, `diagnose_deck_weaknesses`, `refactor_cards_by_criteria`, `get_note_full_profile_360`, `get_cards_by_deck_or_tag`, `get_notes_by_model`, `create_note`, `create_notes_batch`, `set_card_flag`, `get_flagged_cards`, `suspend_card`, `unsuspend_card` |
| `decks_and_hygiene_endpoints.py` | ~220 L | **Tools (18) :** `list_decks`, `create_deck`, `propose_deck_rename`, `propose_deck_deletion`, `apply_patch`, `preview_and_apply_patch`, `abort_staged_patch`, `begin_staged_bundle`, `commit_staged_bundle`, `abort_staged_bundle`, `get_staged_pending_operations`, `sanitize_fields_html`, `set_tags_bulk`, `audit_tag_hygiene`, `merge_tag_clusters`, `move_cards_to_deck`, `list_empty_cards`, `delete_empty_cards` |
| `note_types_endpoints.py` | ~200 L | **Tools (10) :** `list_note_types`, `get_note_type_details`, `propose_note_type_refactor`, `propose_css_tune`, `list_card_models_manifest`, `create_note_type`, `change_note_type`, `audit_note_type_conformity`, `preview_card_render`, `delete_unused_note_type` |
| `documents_endpoints.py` | ~280 L | **Tools (14) :** `search_knowledge_context`, `search_document`, `format_markdown_document`, `render_anki_html`, `get_document_outline`, `structure_document_sections`, `structure_transcript_for_ai`, `exclude_document_region`, `neutralize_document_region`, `update_document_content`, `reindex_document`, `diagnose_domain_knowledge_gaps`, `ingest_authority_source`, `query_peewee` |
| `albums_and_audio_endpoints.py` | ~160 L | **Tools (7) :** `list_albums`, `get_album_plates`, `correct_plate_ocr`, `get_album_ocr_context`, `set_album_page_ocr`, `generate_card_audio`, `generate_cards_batch_audio` |
| `pipelines_and_agents_endpoints.py` | ~220 L | **Tools (11) :** `list_pipelines`, `get_pipeline_run`, `trigger_pipeline_run`, `provide_pipeline_step_content`, `abort_pipeline_run`, `list_mcp_agents`, `get_mcp_agent_details`, `invoke_mcp_agent`, `create_or_update_mcp_agent`, `write_mcp_artifact`, `read_mcp_artifact` · **Resources (2) :** `get_agents_list_resource`, `get_agent_profile_resource` · **Prompt (1) :** `prompt_run_with_agent` |
| `system_and_workspace_endpoints.py` | ~260 L | **Tools (10) :** `search_app_documentation`, `read_app_doc_page`, `list_app_doc_topics`, `get_feature_quick_help`, `init_agent_workspace`, `export_deck_apkg`, `trigger_manual_backup`, `check_guide_version`, `audit_workspace_drift`, `sync_agent_workspace` · **Resources (5) :** `get_docs_topics_resource`, `get_doc_page_resource`, `get_table_schema_resource`, `get_artifact_resource`, `get_workspace_agent_guide_resource` · **Prompts (2) :** `prompt_explain_feature`, `prompt_audit_architecture` |
| `__init__.py` | ~40 L | `register_all_endpoints(mcp: MCPServer) -> None` (protégé par `_endpoints_registered` pour idempotence) |

*(Vérification des totaux : 24 + 18 + 10 + 14 + 7 + 11 + 10 = **94 tools** ; 2 + 5 = **7 resources** ; 1 + 2 = **3 prompts**.)*

### 4. Contrats de Façades & Compatibilité `monkeypatch` / `unittest.mock.patch`

1. **`src/ankidraft/services/ai/mcp_tool_registry.py` (< 150 L) :**
   - Définit `class MCPToolRegistry(CardsAuditToolsMixin, CardsQueryToolsMixin, CardsProposalsToolsMixin, ...): pass`.
   - Maintient `_ALLOWED_SCHEMA_TABLES` sur la façade (les méthodes utilisant `_ALLOWED_SCHEMA_TABLES` ou appelant `preview_and_apply_patch` passent par `@classmethod` / `cls.` pour que tout `monkeypatch.setattr(MCPToolRegistry, ...)` reste effectif).
   - Conserve les imports de module `get_active_profile` et `get_artifacts_dir` ; `common.resolve_active_profile()` et `common.resolve_artifacts_dir()` inspectent d'abord `sys.modules.get("ankidraft.services.ai.mcp_tool_registry")` afin que `patch("ankidraft.services.ai.mcp_tool_registry.get_active_profile", ...)` (notamment dans `tests/ai/test_mcp_system_tools.py`) fonctionne sans aucune modification des tests.
   - Ré-exporte `ConsultantToolRegistry = MCPToolRegistry`, `DEFAULT_CONSULTANT_TOOLS`, `MCP_TOOLS`, `TOOL_MAP`, `robust_json_loads`, `_wrap_tool_observation` et `__all__`.

2. **`src/ankidraft/services/ai/mcp_server.py` (< 200 L) :**
   - Instancie `mcp = MCPServer("AnkiDraft")`, attache `get_mcp_activity_tracker().attach_to_server(mcp)`, puis appelle `register_all_endpoints(mcp)`.
   - Ré-exporte depuis `mcp_events.py` : `DEFAULT_MCP_MUTATION_DOMAIN`, `MCP_MUTATION_DOMAINS`, `normalize_mutation_type`, `resolve_mcp_mutation_domain`, `register_mutation_listener`, `unregister_mutation_listener`, `register_staged_patch_listener`, `unregister_staged_patch_listener`, `register_staged_bundle_listener`, `unregister_staged_bundle_listener`, `_notify_mcp_mutation`, `_notify_mcp_patch_staged`, `_notify_mcp_bundle_staged`.
   - Ré-exporte depuis `system_and_workspace.py` : `_GUIDE_VERSION_HASH`, `_compute_guide_version_hash`, `_TEMPLATES_DIR`.
   - Ré-exporte les fonctions `@resource` et `@prompt` importées directement par les tests (`get_doc_page_resource`, `get_docs_topics_resource`, `get_table_schema_resource`, `get_artifact_resource`, `get_agents_list_resource`, `get_agent_profile_resource`, `get_workspace_agent_guide_resource`, `prompt_explain_feature`, `prompt_audit_architecture`, `prompt_run_with_agent`).
   - Conserve `run_server(...)` et le point d'entrée `if __name__ == "__main__": run_server()`.
   - Maintient `VirtualDeck` (si importé historiquement) et `__all__`.

3. **Maîtrise du score CRAP lors de l'extraction (`ADR 0054`) :**
   - Toute méthode déplacée dont la complexité cyclomatique actuelle dépasse 15 (`apply_patch`, `ingest_authority_source`, `change_note_type`, `trigger_pipeline_run`, `propose_cards_batch_refactor`, `generate_cards_batch_audio`, `diagnose_deck_weaknesses`, `propose_note_type_refactor`, `_get_table_schema_data`, `search_knowledge_context`, `generate_card_audio`, `refactor_cards_by_criteria`) **MUST** être décomposée en sous-fonctions privées cohésives de $CC \le 15$ au moment de son extraction, afin de respecter `script/crap.py --changed --threshold 25`.

---

## Décisions de Test

Couture d'intégration la plus haute : appel direct via `mcp.call_tool(...)`, `mcp._tool_manager.list_tools()`, lecture des ressources FastMCP, et appels directs aux méthodes de `MCPToolRegistry`.

1. **Parité d'enregistrement FastMCP (nouveau test unitaire/intégration dédié `tests/services/ai/test_mcp_modularization_parity.py`) :**
   - Vérifier que `mcp._tool_manager.list_tools()` expose exactement les **94 outils** attendus, sans doublon ni omission, avec leurs noms et paramètres requis inchangés.
   - Vérifier que les **7 ressources** et **3 prompts** sont enregistrés sur `mcp` et que `register_all_endpoints(fresh_mcp)` sur une instance `MCPServer("ParityTest")` vierge enregistre un ensemble identique de façon idempotente.
   - Vérifier que `len(DEFAULT_CONSULTANT_TOOLS) == 74`, que `MCP_TOOLS is DEFAULT_CONSULTANT_TOOLS` (ou contenu identique), et que `TOOL_MAP` couvre les 74 noms.
2. **Rétrocompatibilité des façades et des mocks :**
   - Vérifier `ConsultantToolRegistry is MCPToolRegistry`, les ré-exports `robust_json_loads`, `_wrap_tool_observation`, `_GUIDE_VERSION_HASH`, `_notify_mcp_*`, `register_*_listener`, et l'absence de régression sur `tests/ai/test_mcp_system_tools.py` (patch `mcp_tool_registry.get_active_profile`).
   - Vérifier la contrainte de taille (< 800 lignes par module) et l'absence d'import circulaire (import isolé de `mcp_events` et de chaque sous-module `mcp_tools.*` sans importer `mcp_server`).
3. **Non-régression complète et Verification Gate :**
   - Exécuter l'ensemble des tests `tests/ai/`, `tests/services/ai/`, `tests/integration/test_mcp_*`, `tests/unit/test_cli_mcp.py`, `tests/unit/test_mcp_daemon.py`.
   - Exécuter `uv run python script/verify.py` (incluant `ruff`, `mypy src/ankidraft`, `bandit`, `crap.py --changed --threshold 25`, `pytest -m "not slow"`).
   - Tous les appels LLM/RAG restent intégralement mockés (zéro appel réseau, `QT_QPA_PLATFORM=offscreen`).

---

## Hors Périmètre (Out of Scope)

- Modification des contrats JSON de réponse des outils MCP existants, ajout de nouveaux outils ou dépréciation de paramètres publics.
- Refonte de `staged_patch_registry.py` ou `patch_appliers/` (déjà modularisés via ADR 0054).
- Refonte de `mcp_daemon.py`, `mcp_cli.py`, `mcp_tracker.py`, `workspace_sync_service.py` ou des vues PySide6.
- Unification fonctionnelle entre `NoteManager.get_flagged_cards` (appelé par `mcp_server.get_flagged_cards`) et `MCPToolRegistry.get_flagged_cards` : le câblage existant est préservé à l'identique afin d'éviter toute dérive comportementale silencieuse durant le refactoring structurel.
- Modification du schéma SQLite / migrations Peewee.

---

## Revue contradictoire de spécification (Doubt-Driven Development)

| # | Point critiqué | Risque / Inconvénient | Correction intégrée à la spec | Statut |
| :--- | :--- | :--- | :--- | :--- |
| 1 | **Échelle & Score CRAP (`ADR 0054`)** : déplacer des méthodes de 130 à 300 lignes vers de nouveaux modules sous `mcp_tools/` | `script/crap.py --changed --threshold 25` analyse tout fichier neuf en entier ; une méthode à $CC > 25$ fait échouer `verify.py` même à 100 % de couverture | Imposer la décomposition des 12 méthodes volumineuses en helpers cohésifs ($CC \le 15$) lors de leur extraction, et valider `crap.py --changed --threshold 25` par lot | accepte |
| 2 | **Patch `get_active_profile` sur `mcp_tool_registry`** (`test_mcp_system_tools.py:136`) | Après déplacement de `export_deck_apkg` et `trigger_manual_backup` dans `system_and_workspace.py`, `patch("ankidraft.services.ai.mcp_tool_registry.get_active_profile")` ne toucherait pas la globale du sous-module | Garder `get_active_profile` dans `mcp_tool_registry` et passer par `common.resolve_active_profile()` qui lit dynamiquement l'attribut sur `sys.modules["ankidraft.services.ai.mcp_tool_registry"]` | accepte |
| 3 | **Ancre `__file__` de `_TEMPLATES_DIR`** (`mcp_server.py:256`) | Déplacer `_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"` dans `mcp_tools/` ferait pointer vers un dossier inexistant et renverrait silencieusement un SHA-256 vide pour `_GUIDE_VERSION_HASH` | Ancrer explicitement sur `Path(__file__).resolve().parent.parent / "templates"` et vérifier l'existence du dossier | accepte |
| 4 | **Introspection FastMCP et `from __future__ import annotations`** | Avec `annotations` différées, FastMCP/Pydantic peut échouer à résoudre `Annotated[...]` ou des types importés localement lors de `mcp.add_tool()` | Exclure `from __future__ import annotations` dans les modules `mcp_endpoints/` (comme `mcp_server.py` actuel) et tester l'enregistrement complet sur un `MCPServer` frais | accepte |
| 5 | **Imports circulaires via `_notify_mcp_*`** | `mcp_tool_registry.py` et `staged_patch_registry.py` importaient `_notify_mcp_*` paresseusement depuis `mcp_server.py` (13 occurrences), bloquant toute séparation propre | Extraire le bus et le routage vers `mcp_events.py` (module feuille), ré-exporté par `mcp_server.py` pour rétrocompatibilité | accepte |
| 6 | **Idempotence de `register_all_endpoints(mcp)` et double enregistrement** | Un import multiple ou test appelant `register_all_endpoints(mcp)` deux fois sur la même instance dupliquerait ou écraserait des outils | Protéger `register_all_endpoints` par un garde-fou `_endpoints_registered` sur l'instance `mcp` (sur le modèle de `MCPActivityTracker.attach_to_server`) | accepte |

**Verdict final :** **Accepter** — tous les risques structurels identifiés sur les 5 piliers (CRAP, rétrocompatibilité des mocks, sécurité des chemins de templates, introspection FastMCP, acyclicité des imports) sont levés par des invariants explicites avant découpage en tickets (`/to-tickets`).
