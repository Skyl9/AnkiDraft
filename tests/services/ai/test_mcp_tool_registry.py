"""Tests unitaires pour MCPToolRegistry (ADR 0034 §4).

Vérifie l'extraction du registre des outils MCP, son autonomie sans session de chat,
la présence de l'alias de rétrocompatibilité ConsultantToolRegistry, et le bon fonctionnement
des outils clés.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from ankidraft.database.models import CardModel, DeckModel, NoteModel, NoteTypeModel, NoteVersionModel
from ankidraft.services.ai.linter import WozniakLinterEngine
from ankidraft.services.ai.mcp_server import mcp
from ankidraft.services.ai.mcp_tool_registry import (
    MCP_TOOLS,
    ConsultantToolRegistry,
    MCPToolRegistry,
)

pytestmark = pytest.mark.integration


def test_mcp_tool_registry_alias_and_catalogue():
    """Vérifie que ConsultantToolRegistry est bien un alias de MCPToolRegistry et que le catalogue est complet."""
    assert ConsultantToolRegistry is MCPToolRegistry
    assert len(MCP_TOOLS) >= 40
    # Vérifier des outils clés
    tool_names = [t["function"]["name"] for t in MCP_TOOLS if "function" in t]
    assert "audit_deck_wozniak" in tool_names
    assert "query_peewee" in tool_names
    assert "get_deck_stats" in tool_names
    assert "propose_card_refactor" in tool_names
    assert "list_pipelines" in tool_names
    assert "list_albums" in tool_names
    assert "search_app_documentation" in tool_names
    assert "get_flagged_cards" in tool_names


def test_check_card_exists_in_active_versions_and_exact_deck() -> None:
    note_type = NoteTypeModel.create(name="Doublons", fields_schema='["Front", "Back"]', templates="[]")
    other_deck = DeckModel.create(name="Autre paquet")
    deck = DeckModel.create(name="Paquet ciblé")
    child_deck = DeckModel.create(name="Paquet ciblé::Enfant")
    note = NoteModel.create(guid="candidate-match", note_type=note_type)
    NoteVersionModel.create(note=note, is_active=False, content='{"Front": "Ancienne question"}')
    NoteVersionModel.create(note=note, version_number=2, content='{"Recto": "ABCDEFGHXX"}')
    CardModel.create(note=note, deck=other_deck)
    CardModel.create(note=note, deck=deck)
    CardModel.create(note=note, deck=deck, template_index=1)
    child_note = NoteModel.create(guid="child-match", note_type=note_type)
    NoteVersionModel.create(note=child_note, content='{"Front": "ABCDEFGHIJ"}')
    CardModel.create(note=child_note, deck=child_deck)

    match = json.loads(MCPToolRegistry.check_card_exists("  ABCDEFGHIJ  ", deck.name))
    expected_candidate = {"note_id": note.id, "deck_name": deck.name, "similarity": 0.8, "preview": "ABCDEFGHXX"}
    assert match == {
        "status": "success",
        "exists": True,
        "query": "ABCDEFGHIJ",
        "deck_name": deck.name,
        "threshold": 0.8,
        "max_similarity": 0.8,
        "recommendation": "DO_NOT_CREATE",
        "best_match": expected_candidate,
        "similar_candidates": [expected_candidate],
    }

    near_match = json.loads(MCPToolRegistry.check_card_exists("ABCDEFGHIJ", deck.name, 0.8001))
    assert near_match["exists"] is False
    assert near_match["recommendation"] == "REVIEW_BEFORE_CREATE"
    assert near_match["best_match"] == expected_candidate

    old_match = json.loads(MCPToolRegistry.check_card_exists("Ancienne question", deck.name))
    assert old_match["recommendation"] == "SAFE_TO_CREATE"
    assert old_match["best_match"] is None
    assert old_match["similar_candidates"] == []

    collection_match = json.loads(MCPToolRegistry.check_card_exists("ABCDEFGHIJ"))
    assert collection_match["max_similarity"] == 1.0
    assert collection_match["best_match"]["note_id"] == child_note.id
    assert [item["note_id"] for item in collection_match["similar_candidates"]] == [child_note.id, note.id]


@pytest.mark.parametrize(
    ("query", "deck_name", "threshold", "message"),
    [
        ("  ", "", 0.8, "query"),
        ("Question", "Absent", 0.8, "Paquet introuvable"),
        ("Question", "", float("nan"), "threshold"),
        ("Question", "", float("inf"), "threshold"),
    ],
)
def test_check_card_exists_rejects_invalid_input(query: str, deck_name: str, threshold: float, message: str) -> None:
    result = json.loads(MCPToolRegistry.check_card_exists(query, deck_name, threshold))
    assert result["status"] == "error"
    assert message in result["message"]


def test_check_card_exists_handles_empty_collection() -> None:
    result = json.loads(MCPToolRegistry.check_card_exists("Question", threshold=-1.0))
    assert result["threshold"] == 0.1
    assert result["exists"] is False
    assert result["max_similarity"] == 0.0
    assert result["recommendation"] == "SAFE_TO_CREATE"
    assert result["best_match"] is None
    assert result["similar_candidates"] == []


def _extract_text(res: Any) -> str:
    return str(res.content[0].text) if hasattr(res, "content") and res.content else str(res)


def test_check_card_exists_mcp_scans_entire_deck_and_limits_candidates() -> None:
    note_type = NoteTypeModel.create(name="Doublons", fields_schema='["Terme", "Définition"]', templates="[]")
    deck = DeckModel.create(name="Grand paquet")
    for index in range(305):
        note = NoteModel.create(guid=f"candidate-{index}", note_type=note_type)
        NoteVersionModel.create(note=note, content='{"Terme": "ABCDEFGHIJXX"}')
        CardModel.create(note=note, deck=deck)
    exact_note = NoteModel.create(guid="candidate-exact", note_type=note_type)
    NoteVersionModel.create(note=exact_note, content='{"Définition": "Sur le verso", "Terme": "ABCDEFGHIJ"}')
    CardModel.create(note=exact_note, deck=deck)

    schemas = [tool["function"] for tool in MCP_TOOLS if tool["function"]["name"] == "check_card_exists"]
    assert len(schemas) == 1
    assert schemas[0]["parameters"]["required"] == ["query"]

    async def _run() -> None:
        result = await mcp.call_tool("check_card_exists", {"query": "ABCDEFGHIJ", "deck_name": deck.name, "threshold": 2.0})
        report = json.loads(_extract_text(result))
        assert report["threshold"] == 1.0
        assert report["max_similarity"] == 1.0
        assert report["exists"] is True
        assert report["best_match"]["note_id"] == exact_note.id
        assert len(report["similar_candidates"]) == 5
        assert report["similar_candidates"][0] == report["best_match"]

    asyncio.run(_run())


def test_mcp_tool_registry_get_flagged_cards(mock_db):
    """Retourne les cartes par couleur ou valeur, sans exclure les suspendues."""
    note_type = NoteTypeModel.create(name="Flagged NT", fields_schema='["Front", "Back"]', templates="[]", css_style="")
    deck = DeckModel.create(name="Flagged Deck")
    subdeck = DeckModel.create(name="Flagged Deck::Child")
    note = NoteModel.create(guid="flagged-guid", note_type=note_type, tags="")
    NoteVersionModel.create(note=note, version_number=1, is_active=True, content='{"Front": "Question", "Back": "Réponse"}')
    red_card = CardModel.create(note=note, deck=deck, flags=1, is_suspended=True)
    CardModel.create(note=note, deck=subdeck, flags=1)
    CardModel.create(note=note, deck=deck, flags=0)

    by_name = json.loads(MCPToolRegistry.get_flagged_cards("RED", deck_name=deck.name))
    by_value = json.loads(MCPToolRegistry.get_flagged_cards(1, deck_name=deck.name))

    assert by_name == by_value
    assert by_name["total"] == 1
    assert by_name["items"][0]["card_id"] == red_card.id
    assert by_name["items"][0]["fields"]["Front"] == "Question"
    assert by_name["items"][0]["flag"] == "red"
    assert json.loads(MCPToolRegistry.get_flagged_cards("none", deck_name=deck.name))["total"] == 1
    assert json.loads(MCPToolRegistry.get_flagged_cards("purple"))["items"] == []
    assert json.loads(MCPToolRegistry.get_flagged_cards("magenta"))["status"] == "error"


def test_mcp_tool_registry_get_deck_stats(mock_db):
    """Vérifie le fonctionnement direct de l'outil get_deck_stats via MCPToolRegistry."""
    deck = DeckModel.create(name="Deck Test MCP Registry")
    res = MCPToolRegistry.get_deck_stats(deck.name)
    assert "Deck Test MCP Registry" in res
    assert "Cartes" in res or "Notes" in res


