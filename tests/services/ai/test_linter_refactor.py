"""Tests unitaires pour la refonte du linter Wozniak : détecteurs réels, zéro carte factice, contrat cohérent."""

from __future__ import annotations

import pytest

from ankidraft.services.ai.linter import WozniakLinterEngine, resolve_audit_front

pytestmark = pytest.mark.integration


def _note(nid: int, recto: str, verso: str = "", extra: str = "", tags: str = "") -> dict:
    return {
        "id": nid,
        "note_type": "AnkiForge-Basic",
        "tags": tags or "#general",
        "recto": recto,
        "verso": verso,
        "extra": extra,
    }


def test_audit_deck_without_notes_returns_no_dummy_cards():
    """Aucune carte factice (card_id 1042, 1105, ...) ne doit être générée quand la base est vide."""
    report = WozniakLinterEngine.audit_deck(deck_id=None)
    assert report["score_global"] == 100
    for cat in report["categories"].values():
        assert cat["count"] == 0
        assert cat["items"] == []
    dummy_ids = {1042, 1105, 1218, 1340, 1088, 1092, 1095, 1120, 1135, 1012}
    for cat in report["categories"].values():
        for item in cat["items"]:
            assert item["card_id"] not in dummy_ids


def test_detect_atomicite_no_et_false_positive():
    """Le mot 'et' isolé dans le recto ne doit pas déclencher un faux positif d'atomicité."""
    real = [_note(1, "La question contient le mot et mais reste atomique et univoque.", "Réponse courte.")]
    items = WozniakLinterEngine._detect_atomicite_issues(real)
    assert items == []


def test_detect_atomicite_flags_overlong_note():
    real = [_note(2, " ".join(["mot"] * 50), "Réponse.")]
    items = WozniakLinterEngine._detect_atomicite_issues(real)
    assert len(items) == 1
    assert items[0]["card_id"] == 2


def test_detect_katex_flags_undelimited_latex():
    real = [_note(3, r"L'integrale \int_{-\infty}^{\infty} |f|^2 dx vaut 1.", "Réponse.")]
    items = WozniakLinterEngine._detect_katex_issues(real)
    assert len(items) == 1
    assert items[0]["card_id"] == 3


def test_detect_katex_accepts_delimited_latex():
    real = [_note(4, r"Voici la formule : $\int_{-\infty}^{\infty} |f|^2 dx = 1$.", "Réponse.")]
    items = WozniakLinterEngine._detect_katex_issues(real)
    assert items == []


def test_detect_katex_flags_unbalanced_dollars():
    real = [_note(5, r"Formule $\int x dx non fermee.", "Réponse.")]
    items = WozniakLinterEngine._detect_katex_issues(real)
    assert len(items) == 1


def test_detect_cloze_flags_cloze_on_basic_note():
    real = [_note(6, r"Les principes sont {{c1::Single Responsibility}} et {{c2::Open-Closed}}.", "Réponse.")]
    items = WozniakLinterEngine._detect_cloze_issues(real)
    assert len(items) == 1
    assert items[0]["card_id"] == 6


def test_detect_cloze_accepts_plain_note():
    real = [_note(7, "Question simple ?", "Réponse simple.")]
    items = WozniakLinterEngine._detect_cloze_issues(real)
    assert items == []


def test_detect_interference_flags_similar_recto():
    real = [
        _note(8, "Quelle est la formule de l'energie cinétique ?", "Ec = 1/2 m v^2."),
        _note(9, "Quelle est la formule de l'énergie cinétique ?", "Ec = 0.5 * m * v**2."),
    ]
    items = WozniakLinterEngine._detect_interference_issues(real)
    assert len(items) == 1


def test_detect_interference_no_false_positive_on_different_notes():
    real = [
        _note(10, "Quelle est la capitale de la France ?", "Paris."),
        _note(11, "Qui a écrit Les Misérables ?", "Victor Hugo."),
    ]
    items = WozniakLinterEngine._detect_interference_issues(real)
    assert items == []


def test_sources_diagnostic_service_removed():
    """La classe morte SourcesDiagnosticService n'existe plus dans le module linter."""
    import ankidraft.services.ai.linter as linter_mod

    assert not hasattr(linter_mod, "SourcesDiagnosticService")


def test_audit_deck_contract_exposes_score_global_and_titles():
    """Le contrat retourne score_global et categories[*].{title, count}, jamais total_notes/notes_flagged/name."""
    report = WozniakLinterEngine.audit_deck(deck_id=None)
    assert "score_global" in report
    assert "enable_cloze_audit" in report
    assert "categories" in report
    for _cat_id, cat in report["categories"].items():
        assert "title" in cat
        assert "count" in cat
        assert "items" in cat
        assert "score" in cat
        assert isinstance(cat["score"], int)
    # Pas de clés obsolètes du contrat
    assert "total_notes" not in report
    assert "notes_flagged" not in report
    for cat in report["categories"].values():
        assert "name" not in cat


def test_detect_interference_ignores_empty_rectos():
    """Des notes ayant un recto vide (ou uniquement des espaces) ne doivent pas générer de faux positifs quadratiques."""
    notes = [_note(100 + idx, "" if idx % 2 == 0 else "   ", f"Réponse {idx}") for idx in range(10)]
    items = WozniakLinterEngine._detect_interference_issues(notes)
    assert items == []


