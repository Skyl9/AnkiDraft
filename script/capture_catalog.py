"""Capture d'écran généralisée et cataloguée des vues et états d'AnkiForge.

Génère une arborescence sémantique (PNG + _view.json par vue + manifest.json + INDEX.md)
exploitable directement pour concevoir ou aligner les maquettes dans Maquette Studio.
Exécution 100 % isolée dans un dossier temporaire : aucune modification du profil réel.

Usage :
    uv run python script/capture_catalog.py --list
    uv run python script/capture_catalog.py --tier core --output temp/mockup_captures/
    uv run python script/capture_catalog.py --tier extended --output temp/mockup_captures/
    uv run python script/capture_catalog.py --tier full --output temp/mockup_captures/
    uv run python script/capture_catalog.py --view edition --tier extended
    uv run python script/capture_catalog.py --only edition__notes__selected-editing
    uv run python script/capture_catalog.py --tier full --manifest-only --output temp/mockup_captures/
"""

from __future__ import annotations

import argparse
import datetime
import json
import logging
import os
import sys
import tempfile
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal
from unittest.mock import patch

# Environnement headless Qt avant tout import PySide6
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
os.environ.setdefault("ANKIFORGE_MOCK_WEBENGINE", "1")

logger = logging.getLogger("ankidraft.capture_catalog")

Tier = Literal["core", "extended", "full"]
DatasetName = Literal["populated", "empty", "sandbox"]

TIER_ORDER: dict[Tier, int] = {"core": 0, "extended": 1, "full": 2}

PRESETS: dict[str, tuple[int, int]] = {
    "macbook13": (1280, 800),
    "macbook14": (1512, 982),
    "macbook16": (1728, 1117),
    "fhd": (1920, 1080),
    "hd": (1366, 768),
}


@dataclass(frozen=True)
class ViewCatalogEntry:
    """Métadonnées d'une vue logique pour la génération de `_view.json`."""

    folder: str
    view_id: str
    title: str
    mockup_target: str
    qt_source: str
    layout_structure: list[str]
    notes: str = ""


@dataclass(frozen=True)
class CaptureScenario:
    """Définition déclarative d'une capture sémantique (vue × sous-vue × état)."""

    id: str
    view_id: str
    folder: str
    tier: Tier
    dataset: DatasetName
    subtab: str
    data_state: str
    ui_state: str
    purpose: str
    mockup_notes: str = ""
    runner: Callable[[CaptureContext], Any] | None = field(default=None, repr=False, compare=False)


@dataclass
class CaptureResult:
    """Résultat d'exécution d'un scénario enregistré dans le manifeste."""

    id: str
    view_id: str
    folder: str
    file: str
    tier: Tier
    dataset: DatasetName
    subtab: str
    data_state: str
    ui_state: str
    purpose: str
    mockup_notes: str
    status: Literal["ok", "skipped", "error", "manifest_only"]
    resolution: list[int]
    theme: str
    layout: str
    error: str | None = None


@dataclass
class CaptureContext:
    """Contexte partagé passé à chaque runner de scénario."""

    app: Any
    window: Any
    dataset: DatasetName
    theme_id: str
    layout_id: str
    width: int
    height: int
    default_doc_id: int | None = None
    default_note_id: int | None = None
    default_pipeline_id: int | None = None
    default_persona_id: int | None = None

    def flush(self, ticks: int = 6) -> None:
        """Traite la boucle d'événements Qt pour stabiliser le rendu."""
        for _ in range(ticks):
            self.app.processEvents()

    def select_view(self, view_id: str) -> Any:
        """Sélectionne une vue dans MainWindow et retourne son widget instancié."""
        self.window._on_view_selected(view_id)
        self.flush(8)
        return self.window._view_widgets.get(view_id)


# ---------------------------------------------------------------------------
# 1. Référentiel des vues (14 dossiers sémantiques alignés sur Maquette Studio)
# ---------------------------------------------------------------------------

VIEW_CATALOG: dict[str, ViewCatalogEntry] = {
    "shell": ViewCatalogEntry(
        folder="00_shell",
        view_id="shell",
        title="Shell Global, 4 Layouts & Overlays",
        mockup_target="views/layout.html",
        qt_source="src/ankidraft/ui/layouts/* & src/ankidraft/ui/main_window.py",
        layout_structure=[
            "TopBar globale (logo, collapse sidebar, breadcrumb, Omnibox, Token Tracker, Import/Export, Notifications)",
            "Sidebar rétractable (260px <-> 68px) + MCPStatusWidget + profil actif",
            "4 dispositions interchangeables (ide, macos, dashboard, glassmorphism)",
            "Overlays globaux (CommandPalette, NotificationMenuPopup, ReindexActivityBanner, Toast)",
        ],
        notes="Référence du chrome applicatif et des composants flottants partagés par toutes les vues.",
    ),
    "dashboard": ViewCatalogEntry(
        folder="01_dashboard",
        view_id="dashboard",
        title="Tableau de bord",
        mockup_target="views/dashboard.html",
        qt_source="src/ankidraft/ui/views/dashboard_view.py::DashboardView",
        layout_structure=[
            "Colonne gauche (65%) : HeroBanner, IntroSandboxBanner/OnboardingChecklist, 4 ActionButtons, DropZone, ProactiveDiagnostics",
            "Colonne droite (35%) : 3 IdePanel empilés (Supervision & Santé 2x2 KPIs, Rétention & Charge FSRS, Activité Récente)",
        ],
    ),
    "creation": ViewCatalogEntry(
        folder="02_creation",
        view_id="creation",
        title="Studio de Création",
        mockup_target="views/creation.html",
        qt_source="src/ankidraft/ui/views/creation_view/view.py::CreationView",
        layout_structure=[
            "Panneau gauche config_panel : 2 onglets (Explorateur / Config IA avec SegmentInspector, VisionCard, paramètres avancés)",
            "Zone centrale haute source_panel : CreationHubWidget ou onglets DocumentEditorTab (PDF, Markdown brut/aperçu, Album, Audio)",
            "Zone centrale basse results_panel : 3 onglets (Cartes Générées + FlashcardPreview, Journal d'Exécution, Journal des Erreurs)",
        ],
    ),
    "edition": ViewCatalogEntry(
        folder="03_edition",
        view_id="edition",
        title="Édition & Navigateur",
        mockup_target="views/edition.html",
        qt_source="src/ankidraft/ui/views/edition_view/view.py::EditionView",
        layout_structure=[
            "Barre d'outils & filtres (toggle Notes/Cartes, recherche, drapeaux, statuts, tri, tags, type de note, import/export)",
            "Partie haute : Table virtualisée des notes/cartes (repliable)",
            "Partie basse : Placeholder ou Éditeur (EditorToolbarWidget, champs, NoteTagsEditor, SourceBadge, prévisualisation Anki repliable)",
        ],
    ),
    "analysis": ViewCatalogEntry(
        folder="04_analysis",
        view_id="analysis",
        title="Analyse & Audit IA",
        mockup_target="views/analysis.html",
        qt_source="src/ankidraft/ui/views/analysis_view/view.py::AnalysisView",
        layout_structure=[
            "Onglet 0 : Audit & Linter Wozniak (filtres règles, bannière Cloze, liste anomalies)",
            "Onglet 1 : Documents (vue grille KPIs + DocumentInspectorPanel chunks/cartes)",
            "Onglet 2 : Jetons & SRS (coûts LLM + table des sangsues)",
            "Onglet 3 : Fusions & Doublons (matrice conflits + merge_inspector)",
        ],
    ),
    "consultant": ViewCatalogEntry(
        folder="05_consultant",
        view_id="consultant",
        title="Serveur MCP & Agents",
        mockup_target="views/consultant.html",
        qt_source="src/ankidraft/ui/views/consultant_view/view.py::MCPServerView",
        layout_structure=[
            "SegmentedTabBar à 5 sous-onglets : Supervision, Garde-Fou, Catalogue d'Outils, Activité, Guides & Workspaces",
            "Garde-Fou : arbre hiérarchique bundles/patches (En attente / Abandonnés) + 6 vues polymorphes de diff",
        ],
    ),
    "batch": ViewCatalogEntry(
        folder="06_batch",
        view_id="batch",
        title="Batch Factory",
        mockup_target="views/batch.html",
        qt_source="src/ankidraft/ui/views/batch_view/view.py::BatchView",
        layout_structure=[
            "Barre supérieure BatchMetricsBar (cartes CI/CD)",
            "Zone haute : Paramètres du Build (gauche) + File d'attente détaillée BatchQueueTable (droite)",
            "Zone basse terminal_panel : 2 onglets (pipeline_logs + Revue / BatchStagingPanel)",
        ],
    ),
    "documents": ViewCatalogEntry(
        folder="07_documents",
        view_id="documents",
        title="My Documents",
        mockup_target="views/documents.html",
        qt_source="src/ankidraft/ui/views/documents_view/view.py::DocumentsView",
        layout_structure=[
            "Colonne gauche explorer_panel : arborescence DocumentsTreeWidget + recherche + progression lot",
            "Colonne centrale editor_panel : état vide, document (PDF/Markdown/Terminal) ou AlbumViewerWidget",
            "Colonne droite coverage_panel (repliable) : 2 onglets (Couverture Smart Coverage + bac à sable RAG)",
        ],
    ),
    "card-models": ViewCatalogEntry(
        folder="08_card-models",
        view_id="card-models",
        title="Types de note",
        mockup_target="views/card-models.html",
        qt_source="src/ankidraft/ui/views/card_models_view/view.py::CardModelsView",
        layout_structure=[
            "Panneau gauche left_panel : 2 onglets (Types de note + Snippets)",
            "Panneau droit editor_panel : barre d'actions, champs/aides repliables, 4 onglets code (CSS, HTML Recto, HTML Verso, LaTeX), prévisualisation live",
        ],
    ),
    "agents": ViewCatalogEntry(
        folder="09_agents",
        view_id="agents",
        title="Éditeur d'Agents",
        mockup_target="views/agents.html",
        qt_source="src/ankidraft/ui/views/agents_view/view.py::AgentsView",
        layout_structure=[
            "Panneau gauche list_panel : dossiers, personas, filtres par tags, recherche",
            "Panneau droit editor_panel : état vide ou 3 sous-onglets (Identité & Moteur IA, Instructions & Prompt, Permissions d'Outils)",
        ],
    ),
    "pipelines": ViewCatalogEntry(
        folder="10_pipelines",
        view_id="pipelines",
        title="Pipelines",
        mockup_target="views/pipelines.html",
        qt_source="src/ankidraft/ui/views/pipelines_view/view.py::PipelinesView",
        layout_structure=[
            "Barre supérieure : sélecteur de pipeline + actions CRUD / Modèles / Import-Export / Aide DAG",
            "Zone gauche : liste ordonnée des étapes StepItem (ou état vide)",
            "Zone droite StepInspector : 2 sous-onglets (Paramètres & Prompt polymorphe 6 types / Transitions DAG & Erreurs)",
        ],
    ),
    "ab-tests": ViewCatalogEntry(
        folder="11_ab-tests",
        view_id="ab-tests",
        title="Tests A/B",
        mockup_target="views/ab-tests.html",
        qt_source="src/ankidraft/ui/views/ab_tests_view/view.py::ABTestsView",
        layout_structure=[
            "Phase 0 Configuration : texte source à gauche, configuration Test / Évaluation / Branche A vs B / Inférence à droite",
            "Phase 1 Résultats : 4 sous-onglets synchronisés (Rendu Visuel, Tableau des Champs, JSON Brut, Diff A<->B) + KPIs comparatifs",
        ],
    ),
    "settings": ViewCatalogEntry(
        folder="12_settings",
        view_id="settings",
        title="Paramètres (SettingsModal)",
        mockup_target="views/settings.html",
        qt_source="src/ankidraft/ui/widgets/settings_modal/modal.py::SettingsModal",
        layout_structure=[
            "Header (badge profil actif) + Sidebar latérale (champ recherche Ctrl+F + 9/10 onglets)",
            "QStackedWidget : Général, Moteurs IA, Anki & Formats, Audio & TTS, Maintenance, Extensions, Soutien, Clavier, Aide, Développeur + vue Recherche",
            "Footer global : Annuler, Enregistrer les paramètres (état dirty), indicateur de confirmation",
        ],
    ),
    "modals": ViewCatalogEntry(
        folder="13_modals",
        view_id="modals",
        title="Modales, Dialogues, Sélecteurs & Wizards",
        mockup_target="components/organisms/modals/",
        qt_source="src/ankidraft/ui/dialogs/* & views/*/dialogs/* & widgets/*dialog*",
        layout_structure=[
            "Modales globales (FirstLaunch, Import, Export, Feedback, Support, ProfileSelector, ProfileTransfer)",
            "Sélecteurs hiérarchiques partagés (DeckSelect, TagSelect, ModelDiscovery)",
            "Modales métier par vue (BatchSliceComposer 3 étapes, TimeMachine, DocumentDelimitation, PersonaWizard, StepPicker, etc.)",
        ],
    ),
}