def test_audit_deck_wozniak_aligned_on_contract(mock_db, monkeypatch):
    """L'outil MCP lit score_global, categories[*].title et count — jamais total_notes/notes_flagged/name."""
    fake_report = {
        "score_global": 78,
        "enable_cloze_audit": True,
        "categories": {
            "cat-atomicite": {"title": "Atomicité & Restructuration", "count": 3, "items": []},
            "cat-katex": {"title": "Formules & Clarté", "count": 0, "items": []},
        },
    }
    monkeypatch.setattr(WozniakLinterEngine, "audit_deck", staticmethod(lambda *a, **k: fake_report))

    deck = DeckModel.create(name="Deck Contrat Wozniak")
    res = MCPToolRegistry.audit_deck_wozniak(deck.name)

    assert "Rapport d'Audit Qualité Wozniak" in res
    assert "Score de conformité global : 78/100" in res
    assert "Atomicité & Restructuration : 3 anomalies détectées" in res
    assert "total_notes" not in res
    assert "notes_flagged" not in res
    assert "'name'" not in res


def test_mcp_tool_registry_query_peewee_security(mock_db):
    """Vérifie que query_peewee autorise les requêtes SELECT sécurisées et bloque les écritures ou accès sensibles."""
    DeckModel.create(name="Deck Test MCP Registry")
    DeckModel.create(name="Deck &nbsp; entity")
    DeckModel.create(name="Deck -&gt; entity")
    # Requête SELECT normale
    res = MCPToolRegistry.query_peewee("SELECT name FROM deckmodel;")
    assert "Deck Test MCP Registry" in res or "name" in res or "[]" in res

    nbsp_result = MCPToolRegistry.query_peewee("SELECT name FROM deckmodel WHERE name LIKE '%&nbsp;%'")
    assert "Deck &nbsp; entity" in nbsp_result
    entity_result = MCPToolRegistry.query_peewee("SELECT name FROM deckmodel WHERE name LIKE '%-&gt;%'")
    assert "Deck -&gt; entity" in entity_result

    literal_result = MCPToolRegistry.query_peewee("SELECT '-- literal; /* still literal */' AS value")
    assert "-- literal; /* still literal */" in literal_result
    escaped_quote_result = MCPToolRegistry.query_peewee("SELECT 'a''; DROP TABLE notemodel' AS value")
    assert "a'; DROP TABLE notemodel" in escaped_quote_result

    commented_result = MCPToolRegistry.query_peewee("-- leading comment\nSELECT 1 /* ignored ; */")
    assert "1" in commented_result
    multi_statement_result = MCPToolRegistry.query_peewee("SELECT 1; DROP TABLE notemodel")
    assert "une seule instruction SQL" in multi_statement_result
    commented_multi_statement_result = MCPToolRegistry.query_peewee("SELECT 1; -- trailing comment\nDROP TABLE notemodel")
    assert "une seule instruction SQL" in commented_multi_statement_result
    assert NoteModel.select().count() == 0

    # Requête bloquée sur table sensible
    res_secret = MCPToolRegistry.query_peewee("SELECT * FROM llm_configs;")
    assert "Erreur" in res_secret or "interdite" in res_secret.lower() or "sécurité" in res_secret.lower()


