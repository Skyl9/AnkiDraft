"""Mixin du domaine MCP : cards query."""

from __future__ import annotations

import logging

from ankidraft.services.ai.mcp_tools._dependencies import (
    Any,
    CardModel,
    DeckModel,
    DocumentModel,
    NoteModel,
    NoteVersionModel,
    _notify_mcp_mutation,
    db,
    fn,
    json,
    robust_json_loads,
)
from ankidraft.services.ai.mcp_tools.cards_audit import _audit_deck_scope

logger = logging.getLogger(__name__)


class CardsQueryMixin:
    """Regroupe les opérations MCP de ce domaine."""

    @staticmethod
    def find_cards_by_content(query: str, deck_name: str = "", limit: int = 10, offset: int = 0) -> str:
        """Recherche des cartes par mot-clé avec pagination (limit, offset) dans leur question/réponse."""
        try:
            eff_limit = max(1, min(limit, 50))
            eff_offset = max(0, offset)

            q_db = NoteModel.select().join(CardModel).distinct()
            if deck_name:
                deck = DeckModel.get_or_none(DeckModel.name == deck_name.strip())
                if deck:
                    q_db = q_db.where(CardModel.deck == deck)

            clean_query = query.strip().lower()
            matching_notes = []

            for note in q_db.limit(300):
                v = note.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
                if not v or not v.content:
                    continue

                content_lower = v.content.lower()
                keywords = [k for k in clean_query.split() if len(k) > 2]
                if clean_query in content_lower or (keywords and any(k in content_lower for k in keywords)):
                    try:
                        d = json.loads(v.content)
                    except Exception:
                        d = {"Front": v.content}
                    card_rel = note.cards.first()
                    d_name = card_rel.deck.name if card_rel and card_rel.deck else "Sans paquet"
                    matching_notes.append(
                        {
                            "note_id": note.id,
                            "paquet": d_name,
                            "tags": note.tags,
                            "champs": d,
                        }
                    )

            if not matching_notes:
                return f"Aucune carte trouvée pour la recherche '{query}' dans le paquet '{deck_name or 'tous'}'. Utilise get_cards_by_deck_or_tag pour lister les cartes disponibles."

            total_found = len(matching_notes)
            page_slice = matching_notes[eff_offset : eff_offset + eff_limit]
            start_num = eff_offset + 1 if total_found > 0 and page_slice else 0
            end_num = min(eff_offset + len(page_slice), total_found)

            header = f"🔍 {total_found} cartes trouvées pour '{query}' (Affichage {start_num}-{end_num}, limit={eff_limit}, offset={eff_offset}) :"
            res_str = header + "\n" + json.dumps(page_slice, ensure_ascii=False, indent=2)
            if end_num < total_found:
                res_str += f"\n... ({total_found - end_num} autres cartes trouvées. Spécifie offset={end_num} pour la suite)"
            return res_str
        except Exception as e:
            logger.error("Erreur find_cards_by_content : %s", e)
            return f"Erreur recherche cartes : {e}"

    @staticmethod
    def get_deck_stats(deck_name: str, recursive: bool = True) -> str:
        """Calcule les statistiques SRS d'un paquet Anki (total, révisions, oublis, sangsues)."""
        try:
            deck_label = deck_name.strip()
            scope = _audit_deck_scope(deck_label, recursive)
            if not deck_label or not scope.exists():
                return f"Erreur : Le paquet '{deck_name}' n'a pas été trouvé."

            total_cards, avg_reps, total_lapses, leeches = (
                CardModel.select(fn.COUNT(CardModel.id), fn.AVG(CardModel.reps), fn.SUM(CardModel.lapses), fn.SUM(CardModel.lapses >= 4)).where(CardModel.deck_id.in_(scope)).scalar(as_tuple=True)
            )

            return (
                f"📊 Statistiques du Paquet '{deck_label}' :\n"
                f"- Nombre total de cartes : {total_cards}\n"
                f"- Nombre moyen de révisions : {float(avg_reps or 0):.1f}\n"
                f"- Nombre total d'oublis (lapses) : {total_lapses or 0}\n"
                f"- Cartes sangsues (≥ 4 oublis) : {leeches or 0} cartes critiques\n"
            )
        except Exception as e:
            return f"Erreur lors du calcul des statistiques : {e}"

    @staticmethod
    def get_collection_panorama_360() -> str:
        """Fournit une vision 360° globale de la collection Anki (paquets, cartes, sangsues, santé globale)."""
        try:
            total_decks = DeckModel.select().count()
            total_cards = CardModel.select().count()
            total_notes = NoteModel.select().count()
            total_docs = DocumentModel.select().count()
            total_leeches = CardModel.select().where(CardModel.lapses >= 4).count()

            decks = list(DeckModel.select().order_by(DeckModel.name.asc()))
            deck_summaries = []
            for d in decks[:15]:
                cnt = CardModel.select().where(CardModel.deck == d).count()
                lapses = CardModel.select(fn.SUM(CardModel.lapses)).where(CardModel.deck == d).scalar() or 0
                deck_summaries.append(f"  • {d.name} : {cnt} cartes (oublis: {lapses})")

            recent_notes = list(NoteModel.select().order_by(NoteModel.id.desc()).limit(5))
            recent_ids = [str(n.id) for n in recent_notes]

            return (
                f"🌐 Panorama 360° de la Collection AnkiDraft :\n"
                f"- Total Paquets : {total_decks}\n"
                f"- Total Notes : {total_notes}\n"
                f"- Total Cartes : {total_cards}\n"
                f"- Cartes Sangsues globales (lapses ≥ 4) : {total_leeches}\n"
                f"- Documents Sources indexés : {total_docs}\n"
                f"- Répartition des principaux paquets :\n" + ("\n".join(deck_summaries) if deck_summaries else "  (Aucun paquet)") + "\n"
                f"- Dernières notes créées (IDs) : {', '.join(recent_ids) if recent_ids else 'Aucune'}\n"
            )
        except Exception as e:
            logger.error("Erreur get_collection_panorama_360 : %s", e)
            return f"Erreur lors de la génération du panorama 360° : {e}"

    @staticmethod
    def get_note_full_profile_360(note_id: int) -> str:
        """Génère le profil complet 360° d'une note (cartes physiques, modèle, historique Time Machine, stats SRS, templates)."""
        try:
            note = NoteModel.get_or_none(NoteModel.id == note_id)
            if not note:
                return f"Erreur : La note #{note_id} n'a pas été trouvée."

            active_v = note.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
            total_versions = note.versions.count()

            nt = note.note_type
            nt_name = nt.name if nt else "Inconnu"
            fields_schema = []
            templates = []
            if nt:
                if nt.fields_schema:
                    try:
                        fields_schema = robust_json_loads(nt.fields_schema)
                    except Exception:
                        fields_schema = [nt.fields_schema]
                if nt.templates:
                    try:
                        templates = robust_json_loads(nt.templates)
                    except Exception:
                        templates = []

            cards = list(note.cards)
            cards_info = []
            for c in cards:
                d_name = c.deck.name if c.deck else "Sans paquet"
                t_idx = getattr(c, "template_index", 0)
                t_name = f"Template #{t_idx}"
                if templates and 0 <= t_idx < len(templates) and isinstance(templates[t_idx], dict):
                    t_name = templates[t_idx].get("name", t_name)

                cards_info.append(
                    f"  • Carte #{c.id} (Template: '{t_name}' [idx {t_idx}], Paquet: '{d_name}', "
                    f"Rév: {c.reps or 0}, Oublis: {c.lapses or 0}, Intervalle: {getattr(c, 'ivl', 0)}j, "
                    f"Stabilité: {getattr(c, 'stability', 0.0):.1f}, Difficulté: {getattr(c, 'difficulty', 0.0):.1f})"
                )

            content_parsed = active_v.content if active_v else "{}"
            try:
                content_obj = robust_json_loads(content_parsed)
                formatted_content = json.dumps(content_obj, ensure_ascii=False, indent=2)
            except Exception:
                formatted_content = str(content_parsed)

            return (
                f"📋 Profil 360° de la Note #{note.id} :\n"
                f"- GUID : {note.guid}\n"
                f"- Modèle de note : '{nt_name}' (Schéma des champs requis : {json.dumps(fields_schema, ensure_ascii=False)})\n"
                f"- Tags : {note.tags}\n"
                f"- Statut : {note.status}\n"
                f"- Historique Time Machine : {total_versions} versions enregistrées\n"
                f"- Cartes physiques générées par ce modèle ({len(cards)}) :\n" + ("\n".join(cards_info) if cards_info else "  (Aucune carte)") + "\n"
                f"- Contenu actif actuel de la note (champs dynamiques) :\n{formatted_content}\n"
                f"- Style CSS du modèle :\n{nt.css_style if nt and nt.css_style else '/* Aucun CSS personnalisé */'}\n"
            )
        except Exception as e:
            logger.error("Erreur get_note_full_profile_360 : %s", e)
            return f"Erreur lors de la récupération du profil de note : {e}"

    @staticmethod
    def get_cards_by_deck_or_tag(
        deck_name: str = "",
        tag: str = "",
        limit: int = 20,
        offset: int = 0,
        note_type_name: str = "",
        include_subdecks: bool = True,
    ) -> str:
        """Récupère une liste de cartes selon leur paquet (avec sous-paquets optionnels), tag ou type de note avec pagination (limit, offset)."""
        try:
            eff_limit = max(1, min(limit, 50))
            eff_offset = max(0, offset)

            query = NoteModel.select().join(CardModel).distinct()

            if note_type_name:
                from ankidraft.services.cards.note_type_service import NoteTypeService

                try:
                    target_nt = NoteTypeService.resolve_target_model(note_type_name)
                    query = query.where(NoteModel.note_type == target_nt)
                except Exception:
                    return f"Erreur : Le type de note '{note_type_name}' n'a pas été trouvé."

            if deck_name:
                cleaned_deck = deck_name.strip()
                if include_subdecks:
                    matching_decks = list(DeckModel.select().where((DeckModel.name == cleaned_deck) | (DeckModel.name.startswith(f"{cleaned_deck}::"))))
                    if matching_decks:
                        query = query.where(CardModel.deck.in_(matching_decks))
                    else:
                        return f"Aucune carte trouvée pour le paquet '{cleaned_deck}' (sous-paquets inclus)."
                else:
                    deck = DeckModel.get_or_none(DeckModel.name == cleaned_deck)
                    if deck:
                        query = query.where(CardModel.deck == deck)
                    else:
                        return f"Aucune carte trouvée pour le paquet '{cleaned_deck}'."

            if tag:
                query = query.where(NoteModel.tags.contains(tag.strip()))

            total_notes = query.count()
            notes = list(query.offset(eff_offset).limit(eff_limit))
            if not notes:
                return "Aucune carte trouvée pour ces critères."

            res_list = []
            for n in notes:
                active_v = NoteVersionModel.get_or_none(note=n, is_active=True)
                content: Any = {}
                if active_v and active_v.content:
                    try:
                        content = robust_json_loads(active_v.content)
                    except Exception:
                        content = {"raw": active_v.content}
                card_rel = n.cards.first()
                deck_str = card_rel.deck.name if card_rel and card_rel.deck else "Sans paquet"
                res_list.append(
                    {
                        "note_id": n.id,
                        "guid": n.guid,
                        "status": n.status,
                        "paquet": deck_str,
                        "modele": n.note_type.name if n.note_type else "Inconnu",
                        "tags": n.tags,
                        "champs": content,
                    }
                )

            start_num = eff_offset + 1 if total_notes > 0 and res_list else 0
            end_num = min(eff_offset + len(res_list), total_notes)
            header = f"🎴 {total_notes} notes au total (Affichage {start_num}-{end_num}, limit={eff_limit}, offset={eff_offset}) :"
            output = header + "\n" + json.dumps(res_list, ensure_ascii=False, indent=2)
            if end_num < total_notes:
                output += f"\n... ({total_notes - end_num} autres notes disponibles. Spécifie offset={end_num} pour la suite)"
            return output
        except Exception as e:
            return f"Erreur de récupération des cartes : {e}"

    @staticmethod
    def get_flagged_cards(
        flag: str | int,
        deck_name: str = "",
        limit: int = 20,
        offset: int = 0,
    ) -> str:
        """Retourne les cartes portant un drapeau Anki, avec pagination bornée."""
        flag_map = {
            "none": 0,
            "red": 1,
            "orange": 2,
            "green": 3,
            "blue": 4,
            "pink": 5,
            "turquoise": 6,
            "purple": 7,
        }
        try:
            if isinstance(flag, bool):
                raise ValueError("Le drapeau doit être une couleur ou un entier de 0 à 7.")
            if isinstance(flag, int):
                flag_value = flag
                flag_name = next((name for name, value in flag_map.items() if value == flag_value), None)
            elif isinstance(flag, str):
                normalized_flag = flag.strip().lower()
                if normalized_flag.isdigit():
                    flag_value = int(normalized_flag)
                    flag_name = next((name for name, value in flag_map.items() if value == flag_value), None)
                else:
                    flag_name = normalized_flag
                    mapped_val = flag_map.get(flag_name)
                    flag_value = mapped_val if mapped_val is not None else -1
            else:
                raise ValueError("Le drapeau doit être une couleur ou un entier de 0 à 7.")

            if flag_name is None or flag_value not in flag_map.values():
                raise ValueError("Drapeau invalide. Valeurs autorisées : none, red, orange, green, blue, pink, turquoise, purple, ou 0 à 7.")

            effective_limit = max(1, min(limit, 50))
            effective_offset = max(0, offset)
            cleaned_deck = deck_name.strip()
            query = CardModel.select().where(CardModel.flags == flag_value)
            if cleaned_deck:
                query = query.join(DeckModel).where(DeckModel.name == cleaned_deck)

            total = query.count()
            cards = list(query.order_by(CardModel.id.asc()).offset(effective_offset).limit(effective_limit))
            items: list[dict[str, Any]] = []
            for card in cards:
                active_version = NoteVersionModel.get_or_none(note=card.note, is_active=True)
                fields: Any = {}
                if active_version and active_version.content:
                    try:
                        fields = robust_json_loads(active_version.content)
                    except (ValueError, TypeError):
                        fields = {"raw": active_version.content}
                items.append(
                    {
                        "card_id": card.id,
                        "note_id": card.note_id,
                        "deck_name": card.deck.name,
                        "flag": flag_name,
                        "flag_value": flag_value,
                        "fields": fields,
                    }
                )

            return json.dumps(
                {
                    "status": "success",
                    "filters": {
                        "flag": flag_name,
                        "flag_value": flag_value,
                        "deck_name": cleaned_deck or None,
                        "limit": effective_limit,
                        "offset": effective_offset,
                    },
                    "total": total,
                    "items": items,
                },
                ensure_ascii=False,
            )
        except (TypeError, ValueError) as e:
            return json.dumps({"status": "error", "message": str(e)}, ensure_ascii=False)
        except Exception as e:
            logger.exception("Erreur get_flagged_cards : %s", e)
            return json.dumps(
                {"status": "error", "message": f"Erreur de récupération des cartes : {e}"},
                ensure_ascii=False,
            )

    @staticmethod
    def set_card_flag(
        note_id: int,
        flag: str,
    ) -> str:
        """Assigne un drapeau de couleur Anki (red, orange, green, blue, pink, turquoise, purple, none) à toutes les cartes d'une note."""
        try:
            flag_clean = flag.strip().lower()
            flag_map: dict[str, int] = {
                "none": 0,
                "0": 0,
                "red": 1,
                "1": 1,
                "orange": 2,
                "2": 2,
                "green": 3,
                "3": 3,
                "blue": 4,
                "4": 4,
                "pink": 5,
                "5": 5,
                "turquoise": 6,
                "6": 6,
                "purple": 7,
                "7": 7,
            }
            if flag_clean not in flag_map:
                allowed_keys = ["none", "red", "orange", "green", "blue", "pink", "turquoise", "purple"]
                return json.dumps(
                    {
                        "status": "error",
                        "message": f"Couleur de drapeau '{flag}' invalide. Valeurs autorisées : {', '.join(allowed_keys)}.",
                    },
                    ensure_ascii=False,
                )

            note = NoteModel.get_or_none(NoteModel.id == int(note_id))
            if not note:
                return json.dumps(
                    {"status": "error", "message": f"Note #{note_id} introuvable."},
                    ensure_ascii=False,
                )

            cards = list(CardModel.select().where(CardModel.note == note))
            if not cards:
                return json.dumps(
                    {"status": "error", "message": f"Aucune carte associée à la note #{note_id}."},
                    ensure_ascii=False,
                )

            flag_val = flag_map[flag_clean]
            canonical_names = {0: "none", 1: "red", 2: "orange", 3: "green", 4: "blue", 5: "pink", 6: "turquoise", 7: "purple"}
            canonical_flag = canonical_names.get(flag_val, "none")

            with db.atomic():
                for c in cards:
                    c.flags = flag_val
                    c.save()

            _notify_mcp_mutation(
                {
                    "type": "note_flag_update",
                    "mutation_type": "note_update",
                    "note_id": note.id,
                    "flag": canonical_flag,
                    "flag_value": flag_val,
                    "updated_cards_count": len(cards),
                }
            )

            return json.dumps(
                {
                    "status": "success",
                    "note_id": note.id,
                    "flag": canonical_flag,
                    "flag_value": flag_val,
                    "updated_cards_count": len(cards),
                    "card_ids": [c.id for c in cards],
                },
                ensure_ascii=False,
            )
        except Exception as e:
            logger.exception("Erreur set_card_flag : %s", e)
            return json.dumps(
                {"status": "error", "message": f"Erreur lors de la modification du drapeau : {e}"},
                ensure_ascii=False,
            )

    @staticmethod
    def suspend_card(card_id: int) -> str:
        """Suspend une carte physique dans l'ordonnanceur SRS (queue == -1 dans Anki)."""
        try:
            card = CardModel.get_or_none(CardModel.id == int(card_id))
            if not card:
                return json.dumps(
                    {"status": "error", "message": f"Carte #{card_id} introuvable."},
                    ensure_ascii=False,
                )

            card.is_suspended = True
            card.save()

            _notify_mcp_mutation(
                {
                    "type": "card_suspend",
                    "mutation_type": "card_update",
                    "card_id": card.id,
                    "note_id": card.note_id,
                    "deck_id": card.deck_id,
                    "is_suspended": True,
                }
            )

            return json.dumps(
                {
                    "status": "success",
                    "card_id": card.id,
                    "note_id": card.note_id,
                    "deck_id": card.deck_id,
                    "is_suspended": True,
                },
                ensure_ascii=False,
            )
        except Exception as e:
            logger.exception("Erreur suspend_card : %s", e)
            return json.dumps(
                {"status": "error", "message": f"Erreur lors de la suspension de la carte : {e}"},
                ensure_ascii=False,
            )

    @staticmethod
    def unsuspend_card(card_id: int) -> str:
        """Réactive une carte suspendue dans l'ordonnanceur SRS pour reprendre les révisions."""
        try:
            card = CardModel.get_or_none(CardModel.id == int(card_id))
            if not card:
                return json.dumps(
                    {"status": "error", "message": f"Carte #{card_id} introuvable."},
                    ensure_ascii=False,
                )

            card.is_suspended = False
            card.save()

            _notify_mcp_mutation(
                {
                    "type": "card_unsuspend",
                    "mutation_type": "card_update",
                    "card_id": card.id,
                    "note_id": card.note_id,
                    "deck_id": card.deck_id,
                    "is_suspended": False,
                }
            )

            return json.dumps(
                {
                    "status": "success",
                    "card_id": card.id,
                    "note_id": card.note_id,
                    "deck_id": card.deck_id,
                    "is_suspended": False,
                },
                ensure_ascii=False,
            )
        except Exception as e:
            logger.exception("Erreur unsuspend_card : %s", e)
            return json.dumps(
                {"status": "error", "message": f"Erreur lors de la réactivation de la carte : {e}"},
                ensure_ascii=False,
            )
