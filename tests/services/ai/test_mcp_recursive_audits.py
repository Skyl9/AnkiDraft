"""Contrats des audits MCP sur les branches de paquets."""

import asyncio
import json

import pytest

from ankidraft.database.models import CardModel, DeckModel, NoteModel, NoteTypeModel, NoteVersionModel
from ankidraft.services.ai.mcp_server import mcp
from ankidraft.services.ai.mcp_tool_registry import MCP_TOOLS, MCPToolRegistry
from ankidraft.services.cards.image_occlusion_service import IOE_FIELDS

pytestmark = pytest.mark.integration


def test_recursive_stats_and_scan() -> None:
    parent = DeckModel.create(name="Parent_%")
    child = DeckModel.create(name="Parent_%::Enfant")
    grandchild = DeckModel.create(name="Parent_%::Enfant::Feuille")
    neighbour = DeckModel.create(name="parent_%::Exclu")
    wildcard_neighbour = DeckModel.create(name="ParentXYZX::Exclu")
    note_type = NoteTypeModel.create(name="Audit")
    tied_notes = []
    for deck, count, reps in [(child, 1, 10), (grandchild, 3, 2), (neighbour, 1, 100), (wildcard_neighbour, 1, 100)]:
        for index in range(count):
            note = NoteModel.create(note_type=note_type)
            CardModel.create(deck=deck, note=note, reps=reps, lapses=index + 1)
            if deck in (child, grandchild) and index == 0:
                tied_notes.append(note.id)

    async def call_scan(*, recursive: bool = True) -> str:
        result = await mcp.call_tool("inspect_deck_deep_scan", {"deck_name": parent.name, "leech_limit": 0, "recursive": recursive})
        return str(result.content[0].text)

    assert "Nombre moyen de révisions : 4.0" in MCPToolRegistry.get_deck_stats(parent.name)
    assert "Nombre total de cartes : 0" in MCPToolRegistry.get_deck_stats(parent.name, recursive=False)
    report = asyncio.run(call_scan())
    assert "4 cartes" in report
    assert "Top cartes" not in report
    assert "ne contient aucune carte" in asyncio.run(call_scan(recursive=False))
    assert MCPToolRegistry.inspect_deck_deep_scan(parent.name, leech_limit=2).count(" oublis, intervalle") == 2
    assert "Erreur" in MCPToolRegistry.inspect_deck_deep_scan(parent.name, leech_limit=-1)
    all_cards = MCPToolRegistry.inspect_deck_deep_scan(parent.name, leech_limit=2**63)
    assert all_cards.count(" oublis, intervalle") == 4
    first, second = tied_notes
    assert all_cards.index(f"Note #{first} (") < all_cards.index(f"Note #{second} (")
    for _ in range(3):
        CardModel.create(deck=child, note=NoteModel.create(note_type=note_type), lapses=1)
    assert MCPToolRegistry.inspect_deck_deep_scan(parent.name).count(" oublis, intervalle") == 5
    assert MCPToolRegistry.inspect_deck_deep_scan(parent.name, leech_limit=6).count(" oublis, intervalle") == 6
    schemas = {tool["function"]["name"]: tool["function"]["parameters"] for tool in MCP_TOOLS}
    assert schemas["inspect_deck_deep_scan"]["properties"]["leech_limit"]["minimum"] == 0