# ---------------------------------------------------------------------------
# 2. Seeding déterministe en environnement isolé
# ---------------------------------------------------------------------------


def seed_populated_dataset() -> dict[str, int | None]:
    """Peuple un profil isolé avec un jeu de données complet couvrant toutes les vues."""
    from ankidraft.database.models import (
        AuditRecordModel,
        CardModel,
        DeckModel,
        DocumentChunkModel,
        DocumentModel,
        FolderModel,
        NoteChunkLinkModel,
        NoteModel,
        NoteTypeModel,
        PersonaFolderModel,
        PersonaModel,
        PersonaVersionModel,
        PipelineModel,
        PipelineStepModel,
        StagedBundleModel,
        StagedPatchModel,
        TokenUsageModel,
    )

    deck_phys, _ = DeckModel.get_or_create(
        name="Sciences::Physique Quantique",
        defaults={"description": "Cours de mécanique quantique L3"},
    )
    deck_math, _ = DeckModel.get_or_create(
        name="Sciences::Mathématiques",
        defaults={"description": "Algèbre linéaire & Analyse"},
    )
    deck_med, _ = DeckModel.get_or_create(
        name="Médecine::Anatomie",
        defaults={"description": "Système nerveux central"},
    )

    nt_basic = NoteTypeModel.select().where(NoteTypeModel.name == "Basique").first()
    if nt_basic is None:
        nt_basic = NoteTypeModel.create(
            name="Basique",
            fields_schema='["Front", "Back"]',
            description="Questions simples Recto/Verso",
        )

    folder_sci, _ = FolderModel.get_or_create(name="Cours Sciences")
    doc, _ = DocumentModel.get_or_create(
        title="Physique Quantique - Chapitre 1 : Dualité Onde-Corpuscule",
        defaults={
            "folder": folder_sci,
            "content": (
                "# Physique Quantique\n\n"
                "## 1. Dualité Onde-Corpuscule\n"
                "La relation de de Broglie associe une longueur d'onde $\\lambda$ à toute particule "
                "d'impulsion $p$ : $\\lambda = h / p$.\n\n"
                "## 2. Principe d'Incertitude d'Heisenberg\n"
                "Il est impossible de mesurer simultanément la position $x$ et l'impulsion $p$ "
                "avec une précision infinie : $\\Delta x \\cdot \\Delta p \\ge \\hbar / 2$.\n\n"
                "## 3. Équation de Schrödinger\n"
                "L'évolution temporelle de la fonction d'onde $\\psi(x, t)$ est régie par l'opérateur hamiltonien $\\hat{H}$."
            ),
            "file_type": "md",
        },
    )

    chunk1, _ = DocumentChunkModel.get_or_create(
        document=doc,
        chunk_index=0,
        defaults={
            "heading_path": "Physique Quantique > 1. Dualité Onde-Corpuscule",
            "page_number": 1,
            "content": "La relation de de Broglie associe une longueur d'onde lambda à toute particule d'impulsion p : lambda = h / p.",
            "content_hash": "capture_hash_chunk_1",
        },
    )
    DocumentChunkModel.get_or_create(
        document=doc,
        chunk_index=1,
        defaults={
            "heading_path": "Physique Quantique > 2. Principe d'Incertitude d'Heisenberg",
            "page_number": 2,
            "content": "Delta x * Delta p >= hbar / 2.",
            "content_hash": "capture_hash_chunk_2",
        },
    )

    note1 = NoteModel.create(note_type=nt_basic, tags="quantique physique formule")
    v1 = note1.add_version(
        {
            "Front": "Quelle est la <b>relation de de Broglie</b> pour la longueur d'onde de matière ?",
            "Back": "La longueur d'onde est donnée par :<br>\\[ \\lambda = \\frac{h}{p} \\]",
        },
        source="ai_generator",
    )
    CardModel.create(note=note1, deck=deck_phys, flag=2)
    NoteChunkLinkModel.get_or_create(note=note1, chunk=chunk1)

    note2 = NoteModel.create(note_type=nt_basic, tags="maths algebre theoreme")
    v2 = note2.add_version(
        {
            "Front": "Énoncer l'<b>inégalité de Cauchy-Schwarz</b> dans un espace préhilbertien réel :",
            "Back": "Pour tous vecteurs \\( x, y \\) :<br>\\[ |\\langle x, y \\rangle| \\le \\|x\\| \\cdot \\|y\\| \\]",
        },
        source="manual",
    )
    CardModel.create(note=note2, deck=deck_math, flag=1)

    note3 = NoteModel.create(note_type=nt_basic, tags="medecine anatomie revision")
    v3 = note3.add_version(
        {
            "Front": "Quelles sont les trois couches des méninges, leurs rôles vasculaires, et les pathologies associées ?",
            "Back": "Dure-mère, arachnoïde et pie-mère (carte volontairement non atomique pour l'audit Wozniak).",
        },
        source="ai_generator",
    )
    CardModel.create(note=note3, deck=deck_med, suspended=True, lapses=9)

    # Enregistrements d'audit Wozniak
    AuditRecordModel.get_or_create(
        note=note1,
        note_version=v1,
        defaults={"is_compliant": True, "rule_broken": None, "reason": "Carte atomique conforme."},
    )
    AuditRecordModel.get_or_create(
        note=note3,
        note_version=v3,
        defaults={
            "is_compliant": False,
            "rule_broken": "Principe d'Atomicité Minimale",
            "reason": "La question cumule trois notions distinctes (couches, rôles, pathologies).",
            "suggestion": json.dumps(
                {
                    "Front": "Quelles sont les trois couches des méninges de l'extérieur vers l'intérieur ?",
                    "Back": "Dure-mère, arachnoïde, pie-mère.",
                },
                ensure_ascii=False,
            ),
        },
    )

    # Personas & Historique
    p_folder, _ = PersonaFolderModel.get_or_create(name="Création Scientifique")
    persona, _ = PersonaModel.get_or_create(
        name="Professeur Quantique",
        defaults={
            "description": "Génère des cartes atomiques rigoureuses avec formules KaTeX.",
            "system_prompt": (
                "Tu es un professeur de physique rigoureux.\n"
                "Crée des cartes conformes aux 20 règles de Wozniak à partir de :\n{{ source_text }}"
            ),
            "output_format": "json",
            "persona_type": "universal",
            "folder": p_folder,
            "allowed_tools": '["rag_retrieval", "query_peewee"]',
        },
    )
    PersonaVersionModel.get_or_create(
        persona=persona,
        version_number=1,
        defaults={
            "system_prompt": persona.system_prompt,
            "description": persona.description,
            "commit_message": "Version initiale calibrée",
        },
    )

    # Pipeline complet couvrant les 6 types d'étapes DAG
    pipeline, _ = PipelineModel.get_or_create(
        name="Forge Scientifique Complète (6 étapes)",
        defaults={"description": "Pipeline démonstrateur couvrant les 6 types d'étapes DAG."},
    )
    if pipeline.steps.count() == 0:
        step_specs = [
            (1, "RAG_RETRIEVAL", None, {"top_k": 5, "query": "{{ source_text }}"}),
            (2, "LLM_PROMPT", persona, {"prompt": "Extrait les concepts atomiques de {{ source_text }}"}),
            (3, "MAP_REDUCE", persona, {"chunk_size": 1500}),
            (4, "PYTHON_TOOL", None, {"tool_name": "clean_html_latex"}),
            (5, "HUMAN_VALIDATION", None, {"instruction": "Vérifier les formules LaTeX avant enregistrement."}),
            (6, "AUDIO_TTS", None, {"voice": "fr_FR-siwis-medium", "field": "Front"}),
        ]
        for order, stype, step_persona, cfg in step_specs:
            PipelineStepModel.create(
                pipeline=pipeline,
                persona=step_persona,
                step_order=order,
                step_type=stype,
                config_data=json.dumps(cfg, ensure_ascii=False),
            )

    # Bundle MCP & Patches staged (Garde-Fou)
    bundle, _ = StagedBundleModel.get_or_create(
        bundle_id="bundle_capture_demo_01",
        defaults={
            "title": "Refonte atomique — Physique & Médecine",
            "explanation": "Amélioration de l'atomicité et nettoyage taxonomique proposés par l'agent MCP.",
            "status": "pending",
            "total_steps": 2,
            "current_step": 1,
        },
    )
    StagedPatchModel.get_or_create(
        patch_id="patch_capture_card_01",
        defaults={
            "bundle": bundle,
            "step_order": 1,
            "patch_type": "card",
            "target_id": int(note3.id),
            "original_version_id": int(v3.id),
            "diff_payload": json.dumps(
                {
                    "old_fields": {
                        "Front": "Quelles sont les trois couches des méninges, leurs rôles vasculaires, et les pathologies associées ?",
                        "Back": "Dure-mère, arachnoïde et pie-mère.",
                    },
                    "new_fields": {
                        "Front": "Quelles sont les <b>trois couches des méninges</b> de l'extérieur vers l'intérieur ?",
                        "Back": "1. Dure-mère<br>2. Arachnoïde<br>3. Pie-mère",
                    },
                    "reason": "Respect du principe d'atomicité minimale (Wozniak #4).",
                },
                ensure_ascii=False,
            ),
            "status": "pending",
        },
    )
    StagedPatchModel.get_or_create(
        patch_id="patch_capture_aborted_02",
        defaults={
            "bundle": None,
            "step_order": 1,
            "patch_type": "card",
            "target_id": int(note2.id),
            "original_version_id": int(v2.id),
            "diff_payload": json.dumps(
                {
                    "old_fields": {"Front": "Cauchy-Schwarz", "Back": "..."},
                    "new_fields": {"Front": "Cauchy-Schwarz (version révisée)", "Back": "..."},
                },
                ensure_ascii=False,
            ),
            "status": "aborted",
            "reason": "Abandonné par l'agent suite à un changement de périmètre.",
        },
    )

    # Usage tokens pour l'onglet Jetons & SRS
    try:
        TokenUsageModel.create(
            provider="gemini",
            model_name="gemini-2.5-flash",
            prompt_tokens=14200,
            completion_tokens=3850,
            cost_usd=0.0124,
            task_type="card_generation",
        )
    except Exception:
        pass

    return {
        "doc_id": int(doc.id),
        "note_id": int(note1.id),
        "pipeline_id": int(pipeline.id),
        "persona_id": int(persona.id),
    }


