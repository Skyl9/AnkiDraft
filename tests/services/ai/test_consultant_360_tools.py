"""Tests unitaires pour les outils de contrôle qualité et de diagnostic 360° du Consultant IA."""

import asyncio
import json
import uuid
from typing import Any

import pytest

from ankidraft.database.models import (
    CardModel,
    DeckModel,
    DocumentModel,
    NoteModel,
    NoteTypeModel,
    NoteVersionModel,
)
from ankidraft.services.ai.mcp_server import mcp
from ankidraft.services.ai.mcp_tool_registry import DEFAULT_CONSULTANT_TOOLS, MCPToolRegistry
from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

pytestmark = pytest.mark.integration


def _extract_text(res: Any) -> str:
    return str(res.content[0].text) if hasattr(res, "content") and res.content else str(res)


@pytest.fixture
def sample_data():
    uid = uuid.uuid4().hex[:6]
    deck = DeckModel.create(name=f"Deck 360 {uid}")
    nt = NoteTypeModel.create(
        name=f"NoteType 360 {uid}",
        fields_schema='["Front", "Back"]',
        templates="[]",
        css_style=".card { font-size: 14px; }",
    )
    doc = DocumentModel.create(title=f"Doc 360 {uid}", file_path=f"/path/{uid}.pdf", format="pdf")

    # Carte 1 normale
    note1 = NoteModel.create(guid=f"g1_{uid}", note_type=nt, tags="tag1 tag2")
    NoteVersionModel.create(note=note1, version_number=1, content='{"Front": "Question courte", "Back": "Reponse claire"}', is_active=True)
    card1 = CardModel.create(note=note1, deck=deck, reps=4, lapses=0, ivl=10)

    # Carte 2 sangsue et verbeuse (pour audit Wozniak)
    note2 = NoteModel.create(guid=f"g2_{uid}", note_type=nt, tags="tag2 sangsue")
    long_front = "Voici une question extrêmement longue avec beaucoup trop de détails inutiles pour tester l'atomicité de la carte mémoire."
    long_back = "Voici une réponse détaillée comportant une liste :\n- Point 1\n- Point 2\n- Point 3"
    NoteVersionModel.create(note=note2, version_number=1, content=json.dumps({"Front": long_front, "Back": long_back}), is_active=True)
    card2 = CardModel.create(note=note2, deck=deck, reps=10, lapses=5, ivl=1)

    return {
        "uid": uid,
        "deck": deck,
        "nt": nt,
        "doc": doc,
        "note1": note1,
        "note2": note2,
        "card1": card1,
        "card2": card2,
    }


def test_get_collection_panorama_360(sample_data):
    panorama = MCPToolRegistry.get_collection_panorama_360()
    assert "Panorama 360° de la Collection AnkiDraft" in panorama
    assert "Total Paquets :" in panorama
    assert "Total Cartes :" in panorama
    assert "Cartes Sangsues globales" in panorama


def test_inspect_deck_deep_scan(sample_data):
    deck = sample_data["deck"]
    scan = MCPToolRegistry.inspect_deck_deep_scan(deck.name)
    assert f"Deep Scan du Paquet '{deck.name}'" in scan
    assert "Apprentissage" in scan
    assert "Top cartes sangsues" in scan


def test_inspect_deck_deep_scan_non_existent():
    res = MCPToolRegistry.inspect_deck_deep_scan("Paquet_Totalement_Inconnu_XYZ")
    assert "Erreur" in res or "n'existe pas" in res


def test_audit_deck_wozniak(sample_data):
    deck = sample_data["deck"]
    res = MCPToolRegistry.audit_deck_wozniak(deck.name)
    assert "Rapport d'Audit Qualité Wozniak" in res
    assert "Score de conformité global" in res


def test_audit_card_wozniak(sample_data):
    note = sample_data["note2"]
    res = MCPToolRegistry.audit_card_wozniak(note.id)
    assert "Audit Wozniak de la Note" in res
    assert "Règle #4 (Atomicité)" in res or "Score Qualité" in res


def test_find_duplicate_cards(sample_data):
    deck = sample_data["deck"]
    res = MCPToolRegistry.find_duplicate_cards(deck.name, threshold=0.8)
    assert "doublon" in res.lower() or "similarité" in res.lower()


