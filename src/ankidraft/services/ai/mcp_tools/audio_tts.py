"""Mixin du domaine MCP : audio tts."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from ankidraft.services.ai.mcp_tools._dependencies import (
    Any,
    MediaModel,
    NoteModel,
    NoteVersionModel,
    db,
    hashlib,
    json,
)

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from ankidraft.services.cards.tts_service import TTSService


class _BatchAudioPreparation(NamedTuple):
    active_version: NoteVersionModel | None
    content: dict[str, Any] | None
    clean_text: str | None
    error_message: str | None


def _prepare_batch_audio_note(
    note_id: int,
    source_field: str,
    target_field: str,
    tts: TTSService,
) -> _BatchAudioPreparation:
    note = NoteModel.get_or_none(NoteModel.id == note_id)
    if note is None:
        return _BatchAudioPreparation(None, None, None, f"La note #{note_id} est introuvable en base.")

    active_version = note.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
    if active_version is None or not active_version.content:
        return _BatchAudioPreparation(None, None, None, f"La note #{note_id} n'a pas de version active avec du contenu.")

    try:
        parsed_content = json.loads(active_version.content)
    except Exception:
        parsed_content = {}
    content = parsed_content if isinstance(parsed_content, dict) else {}

    if source_field not in content:
        return _BatchAudioPreparation(None, None, None, f"Le champ source '{source_field}' est introuvable sur la note #{note_id}.")
    if target_field not in content:
        return _BatchAudioPreparation(None, None, None, f"Le champ cible '{target_field}' est introuvable sur la note #{note_id}.")

    raw_text = str(content.get(source_field, ""))
    clean_text = tts.normalizer.clean_for_tts(raw_text, strip_cloze=True)
    if not clean_text:
        return _BatchAudioPreparation(
            None,
            None,
            None,
            f"Le texte du champ '{source_field}' est vide après nettoyage sur la note #{note_id}.",
        )

    return _BatchAudioPreparation(active_version, content, clean_text, None)


def _ensure_audio_media(audio_path: Path) -> MediaModel:
    media = MediaModel.get_or_none(MediaModel.filename == audio_path.name)
    if media is not None:
        return media

    import mimetypes

    mime_type, _ = mimetypes.guess_type(str(audio_path))
    return MediaModel.create(
        filename=audio_path.name,
        original_name=audio_path.name,
        checksum=hashlib.md5(audio_path.read_bytes(), usedforsecurity=False).hexdigest(),
        mime_type=mime_type or "audio/mpeg",
    )


def _generate_batch_audio_for_note(
    note_id: int,
    source_field: str,
    target_field: str,
    target_lang: str | None,
    tts: TTSService,
) -> dict[str, Any]:
    try:
        prepared = _prepare_batch_audio_note(note_id, source_field, target_field, tts)
        if prepared.error_message is not None:
            return {"note_id": note_id, "status": "error", "message": prepared.error_message}

        active_version = prepared.active_version
        content = prepared.content
        clean_text = prepared.clean_text
        if active_version is None or content is None or clean_text is None:
            return {"note_id": note_id, "status": "error", "message": "Données audio préparées incomplètes."}

        audio_tag, audio_path, used_engine, used_voice, fallback_used = tts.synthesize_detailed(
            clean_text,
            target_lang=target_lang,
        )
        media = _ensure_audio_media(audio_path)
        content[target_field] = audio_tag
        with db.atomic():
            active_version.content = json.dumps(content, ensure_ascii=False)
            active_version.save()
        return {
            "note_id": note_id,
            "status": "success",
            "audio_tag": audio_tag,
            "audio_file": audio_path.name,
            "media_id": media.id,
            "engine": used_engine,
            "voice": used_voice,
            "fallback_used": fallback_used,
        }
    except RuntimeError as error:
        logger.error("Erreur generate_cards_batch_audio (TTS) note #%s : %s", note_id, error)
        return {"note_id": note_id, "status": "error", "message": f"Échec de la synthèse TTS : {error}"}
    except Exception as error:
        logger.exception("Erreur generate_cards_batch_audio note #%s : %s", note_id, error)
        return {"note_id": note_id, "status": "error", "message": f"Erreur lors de la génération audio : {error}"}


class AudioTtsMixin:
    """Regroupe les opérations MCP de ce domaine."""

    @staticmethod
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
        - Met à jour le champ ``target_field`` avec [sound:audio_xxx.mp3].
        """
        from ankidraft.services.cards.tts_service import TTSService

        try:
            note = NoteModel.get_or_none(NoteModel.id == note_id)
            if not note:
                return json.dumps(
                    {"status": "error", "message": f"La note #{note_id} est introuvable en base."},
                    ensure_ascii=False,
                )

            active_v = note.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
            if not active_v or not active_v.content:
                return json.dumps(
                    {"status": "error", "message": f"La note #{note_id} n'a pas de version active avec du contenu."},
                    ensure_ascii=False,
                )

            try:
                content = json.loads(active_v.content)
            except Exception:
                content = {}

            if not isinstance(content, dict):
                content = {}

            if source_field not in content:
                return json.dumps(
                    {
                        "status": "error",
                        "message": f"Le champ source '{source_field}' est introuvable sur la note #{note_id}.",
                    },
                    ensure_ascii=False,
                )

            if target_field not in content:
                return json.dumps(
                    {
                        "status": "error",
                        "message": f"Le champ cible '{target_field}' est introuvable sur la note #{note_id}.",
                    },
                    ensure_ascii=False,
                )

            raw_text = str(content.get(source_field, ""))
            clean_text = TTSService().normalizer.clean_for_tts(raw_text, strip_cloze=True)
            if not clean_text:
                return json.dumps(
                    {
                        "status": "error",
                        "message": f"Le texte du champ '{source_field}' est vide après nettoyage (balises HTML, cloze, maths retirées).",
                    },
                    ensure_ascii=False,
                )

            tts = TTSService()
            audio_tag, audio_path = tts.synthesize(
                clean_text,
                engine=engine,
                voice=voice,
            )

            # TTSService a déjà écrit le fichier sur disque et créé l'entrée MediaModel.
            # On récupère (ou crée) le MediaModel correspondant au fichier généré.
            media = MediaModel.get_or_none(MediaModel.filename == audio_path.name)
            if media is None:
                import mimetypes

                mime_type, _ = mimetypes.guess_type(str(audio_path))
                mime_type = mime_type or "audio/mpeg"
                media = MediaModel.create(
                    filename=audio_path.name,
                    original_name=audio_path.name,
                    checksum=hashlib.md5(audio_path.read_bytes(), usedforsecurity=False).hexdigest(),
                    mime_type=mime_type,
                )

            # Mise à jour du champ cible dans la version active
            content[target_field] = audio_tag
            with db.atomic():
                active_v.content = json.dumps(content, ensure_ascii=False)
                active_v.save()

            return json.dumps(
                {
                    "status": "success",
                    "note_id": note_id,
                    "source_field": source_field,
                    "target_field": target_field,
                    "audio_tag": audio_tag,
                    "audio_file": audio_path.name,
                    "media_id": media.id,
                    "message": (f"Audio généré pour la note #{note_id} : champ '{target_field}' mis à jour avec {audio_tag}."),
                },
                ensure_ascii=False,
            )
        except RuntimeError as e:
            logger.error("Erreur generate_card_audio (TTS) : %s", e)
            return json.dumps(
                {"status": "error", "message": f"Échec de la synthèse TTS : {e}"},
                ensure_ascii=False,
            )
        except Exception as e:
            logger.exception("Erreur generate_card_audio : %s", e)
            return json.dumps(
                {"status": "error", "message": f"Erreur lors de la génération audio : {e}"},
                ensure_ascii=False,
            )

    @staticmethod
    def generate_cards_batch_audio(
        note_ids: list[int],
        source_field: str = "Japonais",
        target_field: str = "Audio",
        target_lang: str | None = None,
    ) -> str:
        """Génère l'audio pour un lot de notes et met à jour le champ cible de chaque note.

        Retourne un rapport détaillé avec succès et échecs par note.
        """
        from ankidraft.services.cards.tts_service import TTSService

        try:
            if not note_ids or not isinstance(note_ids, list) or len(note_ids) == 0:
                return json.dumps(
                    {
                        "status": "error",
                        "message": "note_ids doit être une liste non vide d'identifiants de notes.",
                    },
                    ensure_ascii=False,
                )

            tts = TTSService()
            results: list[dict[str, Any]] = []

            for nid in note_ids:
                results.append(_generate_batch_audio_for_note(nid, source_field, target_field, target_lang, tts))

            total_success = sum(1 for result in results if result["status"] == "success")
            total_failed = len(results) - total_success
            overall_status = "success" if total_failed == 0 else "partial"
            note_ids_without_audio = [result["note_id"] for result in results if result["status"] != "success"]
            return json.dumps(
                {
                    "status": overall_status,
                    "total_requested": len(note_ids),
                    "total_success": total_success,
                    "total_failed": total_failed,
                    "results": results,
                    "note_ids_without_audio": note_ids_without_audio,
                    "message": (f"Lot traité : {total_success}/{len(note_ids)} note(s) avec succès, {total_failed} échec(s)."),
                },
                ensure_ascii=False,
            )
        except Exception as e:
            logger.exception("Erreur generate_cards_batch_audio : %s", e)
            return json.dumps(
                {"status": "error", "message": f"Erreur lors de la génération audio par lot : {e}"},
                ensure_ascii=False,
            )