# ---------------------------------------------------------------------------
# 3. Runners spécialisés par vue / état
# ---------------------------------------------------------------------------


def _run_shell_layout(layout_id: str, collapse_sidebar: bool = False, update_badge: bool = False) -> Callable[[CaptureContext], Any]:
    def _runner(ctx: CaptureContext) -> Any:
        ctx.window.apply_layout(layout_id)
        ctx.select_view("dashboard")
        if layout_id == "ide" and hasattr(ctx.window, "sidebar") and ctx.window.sidebar is not None:
            is_collapsed = bool(getattr(ctx.window.sidebar, "is_collapsed", False))
            if is_collapsed != collapse_sidebar and hasattr(ctx.window, "_toggle_sidebar"):
                ctx.window._toggle_sidebar()
        if (
            update_badge
            and hasattr(ctx.window, "topbar")
            and ctx.window.topbar is not None
            and hasattr(ctx.window.topbar, "set_update_available")
        ):
            ctx.window.topbar.set_update_available("v2.5.0")
        ctx.flush(8)
        return ctx.window

    return _runner


def _run_shell_command_palette(query: str = "") -> Callable[[CaptureContext], Any]:
    def _runner(ctx: CaptureContext) -> Any:
        from ankidraft.ui.widgets.command_palette import CommandPalette

        ctx.select_view("dashboard")
        palette = CommandPalette(ctx.window)
        palette.show()
        if query and hasattr(palette, "search_input"):
            palette.search_input.setText(query)
        ctx.flush(6)
        return palette

    return _runner


def _run_shell_reindex_banner(ctx: CaptureContext) -> Any:
    ctx.select_view("documents")
    banner = getattr(ctx.window, "reindex_banner", None) or getattr(ctx.window, "_reindex_banner", None)
    if banner is not None:
        if hasattr(banner, "update_progress"):
            banner.update_progress(2, 5, 42, 120)
        banner.show()
        ctx.flush(6)
    return ctx.window


def _run_shell_toasts(ctx: CaptureContext) -> Any:
    from ankidraft.ui.widgets.toast import ToastLevel, ToastManager

    ctx.select_view("dashboard")
    mgr = ToastManager.instance() if hasattr(ToastManager, "instance") else None
    if mgr is not None and hasattr(mgr, "show_toast"):
        mgr.show_toast("Export .apkg terminé avec succès", ToastLevel.SUCCESS)
        mgr.show_toast("3 cartes nécessitent une révision Wozniak", ToastLevel.WARNING)
    ctx.flush(6)
    return ctx.window


def _run_simple_view(view_id: str) -> Callable[[CaptureContext], Any]:
    def _runner(ctx: CaptureContext) -> Any:
        ctx.select_view(view_id)
        return ctx.window

    return _runner


def _run_creation_state(
    config_tab: int = 0,
    results_tab: int = 0,
    open_doc: bool = False,
    doc_mode_index: int | None = None,
    open_advanced: bool = False,
) -> Callable[[CaptureContext], Any]:
    def _runner(ctx: CaptureContext) -> Any:
        view = ctx.select_view("creation")
        if view is None:
            return ctx.window
        if hasattr(view, "config_panel") and hasattr(view.config_panel, "set_current_tab"):
            view.config_panel.set_current_tab(config_tab)
        elif hasattr(view, "config_panel") and hasattr(view.config_panel, "tab_bar"):
            view.config_panel.tab_bar.setCurrentIndex(config_tab)
        if open_advanced:
            for attr in ("_toggle_vision_card", "_toggle_advanced_settings"):
                fn = getattr(view, attr, None)
                if callable(fn):
                    try:
                        fn()
                    except Exception:
                        pass
        if open_doc and ctx.default_doc_id is not None and hasattr(view, "_open_document_tab"):
            try:
                view._open_document_tab(ctx.default_doc_id)
                ctx.flush(6)
                if doc_mode_index is not None and hasattr(view, "source_panel"):
                    curr = view.source_panel.current_widget() if hasattr(view.source_panel, "current_widget") else None
                    if curr is not None and hasattr(curr, "editor_stack"):
                        curr.editor_stack.setCurrentIndex(doc_mode_index)
            except Exception:
                pass
        if hasattr(view, "results_panel"):
            if hasattr(view.results_panel, "set_current_tab"):
                view.results_panel.set_current_tab(results_tab)
            elif hasattr(view.results_panel, "tab_bar"):
                view.results_panel.tab_bar.setCurrentIndex(results_tab)
        ctx.flush(6)
        return ctx.window

    return _runner


def _run_edition_state(
    mode: str = "notes",
    select_first: bool = False,
    search_text: str = "",
    collapse_table: bool = False,
    hide_preview: bool = False,
) -> Callable[[CaptureContext], Any]:
    def _runner(ctx: CaptureContext) -> Any:
        view = ctx.select_view("edition")
        if view is None:
            return ctx.window
        if mode == "cards" and hasattr(view, "btn_mode_cards"):
            view.btn_mode_cards.click()
            ctx.flush(6)
        elif mode == "notes" and hasattr(view, "btn_mode_notes"):
            view.btn_mode_notes.click()
            ctx.flush(6)
        if hasattr(view, "search_input"):
            view.search_input.setText(search_text)
            ctx.flush(6)
        if select_first:
            table = getattr(view, "card_table", None) or getattr(view, "table_view", None)
            model = getattr(view, "note_table_model", None)
            if table is not None and hasattr(table, "selectRow"):
                table.selectRow(0)
                ctx.flush(4)
            if model is not None and hasattr(view, "_on_card_selected") and model.rowCount() > 0:
                view._on_card_selected(model.index(0, 1))
                ctx.flush(8)
        if collapse_table and hasattr(view, "_toggle_table_collapsed"):
            view._toggle_table_collapsed()
        if hide_preview and hasattr(view, "_toggle_preview_pane") and getattr(view, "_preview_visible", True):
            view._toggle_preview_pane()
        ctx.flush(6)
        return ctx.window

    return _runner


def _run_analysis_tab(tab_index: int, open_doc_inspector: bool = False) -> Callable[[CaptureContext], Any]:
    def _runner(ctx: CaptureContext) -> Any:
        view = ctx.select_view("analysis")
        if view is None:
            return ctx.window
        if hasattr(view, "main_panel"):
            if hasattr(view.main_panel, "set_current_tab"):
                view.main_panel.set_current_tab(tab_index)
            elif hasattr(view.main_panel, "tab_bar"):
                view.main_panel.tab_bar.setCurrentIndex(tab_index)
        ctx.flush(6)
        if open_doc_inspector and hasattr(view, "sources_tab"):
            st = view.sources_tab
            if hasattr(st, "open_document_inspector") and ctx.default_doc_id is not None:
                try:
                    st.open_document_inspector(ctx.default_doc_id)
                except Exception:
                    pass
            elif hasattr(st, "stack") and st.stack.count() > 1:
                st.stack.setCurrentIndex(1)
            ctx.flush(6)
        return ctx.window

    return _runner


def _run_consultant_subtab(
    subtab_index: int,
    garde_fou_aborted: bool = False,
    garde_fou_collapse_left: bool = False,
    workspace_inspector_page: int | None = None,
) -> Callable[[CaptureContext], Any]:
    def _runner(ctx: CaptureContext) -> Any:
        view = ctx.select_view("consultant")
        if view is None:
            return ctx.window
        dash = getattr(view, "mcp_dashboard", None)
        if dash is not None and hasattr(dash, "sub_tab_bar"):
            dash.sub_tab_bar.setCurrentIndex(subtab_index)
            ctx.flush(6)
            if subtab_index == 1 and hasattr(dash, "garde_fou_widget"):
                gf = dash.garde_fou_widget
                if garde_fou_aborted and hasattr(gf, "_switch_queue_mode"):
                    try:
                        gf._switch_queue_mode("aborted")
                    except Exception:
                        pass
                if garde_fou_collapse_left and hasattr(gf, "toggle_left_panel"):
                    try:
                        gf.toggle_left_panel()
                    except Exception:
                        pass
                ctx.flush(6)
            if subtab_index == 4 and workspace_inspector_page is not None and hasattr(dash, "workspace_guide_widget"):
                wg = dash.workspace_guide_widget
                if hasattr(wg, "inspector_pages"):
                    wg.inspector_pages.setCurrentIndex(workspace_inspector_page)
                    ctx.flush(4)
        return ctx.window

    return _runner


def _run_batch_state(terminal_tab: int = 0) -> Callable[[CaptureContext], Any]:
    def _runner(ctx: CaptureContext) -> Any:
        view = ctx.select_view("batch")
        if view is None:
            return ctx.window
        if hasattr(view, "terminal_panel"):
            if hasattr(view.terminal_panel, "set_current_tab"):
                view.terminal_panel.set_current_tab(terminal_tab)
            elif hasattr(view.terminal_panel, "tab_bar"):
                view.terminal_panel.tab_bar.setCurrentIndex(terminal_tab)
        ctx.flush(6)
        return ctx.window

    return _runner


def _run_documents_state(
    select_doc: bool = False,
    inner_mode: int = 1,
    coverage_tab: int = 0,
    collapse_inspector: bool = False,
) -> Callable[[CaptureContext], Any]:
    def _runner(ctx: CaptureContext) -> Any:
        view = ctx.select_view("documents")
        if view is None:
            return ctx.window
        if select_doc and ctx.default_doc_id is not None:
            for attr in ("_load_document", "select_document_by_id", "_on_document_selected"):
                fn = getattr(view, attr, None)
                if callable(fn):
                    try:
                        fn(ctx.default_doc_id)
                        break
                    except Exception:
                        pass
            ctx.flush(6)
            if hasattr(view, "editor_stack") and view.editor_stack.count() > 1:
                view.editor_stack.setCurrentIndex(1)
            if hasattr(view, "inner_editor_stack") and view.inner_editor_stack.count() > inner_mode:
                view.inner_editor_stack.setCurrentIndex(inner_mode)
        if hasattr(view, "coverage_panel"):
            if hasattr(view.coverage_panel, "set_current_tab"):
                view.coverage_panel.set_current_tab(coverage_tab)
            elif hasattr(view.coverage_panel, "tab_bar"):
                view.coverage_panel.tab_bar.setCurrentIndex(coverage_tab)
        if collapse_inspector and hasattr(view, "_toggle_coverage_panel"):
            view._toggle_coverage_panel()
        ctx.flush(6)
        return ctx.window

    return _runner


def _run_card_models_state(
    left_tab: int = 0,
    editor_subtab: int = 0,
    hide_preview: bool = False,
) -> Callable[[CaptureContext], Any]:
    def _runner(ctx: CaptureContext) -> Any:
        view = ctx.select_view("card-models")
        if view is None:
            return ctx.window
        if hasattr(view, "left_panel"):
            if hasattr(view.left_panel, "set_current_tab"):
                view.left_panel.set_current_tab(left_tab)
            elif hasattr(view.left_panel, "tab_bar"):
                view.left_panel.tab_bar.setCurrentIndex(left_tab)
        if hasattr(view, "editor_stack") and view.editor_stack.count() > editor_subtab:
            view.editor_stack.setCurrentIndex(editor_subtab)
        if hide_preview and hasattr(view, "_toggle_preview_panel"):
            view._toggle_preview_panel()
        ctx.flush(6)
        return ctx.window

    return _runner


def _run_agents_state(select_persona: bool = False, subtab_index: int = 0) -> Callable[[CaptureContext], Any]:
    def _runner(ctx: CaptureContext) -> Any:
        view = ctx.select_view("agents")
        if view is None:
            return ctx.window
        if select_persona:
            if hasattr(view, "editor_master_stack") and view.editor_master_stack.count() > 1:
                view.editor_master_stack.setCurrentIndex(1)
            if hasattr(view, "tabs") and view.tabs.count() > subtab_index:
                view.tabs.setCurrentIndex(subtab_index)
        ctx.flush(6)
        return ctx.window

    return _runner


