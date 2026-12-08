"""Mixin du domaine MCP : decks and hygiene."""

from __future__ import annotations

import logging

from ankidraft.services.ai.mcp_tools._dependencies import (
    Any,
    json,
)

logger = logging.getLogger(__name__)


class DecksAndHygieneMixin:
    """Regroupe les opérations MCP de ce domaine."""

    @staticmethod
    def propose_deck_rename(old_name: str, new_name: str, reason: str = "") -> str:
        """Garde-fou : Propose le renommage d'un paquet sous Two-Phase Commit."""
        from ankidraft.database.models import CardModel, DeckModel
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

        try:
            old = old_name.strip()
            new = new_name.strip()
            if not old or not new:
                return json.dumps(
                    {"status": "error", "message": "Les noms source et cible du paquet doivent être non vides."},
                    ensure_ascii=False,
                    indent=2,
                )
            if old == new:
                return json.dumps(
                    {"status": "error", "message": "Le nouveau nom est identique au nom actuel."},
                    ensure_ascii=False,
                    indent=2,
                )

            deck = DeckModel.get_or_none(DeckModel.name == old)
            if not deck:
                overlay = StagedPatchRegistry.get_active_overlay()
                if not (overlay and overlay.is_deck_available(old)):
                    return json.dumps(
                        {"status": "error", "message": f"Le paquet '{old}' n'existe pas en base."},
                        ensure_ascii=False,
                        indent=2,
                    )

            target_deck = DeckModel.get_or_none(DeckModel.name == new)
            if target_deck:
                return json.dumps(
                    {"status": "error", "message": f"Un paquet nommé '{new}' existe déjà."},
                    ensure_ascii=False,
                    indent=2,
                )

            cards_count = CardModel.select().where(CardModel.deck == deck).count() if deck else 0

            diff_payload = {
                "status": "staged_diff",
                "type": "deck_rename",
                "title": f"Renommage du paquet '{old}' → '{new}'",
                "explanation": reason or f"Renommage du paquet '{old}' vers '{new}'.",
                "old_name": old,
                "new_name": new,
                "deck_name": old,
                "cards_count": cards_count,
                "reason": reason,
            }

            patch = StagedPatchRegistry.create_patch(
                patch_type="deck_rename",
                target_id=deck.id if deck else 0,
                diff_payload=diff_payload,
            )

            return json.dumps(
                {
                    "status": "staged",
                    "patch_id": patch.patch_id,
                    "patch_type": "deck_rename",
                    "old_name": old,
                    "new_name": new,
                    "cards_count": cards_count,
                    "reason": reason,
                    "message": (f"Renommage du paquet '{old}' vers '{new}' enregistré sous le patch {patch.patch_id} (Two-Phase Commit). Validez dans le Garde-Fou ou via preview_and_apply_patch."),
                },
                ensure_ascii=False,
                indent=2,
            )
        except Exception as e:
            logger.error("Erreur propose_deck_rename : %s", e)
            return json.dumps({"status": "error", "message": f"Erreur lors de la préparation du renommage : {e}"}, ensure_ascii=False, indent=2)

    @staticmethod
    def propose_deck_deletion(deck_name: str, move_cards_to_deck: str = "", reason: str = "") -> str:
        """Garde-fou : Propose la suppression d'un paquet sous Two-Phase Commit avec réassignation optionnelle des cartes."""
        from ankidraft.database.models import CardModel, DeckModel
        from ankidraft.repositories.deck_repository import DeckRepository
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry
        from ankidraft.utils.hierarchy import descendants_prefix

        try:
            dk_clean = deck_name.strip()
            move_clean = move_cards_to_deck.strip()

            if not dk_clean:
                return json.dumps(
                    {"status": "error", "message": "Le nom du paquet à supprimer ne peut pas être vide."},
                    ensure_ascii=False,
                    indent=2,
                )

            deck = DeckModel.get_or_none(DeckModel.name == dk_clean)
            if not deck:
                return json.dumps(
                    {"status": "error", "message": f"Le paquet '{dk_clean}' n'existe pas en base."},
                    ensure_ascii=False,
                    indent=2,
                )

            if move_clean and (move_clean == dk_clean or move_clean.startswith(descendants_prefix(dk_clean))):
                return json.dumps(
                    {"status": "error", "message": "Le paquet de destination des cartes ne peut pas être le paquet supprimé ni un de ses sous-paquets."},
                    ensure_ascii=False,
                    indent=2,
                )

            repo = DeckRepository()
            descendant_ids = [d.id for d in repo.get_descendant_decks(deck.name)]
            cards_count = CardModel.select().where(CardModel.deck.in_(descendant_ids)).count()

            diff_payload = {
                "status": "staged_diff",
                "type": "deck_delete",
                "title": f"Suppression du paquet '{dk_clean}'",
                "explanation": reason or f"Demande de suppression du paquet '{dk_clean}' ({cards_count} carte(s) associées).",
                "deck_name": dk_clean,
                "deck": dk_clean,
                "move_cards_to_deck": move_clean,
                "cards_count": cards_count,
                "reason": reason,
            }

            patch = StagedPatchRegistry.create_patch(
                patch_type="deck_delete",
                target_id=deck.id,
                diff_payload=diff_payload,
            )

            return json.dumps(
                {
                    "status": "staged",
                    "patch_id": patch.patch_id,
                    "patch_type": "deck_delete",
                    "deck_name": dk_clean,
                    "move_cards_to_deck": move_clean,
                    "cards_count": cards_count,
                    "reason": reason,
                    "message": (f"Suppression du paquet '{dk_clean}' enregistrée sous le patch {patch.patch_id} (Two-Phase Commit). Validez dans le Garde-Fou ou via preview_and_apply_patch."),
                },
                ensure_ascii=False,
                indent=2,
            )
        except Exception as e:
            logger.error("Erreur propose_deck_deletion : %s", e)
            return json.dumps({"status": "error", "message": f"Erreur lors de la préparation de la suppression du paquet : {e}"}, ensure_ascii=False, indent=2)

    @staticmethod
    def sanitize_fields_html(
        note_ids: list[int] | str,
        strip_tags: list[str] | str = "",
        strip_all_html: bool = False,
        force_apply: bool = False,
        stage_threshold: int = 5,
    ) -> str:
        """Garde-fou : Nettoie le HTML inline des champs d'un lot de notes sous Two-Phase Commit systématique (StagedPatch bulk_html_sanitize)."""
        from ankidraft.services.cards.bulk_hygiene_service import BulkHygieneService, parse_id_list, parse_str_list

        n_ids = parse_id_list(note_ids)
        s_tags = parse_str_list(strip_tags) if strip_tags else None
        res = BulkHygieneService.sanitize_notes_html(
            note_ids=n_ids,
            strip_tags=s_tags,
            strip_all_html=strip_all_html,
            force_apply=force_apply,
            stage_threshold=stage_threshold,
        )
        return json.dumps(res, ensure_ascii=False, indent=2)

    @staticmethod
    def set_tags_bulk(
        note_ids: list[int] | str,
        tags: list[str] | str,
        mode: str = "add",
        allow_remove_provenance_tags: bool = False,
    ) -> str:
        """Pose, retire ou remplace des tags sur un lot de notes via l'écrivain canonique JSON."""
        from ankidraft.services.cards.bulk_hygiene_service import BulkHygieneService, parse_id_list

        n_ids = parse_id_list(note_ids)
        res = BulkHygieneService.set_tags_bulk(
            note_ids=n_ids,
            tags=tags,
            mode=mode,
            allow_remove_provenance_tags=allow_remove_provenance_tags,
        )
        return json.dumps(res, ensure_ascii=False, indent=2)

    @staticmethod
    def audit_tag_hygiene(
        note_ids: list[int] | str | None = None,
        deck_id: int | str | None = None,
        include_levenshtein: bool = True,
    ) -> str:
        """Analyse la collection pour détecter les grappes de tags proches ou sensibles à la casse."""
        from ankidraft.services.cards.bulk_hygiene_service import BulkHygieneService, parse_id_list

        d_id: int | None = None
        if deck_id is not None and str(deck_id).strip():
            try:
                d_id = int(str(deck_id).strip())
            except ValueError:
                d_id = None

        n_ids = parse_id_list(note_ids) if note_ids else None
        report = BulkHygieneService.analyze_tag_clusters(
            note_ids=n_ids,
            deck_id=d_id,
            include_levenshtein=include_levenshtein,
        )
        data = {
            "status": "success",
            "total_clusters": report.total_clusters_count,
            "total_notes_impacted": report.total_notes_impacted,
            "inspected_tags_count": report.inspected_tags_count,
            "inspected_notes_count": report.inspected_notes_count,
            "case_clusters": [
                {
                    "cluster_id": c.cluster_id,
                    "canonical_tag": c.canonical_tag,
                    "total_notes": c.total_notes_count,
                    "tags": [{"tag": t.tag, "count": t.count} for t in c.tags],
                }
                for c in report.case_clusters
            ],
            "levenshtein_clusters": [
                {
                    "cluster_id": c.cluster_id,
                    "canonical_tag": c.canonical_tag,
                    "total_notes": c.total_notes_count,
                    "tags": [{"tag": t.tag, "count": t.count} for t in c.tags],
                }
                for c in report.levenshtein_clusters
            ],
        }
        return json.dumps(data, ensure_ascii=False, indent=2)

    @staticmethod
    def merge_tag_clusters(
        merges: list[dict[str, Any]] | str,
        note_ids: list[int] | str | None = None,
        deck_id: int | str | None = None,
    ) -> str:
        """Applique des fusions de tags planifiées sur la collection."""
        from ankidraft.services.cards.bulk_hygiene_service import BulkHygieneService, TagMergePlan, parse_id_list

        plan_list: list[TagMergePlan] = []
        raw_merges = merges
        if isinstance(merges, str):
            try:
                raw_merges = json.loads(merges)
            except Exception:
                return json.dumps({"status": "error", "message": "Format JSON invalide pour merges"}, ensure_ascii=False)

        if isinstance(raw_merges, list):
            for item in raw_merges:
                if isinstance(item, dict):
                    tags = item.get("tags_to_merge", [])
                    target = item.get("target_tag", "")
                    if tags and target:
                        plan_list.append(TagMergePlan(tags_to_merge=tags, target_tag=target))

        if not plan_list:
            return json.dumps({"status": "error", "message": "Aucun plan de fusion valide fourni"}, ensure_ascii=False)

        d_id: int | None = None
        if deck_id is not None and str(deck_id).strip():
            try:
                d_id = int(str(deck_id).strip())
            except ValueError:
                d_id = None

        n_ids = parse_id_list(note_ids) if note_ids else None
        res = BulkHygieneService.apply_tag_merges(
            merges=plan_list,
            note_ids=n_ids,
            deck_id=d_id,
        )
        return json.dumps(
            {
                "status": "success" if res.success else "error",
                "merged_clusters_count": res.merged_clusters_count,
                "modified_notes_count": res.modified_notes_count,
                "modified_note_ids": res.modified_note_ids,
                "error_message": res.error_message,
            },
            ensure_ascii=False,
            indent=2,
        )

    @staticmethod
    def move_cards_to_deck(
        card_ids: list[int] | str,
        deck: str,
    ) -> str:
        """Déplace un lot de cartes physiques vers un paquet ou sous-paquet hiérarchique ('Parent::Enfant')."""
        from ankidraft.services.cards.bulk_hygiene_service import BulkHygieneService, parse_id_list

        c_ids = parse_id_list(card_ids)
        res = BulkHygieneService.move_cards_to_deck(card_ids=c_ids, deck=deck)
        return json.dumps(res, ensure_ascii=False, indent=2)

    @staticmethod
    def list_empty_cards(
        deck_name: str = "",
        limit: int = 100,
        offset: int = 0,
    ) -> str:
        """Détecte les cartes physiques dont le recto (question) est vide après substitution du gabarit."""
        from ankidraft.services.cards.bulk_hygiene_service import BulkHygieneService

        res = BulkHygieneService.list_empty_cards(deck_name=deck_name, limit=limit, offset=offset)
        return json.dumps(res, ensure_ascii=False, indent=2)

    @staticmethod
    def delete_empty_cards(
        card_ids: list[int] | str = "",
        deck_name: str = "",
        confirm: bool = False,
    ) -> str:
        """Garde-fou : Propose la suppression des cartes à front vide sous Two-Phase Commit (patch_type='empty_cards_delete')."""
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry
        from ankidraft.services.cards.bulk_hygiene_service import BulkHygieneService, parse_id_list

        if card_ids:
            c_ids = parse_id_list(card_ids)
            target_ids = list(c_ids)
        else:
            list_res = BulkHygieneService.list_empty_cards(deck_name=deck_name, limit=10000, offset=0)
            if list_res.get("status") == "error":
                return json.dumps(list_res, ensure_ascii=False, indent=2)
            empty_list = list_res.get("empty_cards", [])
            target_ids = [c["card_id"] for c in empty_list if isinstance(c, dict) and "card_id" in c]

        if not target_ids:
            return json.dumps(
                {
                    "status": "no_op",
                    "deleted_count": 0,
                    "card_ids": [],
                    "message": "Aucune carte vide trouvée à supprimer.",
                },
                ensure_ascii=False,
                indent=2,
            )

        patch = StagedPatchRegistry.create_patch(
            patch_type="empty_cards_delete",
            target_id=0,
            diff_payload={
                "type": "empty_cards_delete",
                "card_ids": target_ids,
                "deck_name": deck_name,
                "empty_cards_count": len(target_ids),
                "title": f"Suppression de {len(target_ids)} carte(s) vide(s)",
                "explanation": f"Suppression sécurisée de {len(target_ids)} carte(s) dont le recto est vide.",
            },
        )

        return json.dumps(
            {
                "status": "staged",
                "patch_id": patch.patch_id,
                "patch_type": "empty_cards_delete",
                "empty_cards_count": len(target_ids),
                "card_ids": target_ids,
                "message": (f"Suppression de {len(target_ids)} carte(s) vide(s) préparée sous le patch {patch.patch_id} (Two-Phase Commit). Validez dans le Garde-Fou ou via preview_and_apply_patch."),
            },
            ensure_ascii=False,
            indent=2,
        )