def test_recursive_content_audits_deduplicate_notes() -> None:
    parent = DeckModel.create(name="Arbre")
    child = DeckModel.create(name="Arbre::Enfant")
    sibling = DeckModel.create(name="Arbre::Autre")
    note_type = NoteTypeModel.create(name="Contenu")
    first = NoteModel.create(note_type=note_type)
    second = NoteModel.create(note_type=note_type)
    for note in (first, second):
        NoteVersionModel.create(note=note, content='{"Front": "Question identique", "Back": "Réponse"}')
    CardModel.create(deck=child, note=first)
    CardModel.create(deck=child, note=first, template_index=1)
    CardModel.create(deck=sibling, note=second)

    assert "3 cartes physiques pour 2 notes distinctes" in MCPToolRegistry.diagnose_deck_weaknesses(parent.name)
    assert "ne contient aucune carte" in MCPToolRegistry.diagnose_deck_weaknesses(parent.name, recursive=False)
    assert "1 anomalies détectées" in MCPToolRegistry.audit_deck_wozniak(parent.name)
    assert "0 notes examinées" in MCPToolRegistry.audit_deck_wozniak(parent.name, recursive=False)

    def interrupted_read(*args: object, **kwargs: object) -> None:
        raise RuntimeError("Lecture interrompue")

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(NoteVersionModel, "get_or_none", interrupted_read)
        assert "Erreur lors de l'audit Wozniak" in MCPToolRegistry.audit_deck_wozniak(parent.name)


def test_weakness_verbosity_uses_rendered_faces_and_penalizes_each_note_once() -> None:
    deck = DeckModel.create(name="Verbosité rendue")
    note_type = NoteTypeModel.create(
        name="Faces rendues",
        templates=json.dumps(
            [
                {"name": "Principale", "qfmt": "<div>{{Front}}</div>", "afmt": "<section>{{Back}}</section>"},
                {"name": "Bis", "qfmt": "{{Front}}", "afmt": "{{Back}}"},
            ]
        ),
    )
    visible_long_text = " ".join(["motvisible"] * 31)
    verbose_note = NoteModel.create(note_type=note_type)
    NoteVersionModel.create(
        note=verbose_note,
        content=json.dumps({"Front": visible_long_text, "Back": "x" * 201}),
        is_active=True,
    )
    CardModel.create(deck=deck, note=verbose_note, template_index=0)
    CardModel.create(deck=deck, note=verbose_note, template_index=1)

    clean_type = NoteTypeModel.create(
        name="HTML et formules",
        templates=json.dumps([{"name": "Maths", "qfmt": "{{Front}}", "afmt": "{{Back}}"}]),
    )
    clean_note = NoteModel.create(note_type=clean_type)
    long_formula = " ".join([r"x_{i}" + " + " * 8] * 8)
    NoteVersionModel.create(
        note=clean_note,
        content=json.dumps(
            {
                "Front": "<div><b>Énergie</b>&nbsp;: <span>$" + long_formula + "$</span></div>",
                "Back": '<img src="' + ("dossier/nom-de-fichier-extremement-long/" * 15) + 'schema.png">',
            }
        ),
        is_active=True,
    )
    CardModel.create(deck=deck, note=clean_note, template_index=0)

    boundary_note = NoteModel.create(note_type=clean_type)
    NoteVersionModel.create(
        note=boundary_note,
        content=json.dumps({"Front": " ".join(["mot"] * 30), "Back": "x" * 200}),
        is_active=True,
    )
    CardModel.create(deck=deck, note=boundary_note, template_index=0)

    report = MCPToolRegistry.diagnose_deck_weaknesses(deck.name)

    assert "Surcharge textuelle / Verbosité (>200 car. ou >30 mots) : 1" in report
    assert f"Note #{verbose_note.id}" in report
    assert "Recto" in report
    assert "Verso" in report
    assert f"Note #{clean_note.id}" not in report
    assert f"Note #{boundary_note.id}" not in report


