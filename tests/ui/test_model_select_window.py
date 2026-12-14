"""Tests unitaires et UI pour ModelSelectWindow."""

import uuid
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from ankidraft.database.models import NoteModel, NoteTypeModel
from ankidraft.ui.components.model_select_window import ModelSelectWindow

pytestmark = pytest.mark.ui


def test_model_select_window_init_allow_all(qtbot: Any, mock_db: Any) -> None:
    """Vérifie l'initialisation de ModelSelectWindow avec allow_all=True."""
    uid = uuid.uuid4().hex[:6]
    nt1 = NoteTypeModel.create(name=f"Basique {uid}", fields_schema='["Front", "Back"]', description="Description 1")
    NoteTypeModel.create(name=f"Cloze {uid}", fields_schema='["Text", "Extra"]', description="Description 2")

    # Créer une note liée à nt1
    NoteModel.create(note_type=nt1, tags="test")

    win = ModelSelectWindow(allow_all=True, current_model_id=-1)
    qtbot.addWidget(win)

    assert win.windowTitle() == "Sélectionner un type de note"
    assert win.tree.topLevelItemCount() >= 3  # "Tous les types de note" + nt1 + nt2

    # Vérifier l'item racine "Tous les types de note"
    root_item = win.tree.topLevelItem(0)
    assert root_item is not None
    assert "Tous les types de note" in root_item.text(0)

    # Tester la sélection et l'émission du signal
    emitted: list[tuple[int, str]] = []
    win.model_selected.connect(lambda mid, name: emitted.append((mid, name)))

    # Sélectionner le modèle nt1
    item_nt1 = win._items_by_id.get(nt1.id)
    assert item_nt1 is not None
    win.tree.setCurrentItem(item_nt1)
    win.btn_confirm.click()

    assert len(emitted) == 1
    assert emitted[0][0] == nt1.id
    assert f"Basique {uid}" in emitted[0][1]


def test_model_select_window_search_filter(qtbot: Any, mock_db: Any) -> None:
    """Vérifie le filtrage dynamique en direct par la barre de recherche."""
    uid = uuid.uuid4().hex[:6]
    nt1 = NoteTypeModel.create(name=f"Physique {uid}", fields_schema='["Formule", "Unite"]')
    nt2 = NoteTypeModel.create(name=f"Histoire {uid}", fields_schema='["Date", "Evenement"]')

    win = ModelSelectWindow(allow_all=False)
    qtbot.addWidget(win)

    # Avant recherche, nt1 et nt2 sont visibles
    item1 = win._items_by_id[nt1.id]
    item2 = win._items_by_id[nt2.id]
    assert not item1.isHidden()
    assert not item2.isHidden()

    # Rechercher "Physique"
    win.search_input.setText("Physique")
    assert not item1.isHidden()
    assert item2.isHidden()

    # Rechercher un champ "Evenement"
    win.search_input.setText("Evenement")
    assert item1.isHidden()
    assert not item2.isHidden()

    # Effacer la recherche
    win.search_input.setText("")
    assert not item1.isHidden()
    assert not item2.isHidden()


def test_model_select_window_allow_all_false_and_get_selected(qtbot: Any, mock_db: Any) -> None:
    """Vérifie le mode allow_all=False (assignation de modèle) et get_selected_model."""
    uid = uuid.uuid4().hex[:6]
    nt = NoteTypeModel.create(name=f"Medical {uid}", fields_schema='["Symptome", "Traitement"]')

    win = ModelSelectWindow(allow_all=False, current_model_id=nt.id)
    qtbot.addWidget(win)

    # -1 ne doit pas être présent
    assert -1 not in win._items_by_id

    # nt doit être pré-sélectionné
    selected_model = win.get_selected_model()
    assert selected_model is not None
    assert selected_model.id == nt.id
    assert selected_model.name == f"Medical {uid}"


def test_model_select_window_context_menu_actions_and_root_exclusion(qtbot: Any, mock_db: Any) -> None:
    """Le menu contextuel expose les actions du modèle, jamais celles de la racine."""
    uid = uuid.uuid4().hex[:6]
    model = NoteTypeModel.create(name=f"Menu {uid}", fields_schema='["Front", "Back"]')

    win = ModelSelectWindow(allow_all=True, current_model_id=-1)
    qtbot.addWidget(win)

    menu = win._build_context_menu(model)
    labels = [action.text() for action in menu.actions() if action.text()]

    assert "Renommer" in labels
    assert "Dupliquer" in labels
    assert "Définir comme modèle par défaut" in labels
    assert "Exporter (.afmodel / JSON)" in labels
    assert "Supprimer" in labels
    assert win.tree.topLevelItem(0).data(0, Qt.ItemDataRole.UserRole) == -1


def test_model_select_window_duplicate_preserves_model_definition(qtbot: Any, mock_db: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """La duplication conserve le schéma complet et attribue un nom libre."""
    uid = uuid.uuid4().hex[:6]
    model = NoteTypeModel.create(
        name=f"Copie {uid}",
        fields_schema='["Recto", "Verso"]',
        templates='[{"name": "Carte", "qfmt": "{{Recto}}", "afmt": "{{Verso}}"}]',
        css_style=".card { color: blue; }",
        latex_pre="custom preamble",
        latex_post="custom postamble",
        latex_svg=False,
        description="Description complète",
    )
    win = ModelSelectWindow(allow_all=False)
    qtbot.addWidget(win)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: None)

    win._on_duplicate_model(model)

    duplicate = NoteTypeModel.get_or_none(NoteTypeModel.name == f"Copie {uid} (2)")
    assert duplicate is not None
    assert duplicate.fields_schema == model.fields_schema
    assert duplicate.templates == model.templates
    assert duplicate.css_style == model.css_style
    assert duplicate.latex_pre == model.latex_pre
    assert duplicate.latex_post == model.latex_post
    assert duplicate.latex_svg is False
    assert duplicate.description == model.description
    assert duplicate.id in win._items_by_id


def test_model_select_window_delete_uses_note_type_safety_rules(qtbot: Any, mock_db: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """La suppression refuse les modèles utilisés et supprime un modèle inutilisé."""
    uid = uuid.uuid4().hex[:6]
    used_model = NoteTypeModel.create(name=f"Utilisé {uid}")
    unused_model = NoteTypeModel.create(name=f"Inutilisé {uid}")
    NoteModel.create(note_type=used_model, tags="test")
    win = ModelSelectWindow(allow_all=False, current_model_id=used_model.id)
    qtbot.addWidget(win)
    warnings: list[str] = []
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Yes,
    )
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda parent, title, message: warnings.append(str(message)),
    )

    win._on_delete_model(used_model)

    assert NoteTypeModel.get_or_none(NoteTypeModel.id == used_model.id) is not None
    assert warnings

    win.current_model_id = unused_model.id
    win._on_delete_model(unused_model)

    assert NoteTypeModel.get_or_none(NoteTypeModel.id == unused_model.id) is None
    assert win.current_model_id is None