def _run_pipelines_state(step_index: int | None = None, inspector_tab: int = 0) -> Callable[[CaptureContext], Any]:
    def _runner(ctx: CaptureContext) -> Any:
        view = ctx.select_view("pipelines")
        if view is None:
            return ctx.window
        if step_index is not None:
            steps_list = getattr(view, "steps_list", None) or getattr(view, "step_list", None)
            if steps_list is not None and hasattr(steps_list, "setCurrentRow") and steps_list.count() > step_index:
                steps_list.setCurrentRow(step_index)
                ctx.flush(6)
            inspector = getattr(view, "step_inspector", None) or getattr(view, "inspector", None)
            if inspector is not None and hasattr(inspector, "tabs") and inspector.tabs.count() > inspector_tab:
                inspector.tabs.setCurrentIndex(inspector_tab)
        ctx.flush(6)
        return ctx.window

    return _runner


def _run_ab_tests_state(phase: int = 0, subtab_index: int = 0) -> Callable[[CaptureContext], Any]:
    def _runner(ctx: CaptureContext) -> Any:
        view = ctx.select_view("ab-tests")
        if view is None:
            return ctx.window
        if hasattr(view, "phase_stack") and view.phase_stack.count() > phase:
            view.phase_stack.setCurrentIndex(phase)
        if phase == 1:
            for stack_attr in ("stack_a", "stack_b"):
                st = getattr(view, stack_attr, None)
                if st is not None and st.count() > subtab_index:
                    st.setCurrentIndex(subtab_index)
        ctx.flush(6)
        return ctx.window

    return _runner


def _run_settings_tab(tab_index: int | None = None, search_query: str | None = None) -> Callable[[CaptureContext], Any]:
    def _runner(ctx: CaptureContext) -> Any:
        from ankidraft.ui.widgets.settings_modal import SettingsModal

        modal = SettingsModal(parent=ctx.window, profile_name=ctx.window.profile_name)
        modal.resize(1120, 760)
        modal.show()
        ctx.flush(6)
        if tab_index is not None and hasattr(modal, "_select_tab"):
            try:
                modal._select_tab(tab_index)
            except Exception:
                pass
        if search_query is not None and hasattr(modal, "_search_field"):
            modal._search_field.setText(search_query)
        ctx.flush(8)
        return modal

    return _runner


def _run_modal_factory(factory: Callable[[CaptureContext], Any]) -> Callable[[CaptureContext], Any]:
    def _runner(ctx: CaptureContext) -> Any:
        dlg = factory(ctx)
        if dlg is not None:
            dlg.show()
            ctx.flush(8)
        return dlg

    return _runner


# ---------------------------------------------------------------------------
# 4. Catalogue déclaratif complet des scénarios
# ---------------------------------------------------------------------------