def test_find_duplicate_cards_filters_image_occlusion_siblings_and_keeps_real_duplicates(sample_data):
    deck = sample_data["deck"]
    ioe_type = NoteTypeModel.create(
        name=f"Image Occlusion Enhanced {sample_data['uid']}",
        fields_schema=json.dumps(["ID (hidden)", "Image", "Question Mask", "Answer Mask", "Original Mask", "Header"]),
    )
    sibling_notes = []
    for index in range(1, 5):
        note = NoteModel.create(note_type=ioe_type)
        NoteVersionModel.create(
            note=note,
            version_number=1,
            content=json.dumps(
                {
                    "ID (hidden)": f"group-b20a425a-oa-{index}",
                    "Image": "<img src='plate.png'>",
                    "Question Mask": f"<img src='question-{index}.svg'>",
                    "Answer Mask": f"<img src='answer-{index}.svg'>",
                    "Original Mask": "<img src='original.svg'>",
                    "Header": "Schéma anatomique",
                }
            ),
            is_active=True,
        )
        CardModel.create(note=note, deck=deck)
        sibling_notes.append(note)

    for index in range(1, 5):
        note = NoteModel.create(note_type=ioe_type)
        NoteVersionModel.create(
            note=note,
            version_number=1,
            content=json.dumps(
                {
                    "id": f"occl_1730000000_abcdef_{index}",
                    "Image": "<img src='plate.png'>",
                    "Question Mask": f"<img src='question-{index}.svg'>",
                    "Answer Mask": f"<img src='answer-{index}.svg'>",
                    "Original Mask": "<img src='original.svg'>",
                    "Header": "Le noyau est entouré d'une membrane double.",
                }
            ),
            is_active=True,
        )
        CardModel.create(note=note, deck=deck)
        sibling_notes.append(note)

    duplicate_notes = []
    for _index in range(2):
        note = NoteModel.create(note_type=sample_data["nt"])
        NoteVersionModel.create(
            note=note,
            version_number=1,
            content=json.dumps({"Front": "Quelle est la définition de la compacité ?", "Back": "Une propriété topologique."}),
            is_active=True,
        )
        CardModel.create(note=note, deck=deck)
        duplicate_notes.append(note)

    result = MCPToolRegistry.find_duplicate_cards(deck.name, threshold=0.8)

    assert f"Note #{duplicate_notes[0].id} vs Note #{duplicate_notes[1].id}" in result
    assert all(f"Note #{note.id}" not in result for note in sibling_notes)


@pytest.mark.parametrize("answer", ["", "Nerf médian"])
def test_find_duplicate_cards_compares_image_occlusion_text_across_groups(sample_data, answer: str) -> None:
    deck = sample_data["deck"]
    ioe_type = NoteTypeModel.create(
        name=f"Image Occlusion Groups {sample_data['uid']}",
        fields_schema=json.dumps(["ID (hidden)", "Image", "Question Mask", "Answer Mask", "Header", "Back"]),
    )
    group_notes = []
    for group_index in range(2):
        note = NoteModel.create(note_type=ioe_type)
        NoteVersionModel.create(
            note=note,
            version_number=1,
            content=json.dumps(
                {
                    "ID (hidden)": f"group-{group_index}-oa-1",
                    "Image": f"<img src='plate-{group_index}.png'>",
                    "Question Mask": f"<img src='question-{group_index}.svg'>",
                    "Answer Mask": f"<img src='answer-{group_index}.svg'>",
                    "Header": "Quelle structure anatomique est représentée ?",
                    "Back": answer,
                }
            ),
            is_active=True,
        )
        CardModel.create(note=note, deck=deck)
        group_notes.append(note)

    result = MCPToolRegistry.find_duplicate_cards(deck.name, threshold=0.8)

    pair = f"Note #{group_notes[0].id} vs Note #{group_notes[1].id}"
    assert pair in result
    expected_qualification = "1 paire(s) à fusionner" if answer else "1 ambiguïté(s) à reformuler"
    assert expected_qualification in result
    assert "4 notes examinées sur 4" in result