def test_weakness_audit_reports_empty_conditional_physical_cards_once() -> None:
    deck = DeckModel.create(name="Rectos conditionnels")
    note_type = NoteTypeModel.create(
        name="Conditionnels",
        templates=json.dumps(
            [
                {
                    "name": "Positif puis négatif",
                    "qfmt": "{{#Gate}}{{^Optional}}{{Front}}{{/Optional}}{{/Gate}}",
                    "afmt": "{{Back}}",
                },
                {"name": "Condition média", "qfmt": "{{#Image}}<img src='image.png'>{{/Image}}", "afmt": "{{Back}}"},
                {"name": "Sans condition", "qfmt": "{{Front}}", "afmt": "{{Back}}"},
            ]
        ),
    )
    note = NoteModel.create(note_type=note_type)
    note.add_version({"Gate": "oui", "Optional": "présent", "Front": "Question", "Back": "Réponse"})
    empty_conditional = CardModel.create(deck=deck, note=note, template_index=0)
    second_empty_conditional = CardModel.create(deck=deck, note=note, template_index=0)

    empty_field_note = NoteModel.create(note_type=note_type)
    empty_field_note.add_version({"Gate": "", "Front": "Question", "Back": "Réponse"})
    empty_field_conditional = CardModel.create(deck=deck, note=empty_field_note, template_index=0)

    media_note = NoteModel.create(note_type=note_type)
    media_note.add_version({"Image": '<img src="image.png">', "Back": "Réponse"})
    CardModel.create(deck=deck, note=media_note, template_index=1)

    non_conditional_note = NoteModel.create(note_type=note_type)
    non_conditional_note.add_version({"Front": "", "Back": "Réponse"})
    CardModel.create(deck=deck, note=non_conditional_note, template_index=2)

    cloze_type = NoteTypeModel.create(
        name="Cloze à exclure",
        templates=json.dumps(
            [
                {"name": "Conditionnel", "qfmt": "{{#Gate}}{{Front}}{{/Gate}}", "afmt": "{{Back}}"},
                {"name": "Cloze au verso", "qfmt": "{{Front}}", "afmt": "{{cloze:Text}}"},
            ]
        ),
    )
    cloze_note = NoteModel.create(note_type=cloze_type)
    cloze_note.add_version({"Gate": "", "Text": "{{c1::mot}}"})
    CardModel.create(deck=deck, note=cloze_note, template_index=0)

    out_of_range_note = NoteModel.create(note_type=note_type)
    out_of_range_note.add_version({"Front": "", "Back": "Réponse"})
    CardModel.create(deck=deck, note=out_of_range_note, template_index=99)

    report = MCPToolRegistry.diagnose_deck_weaknesses(deck.name)

    assert "Cartes conditionnelles au recto vide : 3" in report
    assert report.count(f"Carte #{empty_conditional.id}") == 1
    assert report.count(f"Carte #{second_empty_conditional.id}") == 1
    assert report.count(f"Carte #{empty_field_conditional.id}") == 1
    assert report.count("Carte #") == 3
    assert f"Note #{note.id}" in report
    assert "Rectos conditionnels" in report
    assert "index 0" in report
    assert "Positif puis négatif" in report
    assert "Score de Santé Global : 100/100" in report


def test_recursive_duplicates_beyond_legacy_limit() -> None:
    parent = DeckModel.create(name="Doublons")
    child = DeckModel.create(name="Doublons::Premier")
    sibling = DeckModel.create(name="Doublons::Second")
    note_type = NoteTypeModel.create(name="Paires")
    for _ in range(81):
        CardModel.create(deck=child, note=NoteModel.create(note_type=note_type))
    for deck, question, answer in [
        (child, "Quelle capitale ?", "Paris"),
        (sibling, "Quelle capitale ?", "Paris"),
        (sibling, "Quelle capitale ?", "Rome"),
        (child, "Quelle norme 1 ?", "Formule"),
        (sibling, "Quelle norme 2 ?", "Formule"),
    ]:
        note = NoteModel.create(note_type=note_type)
        note.add_version({"Front": question, "Back": answer})
        CardModel.create(deck=deck, note=note)

    report = MCPToolRegistry.find_duplicate_cards(parent.name)
    assert "5 notes examinées sur 86" in report
    assert "1 paire(s) à fusionner" in report
    assert "2 ambiguïté(s) à reformuler" in report
    assert "0 notes examinées sur 0" in MCPToolRegistry.find_duplicate_cards(parent.name, recursive=False)
    assert "Erreur" in MCPToolRegistry.find_duplicate_cards("Introuvable")