def build_scenarios() -> list[CaptureScenario]:
    """Construit la liste ordonnée de tous les scénarios de capture."""
    scenarios: list[CaptureScenario] = [
        # --- 00_shell ---
        CaptureScenario(
            id="shell__layout__ide-expanded",
            view_id="shell",
            folder="00_shell",
            tier="core",
            dataset="populated",
            subtab="layout-ide",
            data_state="populated",
            ui_state="sidebar-expanded",
            purpose="Disposition IDE par défaut : TopBar pleine largeur + Sidebar dépliée (260px).",
            mockup_notes="Référence principale pour views/layout.html (mode IDE).",
            runner=_run_shell_layout("ide", collapse_sidebar=False),
        ),
        CaptureScenario(
            id="shell__layout__ide-collapsed",
            view_id="shell",
            folder="00_shell",
            tier="extended",
            dataset="populated",
            subtab="layout-ide",
            data_state="populated",
            ui_state="sidebar-collapsed",
            purpose="Disposition IDE avec Sidebar repliée (68px) en icônes seules.",
            runner=_run_shell_layout("ide", collapse_sidebar=True),
        ),
        CaptureScenario(
            id="shell__layout__ide-update-badge",
            view_id="shell",
            folder="00_shell",
            tier="extended",
            dataset="populated",
            subtab="layout-ide",
            data_state="populated",
            ui_state="update-badge-visible",
            purpose="TopBar avec indicateur de mise à jour disponible.",
            runner=_run_shell_layout("ide", update_badge=True),
        ),
        CaptureScenario(
            id="shell__layout__macos",
            view_id="shell",
            folder="00_shell",
            tier="core",
            dataset="populated",
            subtab="layout-macos",
            data_state="populated",
            ui_state="default",
            purpose="Disposition macOS : barre supérieure compacte (54px) avec sélecteur segmenté.",
            runner=_run_shell_layout("macos"),
        ),
        CaptureScenario(
            id="shell__layout__dashboard",
            view_id="shell",
            folder="00_shell",
            tier="core",
            dataset="populated",
            subtab="layout-dashboard",
            data_state="populated",
            ui_state="default",
            purpose="Disposition Dashboard Portal : navigation en cartes horizontales sans sidebar.",
            runner=_run_shell_layout("dashboard"),
        ),
        CaptureScenario(
            id="shell__layout__glassmorphism",
            view_id="shell",
            folder="00_shell",
            tier="core",
            dataset="populated",
            subtab="layout-glassmorphism",
            data_state="populated",
            ui_state="default",
            purpose="Disposition Glassmorphism : en-tête flottant et pilules translucides.",
            runner=_run_shell_layout("glassmorphism"),
        ),
        CaptureScenario(
            id="shell__command-palette__default",
            view_id="shell",
            folder="00_shell",
            tier="extended",
            dataset="populated",
            subtab="command-palette",
            data_state="populated",
            ui_state="open-all",
            purpose="Palette de commandes Ctrl+K ouverte avec la liste complète.",
            runner=_run_shell_command_palette(""),
        ),
        CaptureScenario(
            id="shell__command-palette__filtered",
            view_id="shell",
            folder="00_shell",
            tier="extended",
            dataset="populated",
            subtab="command-palette",
            data_state="populated",
            ui_state="filtered",
            purpose="Palette de commandes filtrée sur une recherche.",
            runner=_run_shell_command_palette("export"),
        ),
        CaptureScenario(
            id="shell__reindex-banner__running",
            view_id="shell",
            folder="00_shell",
            tier="extended",
            dataset="populated",
            subtab="reindex-banner",
            data_state="populated",
            ui_state="banner-visible",
            purpose="Bandeau global de réindexation RAG visible au-dessus du layout.",
            runner=_run_shell_reindex_banner,
        ),
        CaptureScenario(
            id="shell__toasts__levels",
            view_id="shell",
            folder="00_shell",
            tier="extended",
            dataset="populated",
            subtab="toasts",
            data_state="populated",
            ui_state="success-and-warning",
            purpose="Notifications Toast flottantes (succès + avertissement).",
            runner=_run_shell_toasts,
        ),
        # --- 01_dashboard ---
        CaptureScenario(
            id="dashboard__default__populated",
            view_id="dashboard",
            folder="01_dashboard",
            tier="core",
            dataset="populated",
            subtab="accueil",
            data_state="populated",
            ui_state="nominal",
            purpose="Tableau de bord peuplé : Hero, actions rapides, DropZone, KPIs, courbe FSRS, activité.",
            runner=_run_simple_view("dashboard"),
        ),
        CaptureScenario(
            id="dashboard__empty__fresh-profile",
            view_id="dashboard",
            folder="01_dashboard",
            tier="core",
            dataset="empty",
            subtab="accueil",
            data_state="empty",
            ui_state="onboarding-0-of-4",
            purpose="Tableau de bord sur profil vierge : OnboardingChecklist dépliée et activité vide.",
            runner=_run_simple_view("dashboard"),
        ),
        CaptureScenario(
            id="dashboard__sandbox__intro-example",
            view_id="dashboard",
            folder="01_dashboard",
            tier="extended",
            dataset="sandbox",
            subtab="accueil",
            data_state="sandbox",
            ui_state="intro-banner-and-tour-hub",
            purpose="Mode Découverte (intro-example) : IntroSandboxBanner + TourHubWidget visibles.",
            runner=_run_simple_view("dashboard"),
        ),
        # --- 02_creation ---
        CaptureScenario(
            id="creation__hub__initial-empty",
            view_id="creation",
            folder="02_creation",
            tier="core",
            dataset="empty",
            subtab="hub",
            data_state="empty",
            ui_state="explorer-tab",
            purpose="Studio de Création à l'ouverture : CreationHubWidget + Explorateur vide.",
            runner=_run_creation_state(config_tab=0, results_tab=0),
        ),
        CaptureScenario(
            id="creation__config-ia__default",
            view_id="creation",
            folder="02_creation",
            tier="core",
            dataset="populated",
            subtab="config-ia",
            data_state="populated",
            ui_state="config-tab-open",
            purpose="Onglet Config IA actif (SegmentInspector, moteur, pipeline, modèle, deck).",
            runner=_run_creation_state(config_tab=1, results_tab=0),
        ),
        CaptureScenario(
            id="creation__config-ia__advanced-vision-open",
            view_id="creation",
            folder="02_creation",
            tier="extended",
            dataset="populated",
            subtab="config-ia",
            data_state="populated",
            ui_state="vision-and-advanced-expanded",
            purpose="Config IA avec VisionCard et paramètres avancés dépliés.",
            runner=_run_creation_state(config_tab=1, open_advanced=True),
        ),
        CaptureScenario(
            id="creation__source__markdown-preview",
            view_id="creation",
            folder="02_creation",
            tier="core",
            dataset="populated",
            subtab="source-markdown",
            data_state="populated",
            ui_state="markdown-preview",
            purpose="Document Markdown ouvert dans source_panel en mode aperçu.",
            runner=_run_creation_state(config_tab=0, open_doc=True, doc_mode_index=2),
        ),
        CaptureScenario(
            id="creation__source__markdown-raw",
            view_id="creation",
            folder="02_creation",
            tier="extended",
            dataset="populated",
            subtab="source-markdown",
            data_state="populated",
            ui_state="markdown-raw",
            purpose="Document ouvert dans source_panel en mode Markdown brut.",
            runner=_run_creation_state(config_tab=0, open_doc=True, doc_mode_index=1),
        ),
        CaptureScenario(
            id="creation__results__execution-log",
            view_id="creation",
            folder="02_creation",
            tier="extended",
            dataset="populated",
            subtab="results-logs",
            data_state="populated",
            ui_state="logs-tab-active",
            purpose="Panneau bas sur l'onglet Journal d'Exécution.",
            runner=_run_creation_state(config_tab=1, results_tab=1),
        ),
        CaptureScenario(
            id="creation__results__errors-tab",
            view_id="creation",
            folder="02_creation",
            tier="extended",
            dataset="populated",
            subtab="results-errors",
            data_state="populated",
            ui_state="errors-tab-active",
            purpose="Panneau bas sur l'onglet Journal des Erreurs.",
            runner=_run_creation_state(config_tab=1, results_tab=2),
        ),
        # --- 03_edition ---
        CaptureScenario(
            id="edition__notes__empty-collection",
            view_id="edition",
            folder="03_edition",
            tier="extended",
            dataset="empty",
            subtab="notes",
            data_state="empty",
            ui_state="empty-table-placeholder",
            purpose="Navigateur sur collection vide avec placeholder éditeur.",
            runner=_run_edition_state(mode="notes", select_first=False),
        ),
        CaptureScenario(
            id="edition__notes__no-selection",
            view_id="edition",
            folder="03_edition",
            tier="core",
            dataset="populated",
            subtab="notes",
            data_state="populated",
            ui_state="no-selection",
            purpose="Table des notes peuplée sans sélection (placeholder bas visible).",
            runner=_run_edition_state(mode="notes", select_first=False),
        ),
        CaptureScenario(
            id="edition__notes__selected-editing",
            view_id="edition",
            folder="03_edition",
            tier="core",
            dataset="populated",
            subtab="notes",
            data_state="populated",
            ui_state="selected-with-preview",
            purpose="Note sélectionnée : champs éditables, tags, SourceBadge et prévisualisation Anki.",
            runner=_run_edition_state(mode="notes", select_first=True),
        ),
        CaptureScenario(
            id="edition__cards__mode-cards",
            view_id="edition",
            folder="03_edition",
            tier="core",
            dataset="populated",
            subtab="cards",
            data_state="populated",
            ui_state="mode-cards",
            purpose="Bascule en mode Cartes (colonnes drapeaux, statuts, cartes suspendues).",
            runner=_run_edition_state(mode="cards", select_first=False),
        ),
        CaptureScenario(
            id="edition__notes__filtered-search",
            view_id="edition",
            folder="03_edition",
            tier="extended",
            dataset="populated",
            subtab="notes",
            data_state="populated",
            ui_state="search-filtered",
            purpose="Recherche active filtrant le tableau de notes.",
            runner=_run_edition_state(mode="notes", search_text="Broglie"),
        ),
        CaptureScenario(
            id="edition__layout__table-collapsed",
            view_id="edition",
            folder="03_edition",
            tier="extended",
            dataset="populated",
            subtab="notes",
            data_state="populated",
            ui_state="table-collapsed",
            purpose="Table haute repliée pour consacrer tout l'espace à l'éditeur.",
            runner=_run_edition_state(mode="notes", select_first=True, collapse_table=True),
        ),
        CaptureScenario(
            id="edition__layout__preview-hidden",
            view_id="edition",
            folder="03_edition",
            tier="extended",
            dataset="populated",
            subtab="notes",
            data_state="populated",
            ui_state="preview-hidden",
            purpose="Panneau de prévisualisation masqué dans l'éditeur de note.",
            runner=_run_edition_state(mode="notes", select_first=True, hide_preview=True),
        ),
        # --- 04_analysis ---
        CaptureScenario(
            id="analysis__wozniak__populated",
            view_id="analysis",
            folder="04_analysis",
            tier="core",
            dataset="populated",
            subtab="wozniak",
            data_state="populated",
            ui_state="anomalies-list",
            purpose="Onglet 0 Audit & Linter Wozniak avec règles et anomalies détectées.",
            runner=_run_analysis_tab(0),
        ),
        CaptureScenario(
            id="analysis__wozniak__empty",
            view_id="analysis",
            folder="04_analysis",
            tier="extended",
            dataset="empty",
            subtab="wozniak",
            data_state="empty",
            ui_state="initial-empty",
            purpose="Onglet 0 Wozniak sur profil vierge.",
            runner=_run_analysis_tab(0),
        ),
        CaptureScenario(
            id="analysis__documents__grid-overview",
            view_id="analysis",
            folder="04_analysis",
            tier="core",
            dataset="populated",
            subtab="documents",
            data_state="populated",
            ui_state="grid-kpi-overview",
            purpose="Onglet 1 Documents : barre KPIs couverture/orphelines + grille filtrable.",
            runner=_run_analysis_tab(1, open_doc_inspector=False),
        ),
        CaptureScenario(
            id="analysis__documents__inspector",
            view_id="analysis",
            folder="04_analysis",
            tier="extended",
            dataset="populated",
            subtab="documents",
            data_state="populated",
            ui_state="document-inspector-open",
            purpose="Onglet 1 Documents : DocumentInspectorPanel (chunks + cartes liées).",
            runner=_run_analysis_tab(1, open_doc_inspector=True),
        ),
        CaptureScenario(
            id="analysis__tokens-srs__populated",
            view_id="analysis",
            folder="04_analysis",
            tier="core",
            dataset="populated",
            subtab="tokens-srs",
            data_state="populated",
            ui_state="leeches-and-costs",
            purpose="Onglet 2 Jetons & SRS : suivi coûts LLM et table des cartes sangsues.",
            runner=_run_analysis_tab(2),
        ),
        CaptureScenario(
            id="analysis__duplicates__empty",
            view_id="analysis",
            folder="04_analysis",
            tier="extended",
            dataset="populated",
            subtab="duplicates",
            data_state="populated",
            ui_state="no-duplicates",
            purpose="Onglet 3 Fusions & Doublons : état sans doublon.",
            runner=_run_analysis_tab(3),
        ),
        # --- 05_consultant ---
        CaptureScenario(
            id="consultant__supervision__stopped",
            view_id="consultant",
            folder="05_consultant",
            tier="core",
            dataset="populated",
            subtab="supervision",
            data_state="populated",
            ui_state="server-stopped",
            purpose="Sous-onglet 0 Supervision & Configuration (3 cartes + snippets clients MCP).",
            runner=_run_consultant_subtab(0),
        ),
        CaptureScenario(
            id="consultant__garde-fou__populated",
            view_id="consultant",
            folder="05_consultant",
            tier="core",
            dataset="populated",
            subtab="garde-fou",
            data_state="populated",
            ui_state="pending-bundle-diff",
            purpose="Sous-onglet 1 Garde-Fou avec bundle et patch carte en attente de validation.",
            runner=_run_consultant_subtab(1),
        ),
        CaptureScenario(
            id="consultant__garde-fou__empty",
            view_id="consultant",
            folder="05_consultant",
            tier="extended",
            dataset="empty",
            subtab="garde-fou",
            data_state="empty",
            ui_state="no-pending-patches",
            purpose="Sous-onglet 1 Garde-Fou sans aucune proposition en attente.",
            runner=_run_consultant_subtab(1),
        ),
        CaptureScenario(
            id="consultant__garde-fou__aborted-list",
            view_id="consultant",
            folder="05_consultant",
            tier="extended",
            dataset="populated",
            subtab="garde-fou",
            data_state="populated",
            ui_state="aborted-queue",
            purpose="Sous-onglet 1 Garde-Fou basculé sur la file des patches abandonnés.",
            runner=_run_consultant_subtab(1, garde_fou_aborted=True),
        ),
        CaptureScenario(
            id="consultant__garde-fou__left-collapsed",
            view_id="consultant",
            folder="05_consultant",
            tier="extended",
            dataset="populated",
            subtab="garde-fou",
            data_state="populated",
            ui_state="left-panel-collapsed",
            purpose="Sous-onglet 1 Garde-Fou avec panneau gauche replié.",
            runner=_run_consultant_subtab(1, garde_fou_collapse_left=True),
        ),
        CaptureScenario(
            id="consultant__catalogue__tools",
            view_id="consultant",
            folder="05_consultant",
            tier="core",
            dataset="populated",
            subtab="catalogue",
            data_state="populated",
            ui_state="catalog-list",
            purpose="Sous-onglet 2 Catalogue d'Outils MCP.",
            runner=_run_consultant_subtab(2),
        ),
        CaptureScenario(
            id="consultant__telemetrie__activity",
            view_id="consultant",
            folder="05_consultant",
            tier="extended",
            dataset="populated",
            subtab="telemetrie",
            data_state="populated",
            ui_state="activity-log",
            purpose="Sous-onglet 3 Activité & Télémétrie des appels MCP.",
            runner=_run_consultant_subtab(3),
        ),
        CaptureScenario(
            id="consultant__workspaces__explanation",
            view_id="consultant",
            folder="05_consultant",
            tier="extended",
            dataset="populated",
            subtab="workspaces",
            data_state="populated",
            ui_state="inspector-explanation",
            purpose="Sous-onglet 4 Guides & Workspaces (inspecteur page Explication).",
            runner=_run_consultant_subtab(4, workspace_inspector_page=0),
        ),
        CaptureScenario(
            id="consultant__workspaces__diff",
            view_id="consultant",
            folder="05_consultant",
            tier="extended",
            dataset="populated",
            subtab="workspaces",
            data_state="populated",
            ui_state="inspector-diff",
            purpose="Sous-onglet 4 Guides & Workspaces (inspecteur page Diff).",
            runner=_run_consultant_subtab(4, workspace_inspector_page=1),
        ),
        CaptureScenario(
            id="consultant__workspaces__markdown",
            view_id="consultant",
            folder="05_consultant",
            tier="extended",
            dataset="populated",
            subtab="workspaces",
            data_state="populated",
            ui_state="inspector-markdown",
            purpose="Sous-onglet 4 Guides & Workspaces (inspecteur page Aperçu Markdown).",
            runner=_run_consultant_subtab(4, workspace_inspector_page=2),
        ),
        # --- 06_batch ---
        CaptureScenario(
            id="batch__queue__empty",
            view_id="batch",
            folder="06_batch",
            tier="core",
            dataset="populated",
            subtab="queue-logs",
            data_state="populated",
            ui_state="empty-queue",
            purpose="Batch Factory : barre métriques, paramètres build, file vide, onglet logs.",
            runner=_run_batch_state(terminal_tab=0),
        ),
        CaptureScenario(
            id="batch__review__staging-empty",
            view_id="batch",
            folder="06_batch",
            tier="extended",
            dataset="populated",
            subtab="review-staging",
            data_state="populated",
            ui_state="staging-empty",
            purpose="Batch Factory : panneau bas sur l'onglet Revue (BatchStagingPanel vide).",
            runner=_run_batch_state(terminal_tab=1),
        ),
        # --- 07_documents ---
        CaptureScenario(
            id="documents__empty__no-selection",
            view_id="documents",
            folder="07_documents",
            tier="core",
            dataset="empty",
            subtab="empty",
            data_state="empty",
            ui_state="no-selection",
            purpose="My Documents sans document sélectionné (écran d'accueil vide).",
            runner=_run_documents_state(select_doc=False),
        ),
        CaptureScenario(
            id="documents__editor__markdown-coverage",
            view_id="documents",
            folder="07_documents",
            tier="core",
            dataset="populated",
            subtab="markdown",
            data_state="populated",
            ui_state="coverage-tab-open",
            purpose="Document Markdown ouvert avec panneau Inspecteur sur l'onglet Couverture.",
            runner=_run_documents_state(select_doc=True, inner_mode=1, coverage_tab=0),
        ),
        CaptureScenario(
            id="documents__editor__pdf-rag",
            view_id="documents",
            folder="07_documents",
            tier="extended",
            dataset="populated",
            subtab="pdf",
            data_state="populated",
            ui_state="rag-tab-open",
            purpose="Document en mode PDF avec panneau Inspecteur sur l'onglet RAG.",
            runner=_run_documents_state(select_doc=True, inner_mode=0, coverage_tab=1),
        ),
        CaptureScenario(
            id="documents__editor__terminal-logs",
            view_id="documents",
            folder="07_documents",
            tier="extended",
            dataset="populated",
            subtab="terminal",
            data_state="populated",
            ui_state="terminal-logs",
            purpose="Document en mode Terminal (journaux d'extraction).",
            runner=_run_documents_state(select_doc=True, inner_mode=2, coverage_tab=0),
        ),
        CaptureScenario(
            id="documents__layout__inspector-collapsed",
            view_id="documents",
            folder="07_documents",
            tier="extended",
            dataset="populated",
            subtab="markdown",
            data_state="populated",
            ui_state="inspector-collapsed",
            purpose="My Documents avec panneau Inspecteur droit replié.",
            runner=_run_documents_state(select_doc=True, inner_mode=1, collapse_inspector=True),
        ),
        # --- 08_card-models ---
        CaptureScenario(
            id="card-models__editor__css",
            view_id="card-models",
            folder="08_card-models",
            tier="core",
            dataset="populated",
            subtab="css",
            data_state="populated",
            ui_state="css-with-preview",
            purpose="Types de note : onglet Style CSS avec aperçu temps réel.",
            runner=_run_card_models_state(left_tab=0, editor_subtab=0),
        ),
        CaptureScenario(
            id="card-models__editor__html-front",
            view_id="card-models",
            folder="08_card-models",
            tier="extended",
            dataset="populated",
            subtab="html-front",
            data_state="populated",
            ui_state="html-front-with-preview",
            purpose="Types de note : onglet HTML Recto.",
            runner=_run_card_models_state(left_tab=0, editor_subtab=1),
        ),
        CaptureScenario(
            id="card-models__editor__html-back",
            view_id="card-models",
            folder="08_card-models",
            tier="extended",
            dataset="populated",
            subtab="html-back",
            data_state="populated",
            ui_state="html-back-with-preview",
            purpose="Types de note : onglet HTML Verso.",
            runner=_run_card_models_state(left_tab=0, editor_subtab=2),
        ),
        CaptureScenario(
            id="card-models__editor__latex",
            view_id="card-models",
            folder="08_card-models",
            tier="extended",
            dataset="populated",
            subtab="latex",
            data_state="populated",
            ui_state="latex-editor",
            purpose="Types de note : onglet LaTeX (LatexEditorWidget).",
            runner=_run_card_models_state(left_tab=0, editor_subtab=3),
        ),
        CaptureScenario(
            id="card-models__left__snippets-tab",
            view_id="card-models",
            folder="08_card-models",
            tier="extended",
            dataset="populated",
            subtab="snippets",
            data_state="populated",
            ui_state="left-snippets-active",
            purpose="Types de note : panneau gauche sur l'onglet Snippets.",
            runner=_run_card_models_state(left_tab=1, editor_subtab=0),
        ),
        CaptureScenario(
            id="card-models__layout__preview-hidden",
            view_id="card-models",
            folder="08_card-models",
            tier="extended",
            dataset="populated",
            subtab="css",
            data_state="populated",
            ui_state="preview-hidden",
            purpose="Types de note avec panneau d'aperçu masqué.",
            runner=_run_card_models_state(left_tab=0, editor_subtab=0, hide_preview=True),
        ),
        # --- 09_agents ---
        CaptureScenario(
            id="agents__empty__no-selection",
            view_id="agents",
            folder="09_agents",
            tier="extended",
            dataset="empty",
            subtab="empty",
            data_state="empty",
            ui_state="persona-empty-state",
            purpose="Éditeur d'Agents sans persona sélectionnée (PersonaEmptyStateWidget).",
            runner=_run_agents_state(select_persona=False),
        ),
        CaptureScenario(
            id="agents__editor__identity-engine",
            view_id="agents",
            folder="09_agents",
            tier="core",
            dataset="populated",
            subtab="identity",
            data_state="populated",
            ui_state="tab0-identity-engine",
            purpose="Éditeur de Persona : sous-onglet 0 Identité & Moteur IA.",
            runner=_run_agents_state(select_persona=True, subtab_index=0),
        ),
        CaptureScenario(
            id="agents__editor__prompt-instructions",
            view_id="agents",
            folder="09_agents",
            tier="extended",
            dataset="populated",
            subtab="prompt",
            data_state="populated",
            ui_state="tab1-prompt-jinja2",
            purpose="Éditeur de Persona : sous-onglet 1 Instructions & Prompt Jinja2.",
            runner=_run_agents_state(select_persona=True, subtab_index=1),
        ),
        CaptureScenario(
            id="agents__editor__tools-permissions",
            view_id="agents",
            folder="09_agents",
            tier="extended",
            dataset="populated",
            subtab="tools",
            data_state="populated",
            ui_state="tab2-tools-permissions",
            purpose="Éditeur de Persona : sous-onglet 2 Permissions d'Outils (grille ToolCard).",
            runner=_run_agents_state(select_persona=True, subtab_index=2),
        ),
        # --- 10_pipelines ---
        CaptureScenario(
            id="pipelines__empty__no-steps",
            view_id="pipelines",
            folder="10_pipelines",
            tier="extended",
            dataset="empty",
            subtab="empty",
            data_state="empty",
            ui_state="no-steps",
            purpose="Éditeur de Pipelines DAG sur profil vide / sans étapes.",
            runner=_run_pipelines_state(step_index=None),
        ),
        CaptureScenario(
            id="pipelines__step__rag-retrieval",
            view_id="pipelines",
            folder="10_pipelines",
            tier="extended",
            dataset="populated",
            subtab="step-rag",
            data_state="populated",
            ui_state="step-type-rag-retrieval",
            purpose="Étape DAG de type RAG_RETRIEVAL sélectionnée.",
            runner=_run_pipelines_state(step_index=0, inspector_tab=0),
        ),
        CaptureScenario(
            id="pipelines__step__llm-prompt",
            view_id="pipelines",
            folder="10_pipelines",
            tier="core",
            dataset="populated",
            subtab="step-llm",
            data_state="populated",
            ui_state="step-type-llm-prompt",
            purpose="Étape DAG de type LLM_PROMPT sélectionnée (Paramètres & Prompt).",
            runner=_run_pipelines_state(step_index=1, inspector_tab=0),
        ),
        CaptureScenario(
            id="pipelines__step__map-reduce",
            view_id="pipelines",
            folder="10_pipelines",
            tier="extended",
            dataset="populated",
            subtab="step-map-reduce",
            data_state="populated",
            ui_state="step-type-map-reduce",
            purpose="Étape DAG de type MAP_REDUCE sélectionnée.",
            runner=_run_pipelines_state(step_index=2, inspector_tab=0),
        ),
        CaptureScenario(
            id="pipelines__step__python-tool",
            view_id="pipelines",
            folder="10_pipelines",
            tier="extended",
            dataset="populated",
            subtab="step-python-tool",
            data_state="populated",
            ui_state="step-type-python-tool",
            purpose="Étape DAG de type PYTHON_TOOL sélectionnée.",
            runner=_run_pipelines_state(step_index=3, inspector_tab=0),
        ),
        CaptureScenario(
            id="pipelines__step__human-validation",
            view_id="pipelines",
            folder="10_pipelines",
            tier="extended",
            dataset="populated",
            subtab="step-human-validation",
            data_state="populated",
            ui_state="step-type-human-validation",
            purpose="Étape DAG de type HUMAN_VALIDATION sélectionnée.",
            runner=_run_pipelines_state(step_index=4, inspector_tab=0),
        ),
        CaptureScenario(
            id="pipelines__step__audio-tts",
            view_id="pipelines",
            folder="10_pipelines",
            tier="extended",
            dataset="populated",
            subtab="step-audio-tts",
            data_state="populated",
            ui_state="step-type-audio-tts",
            purpose="Étape DAG de type AUDIO_TTS sélectionnée.",
            runner=_run_pipelines_state(step_index=5, inspector_tab=0),
        ),
        CaptureScenario(
            id="pipelines__step__transitions-dag",
            view_id="pipelines",
            folder="10_pipelines",
            tier="extended",
            dataset="populated",
            subtab="transitions",
            data_state="populated",
            ui_state="tab1-transitions-dag",
            purpose="Sous-onglet 1 Transitions DAG & Erreurs de StepInspector.",
            runner=_run_pipelines_state(step_index=1, inspector_tab=1),
        ),
        # --- 11_ab-tests ---
        CaptureScenario(
            id="ab-tests__phase0__config",
            view_id="ab-tests",
            folder="11_ab-tests",
            tier="core",
            dataset="populated",
            subtab="config",
            data_state="populated",
            ui_state="phase0-config",
            purpose="Laboratoire A/B : Phase 0 Configuration (source + Branche A vs Branche B).",
            runner=_run_ab_tests_state(phase=0),
        ),
        CaptureScenario(
            id="ab-tests__phase1__visual-render",
            view_id="ab-tests",
            folder="11_ab-tests",
            tier="core",
            dataset="populated",
            subtab="results-visual",
            data_state="populated",
            ui_state="phase1-tab0-visual",
            purpose="Laboratoire A/B : Phase 1 Résultats — Sous-onglet 0 Rendu Visuel.",
            runner=_run_ab_tests_state(phase=1, subtab_index=0),
        ),
        CaptureScenario(
            id="ab-tests__phase1__fields-table",
            view_id="ab-tests",
            folder="11_ab-tests",
            tier="extended",
            dataset="populated",
            subtab="results-table",
            data_state="populated",
            ui_state="phase1-tab1-table",
            purpose="Laboratoire A/B : Phase 1 Résultats — Sous-onglet 1 Tableau des Champs.",
            runner=_run_ab_tests_state(phase=1, subtab_index=1),
        ),
        CaptureScenario(
            id="ab-tests__phase1__raw-json",
            view_id="ab-tests",
            folder="11_ab-tests",
            tier="extended",
            dataset="populated",
            subtab="results-json",
            data_state="populated",
            ui_state="phase1-tab2-json",
            purpose="Laboratoire A/B : Phase 1 Résultats — Sous-onglet 2 JSON Brut.",
            runner=_run_ab_tests_state(phase=1, subtab_index=2),
        ),
        CaptureScenario(
            id="ab-tests__phase1__diff-ab",
            view_id="ab-tests",
            folder="11_ab-tests",
            tier="extended",
            dataset="populated",
            subtab="results-diff",
            data_state="populated",
            ui_state="phase1-tab3-diff",
            purpose="Laboratoire A/B : Phase 1 Résultats — Sous-onglet 3 Diff A<->B.",
            runner=_run_ab_tests_state(phase=1, subtab_index=3),
        ),
        # --- 12_settings ---
        CaptureScenario(
            id="settings__tab0__general",
            view_id="settings",
            folder="12_settings",
            tier="core",
            dataset="populated",
            subtab="general",
            data_state="populated",
            ui_state="tab0-general",
            purpose="SettingsModal Onglet 0 Général (12 thèmes, LayoutGridSelector 2x2, langue, LaTeX).",
            runner=_run_settings_tab(tab_index=0),
        ),
        CaptureScenario(
            id="settings__tab1__ai-engines",
            view_id="settings",
            folder="12_settings",
            tier="core",
            dataset="populated",
            subtab="ai-engines",
            data_state="populated",
            ui_state="tab1-ai-engines",
            purpose="SettingsModal Onglet 1 Moteurs IA (clés cloud, Ollama, options RAG).",
            runner=_run_settings_tab(tab_index=1),
        ),
        CaptureScenario(
            id="settings__tab2__anki-sync",
            view_id="settings",
            folder="12_settings",
            tier="extended",
            dataset="populated",
            subtab="anki-sync",
            data_state="populated",
            ui_state="tab2-anki-sync",
            purpose="SettingsModal Onglet 2 Anki & Formats.",
            runner=_run_settings_tab(tab_index=2),
        ),
        CaptureScenario(
            id="settings__tab3__audio-tts",
            view_id="settings",
            folder="12_settings",
            tier="extended",
            dataset="populated",
            subtab="audio-tts",
            data_state="populated",
            ui_state="tab3-audio-tts",
            purpose="SettingsModal Onglet 3 Audio & TTS (Piper / Kokoro-82M).",
            runner=_run_settings_tab(tab_index=3),
        ),
        CaptureScenario(
            id="settings__tab4__storage-maintenance",
            view_id="settings",
            folder="12_settings",
            tier="extended",
            dataset="populated",
            subtab="storage",
            data_state="populated",
            ui_state="tab4-storage",
            purpose="SettingsModal Onglet 4 Maintenance & Stockage.",
            runner=_run_settings_tab(tab_index=4),
        ),
        CaptureScenario(
            id="settings__tab5__extensions",
            view_id="settings",
            folder="12_settings",
            tier="extended",
            dataset="populated",
            subtab="extensions",
            data_state="populated",
            ui_state="tab5-extensions",
            purpose="SettingsModal Onglet 5 Extensions (AddonManagerWidget).",
            runner=_run_settings_tab(tab_index=5),
        ),
        CaptureScenario(
            id="settings__tab6__support",
            view_id="settings",
            folder="12_settings",
            tier="extended",
            dataset="populated",
            subtab="support",
            data_state="populated",
            ui_state="tab6-support",
            purpose="SettingsModal Onglet 6 Soutien.",
            runner=_run_settings_tab(tab_index=6),
        ),
        CaptureScenario(
            id="settings__tab7__keyboard",
            view_id="settings",
            folder="12_settings",
            tier="extended",
            dataset="populated",
            subtab="keyboard",
            data_state="populated",
            ui_state="tab7-keyboard",
            purpose="SettingsModal Onglet 7 Raccourcis Clavier.",
            runner=_run_settings_tab(tab_index=7),
        ),
        CaptureScenario(
            id="settings__tab8__help",
            view_id="settings",
            folder="12_settings",
            tier="extended",
            dataset="populated",
            subtab="help",
            data_state="populated",
            ui_state="tab8-help",
            purpose="SettingsModal Onglet 8 Aide & Guides.",
            runner=_run_settings_tab(tab_index=8),
        ),
        CaptureScenario(
            id="settings__search__results",
            view_id="settings",
            folder="12_settings",
            tier="extended",
            dataset="populated",
            subtab="search",
            data_state="populated",
            ui_state="search-results",
            purpose="SettingsModal en mode Recherche instantanée avec résultats.",
            runner=_run_settings_tab(search_query="thème"),
        ),
        CaptureScenario(
            id="settings__search__empty",
            view_id="settings",
            folder="12_settings",
            tier="extended",
            dataset="populated",
            subtab="search",
            data_state="populated",
            ui_state="search-empty",
            purpose="SettingsModal en mode Recherche sans résultat.",
            runner=_run_settings_tab(search_query="zzzz_introuvable"),
        ),
    ]

    # --- 13_modals (tier="full") ---
    scenarios.extend(_build_modal_scenarios())
    return scenarios


