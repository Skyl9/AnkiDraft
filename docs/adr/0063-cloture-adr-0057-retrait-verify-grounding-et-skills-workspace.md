# ADR 0063 : Clôture de l'ADR 0057 — Retrait de `verify_card_grounding` et intégration dans les skills workspace existants

**Statut :** accepté
**Date :** 2026-12-06
**Amendement à :** [ADR 0057](0057-outillage-mcp-ancrage-documentaire-et-skills-couverture-enrichissement-deck.md)

## 1. Contexte

Lors de la réconciliation entre le ticket parent `RAG : outillage MCP et skill d'ancrage documentaire et d'enrichissement de deck` (resté en `needs-info`) et les livraisons déjà en production issues de l'[ADR 0057](0057-outillage-mcp-ancrage-documentaire-et-skills-couverture-enrichissement-deck.md), l'audit du code source a établi que :

1. Les deux chantiers de recherche (`docs/recherche_sourcage_ingestion_agent.md` et `docs/recherche_modelisation_lacunes_cartes.md`) ont abouti à la livraison effective de **`ingest_authority_source`** (`mcp_server.py`, `mcp_tool_registry.py`, migration `052`), **`diagnose_domain_knowledge_gaps`** (`services/rag/domain_gap_detector.py`, `mcp_server.py`) et du skill dépôt **`diagnostic-lacunes-collection`**.
2. Deux éléments mentionnés dans l'ADR 0057 n'avaient pas été livrés :
   - l'outil unitaire `verify_card_grounding(note_id: int)` ;
   - l'intégration du workflow d'ingestion d'autorité et de diagnostic décloisonné dans les skills portables du workspace agentique utilisateur (`templates/workspace/.agents/skills/general/`).

## 2. Décision

Suite à l'arbitrage utilisateur du 2026-12-06 (`/grill-with-docs`) :

1. **Retrait de `verify_card_grounding` :** l'outil `verify_card_grounding` est retiré du périmètre. Les outils de consultation existants (`get_note_full_profile_360`, `search_document`, `search_knowledge_context`, `get_document_outline`) suffisent pour contrôler l'alignement factuel entre une note et ses fragments sources sans multiplier la surface d'outils MCP.
2. **Réutilisation des skills workspace existants (`audit-couverture-rag` et `amelioration-deck`) :** plutôt que de créer deux nouveaux répertoires redondants (`audit-couverture-deck` et `enrichissement-deck-ia`), les gabarits portables existants [audit-couverture-rag](../../src/ankidraft/services/ai/templates/workspace/.agents/skills/general/audit-couverture-rag/SKILL.md.j2) et [amelioration-deck](../../src/ankidraft/services/ai/templates/workspace/.agents/skills/general/amelioration-deck/SKILL.md.j2) sont enrichis pour exposer explicitement `diagnose_domain_knowledge_gaps`, `ingest_authority_source` et le workflow par Staged Bundles (`begin_staged_bundle` / `create_notes_batch` / `propose_cards_batch_refactor` / `commit_staged_bundle`).

## 3. Conséquences

- L'ADR 0057 reste valide pour `ingest_authority_source`, `diagnose_domain_knowledge_gaps` et `diagnostic-lacunes-collection`, et est amendé sur le retrait de `verify_card_grounding` et l'unification des skills workspace.
- Le ticket parent `RAG - Outillage MCP et Skill d Ancrage Documentaire et d Enrichissement de Deck` est clôturé (`done`) et remplacé par un ticket unique borné sur la mise à jour des deux gabarits `SKILL.md.j2` du workspace agentique.