def test_duplicate_audit_applies_inclusive_threshold_and_rejects_invalid_values() -> None:
    deck = DeckModel.create(name="Seuil des doublons")
    note_type = NoteTypeModel.create(name="Questions courtes")
    for front in ("abcd", "abce"):
        note = NoteModel.create(note_type=note_type)
        note.add_version({"Front": front, "Back": "Même réponse"})
        CardModel.create(deck=deck, note=note)

    assert "1 paire(s) à fusionner" in MCPToolRegistry.find_duplicate_cards(deck.name, threshold=0.75)
    assert "Aucun doublon détecté" in MCPToolRegistry.find_duplicate_cards(deck.name, threshold=0.751)
    for threshold in (float("nan"), float("inf"), 0.099, 1.001):
        assert "Erreur" in MCPToolRegistry.find_duplicate_cards(deck.name, threshold=threshold)


def test_duplicate_audit_preserves_math_discriminants_and_canonicalizes_equivalent_norms() -> None:
    deck = DeckModel.create(name="Normalisation mathématique")
    note_type = NoteTypeModel.create(name="Questions mathématiques")
    questions = (
        ("Quelle est la norme 1 de A ?", "Réponse 1"),
        ("Quelle est la norme 2 de A ?", "Réponse 2"),
        (r"Quelle est la norme de $\tilde{\|A\|}_{\infty}$ ?", "Norme infinie"),
        (r"Quelle est la norme de $|||A|||_{\infty}$ ?", "Norme infinie"),
    )
    for front, answer in questions:
        note = NoteModel.create(note_type=note_type)
        note.add_version({"Front": front, "Back": answer})
        CardModel.create(deck=deck, note=note)

    report = MCPToolRegistry.find_duplicate_cards(deck.name)

    assert "1 paire(s) à fusionner" in report
    assert "0 ambiguïté(s) à reformuler" in report
    assert "Note #3 vs Note #4" in report
    assert "Note #1 vs Note #2" not in report


def test_duplicate_audit_preserves_indices_operators_and_greek_symbols() -> None:
    deck = DeckModel.create(name="Discriminants mathématiques")
    note_type = NoteTypeModel.create(name="Expressions")
    for front in (
        "Calculer x_1 + 1",
        "Calculer x_2 + 1",
        "Calculer x_i + 1",
        "Calculer x_j + 1",
        "Calculer x_i - 1",
        "Calculer α_i",
        "Calculer β_i",
        "Déterminer si la somme de la suite x_{i+1} converge vers zéro dans ce contexte",
        "Déterminer si la somme de la suite x_{j+1} converge vers zéro dans ce contexte",
        "Déterminer si l'expression x_i - y converge vers zéro dans ce contexte",
        "Déterminer si l'expression x_i y converge vers zéro dans ce contexte",
    ):
        note = NoteModel.create(note_type=note_type)
        note.add_version({"Front": front, "Back": "Même résultat"})
        CardModel.create(deck=deck, note=note)

    report = MCPToolRegistry.find_duplicate_cards(deck.name)

    assert "Aucun doublon détecté" in report


def test_duplicate_audit_classifies_divergent_or_missing_answers_as_ambiguities() -> None:
    deck = DeckModel.create(name="Réponses ambiguës")
    note_type = NoteTypeModel.create(name="Questions ambiguës")
    for front, answer in (
        ("Question commune", "Paris"),
        ("Question commune", "Rome"),
        ("Question commune", ""),
    ):
        note = NoteModel.create(note_type=note_type)
        note.add_version({"Front": front, "Back": answer})
        CardModel.create(deck=deck, note=note)

    report = MCPToolRegistry.find_duplicate_cards(deck.name)

    assert "0 paire(s) à fusionner" in report
    assert "3 ambiguïté(s) à reformuler" in report