def test_resolve_audit_front_preserves_standard_and_resolves_custom_schema():
    """resolve_audit_front préserve Recto/Front/Text et résout le premier champ métier non technique du schéma."""
    import json
    from types import SimpleNamespace

    assert resolve_audit_front({"Recto": "Q1", "Verso": "R1"}, None) == "Q1"
    assert resolve_audit_front({"Front": "F1", "Back": "B1"}, None) == "F1"
    assert resolve_audit_front({"Text": "T1 {{c1::a}}"}, None) == "T1 {{c1::a}}"

    custom_nt = SimpleNamespace(fields_schema=json.dumps(["Anglais", "Français"]))
    assert resolve_audit_front({"Anglais": "ephemeral", "Français": "éphémère"}, custom_nt) == "ephemeral"

    ioe_nt = SimpleNamespace(fields_schema=json.dumps(["ID (hidden)", "Image", "Header", "Footer"]))
    assert resolve_audit_front({"ID (hidden)": "42", "Image": "<img src='a.png'>", "Header": "Schéma cœur", "Footer": ""}, ioe_nt) == "Schéma cœur"
    assert resolve_audit_front({"ID (hidden)": "42", "Image": "<img src='a.png'>", "Header": "", "Footer": ""}, ioe_nt) == ""


def test_audit_deck_custom_model_without_recto_no_quadratic_false_positives():
    """Un paquet de 55 notes distinctes sans champ Recto ne doit produire aucun faux positif quadratique, tout en détectant une vraie collision."""
    import json

    from ankidraft.database.models import CardModel, DeckModel, NoteModel, NoteTypeModel, NoteVersionModel

    deck = DeckModel.create(name="Prépa année 2::Anglais::Vocabulaire")
    nt_vocab = NoteTypeModel.create(
        name="Anglais vocabulaire",
        fields_schema=json.dumps(["Anglais", "Français"]),
    )

    distinct_words = [
        "aberration",
        "brevity",
        "cacophony",
        "dauntless",
        "ebullient",
        "facetious",
        "garrulous",
        "halcyon",
        "iconoclast",
        "juxtapose",
        "kaleidoscope",
        "labyrinth",
        "magnanimous",
        "nefarious",
        "obfuscate",
        "palliate",
        "quixotic",
        "recalcitrant",
        "sagacious",
        "taciturn",
        "ubiquitous",
        "vacillate",
        "wanderlust",
        "xenophobia",
        "yearning",
        "zealous",
        "alacrity",
        "bellicose",
        "candor",
        "deleterious",
        "ephemeral",
        "fastidious",
        "gregarious",
        "harbinger",
        "idiosyncrasy",
        "jubilant",
        "kinetic",
        "laconic",
        "malleable",
        "nonchalant",
        "ostentatious",
        "paradox",
        "quintessential",
        "resilient",
        "serendipity",
        "tenacious",
        "unanimous",
        "veracity",
        "whimsical",
        "zenith",
        "amalgamate",
        "benevolent",
        "clairvoyant",
        "dichotomy",
        "equanimity",
    ]
    for idx, word in enumerate(distinct_words):
        note = NoteModel.create(note_type=nt_vocab, tags="#vocab")
        NoteVersionModel.create(
            note=note,
            version_number=1,
            content=json.dumps({"Anglais": word, "Français": f"traduction {idx}"}),
            is_active=True,
        )
        CardModel.create(note=note, deck=deck, ord=0)

    report = WozniakLinterEngine.audit_deck(deck_id=deck.id)
    assert report["categories"]["cat-interference"]["count"] == 0
    assert report["categories"]["cat-interference"]["items"] == []

    # Ajout d'une vraie collision sur fields_schema[0] ("Anglais")
    dup_note = NoteModel.create(note_type=nt_vocab, tags="#vocab")
    NoteVersionModel.create(
        note=dup_note,
        version_number=1,
        content=json.dumps({"Anglais": "aberration", "Français": "autre traduction"}),
        is_active=True,
    )
    CardModel.create(note=dup_note, deck=deck, ord=0)

    report_with_collision = WozniakLinterEngine.audit_deck(deck_id=deck.id)
    assert report_with_collision["categories"]["cat-interference"]["count"] == 1


def test_audit_deck_ioe_without_text_header_no_false_positives():
    """Des notes Image Occlusion sans texte métier (uniquement ID (hidden) et Image) n'engendrent pas de faux positifs."""
    import json

    from ankidraft.database.models import CardModel, DeckModel, NoteModel, NoteTypeModel, NoteVersionModel

    deck = DeckModel.create(name="Anatomie IOE")
    nt_ioe = NoteTypeModel.create(
        name="Image Occlusion Enhanced",
        fields_schema=json.dumps(["ID (hidden)", "Image", "Header", "Question Mask", "Answer Mask", "Footer"]),
    )

    for idx in range(15):
        note = NoteModel.create(note_type=nt_ioe, tags="#anatomie")
        NoteVersionModel.create(
            note=note,
            version_number=1,
            content=json.dumps(
                {
                    "ID (hidden)": f"ioe-{idx}",
                    "Image": f"<img src='plate_{idx}.png'>",
                    "Header": "",
                    "Question Mask": f"<img src='q_{idx}.svg'>",
                    "Answer Mask": f"<img src='a_{idx}.svg'>",
                    "Footer": "",
                }
            ),
            is_active=True,
        )
        CardModel.create(note=note, deck=deck, ord=0)

    report = WozniakLinterEngine.audit_deck(deck_id=deck.id)
    assert report["categories"]["cat-interference"]["count"] == 0