def _build_modal_scenarios() -> list[CaptureScenario]:
    """Scénarios dédiés aux modales, sélecteurs et wizards majeurs (tier='full')."""

    def _first_launch(ctx: CaptureContext) -> Any:
        from ankidraft.ui.dialogs.first_launch_welcome_dialog import FirstLaunchWelcomeDialog

        return FirstLaunchWelcomeDialog(ctx.window)

    def _import_dialog(ctx: CaptureContext) -> Any:
        from ankidraft.ui.dialogs.import_dialog import ImportDialog

        return ImportDialog(ctx.window)

    def _export_dialog(ctx: CaptureContext) -> Any:
        from ankidraft.ui.dialogs.export_dialog import ExportDialog

        return ExportDialog(ctx.window)

    def _feedback_dialog(ctx: CaptureContext) -> Any:
        from ankidraft.ui.dialogs.feedback_dialog import FeedbackDialog

        return FeedbackDialog(ctx.window)

    def _support_dialog(ctx: CaptureContext) -> Any:
        from ankidraft.ui.dialogs.support_dialog import SupportDialog

        return SupportDialog(ctx.window)

    def _create_deck_dialog(ctx: CaptureContext) -> Any:
        from ankidraft.ui.dialogs.create_deck_dialog import CreateDeckDialog

        return CreateDeckDialog(ctx.window)

    def _profile_selector(ctx: CaptureContext) -> Any:
        from ankidraft.ui.widgets.profile_selector import ProfileSelectorDialog

        return ProfileSelectorDialog(ctx.window)

    def _profile_transfer(ctx: CaptureContext) -> Any:
        from ankidraft.ui.dialogs.profile_transfer_dialog import ProfileTransferDialog

        return ProfileTransferDialog(ctx.window)

    def _card_export(ctx: CaptureContext) -> Any:
        from ankidraft.ui.dialogs.card_export_dialog import CardExportDialog

        return CardExportDialog(ctx.window)

    def _tag_hygiene(ctx: CaptureContext) -> Any:
        from ankidraft.ui.dialogs.tag_hygiene_dialog import TagHygieneDialog

        return TagHygieneDialog(ctx.window)

    def _batch_slice_composer(ctx: CaptureContext) -> Any:
        from ankidraft.ui.views.batch_view.dialogs.batch_slice_composer_dialog import BatchSliceComposerDialog

        return BatchSliceComposerDialog(ctx.window)

    def _url_import(ctx: CaptureContext) -> Any:
        from ankidraft.ui.dialogs.url_import_dialog import UrlImportDialog

        return UrlImportDialog(ctx.window)

    def _starter_pack(ctx: CaptureContext) -> Any:
        from ankidraft.ui.dialogs.starter_pack_dialog import StarterPackDialog

        return StarterPackDialog(ctx.window)

    def _role_guide(ctx: CaptureContext) -> Any:
        from ankidraft.ui.dialogs.note_type_role_guide_dialog import NoteTypeRoleGuideDialog

        return NoteTypeRoleGuideDialog(ctx.window)

    def _persona_wizard(ctx: CaptureContext) -> Any:
        from ankidraft.ui.views.agents_view.dialogs.persona_wizard_dialog import PersonaCreationWizardDialog

        return PersonaCreationWizardDialog(ctx.window)

    def _step_picker(ctx: CaptureContext) -> Any:
        from ankidraft.ui.views.pipelines_view.widgets.step_picker import StepPickerDialog

        return StepPickerDialog(ctx.window)

    def _dag_help(ctx: CaptureContext) -> Any:
        from ankidraft.ui.views.pipelines_view.widgets.dag_help import DagHelpDialog

        return DagHelpDialog(ctx.window)

    def _deck_select(ctx: CaptureContext) -> Any:
        from ankidraft.ui.components.deck_select_window import DeckSelectWindow

        return DeckSelectWindow(ctx.window)

    def _tag_select(ctx: CaptureContext) -> Any:
        from ankidraft.ui.components.tag_select_window import TagSelectWindow

        return TagSelectWindow(ctx.window)

    modal_defs: list[tuple[str, str, str, Callable[[CaptureContext], Any]]] = [
        ("modals__global__first-launch-welcome", "global", "Modale de premier lancement (3 portes d'entrée).", _first_launch),
        ("modals__global__import-apkg", "global", "Modale d'import .apkg/.colpkg.", _import_dialog),
        ("modals__global__export-apkg", "global", "Modale d'export .apkg.", _export_dialog),
        ("modals__global__feedback-bug-idea", "global", "Modale bivalente Signalement Bug / Proposition d'idée.", _feedback_dialog),
        ("modals__global__support-kofi", "global", "Modale de soutien Ko-fi.", _support_dialog),
        ("modals__global__profile-selector", "global", "Gestionnaire d'espaces de travail / profils.", _profile_selector),
        ("modals__global__profile-transfer", "global", "Transfert inter-profils (4 onglets : Paquets, Tags, Modèles, Albums).", _profile_transfer),
        ("modals__selectors__deck-select", "selectors", "Fenêtre sélectrice hiérarchique de paquets (DeckSelectWindow).", _deck_select),
        ("modals__selectors__tag-select", "selectors", "Fenêtre sélectrice hiérarchique de tags (TagSelectWindow).", _tag_select),
        ("modals__edition__create-deck", "edition", "Dialogue de création de paquet / sous-paquet.", _create_deck_dialog),
        ("modals__edition__card-export", "edition", "Export multi-formats de cartes (JSON/JSONL/TSV/Markdown).", _card_export),
        ("modals__edition__tag-hygiene", "edition", "Audit et fusion de grappes de tags similaires.", _tag_hygiene),
        ("modals__batch__slice-composer", "batch", "Assistant BatchSliceComposerDialog (Wizard 3 étapes Direct/Auto).", _batch_slice_composer),
        ("modals__documents__url-import", "documents", "Import d'une ou plusieurs URLs web en Markdown.", _url_import),
        ("modals__card-models__starter-pack", "card-models", "Catalogue Starter Pack de types de notes.", _starter_pack),
        ("modals__card-models__role-guide", "card-models", "Guide des rôles IA pour les types de notes.", _role_guide),
        ("modals__agents__persona-wizard", "agents", "Assistant de création de Persona (Galerie vs Vierge).", _persona_wizard),
        ("modals__pipelines__step-picker", "pipelines", "Sélecteur d'étapes DAG (Prompts/Agents vs Actions Système).", _step_picker),
        ("modals__pipelines__dag-help", "pipelines", "Modale d'aide pédagogique sur le moteur DAG.", _dag_help),
    ]

    return [
        CaptureScenario(
            id=cid,
            view_id="modals",
            folder="13_modals",
            tier="full",
            dataset="populated",
            subtab=subtab,
            data_state="populated",
            ui_state="modal-open",
            purpose=purpose,
            runner=_run_modal_factory(factory),
        )
        for cid, subtab, purpose, factory in modal_defs
    ]


