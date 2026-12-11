"""Dépendances partagées des mixins MCP, sans import vers les façades."""

from __future__ import annotations

import datetime
import hashlib
import json
import logging
import math
import re
import sqlite3
import threading
import unicodedata
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from itertools import combinations, islice
from operator import itemgetter
from pathlib import Path
from typing import Any, Literal

from peewee import JOIN, ColumnBase, ModelSelect, PeeweeException, fn

from ankidraft.database.base import db
from ankidraft.database.models import (
    AuditRecordModel,
    CardModel,
    DeckModel,
    DocumentChunkModel,
    DocumentModel,
    DocumentPageModel,
    FolderModel,
    LLMConfigModel,
    MediaModel,
    NoteModel,
    NoteTypeModel,
    NoteVersionModel,
    PersonaModel,
    PipelineModel,
    PipelineRunModel,
    PipelineStepModel,
)
from ankidraft.repositories.document_repository import DocumentRepository
from ankidraft.services.ai.linter import WozniakLinterEngine, _extract_schema_fields, resolve_audit_front
from ankidraft.services.ai.mcp_events import _notify_mcp_mutation
from ankidraft.services.ai.mcp_tools.common import (
    _protect_latex_blocks,
    _restore_latex_blocks,
    _wrap_tool_observation,
    resolve_active_profile,
    resolve_artifacts_dir,
    robust_json_loads,
)
from ankidraft.services.ai.state import PipelineRunState
from ankidraft.services.tools.tool_service import ToolService
from ankidraft.utils.c_bridge import get_similarity
from ankidraft.utils.paths import get_active_profile, get_artifacts_dir
from ankidraft.utils.tags import parse_note_tags, split_tag_tokens

logger = logging.getLogger(__name__)

__all__ = [
    "Any",
    "AuditRecordModel",
    "Callable",
    "CardModel",
    "ColumnBase",
    "Counter",
    "DeckModel",
    "DocumentModel",
    "DocumentChunkModel",
    "DocumentPageModel",
    "DocumentRepository",
    "FolderModel",
    "Iterator",
    "JOIN",
    "LLMConfigModel",
    "Literal",
    "MediaModel",
    "ModelSelect",
    "NoteModel",
    "NoteTypeModel",
    "NoteVersionModel",
    "Path",
    "PeeweeException",
    "PersonaModel",
    "PipelineModel",
    "PipelineRunModel",
    "PipelineRunState",
    "PipelineStepModel",
    "ToolService",
    "WozniakLinterEngine",
    "_extract_schema_fields",
    "_notify_mcp_mutation",
    "_protect_latex_blocks",
    "_restore_latex_blocks",
    "_wrap_tool_observation",
    "combinations",
    "datetime",
    "db",
    "fn",
    "get_active_profile",
    "get_artifacts_dir",
    "get_similarity",
    "hashlib",
    "islice",
    "itemgetter",
    "json",
    "logging",
    "math",
    "parse_note_tags",
    "re",
    "resolve_active_profile",
    "resolve_artifacts_dir",
    "resolve_audit_front",
    "robust_json_loads",
    "split_tag_tokens",
    "sqlite3",
    "threading",
    "unicodedata",
    "uuid",
]
