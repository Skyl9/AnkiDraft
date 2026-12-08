"""Mixin du domaine MCP : albums."""

from __future__ import annotations

import logging

from ankidraft.services.ai.mcp_tools._dependencies import (
    Any,
    DocumentModel,
    DocumentPageModel,
    FolderModel,
    _notify_mcp_mutation,
    fn,
    json,
)

logger = logging.getLogger(__name__)


class AlbumsMixin:
    """Regroupe les opérations MCP de ce domaine."""

    @staticmethod
    def list_albums(limit: int = 50, offset: int = 0, folder_name: str = "") -> str:
        """Liste les albums d'images et livres scannés enregistrés dans la collection (titre, nombre de planches, dossier, répartition des statuts d'analyse)."""
        try:
            eff_limit = max(1, min(int(limit), 200))
            eff_offset = max(0, int(offset))

            query = DocumentModel.select().where(DocumentModel.file_type == "album")
            if folder_name and folder_name.strip():
                clean_folder = folder_name.strip()
                query = query.join(FolderModel, on=(DocumentModel.folder == FolderModel.id)).where(FolderModel.name == clean_folder)

            total_count = query.count()
            if total_count == 0:
                msg = f"Aucun album trouvé dans le dossier '{folder_name}'." if folder_name else "Aucun album d'images trouvé dans la collection."
                return msg

            albums = list(query.order_by(DocumentModel.id.desc()).offset(eff_offset).limit(eff_limit))

            res_list: list[dict[str, Any]] = []
            for doc in albums:
                status_query = (
                    DocumentPageModel.select(DocumentPageModel.status, fn.COUNT(DocumentPageModel.id).alias("cnt")).where(DocumentPageModel.document == doc).group_by(DocumentPageModel.status)
                )
                status_counts = {str(row.status): int(getattr(row, "cnt", 0)) for row in status_query}
                plates_count = sum(status_counts.values())

                folder_title = doc.folder.name if doc.folder else None
                created_str = doc.created_at.isoformat() if doc.created_at else None

                res_list.append(
                    {
                        "id": doc.id,
                        "title": doc.title,
                        "total_pages": doc.total_pages or plates_count,
                        "folder": folder_title,
                        "created_at": created_str,
                        "plates_count": plates_count,
                        "status_counts": status_counts,
                    }
                )

            start_num = eff_offset + 1 if res_list else 0
            end_num = min(eff_offset + len(res_list), total_count)
            header = f"📚 {total_count} album(s) trouvé(s) (Affichage {start_num}-{end_num}, limit={eff_limit}, offset={eff_offset}) :"
            output = header + "\n" + json.dumps(res_list, ensure_ascii=False, indent=2)
            if end_num < total_count:
                output += f"\n... ({total_count - end_num} autres albums disponibles. Spécifie offset={end_num} pour la suite)"
            return output
        except Exception as e:
            logger.error("Erreur list_albums : %s", e)
            return f"Erreur lors du listage des albums : {e}"

    @staticmethod
    def get_album_plates(
        album_id: int = 0,
        album_title: str = "",
        limit: int = 50,
        offset: int = 0,
        include_ocr_text: bool = True,
    ) -> str:
        """Consulte la liste ordonnée des planches / pages d'un album avec leurs métadonnées (numéro, rotation, recadrage, statut, texte OCR ou extrait, fichier média)."""
        try:
            eff_limit = max(1, min(int(limit), 200))
            eff_offset = max(0, int(offset))

            doc: DocumentModel | None = None
            if album_id and int(album_id) > 0:
                doc = DocumentModel.get_or_none(DocumentModel.id == int(album_id))
            elif album_title and album_title.strip():
                doc = DocumentModel.get_or_none(DocumentModel.title == album_title.strip())

            if not doc:
                id_or_title = f"l'id {album_id}" if album_id else f"le titre '{album_title}'"
                return f"Erreur : Aucun album trouvé avec {id_or_title}."

            page_query = DocumentPageModel.select().where(DocumentPageModel.document == doc).order_by(DocumentPageModel.page_number.asc())
            total_plates = page_query.count()

            plates = list(page_query.offset(eff_offset).limit(eff_limit))
            if not plates:
                if total_plates == 0:
                    return f"L'album #{doc.id} '{doc.title}' ne contient aucune planche."
                return f"Aucune planche trouvée pour cet intervalle (offset={eff_offset}, total={total_plates})."

            plates_data: list[dict[str, Any]] = []
            for p in plates:
                crop_box_val = None
                if p.crop_data:
                    try:
                        crop_box_val = json.loads(p.crop_data)
                    except Exception:
                        crop_box_val = p.crop_data

                boxes_val: list[Any] = []
                if p.bounding_boxes:
                    try:
                        parsed_b = json.loads(p.bounding_boxes)
                        boxes_val = parsed_b if isinstance(parsed_b, list) else []
                    except Exception:
                        boxes_val = []

                has_ocr = bool(p.ocr_text and p.ocr_text.strip())

                plate_media = p.media
                plate_dict: dict[str, Any] = {
                    "page_id": p.id,
                    "page_number": p.page_number,
                    "rotation": p.rotation,
                    "status": p.status,
                    "crop_box": crop_box_val,
                    "media_filename": plate_media.filename if plate_media else None,
                    "media_id": plate_media.id if plate_media else None,
                    "bounding_boxes_count": len(boxes_val),
                    "has_ocr": has_ocr,
                }
                if include_ocr_text:
                    plate_dict["ocr_text"] = p.ocr_text or ""

                plates_data.append(plate_dict)

            start_num = eff_offset + 1 if plates_data else 0
            end_num = min(eff_offset + len(plates_data), total_plates)
            header = f"🖼️ Album #{doc.id} '{doc.title}' — {total_plates} planche(s) au total (Affichage {start_num}-{end_num}, limit={eff_limit}, offset={eff_offset}) :"
            output = header + "\n" + json.dumps(plates_data, ensure_ascii=False, indent=2)
            if end_num < total_plates:
                output += f"\n... ({total_plates - end_num} autres planches disponibles. Spécifie offset={end_num} pour la suite)"
            return output
        except Exception as e:
            logger.error("Erreur get_album_plates : %s", e)
            return f"Erreur lors de la récupération des planches de l'album : {e}"

    @staticmethod
    def correct_plate_ocr(
        plate_id: int,
        corrected_text: str,
    ) -> str:
        """Corrige la couche textuelle OCR d'une planche d'album visuel sans altérer le fichier image sous-jacent."""
        try:
            plate = DocumentPageModel.get_or_none(DocumentPageModel.id == int(plate_id))
            if not plate:
                return json.dumps(
                    {"status": "error", "message": f"Planche #{plate_id} introuvable."},
                    ensure_ascii=False,
                )

            plate.ocr_text = corrected_text
            plate.save()

            _notify_mcp_mutation(
                {
                    "type": "plate_ocr_update",
                    "mutation_type": "document_update",
                    "plate_id": plate.id,
                    "page_number": plate.page_number,
                    "document_id": plate.document_id,
                }
            )

            return json.dumps(
                {
                    "status": "success",
                    "plate_id": plate.id,
                    "page_number": plate.page_number,
                    "document_id": plate.document_id,
                    "ocr_text_length": len(corrected_text),
                },
                ensure_ascii=False,
            )
        except Exception as e:
            logger.exception("Erreur correct_plate_ocr : %s", e)
            return json.dumps(
                {"status": "error", "message": f"Erreur lors de la correction de l'OCR : {e}"},
                ensure_ascii=False,
            )

    @staticmethod
    def get_album_ocr_context(
        document_id: int,
        page_ids: list[int] | None = None,
        confirm_vision: bool = False,
    ) -> str:
        """Expose le contexte OCR par planche d'un album pour transcription par un agent externe.

        Garde-fou Vision : l'outil est rejeté si ``confirm_vision`` est faux, car l'agent
        externe doit déclarer explicitement disposer d'une capacité VLM/Vision avant de
        transcrire les planches. Le document cible doit impérativement être de type ``album``.
        """
        try:
            if not confirm_vision:
                return json.dumps(
                    {
                        "status": "error",
                        "message": "Garde-fou Vision : l'agent externe doit déclarer explicitement disposer d'une capacité Vision (confirm_vision=True) avant de transcrire les planches d'album.",
                    },
                    ensure_ascii=False,
                )

            doc: DocumentModel | None = DocumentModel.get_or_none((DocumentModel.id == int(document_id)) & (DocumentModel.file_type == "album"))
            if not doc:
                return json.dumps(
                    {
                        "status": "error",
                        "message": f"Album #{document_id} introuvable ou le document n'est pas de type album.",
                    },
                    ensure_ascii=False,
                )

            page_query = DocumentPageModel.select().where(DocumentPageModel.document == doc).order_by(DocumentPageModel.page_number.asc())
            if page_ids:
                valid_ids = [int(pid) for pid in page_ids if pid]
                if valid_ids:
                    page_query = page_query.where(DocumentPageModel.id.in_(valid_ids))

            plates = list(page_query)
            plates_context: list[dict[str, Any]] = []
            for p in plates:
                plate_media = p.media
                has_ocr = bool(p.ocr_text and p.ocr_text.strip())
                plates_context.append(
                    {
                        "page_id": p.id,
                        "page_number": p.page_number,
                        "rotation": p.rotation,
                        "status": p.status,
                        "media_filename": plate_media.filename if plate_media else None,
                        "media_id": plate_media.id if plate_media else None,
                        "has_ocr": has_ocr,
                        "ocr_text": p.ocr_text or "",
                        "besoin_transcription": not has_ocr,
                    }
                )

            return json.dumps(
                {
                    "status": "success",
                    "document_id": doc.id,
                    "title": doc.title,
                    "total_plates": len(plates_context),
                    "plates": plates_context,
                },
                ensure_ascii=False,
                indent=2,
            )
        except Exception as e:
            logger.exception("Erreur get_album_ocr_context : %s", e)
            return json.dumps(
                {"status": "error", "message": f"Erreur lors de la récupération du contexte OCR de l'album : {e}"},
                ensure_ascii=False,
            )

    @staticmethod
    def set_album_page_ocr(
        page_id: int,
        corrected_text: str,
        agent_external: bool = False,
    ) -> str:
        """Enregistre le texte transcrit d'une planche d'album et émet une mutation MCP tracée."""
        try:
            plate: DocumentPageModel | None = DocumentPageModel.get_or_none(DocumentPageModel.id == int(page_id))
            if not plate:
                return json.dumps(
                    {"status": "error", "message": f"Planche #{page_id} introuvable."},
                    ensure_ascii=False,
                )

            previous_text = plate.ocr_text or ""
            plate.ocr_text = corrected_text
            plate.save()

            _notify_mcp_mutation(
                {
                    "type": "plate_ocr_update",
                    "mutation_type": "document_update",
                    "page_id": plate.id,
                    "page_number": plate.page_number,
                    "document_id": plate.document_id,
                    "agent_external": agent_external,
                    "previous_ocr_text_length": len(previous_text),
                    "new_ocr_text_length": len(corrected_text),
                }
            )

            return json.dumps(
                {
                    "status": "success",
                    "page_id": plate.id,
                    "page_number": plate.page_number,
                    "document_id": plate.document_id,
                    "ocr_text_length": len(corrected_text),
                    "agent_external": agent_external,
                },
                ensure_ascii=False,
            )
        except Exception as e:
            logger.exception("Erreur set_album_page_ocr : %s", e)
            return json.dumps(
                {"status": "error", "message": f"Erreur lors de l'enregistrement de l'OCR de planche : {e}"},
                ensure_ascii=False,
            )