def test_mcp_tool_registry_get_collection_panorama_360(mock_db):
    """Vérifie l'outil get_collection_panorama_360."""
    res = MCPToolRegistry.get_collection_panorama_360()
    assert "Panorama 360" in res or "Collection" in res


# =====================================================================
# TESTS RESOURCE MCP : INTROSPECTION DE SCHÉMA (ankidraft://schema/{table})
# =====================================================================


def test_mcp_tool_registry_get_table_schema_data_notes_table(mock_db):
    """Vérifie l'introspection de schéma pour la table 'notemodel'."""
    result = MCPToolRegistry._get_table_schema_data("notemodel")

    assert result["table_name"] == "notemodel"
    assert isinstance(result["columns"], list)
    assert len(result["columns"]) >= 8

    # Vérifier la structure des colonnes (selon NoteModel réel)
    col_names = {c["name"] for c in result["columns"]}
    assert "id" in col_names
    assert "guid" in col_names
    assert "note_type_id" in col_names  # FK vers NoteTypeModel (colonne SQLite réelle)
    assert "tags" in col_names
    assert "status" in col_names
    assert "anki_id" in col_names
    assert "anki_content_hash" in col_names
    assert "sort_field" in col_names

    # Vérifier la clé primaire
    pk_cols = [c for c in result["columns"] if c["primary_key"]]
    assert len(pk_cols) == 1
    assert pk_cols[0]["name"] == "id"

    # Vérifier les index
    assert isinstance(result["indexes"], list)

    # Vérifier les foreign keys (note_type_id vers notetypemodel)
    assert isinstance(result["foreign_keys"], list)
    fk_from_cols = {fk["from"] for fk in result["foreign_keys"]}
    assert "note_type_id" in fk_from_cols

    # Vérifier les contraintes
    assert isinstance(result["constraints"], list)
    constraint_types = {c["type"] for c in result["constraints"]}
    assert "PRIMARY KEY" in constraint_types


