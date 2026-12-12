"""Façade historique du registre canonique des outils MCP."""

from __future__ import annotations

from ankidraft.services.ai.mcp_tools.agents_and_artifacts import AgentsAndArtifactsMixin
from ankidraft.services.ai.mcp_tools.albums import AlbumsMixin
from ankidraft.services.ai.mcp_tools.audio_tts import AudioTtsMixin
from ankidraft.services.ai.mcp_tools.cards_audit import CardsAuditMixin
from ankidraft.services.ai.mcp_tools.cards_creation import CardsCreationMixin
from ankidraft.services.ai.mcp_tools.cards_proposals import CardsProposalsMixin
from ankidraft.services.ai.mcp_tools.cards_query import CardsQueryMixin
from ankidraft.services.ai.mcp_tools.common import _protect_latex_blocks, _restore_latex_blocks, _wrap_tool_observation, resolve_active_profile, resolve_artifacts_dir, robust_json_loads
from ankidraft.services.ai.mcp_tools.database_sql import DatabaseSqlMixin
from ankidraft.services.ai.mcp_tools.decks_and_hygiene import DecksAndHygieneMixin
from ankidraft.services.ai.mcp_tools.documents_ingestion import DocumentsIngestionMixin
from ankidraft.services.ai.mcp_tools.documents_pdf import DocumentsPdfMixin
from ankidraft.services.ai.mcp_tools.documents_rag import DocumentsRagMixin
from ankidraft.services.ai.mcp_tools.note_type_migration import NoteTypeMigrationMixin
from ankidraft.services.ai.mcp_tools.note_types import NoteTypesMixin
from ankidraft.services.ai.mcp_tools.pipelines import PipelinesMixin
from ankidraft.services.ai.mcp_tools.schemas import DEFAULT_CONSULTANT_TOOLS, MCP_TOOLS, TOOL_MAP
from ankidraft.services.ai.mcp_tools.staged_patches import StagedPatchesMixin
from ankidraft.services.ai.mcp_tools.system_and_workspace import SystemAndWorkspaceMixin
from ankidraft.utils.paths import get_active_profile, get_artifacts_dir


class MCPToolRegistry(
    CardsAuditMixin,
    CardsQueryMixin,
    CardsProposalsMixin,
    CardsCreationMixin,
    DecksAndHygieneMixin,
    StagedPatchesMixin,
    NoteTypesMixin,
    NoteTypeMigrationMixin,
    DatabaseSqlMixin,
    DocumentsRagMixin,
    DocumentsPdfMixin,
    DocumentsIngestionMixin,
    AlbumsMixin,
    AudioTtsMixin,
    PipelinesMixin,
    AgentsAndArtifactsMixin,
    SystemAndWorkspaceMixin,
):
    """Exécuteur d’outils in-process sécurisé pour le Consultant IA."""

    pass


ConsultantToolRegistry = MCPToolRegistry

__all__ = [
    "MCPToolRegistry",
    "ConsultantToolRegistry",
    "MCP_TOOLS",
    "DEFAULT_CONSULTANT_TOOLS",
    "TOOL_MAP",
    "robust_json_loads",
    "_wrap_tool_observation",
    "_protect_latex_blocks",
    "_restore_latex_blocks",
    "resolve_active_profile",
    "resolve_artifacts_dir",
    "get_active_profile",
    "get_artifacts_dir",
]