def test_find_duplicate_cards_ignores_image_occlusion_technical_fields(sample_data):
    deck = sample_data["deck"]
    ioe_type = NoteTypeModel.create(
        name=f"Image Occlusion Technical {sample_data['uid']}",
        fields_schema=json.dumps(["ID (hidden)", "Image", "Question Mask", "Answer Mask", "Original Mask"]),
    )
    for group_index in range(2):
        note = NoteModel.create(note_type=ioe_type)
        NoteVersionModel.create(
            note=note,
            version_number=1,
            content=json.dumps(
                {
                    "ID (hidden)": f"group-{group_index}-oa-1",
                    "Image": "<img src='plate.png'>",
                    "Question Mask": "<img src='question.svg'>",
                    "Answer Mask": "<img src='answer.svg'>",
                    "Original Mask": "<img src='original.svg'>",
                }
            ),
            is_active=True,
        )
        CardModel.create(note=note, deck=deck)

    result = MCPToolRegistry.find_duplicate_cards(deck.name, threshold=0.8)

    assert "Aucun doublon détecté" in result


def test_propose_card_refactor_garde_fou(sample_data):
    note = sample_data["note1"]
    new_data = {"Front": "Question Reformulée", "Back": "Réponse Optimisée"}
    res = MCPToolRegistry.propose_card_refactor(note.id, json.dumps(new_data), explanation="Simplification")

    parsed = json.loads(res)
    assert parsed.get("status") == "staged_diff"
    assert parsed.get("type") == "card"
    assert parsed.get("note_id") == note.id
    assert parsed.get("modified") == new_data

    # Vérifier que la BDD n'a PAS été modifiée (Garde-fou)
    v_active = NoteVersionModel.get(note=note, is_active=True)
    assert "Question courte" in v_active.content


def test_propose_card_split_garde_fou(sample_data):
    note = sample_data["note2"]
    atomic_cards = [
        {"Front": "Partie 1", "Back": "Réponse 1"},
        {"Front": "Partie 2", "Back": "Réponse 2"},
    ]
    res = MCPToolRegistry.propose_card_split(note.id, json.dumps(atomic_cards), explanation="Scission atomique")

    parsed = json.loads(res)
    assert parsed.get("status") == "staged_diff"
    assert parsed.get("type") == "split"
    assert len(parsed.get("modified")) == 2

    # Vérifier que la note originale n'est PAS encore archivée
    reloaded_note = NoteModel.get_by_id(note.id)
    assert reloaded_note.status != "archived"


def test_propose_css_tune_garde_fou(sample_data):
    nt = sample_data["nt"]
    current_css = nt.css_style
    css_snippet = ".card.highlight { color: #8b5cf6; }"
    res = MCPToolRegistry.propose_css_tune(nt.name, css_snippet)

    parsed = json.loads(res)
    assert parsed.get("status") == "staged_diff"
    assert parsed.get("type") == "css"
    assert parsed.get("original") == current_css
    assert parsed.get("modified") == f"{current_css}\n\n/* Consultant IA */\n{css_snippet}"

    css_tool_schema = next(tool["function"] for tool in DEFAULT_CONSULTANT_TOOLS if tool["function"]["name"] == "propose_css_tune")
    assert css_tool_schema["parameters"]["properties"]["mode"]["enum"] == ["append", "replace"]
    assert css_tool_schema["parameters"]["properties"]["mode"]["default"] == "append"

    replacement_css = ".card { color: #111827; }"

    async def _call_replace_tool() -> dict[str, Any]:
        tool_result = await mcp.call_tool(
            "propose_css_tune",
            {"note_type_name": nt.name, "css_snippet": replacement_css, "mode": "replace"},
        )
        return json.loads(_extract_text(tool_result))

    replace_payload = asyncio.run(_call_replace_tool())

    assert replace_payload.get("status") == "staged_diff"
    assert replace_payload.get("original") == current_css
    assert replace_payload.get("modified") == replacement_css
    assert NoteTypeModel.get_by_id(nt.id).css_style == current_css

    patch_id = replace_payload["patch_id"]
    apply_result = StagedPatchRegistry.apply_staged_patch(patch_id)

    assert apply_result["status"] == "applied"
    assert NoteTypeModel.get_by_id(nt.id).css_style == replacement_css

    empty_replace_res = MCPToolRegistry.propose_css_tune(nt.name, "", mode="replace")
    empty_replace_payload = json.loads(empty_replace_res)
    assert empty_replace_payload.get("modified") == ""

    empty_apply_result = StagedPatchRegistry.apply_staged_patch(empty_replace_payload["patch_id"])
    assert empty_apply_result["status"] == "applied"
    assert NoteTypeModel.get_by_id(nt.id).css_style == ""