def test_mcp_tool_registry_get_table_schema_data_cards_table(mock_db):
    """Vérifie l'introspection de schéma pour la table 'cardmodel'."""
    result = MCPToolRegistry._get_table_schema_data("cardmodel")

    assert result["table_name"] == "cardmodel"
    col_names = {c["name"] for c in result["columns"]}
    assert "id" in col_names
    assert "note_id" in col_names
    assert "deck_id" in col_names
    assert "ivl" in col_names
    assert "reps" in col_names
    assert "lapses" in col_names
    assert "flags" in col_names


def test_mcp_tool_registry_get_table_schema_data_decks_table(mock_db):
    """Vérifie l'introspection de schéma pour la table 'deckmodel'."""
    result = MCPToolRegistry._get_table_schema_data("deckmodel")

    assert result["table_name"] == "deckmodel"
    col_names = {c["name"] for c in result["columns"]}
    assert "id" in col_names
    assert "name" in col_names
    assert "description" in col_names


def test_mcp_tool_registry_get_table_schema_data_documents_table(mock_db):
    """Vérifie l'introspection de schéma pour la table 'documentmodel'."""
    result = MCPToolRegistry._get_table_schema_data("documentmodel")

    assert result["table_name"] == "documentmodel"
    col_names = {c["name"] for c in result["columns"]}
    assert "id" in col_names
    assert "title" in col_names
    assert "folder_id" in col_names


def test_mcp_tool_registry_get_table_schema_rejects_sqlite_master(mock_db):
    """Vérifie que les tables système sont rejetées."""
    with pytest.raises(PermissionError):
        MCPToolRegistry._get_table_schema_data("sqlite_master")

    with pytest.raises(PermissionError):
        MCPToolRegistry._get_table_schema_data("sqlite_schema")

    with pytest.raises(PermissionError):
        MCPToolRegistry._get_table_schema_data("sqlite_temp_master")


def test_mcp_tool_registry_get_table_schema_rejects_sensitive_tables(mock_db):
    """Vérifie que les tables sensibles sont rejetées."""
    with pytest.raises(PermissionError):
        MCPToolRegistry._get_table_schema_data("llm_configs")

    with pytest.raises(PermissionError):
        MCPToolRegistry._get_table_schema_data("settings")

    with pytest.raises(PermissionError):
        MCPToolRegistry._get_table_schema_data("settingmodel")


def test_mcp_tool_registry_get_table_schema_rejects_unknown_table(mock_db):
    """Vérifie que les tables inconnues ou non listées sont rejetées."""
    with pytest.raises(PermissionError):
        MCPToolRegistry._get_table_schema_data("nonexistent_table")

    with pytest.raises(PermissionError):
        MCPToolRegistry._get_table_schema_data("random_table")


def test_mcp_tool_registry_get_table_schema_case_insensitive(mock_db):
    """Vérifie que le nom de table est traité de manière insensible à la casse."""
    result_lower = MCPToolRegistry._get_table_schema_data("notemodel")
    result_upper = MCPToolRegistry._get_table_schema_data("NOTEMODEL")
    result_mixed = MCPToolRegistry._get_table_schema_data("NoteModel")

    assert result_lower["table_name"] == "notemodel"
    assert result_upper["table_name"] == "notemodel"
    assert result_mixed["table_name"] == "notemodel"


def test_mcp_tool_registry_get_table_schema_json_structure(mock_db):
    """Vérifie la structure JSON exacte retournée."""
    result = MCPToolRegistry._get_table_schema_data("notemodel")

    # Vérifier les clés principales
    assert set(result.keys()) == {"table_name", "columns", "indexes", "foreign_keys", "constraints"}

    # Vérifier structure colonne
    for col in result["columns"]:
        assert set(col.keys()) == {"name", "type", "not_null", "default", "primary_key"}

    # Vérifier structure index
    for idx in result["indexes"]:
        assert set(idx.keys()) == {"name", "columns", "unique"}

    # Vérifier structure foreign key
    for fk in result["foreign_keys"]:
        assert set(fk.keys()) == {"from", "to_table", "to_column", "on_update", "on_delete"}

    # Vérifier structure contrainte
    for constr in result["constraints"]:
        assert set(constr.keys()) == {"name", "type", "columns"}