def test_duplicate_audit_uses_remarks_for_native_image_occlusion() -> None:
    deck = DeckModel.create(name="Occlusions")
    note_type = NoteTypeModel.create(name="Image Occlusion Enhanced", fields_schema=json.dumps(IOE_FIELDS))
    notes = []
    for identifier in ("occl_1730000000_abcdef_1", "occl_1730000001_123456_1"):
        note = NoteModel.create(note_type=note_type)
        note.add_version(
            {
                "id": identifier,
                "Header": "Quelle structure est masquée ?",
                "Image": '<img src="schema.png">',
                "Question Mask": "<svg>question</svg>",
                "Answer Mask": "<svg>answer</svg>",
                "Original Mask": "<svg>original</svg>",
                "Footer": "",
                "Remarks": "Le noyau cellulaire.",
                "Sources": "schema.png",
                "Extra 1": "",
                "Extra 2": "Mode: Hide One",
            }
        )
        CardModel.create(deck=deck, note=note)
        notes.append(note)

    report = MCPToolRegistry.find_duplicate_cards(deck.name)

    assert "2 notes examinées sur 2" in report
    assert "1 paire(s) à fusionner" in report
    assert f"Note #{notes[0].id} vs Note #{notes[1].id}" in report


def test_recursive_scope_and_tool_schemas() -> None:
    child = DeckModel.create(name="Sans racine::Feuille")
    note_type = NoteTypeModel.create(name="Portée")
    CardModel.create(deck=child, note=NoteModel.create(note_type=note_type))
    assert "Nombre total de cartes : 1" in MCPToolRegistry.get_deck_stats("Sans racine")
    assert "Erreur" in MCPToolRegistry.get_deck_stats("Sans racine", recursive=False)

    names = {
        "get_deck_stats",
        "inspect_deck_deep_scan",
        "diagnose_deck_weaknesses",
        "audit_deck_wozniak",
        "find_duplicate_cards",
    }
    consultant = {tool["function"]["name"]: tool["function"]["parameters"] for tool in MCP_TOOLS}

    async def check_fastmcp() -> None:
        tools = await mcp.list_tools()
        schemas = {tool.name: tool.input_schema for tool in tools}
        for schema_map in (consultant, schemas):
            for name in names:
                schema = schema_map[name]
                recursive = schema["properties"]["recursive"]
                assert recursive["type"] == "boolean"
                assert recursive["default"] is True
                assert "recursive" not in schema.get("required", [])
            limit = schema_map["inspect_deck_deep_scan"]["properties"]["leech_limit"]
            assert (limit["type"], limit["minimum"], limit["default"]) == ("integer", 0, 5)

    asyncio.run(check_fastmcp())


def test_duplicate_coverage_and_counts_for_a_large_group() -> None:
    deck = DeckModel.create(name="Groupe")
    note_type = NoteTypeModel.create(name="Questions")
    for question, answer, count in [("Capitale", "Paris", 20), ("Capitale", "Rome", 10), ("", "Paris", 2)]:
        for _ in range(count):
            note = NoteModel.create(note_type=note_type)
            note.add_version({"Front": question, "Back": answer, "Extra": "Une annexe commune"})
            CardModel.create(deck=deck, note=note)

    report = MCPToolRegistry.find_duplicate_cards(deck.name)
    assert "30 notes examinées sur 32" in report
    assert "235 paire(s) à fusionner" in report
    assert "200 ambiguïté(s) à reformuler" in report
    assert report.count(" vs Note #") == 8


def test_read_only_audits_ignore_proposed_note_changes() -> None:
    deck = DeckModel.create(name="Persistance")
    note_type = NoteTypeModel.create(name="Recto verso")
    first = NoteModel.create(note_type=note_type)
    second = NoteModel.create(note_type=note_type)
    for note, question in ((first, "Première question"), (second, "Question distincte")):
        note.add_version({"Front": question, "Back": "Paris"})
        CardModel.create(deck=deck, note=note, lapses=1)

    calls = (
        MCPToolRegistry.get_deck_stats,
        MCPToolRegistry.inspect_deck_deep_scan,
        MCPToolRegistry.diagnose_deck_weaknesses,
        MCPToolRegistry.audit_deck_wozniak,
        MCPToolRegistry.find_duplicate_cards,
    )
    before = [audit(deck.name) for audit in calls]
    staged = MCPToolRegistry.propose_card_refactor(second.id, json.dumps({"Front": "Première question", "Back": "Paris"}))
    assert json.loads(staged)["status"] == "staged_diff"
    assert [audit(deck.name) for audit in calls] == before
