"""Wrappers FastMCP du domaine albums and audio."""

import logging

from mcp.server.mcpserver import MCPServer

from ankidraft.services.ai.mcp_tool_registry import MCPToolRegistry
from ankidraft.utils.jinja_sandbox import create_prompt_environment

logger = logging.getLogger(__name__)
_PROMPT_ENV = create_prompt_environment()


def list_albums(limit: int = 50, offset: int = 0, folder_name: str = "") -> str:
    """Liste les albums d'images et livres scannés enregistrés dans la collection (titre, nombre de planches, dossier, statut d'analyse)."""
    return MCPToolRegistry.list_albums(limit=limit, offset=offset, folder_name=folder_name)


def get_album_plates(
    album_id: int = 0,
    album_title: str = "",
    limit: int = 50,
    offset: int = 0,
    include_ocr_text: bool = True,
) -> str:
    """Consulte la liste ordonnée des planches / pages d'un album avec leurs métadonnées (numéro, rotation, recadrage, statut, texte OCR, fichier média)."""
    return MCPToolRegistry.get_album_plates(
        album_id=album_id,
        album_title=album_title,
        limit=limit,
        offset=offset,
        include_ocr_text=include_ocr_text,
    )


def correct_plate_ocr(
    plate_id: int,
    corrected_text: str,
) -> str:
    """Corrige la couche textuelle OCR d'une planche d'album visuel sans altérer le fichier image sous-jacent."""
    return MCPToolRegistry.correct_plate_ocr(
        plate_id=plate_id,
        corrected_text=corrected_text,
    )


def get_album_ocr_context(
    document_id: int,
    page_ids: list[int] | None = None,
    confirm_vision: bool = False,
) -> str:
    """Expose le contexte OCR par planche d'un album pour transcription par un agent externe.

    Garde-fou Vision : l'outil est rejeté si confirm_vision est faux, car l'agent
    externe doit déclarer explicitement disposer d'une capacité VLM/Vision.
    Le document cible doit impérativement être de type album.
    """
    return MCPToolRegistry.get_album_ocr_context(
        document_id=document_id,
        page_ids=page_ids,
        confirm_vision=confirm_vision,
    )


def set_album_page_ocr(
    page_id: int,
    corrected_text: str,
    agent_external: bool = False,
) -> str:
    """Enregistre le texte transcrit d'une planche d'album et émet une mutation MCP tracée."""
    return MCPToolRegistry.set_album_page_ocr(
        page_id=page_id,
        corrected_text=corrected_text,
        agent_external=agent_external,
    )


def generate_card_audio(
    note_id: int,
    source_field: str = "Japonais",
    target_field: str = "Audio",
    voice: str | None = None,
    engine: str | None = None,
) -> str:
    """Génère la prononciation audio du texte d'un champ et l'injecte dans la note.

    - Extrait le texte épuré du champ ``source_field``.
    - Invoque le fournisseur TTS configuré (ou spécifié).
    - Sauvegarde le MP3 dans le dossier média du profil actif.
    - Enregistre le média dans MediaModel.
    - Propose ou applique la mise à jour du champ ``target_field`` avec [sound:audio_xxx.mp3].
    """
    return MCPToolRegistry.generate_card_audio(
        note_id=note_id,
        source_field=source_field,
        target_field=target_field,
        voice=voice,
        engine=engine,
    )


def generate_cards_batch_audio(
    note_ids: list[int],
    source_field: str = "Japonais",
    target_field: str = "Audio",
    target_lang: str | None = None,
) -> str:
    """Génère l'audio du lot dans la langue demandée et expose le moteur réel par note.

    Le rapport identifie aussi les notes restées sans audio.
    """
    return MCPToolRegistry.generate_cards_batch_audio(
        note_ids=note_ids,
        source_field=source_field,
        target_field=target_field,
        target_lang=target_lang,
    )


ALBUMS_AND_AUDIO_ENDPOINTS_TOOL_NAMES = (
    "list_albums",
    "get_album_plates",
    "correct_plate_ocr",
    "get_album_ocr_context",
    "set_album_page_ocr",
    "generate_card_audio",
    "generate_cards_batch_audio",
)
ALBUMS_AND_AUDIO_ENDPOINTS = {name: globals()[name] for name in ALBUMS_AND_AUDIO_ENDPOINTS_TOOL_NAMES}


def register_albums_and_audio_endpoints(server: MCPServer) -> None:
    """Enregistre les endpoints du domaine de façon idempotente."""
    existing_tools = {tool.name for tool in server._tool_manager.list_tools()}
    for name in ALBUMS_AND_AUDIO_ENDPOINTS_TOOL_NAMES:
        if name not in existing_tools:
            server.add_tool(ALBUMS_AND_AUDIO_ENDPOINTS[name])