# ---------------------------------------------------------------------------
# 5. Génération des artefacts sémantiques (_view.json, manifest.json, INDEX.md)
# ---------------------------------------------------------------------------


def write_catalog_artifacts(
    output_dir: Path,
    results: list[CaptureResult],
    theme_id: str,
    layout_id: str,
    width: int,
    height: int,
    tier: Tier,
) -> None:
    """Écrit `_view.json` par dossier, `manifest.json` et `INDEX.md` à la racine."""
    output_dir.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.datetime.now().isoformat(timespec="seconds")

    by_view: dict[str, list[CaptureResult]] = {}
    for res in results:
        by_view.setdefault(res.view_id, []).append(res)

    # 1. Un _view.json par dossier de vue
    for view_id, items in by_view.items():
        meta = VIEW_CATALOG.get(view_id)
        folder_name = meta.folder if meta else items[0].folder
        folder_path = output_dir / folder_name
        folder_path.mkdir(parents=True, exist_ok=True)

        view_payload: dict[str, Any] = {
            "view_id": view_id,
            "folder": folder_name,
            "title": meta.title if meta else view_id,
            "mockup_target": meta.mockup_target if meta else f"views/{view_id}.html",
            "qt_source": meta.qt_source if meta else "",
            "layout_structure": meta.layout_structure if meta else [],
            "notes": meta.notes if meta else "",
            "generated_at": generated_at,
            "captures": [asdict(item) for item in items],
        }
        (folder_path / "_view.json").write_text(
            json.dumps(view_payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    # 2. manifest.json global
    summary = {
        "total": len(results),
        "ok": sum(1 for r in results if r.status == "ok"),
        "error": sum(1 for r in results if r.status == "error"),
        "manifest_only": sum(1 for r in results if r.status == "manifest_only"),
    }
    manifest = {
        "schema_version": "1.0",
        "generated_at": generated_at,
        "config": {
            "tier": tier,
            "theme": theme_id,
            "layout": layout_id,
            "resolution": [width, height],
        },
        "summary": summary,
        "views": {
            vid: {
                "folder": VIEW_CATALOG[vid].folder,
                "title": VIEW_CATALOG[vid].title,
                "mockup_target": VIEW_CATALOG[vid].mockup_target,
                "view_spec": f"{VIEW_CATALOG[vid].folder}/_view.json",
                "count": len(by_view.get(vid, [])),
            }
            for vid in by_view
            if vid in VIEW_CATALOG
        },
        "captures": [asdict(r) for r in results],
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    # 3. INDEX.md humain & cliquable
    lines: list[str] = [
        "# Index des Captures Maquette — AnkiForge",
        "",
        f"- **Généré le** : `{generated_at}`",
        f"- **Niveau (`--tier`)** : `{tier}` · **Thème** : `{theme_id}` · **Layout** : `{layout_id}` · **Résolution** : `{width}×{height}`",
        f"- **Bilan** : {summary['ok']} capturées / {summary['error']} erreurs / {summary['total']} total",
        "",
    ]
    for view_id, items in by_view.items():
        meta = VIEW_CATALOG.get(view_id)
        folder_name = meta.folder if meta else items[0].folder
        title = meta.title if meta else view_id
        mockup_target = meta.mockup_target if meta else f"views/{view_id}.html"
        lines.extend(
            [
                f"## `{folder_name}` — {title}",
                "",
                f"- **Cible Maquette Studio** : `{mockup_target}`",
                f"- **Fiche JSON** : [{folder_name}/_view.json]({folder_name}/_view.json)",
                "",
                "| ID Capture | Sous-vue | État données | État UI | Statut | Sens / Objectif |",
                "| :--- | :--- | :--- | :--- | :---: | :--- |",
            ]
        )
        for item in items:
            rel_img = f"{folder_name}/{item.file}"
            link = f"[`{item.id}`]({rel_img})" if item.status == "ok" else f"`{item.id}`"
            lines.append(
                f"| {link} | `{item.subtab}` | `{item.data_state}` | `{item.ui_state}` | `{item.status}` | {item.purpose} |"
            )
        lines.append("")

    (output_dir / "INDEX.md").write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------
# 6. Exécuteur principal isolé
# ---------------------------------------------------------------------------


def filter_scenarios(
    scenarios: list[CaptureScenario],
    tier: Tier,
    views: list[str] | None = None,
    only_ids: list[str] | None = None,
) -> list[CaptureScenario]:
    """Filtre les scénarios par niveau, vues ou identifiants exacts."""
    if only_ids:
        wanted = set(only_ids)
        return [s for s in scenarios if s.id in wanted]

    max_rank = TIER_ORDER[tier]
    filtered = [s for s in scenarios if TIER_ORDER[s.tier] <= max_rank]
    if views:
        wanted_views = set(views)
        filtered = [s for s in filtered if s.view_id in wanted_views]
    return filtered


def execute_catalog(
    scenarios: list[CaptureScenario],
    output_dir: Path,
    theme_id: str = "ide",
    layout_id: str = "ide",
    width: int = 1440,
    height: int = 900,
    tier: Tier = "core",
    manifest_only: bool = False,
) -> list[CaptureResult]:
    """Exécute la batterie de scénarios dans un répertoire de profils temporaire."""
    if manifest_only:
        results = [
            CaptureResult(
                id=s.id,
                view_id=s.view_id,
                folder=s.folder,
                file=f"{s.id}.png",
                tier=s.tier,
                dataset=s.dataset,
                subtab=s.subtab,
                data_state=s.data_state,
                ui_state=s.ui_state,
                purpose=s.purpose,
                mockup_notes=s.mockup_notes,
                status="manifest_only",
                resolution=[width, height],
                theme=theme_id,
                layout=layout_id,
            )
            for s in scenarios
        ]
        write_catalog_artifacts(output_dir, results, theme_id, layout_id, width, height, tier)
        return results

    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    from ankidraft.database.models import db
    from ankidraft.services.profile_manager import ProfileManager
    from ankidraft.ui.layouts.layout_manager import LayoutManager
    from ankidraft.ui.main_window import MainWindow
    from ankidraft.ui.style_engine import get_style_engine
    from ankidraft.ui.theme import DesignTokens

    app = QApplication.instance() or QApplication([])
    app.setFont(QFont(DesignTokens.FONT_MAIN, DesignTokens.FONT_SIZE_BASE))
    engine = get_style_engine()

    results_by_id: dict[str, CaptureResult] = {}
    grouped: dict[DatasetName, list[CaptureScenario]] = {}
    for s in scenarios:
        grouped.setdefault(s.dataset, []).append(s)

    orig_profiles_dir = ProfileManager._custom_profiles_dir
    with tempfile.TemporaryDirectory(prefix="ankiforge_capture_") as tmp_dir:
        ProfileManager.PROFILES_DIR = Path(tmp_dir)
        pm = ProfileManager()
        try:
            for dataset_name, ds_scenarios in grouped.items():
                profile_name = "intro-example" if dataset_name == "sandbox" else f"capture_{dataset_name}"
                pm.create_profile(profile_name)
                pm.switch_profile(profile_name)

                seed_ids: dict[str, int | None] = {}
                if dataset_name in ("populated", "sandbox"):
                    seed_ids = seed_populated_dataset()

                engine.save_appearance_preference(profile_name, engine.preference_from_theme_id(theme_id))
                engine.apply_theme(theme_id, app)
                LayoutManager.save_layout_id(profile_name, layout_id)

                with (
                    patch("ankidraft.ui.views.dashboard_view.StatsWorker.start"),
                    patch.object(MainWindow, "_init_mcp_daemon", lambda _self: None),
                ):
                    window = MainWindow(ai_manager=None, profile_name=profile_name)
                    window.resize(width, height)
                    window.show()
                    for _ in range(6):
                        app.processEvents()

                    ctx = CaptureContext(
                        app=app,
                        window=window,
                        dataset=dataset_name,
                        theme_id=theme_id,
                        layout_id=layout_id,
                        width=width,
                        height=height,
                        default_doc_id=seed_ids.get("doc_id"),
                        default_note_id=seed_ids.get("note_id"),
                        default_pipeline_id=seed_ids.get("pipeline_id"),
                        default_persona_id=seed_ids.get("persona_id"),
                    )

                    for scenario in ds_scenarios:
                        target_dir = output_dir / scenario.folder
                        target_dir.mkdir(parents=True, exist_ok=True)
                        filename = f"{scenario.id}.png"
                        target_file = target_dir / filename
                        widget_to_close: Any = None
                        try:
                            # Restaurer le layout cible avant chaque vue métier (hors scénarios shell__layout__)
                            if not scenario.id.startswith("shell__layout__"):
                                current_layout = getattr(window, "current_layout_id", None)
                                if current_layout != layout_id:
                                    window.apply_layout(layout_id)
                                    ctx.flush(6)
                                if (
                                    layout_id == "ide"
                                    and hasattr(window, "sidebar")
                                    and window.sidebar is not None
                                    and bool(getattr(window.sidebar, "is_collapsed", False))
                                    and hasattr(window, "_toggle_sidebar")
                                ):
                                    window._toggle_sidebar()
                                    ctx.flush(4)

                            target_widget = scenario.runner(ctx) if scenario.runner else window
                            if target_widget is None:
                                target_widget = window
                            if target_widget is not window:
                                widget_to_close = target_widget
                            ctx.flush(6)
                            target_widget.grab().save(str(target_file), "PNG")
                            logger.info("Capture OK : %s -> %s", scenario.id, target_file)
                            results_by_id[scenario.id] = CaptureResult(
                                id=scenario.id,
                                view_id=scenario.view_id,
                                folder=scenario.folder,
                                file=filename,
                                tier=scenario.tier,
                                dataset=scenario.dataset,
                                subtab=scenario.subtab,
                                data_state=scenario.data_state,
                                ui_state=scenario.ui_state,
                                purpose=scenario.purpose,
                                mockup_notes=scenario.mockup_notes,
                                status="ok",
                                resolution=[width, height],
                                theme=theme_id,
                                layout=layout_id,
                            )
                        except Exception as exc:
                            logger.error("Capture ERREUR sur %s : %s", scenario.id, exc)
                            results_by_id[scenario.id] = CaptureResult(
                                id=scenario.id,
                                view_id=scenario.view_id,
                                folder=scenario.folder,
                                file=filename,
                                tier=scenario.tier,
                                dataset=scenario.dataset,
                                subtab=scenario.subtab,
                                data_state=scenario.data_state,
                                ui_state=scenario.ui_state,
                                purpose=scenario.purpose,
                                mockup_notes=scenario.mockup_notes,
                                status="error",
                                resolution=[width, height],
                                theme=theme_id,
                                layout=layout_id,
                                error=str(exc),
                            )
                        finally:
                            if widget_to_close is not None:
                                try:
                                    widget_to_close.close()
                                    widget_to_close.deleteLater()
                                    ctx.flush(3)
                                except Exception:
                                    pass

                    window.close()
                    window.deleteLater()
                    for _ in range(4):
                        app.processEvents()
        finally:
            if not db.is_closed():
                db.close()
            ProfileManager._custom_profiles_dir = orig_profiles_dir

    ordered_results = [results_by_id[s.id] for s in scenarios if s.id in results_by_id]
    write_catalog_artifacts(output_dir, ordered_results, theme_id, layout_id, width, height, tier)
    return ordered_results


def _configure_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(levelname)-7s %(message)s",
        stream=sys.stdout,
    )


def main(argv: list[str] | None = None) -> int:
    """Point d'entrée CLI du catalogue de captures."""
    parser = argparse.ArgumentParser(
        description="Capture généralisée des vues et états d'AnkiForge pour Maquette Studio."
    )
    parser.add_argument(
        "--tier",
        choices=["core", "extended", "full"],
        default="core",
        help="Profondeur de capture : core (~22), extended (~65+), full (+ modales).",
    )
    parser.add_argument(
        "--view",
        action="append",
        dest="views",
        default=None,
        help="Filtrer une ou plusieurs vues (répétable, ex: --view edition --view creation).",
    )
    parser.add_argument(
        "--only",
        action="append",
        dest="only_ids",
        default=None,
        help="Capturer uniquement un ou plusieurs IDs exacts de scénario.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Afficher le catalogue des scénarios sélectionnés sans lancer Qt.",
    )
    parser.add_argument(
        "--manifest-only",
        action="store_true",
        help="Générer uniquement manifest.json, _view.json et INDEX.md sans capturer d'images.",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="temp/mockup_captures",
        help="Dossier de sortie racine (défaut : temp/mockup_captures).",
    )
    parser.add_argument("--theme", type=str, default="ide", help="Identifiant du thème AnkiForge.")
    parser.add_argument("--layout", type=str, default="ide", help="Identifiant du layout initial.")
    parser.add_argument("--preset", choices=sorted(PRESETS.keys()), default=None, help="Preset de résolution.")
    parser.add_argument("--width", type=int, default=1440, help="Largeur en pixels.")
    parser.add_argument("--height", type=int, default=900, help="Hauteur en pixels.")
    parser.add_argument("--verbose", action="store_true", help="Activer les logs détaillés.")

    args = parser.parse_args(argv)
    _configure_logging(args.verbose)

    all_scenarios = build_scenarios()
    selected = filter_scenarios(
        all_scenarios,
        tier=args.tier,
        views=args.views,
        only_ids=args.only_ids,
    )

    if args.list:
        logger.info("Catalogue filtré : %d scénarios (tier=%s)", len(selected), args.tier)
        for s in selected:
            logger.info("  [%s] %-44s (%s / %s) — %s", s.tier, s.id, s.folder, s.dataset, s.purpose)
        return 0

    width, height = PRESETS[args.preset] if args.preset else (args.width, args.height)
    output_dir = Path(args.output)

    results = execute_catalog(
        scenarios=selected,
        output_dir=output_dir,
        theme_id=args.theme,
        layout_id=args.layout,
        width=width,
        height=height,
        tier=args.tier,
        manifest_only=args.manifest_only,
    )
    ok_count = sum(1 for r in results if r.status == "ok")
    err_count = sum(1 for r in results if r.status == "error")
    logger.info(
        "Terminé : %d OK, %d erreurs, %d total -> %s",
        ok_count,
        err_count,
        len(results),
        output_dir.resolve(),
    )
    exit_code = 1 if err_count > 0 else 0
    if not args.manifest_only:
        logging.shutdown()
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(exit_code)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
