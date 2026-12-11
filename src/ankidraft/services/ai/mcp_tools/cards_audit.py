"""Mixin du domaine MCP : cards audit."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ankidraft.services.ai.mcp_tools._dependencies import (
    JOIN,
    Any,
    AuditRecordModel,
    CardModel,
    ColumnBase,
    Counter,
    DeckModel,
    Iterator,
    ModelSelect,
    NoteModel,
    NoteTypeModel,
    NoteVersionModel,
    PeeweeException,
    WozniakLinterEngine,
    _extract_schema_fields,
    combinations,
    fn,
    get_similarity,
    islice,
    itemgetter,
    json,
    math,
    re,
    resolve_audit_front,
    robust_json_loads,
    unicodedata,
)
from ankidraft.utils.anki_renderer import (
    duplicate_math_discriminants,
    normalize_duplicate_text,
    project_audit_text,
    render_card_text,
    should_generate_card,
)
from ankidraft.utils.c_bridge import levenshtein_distance

logger = logging.getLogger(__name__)

_IMAGE_OCCLUSION_TECHNICAL_FIELDS = frozenset(
    {
        "id",
        "id (hidden)",
        "image",
        "question mask",
        "answer mask",
        "original mask",
    }
)

_IMAGE_OCCLUSION_MARKER_FIELDS = frozenset({"image", "question mask", "answer mask"})

_IMAGE_OCCLUSION_ID_FIELDS = frozenset({"id", "id (hidden)"})


def _is_image_occlusion_note(content: dict[str, Any]) -> bool:
    field_names = {name.casefold() for name in content}
    return _IMAGE_OCCLUSION_MARKER_FIELDS.issubset(field_names)


def duplicate_comparison_text(content: dict[str, Any]) -> str:
    """Construit le texte métier d'une note Image Occlusion sans ses champs visuels."""
    text_parts: list[str] = []
    for field_name, value in content.items():
        if field_name.casefold() in _IMAGE_OCCLUSION_TECHNICAL_FIELDS:
            continue
        if value is not None and str(value).strip():
            text_parts.append(str(value).strip())
    return " ".join(text_parts)


def _image_occlusion_group_id(content: dict[str, Any]) -> str | None:
    for field_name, value in content.items():
        if field_name.casefold() not in _IMAGE_OCCLUSION_ID_FIELDS:
            continue
        identifier = str(value).strip()
        anki_group = re.fullmatch(r"(.+)-oa-\d+", identifier)
        if anki_group:
            return anki_group.group(1)
        native_group = re.fullmatch(r"(occl_\d+_[0-9a-f]{6})_.+", identifier, re.IGNORECASE)
        if native_group:
            return native_group.group(1)
    return None


def _duplicate_candidate_front(content: str, note_type: NoteTypeModel) -> str:
    try:
        fields = json.loads(content)
    except json.JSONDecodeError:
        return content.strip()
    if isinstance(fields, dict):
        return resolve_audit_front({name: value for name, value in fields.items() if value is not None}, note_type).strip()
    return fields.strip() if isinstance(fields, str) else ""


@dataclass(frozen=True)
class _DuplicateNote:
    note_id: int
    answer: str
    occlusion_group: str | None


@dataclass
class _BKNode:
    value: str
    children: dict[int, _BKNode] = field(default_factory=dict)


class _LevenshteinBKTree:
    """Indexe les rectos distincts pour limiter la recherche aux voisins proches."""

    def __init__(self) -> None:
        self._root: _BKNode | None = None

    def add(self, value: str) -> None:
        if self._root is None:
            self._root = _BKNode(value)
            return
        node = self._root
        while True:
            distance = levenshtein_distance(value, node.value)
            child = node.children.get(distance)
            if child is None:
                node.children[distance] = _BKNode(value)
                return
            node = child

    def search(self, query: str, max_distance: int) -> list[str]:
        if self._root is None:
            return []
        matches: list[str] = []
        pending = [self._root]
        while pending:
            node = pending.pop()
            distance = levenshtein_distance(query, node.value)
            if distance <= max_distance:
                matches.append(node.value)
            lower = max(0, distance - max_distance)
            upper = distance + max_distance
            pending.extend(child for edge, child in node.children.items() if lower <= edge <= upper)
        return matches


_DUPLICATE_QUESTION_FIELDS = ("recto", "front", "text", "texte", "question")

_DUPLICATE_ANSWER_FIELDS = ("back", "verso", "réponse", "reponse", "answer", "définition", "definition")


def _duplicate_faces(content: str, note_type: NoteTypeModel) -> tuple[str, str, str | None]:
    try:
        fields = json.loads(content)
    except json.JSONDecodeError:
        return "", "", None
    if not isinstance(fields, dict):
        return "", "", None

    text_fields = {key: unicodedata.normalize("NFC", str(value).strip()) for key, value in fields.items() if isinstance(value, (str, int, float))}
    by_name = {key.strip().casefold(): value for key, value in text_fields.items()}
    answer = next((by_name[key] for key in _DUPLICATE_ANSWER_FIELDS if by_name.get(key)), "")
    if _is_image_occlusion_note(fields):
        answer = answer or by_name.get("remarks", "")
        front = next((by_name[key] for key in ("recto", "front", "question", "header") if by_name.get(key)), "")
        return front, answer, _image_occlusion_group_id(fields)
    front = next((by_name[key] for key in _DUPLICATE_QUESTION_FIELDS if by_name.get(key)), "")
    if front:
        return front, answer, None

    schema = _extract_schema_fields(note_type)
    declared = {key.casefold() for key in schema} | by_name.keys()
    if declared.intersection(_DUPLICATE_QUESTION_FIELDS):
        return "", answer, None
    front_fields = {key: by_name.get(key.casefold(), "") for key in schema if key.casefold() not in _DUPLICATE_ANSWER_FIELDS}
    return resolve_audit_front(front_fields, note_type).strip(), answer, None


def _unordered_pair_count(size: int) -> int:
    return size * (size - 1) // 2


def _count_duplicate_pairs(first: list[_DuplicateNote], second: list[_DuplicateNote] | None = None) -> tuple[int, int]:
    same_front = second is None
    other = first if second is None else second
    admissible_pairs = _unordered_pair_count(len(first)) if same_front else len(first) * len(other)
    first_occlusions = Counter(note.occlusion_group for note in first if note.occlusion_group is not None)
    second_occlusions = first_occlusions if same_front else Counter(note.occlusion_group for note in other if note.occlusion_group is not None)
    same_group_pairs = sum(map(_unordered_pair_count, first_occlusions.values())) if same_front else sum(count * second_occlusions[group] for group, count in first_occlusions.items())
    admissible_pairs -= same_group_pairs

    first_answers = Counter(note.answer for note in first if note.answer)
    second_answers = first_answers if same_front else Counter(note.answer for note in other if note.answer)
    matching_pairs = sum(map(_unordered_pair_count, first_answers.values())) if same_front else sum(count * second_answers[answer] for answer, count in first_answers.items())
    first_answer_occlusions = Counter((note.answer, note.occlusion_group) for note in first if note.answer and note.occlusion_group is not None)
    second_answer_occlusions = first_answer_occlusions if same_front else Counter((note.answer, note.occlusion_group) for note in other if note.answer and note.occlusion_group is not None)
    excluded_matching_pairs = (
        sum(map(_unordered_pair_count, first_answer_occlusions.values())) if same_front else sum(count * second_answer_occlusions[key] for key, count in first_answer_occlusions.items())
    )
    matching_pairs -= excluded_matching_pairs
    return matching_pairs, admissible_pairs - matching_pairs


def _duplicate_examples(front: str, first: list[_DuplicateNote], second: list[_DuplicateNote] | None = None) -> Iterator[str]:
    pairs = combinations(first, 2) if second is None else ((left, right) for left in first for right in second)
    for left, right in pairs:
        if left.occlusion_group is not None and left.occlusion_group == right.occlusion_group:
            continue
        label = "Paire à fusionner" if left.answer and left.answer == right.answer else "Ambiguïté à reformuler"
        yield f"  • {label} : Note #{left.note_id} vs Note #{right.note_id} — {front[:80]}"


def _active_audit_version_id(note_id: ColumnBase) -> ModelSelect[NoteVersionModel]:
    version = NoteVersionModel.alias()
    return version.select(version.id).where(version.note == note_id, version.is_active).order_by(version.version_number.desc(), version.id.desc()).limit(1)


def _qualify_duplicate_notes(notes: ModelSelect[NoteModel], threshold: float) -> str:
    rows = (
        notes.select(NoteModel.id, NoteTypeModel, NoteVersionModel.content)
        .join(NoteTypeModel)
        .switch(NoteModel)
        .join(NoteVersionModel, JOIN.LEFT_OUTER, on=(NoteVersionModel.id == _active_audit_version_id(NoteModel.id)), attr="active_version")
        .order_by(NoteModel.id)
    )
    available = examined = 0
    by_front: dict[str, list[_DuplicateNote]] = {}
    front_discriminants: dict[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = {}
    for note in rows.iterator():
        available += 1
        active = getattr(note, "active_version", None)
        if active is not None:
            raw_front, raw_answer, occlusion_group = _duplicate_faces(active.content, note.note_type)
            front = normalize_duplicate_text(raw_front)
            answer = normalize_duplicate_text(raw_answer)
            if front:
                examined += 1
                by_front.setdefault(front, []).append(_DuplicateNote(note.id, answer, occlusion_group))
                front_discriminants[front] = duplicate_math_discriminants(raw_front)

    matching_pairs = ambiguities = 0
    examples: list[str] = []
    if by_front:
        tree = _LevenshteinBKTree()
        max_front_length = max(map(len, by_front))
        candidate_radius = math.floor((1.0 - threshold) * max_front_length)
        candidate_pairs: list[tuple[str, str]] = []
        for front in sorted(by_front):
            if len(by_front[front]) > 1:
                candidate_pairs.append((front, front))
            for candidate in tree.search(front, candidate_radius):
                max_length = max(len(front), len(candidate))
                similarity = 1.0 - levenshtein_distance(front, candidate) / max_length
                if similarity >= threshold and front_discriminants[front] == front_discriminants[candidate]:
                    candidate_pairs.append((candidate, front))
            tree.add(front)

        for first_front, second_front in candidate_pairs:
            first_group = by_front[first_front]
            second_group = by_front[second_front]
            second_notes = None if first_front == second_front else second_group
            matching, ambiguous = _count_duplicate_pairs(first_group, second_notes)
            matching_pairs += matching
            ambiguities += ambiguous
            if (matching or ambiguous) and len(examples) < 8:
                examples.extend(islice(_duplicate_examples(first_front, first_group, second_notes), 8 - len(examples)))
    coverage = f"{examined} notes examinées sur {available}"
    if not matching_pairs and not ambiguities:
        return f"Aucun doublon détecté parmi les {coverage}."
    heading = f"{coverage}. {matching_pairs} paire(s) à fusionner, {ambiguities} ambiguïté(s) à reformuler."
    return "\n".join([heading, *examples])


def _audit_deck_scope(deck_name: str, recursive: bool) -> ModelSelect[DeckModel]:
    name = DeckModel.name.collate("BINARY")
    matches = name == deck_name
    if recursive:
        prefix = f"{deck_name}::"
        matches |= fn.SUBSTR(DeckModel.name, 1, len(prefix)).collate("BINARY") == prefix
    return DeckModel.select(DeckModel.id).where(matches)


def _find_empty_conditional_cards(cards: list[CardModel], notes_by_id: dict[int, NoteModel]) -> list[dict[str, Any]]:
    """Repère les cartes physiques standard dont le recto conditionnel est désormais vide."""
    if not cards:
        return []

    note_ids = list(notes_by_id)
    versions_by_note: dict[int, NoteVersionModel] = {}
    note_type_ids = {int(note.note_type_id) for note in notes_by_id.values()}
    note_types_by_id = {int(note_type.id): note_type for note_type in NoteTypeModel.select().where(NoteTypeModel.id.in_(note_type_ids))}
    deck_ids = {int(card.deck_id) for card in cards}
    deck_names_by_id = {int(deck.id): deck.name for deck in DeckModel.select().where(DeckModel.id.in_(deck_ids))}
    active_versions = (
        NoteVersionModel.select(NoteVersionModel, NoteModel)
        .join(NoteModel)
        .where(NoteModel.id.in_(note_ids), NoteVersionModel.is_active == True)  # noqa: E712
        .order_by(NoteVersionModel.version_number.desc(), NoteVersionModel.id.desc())
    )
    for active_version in active_versions:
        versions_by_note.setdefault(int(active_version.note.id), active_version)

    templates_by_type: dict[int, list[Any]] = {}
    fields_by_note: dict[int, dict[str, Any]] = {}
    empty_cards_by_id: dict[int, dict[str, Any]] = {}
    for card in cards:
        note_id = int(card.note_id)
        note = notes_by_id.get(note_id)
        note_version = versions_by_note.get(note_id)
        if note is None or note_version is None:
            continue

        note_type_id = int(note.note_type_id)
        note_type = note_types_by_id.get(note_type_id)
        if note_type is None:
            continue
        if note_type_id not in templates_by_type:
            raw_templates = robust_json_loads(note_type.templates)
            templates_by_type[note_type_id] = raw_templates if isinstance(raw_templates, list) else []
        templates = templates_by_type[note_type_id]

        has_cloze_template = any(isinstance(template, dict) and any("{{cloze:" in str(template.get(face) or "") for face in ("qfmt", "afmt")) for template in templates)
        if has_cloze_template or not 0 <= card.template_index < len(templates):
            continue

        template = templates[card.template_index]
        if not isinstance(template, dict):
            continue
        qfmt = str(template.get("qfmt") or "")
        if not re.search(r"\{\{[#^]\s*[^}]+\}\}", qfmt):
            continue

        if note_id not in fields_by_note:
            raw_fields = robust_json_loads(note_version.content)
            fields_by_note[note_id] = raw_fields if isinstance(raw_fields, dict) else {}
        fields = fields_by_note[note_id]
        if should_generate_card(qfmt, fields):
            continue

        empty_cards_by_id.setdefault(
            int(card.id),
            {
                "card_id": int(card.id),
                "note_id": note_id,
                "deck": deck_names_by_id.get(int(card.deck_id), "Inconnu"),
                "template_index": card.template_index,
                "template_name": str(template.get("name") or f"Gabarit {card.template_index + 1}"),
            },
        )
    return list(empty_cards_by_id.values())


def _classify_card_schedule(cards: list[CardModel]) -> tuple[int, int, int, int, list[CardModel]]:
    learning = sum(1 for card in cards if (getattr(card, "ivl", 0) or 0) <= 1)
    young = sum(1 for card in cards if 1 < (getattr(card, "ivl", 0) or 0) < 21)
    mature = sum(1 for card in cards if (getattr(card, "ivl", 0) or 0) >= 21)
    suspended = sum(1 for card in cards if getattr(card, "is_suspended", False))
    leeches = sorted((card for card in cards if (card.lapses or 0) >= 4), key=lambda card: card.lapses or 0, reverse=True)
    return learning, young, mature, suspended, leeches


def _analyze_note_weaknesses(
    note_id: int,
    note: NoteModel,
    cards: list[CardModel],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    active_version = note.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
    if not active_version or not active_version.content:
        return [], [], []

    try:
        content = robust_json_loads(active_version.content)
    except Exception:
        content = {"Front": active_version.content}
    if not isinstance(content, dict):
        content = {"Front": str(content)}

    try:
        templates_raw = note.note_type.templates
        templates = robust_json_loads(templates_raw) if templates_raw else []
    except Exception:
        templates = []

    verbose_faces: list[dict[str, Any]] = []
    if isinstance(templates, list):
        for card in cards:
            template_index = card.template_index
            if not 0 <= template_index < len(templates):
                continue
            template = templates[template_index]
            if not isinstance(template, dict):
                continue
            qfmt = str(template.get("qfmt") or "")
            afmt = str(template.get("afmt") or "")
            template_name = str(template.get("name") or f"Gabarit {template_index + 1}")
            for face_name, template_html, is_recto in (
                ("Recto", qfmt, True),
                ("Verso", afmt, False),
            ):
                if not template_html:
                    continue
                rendered = render_card_text(
                    template_html,
                    content,
                    template_index=template_index,
                    is_recto=is_recto,
                    front_raw_html=qfmt if not is_recto else "",
                )
                projected = project_audit_text(rendered)
                character_count = len(projected)
                word_count = len(projected.split())
                if character_count > 200 or word_count > 30:
                    verbose_faces.append(
                        {
                            "face": face_name,
                            "template": template_name,
                            "chars": character_count,
                            "words": word_count,
                        }
                    )

    verbose: list[dict[str, Any]] = []
    if verbose_faces:
        unique_faces = {(face["face"], face["template"]): face for face in verbose_faces}
        faces = list(unique_faces.values())
        verbose.append(
            {
                "note_id": note_id,
                "faces": faces,
                "field": "faces rendues",
                "chars": max(face["chars"] for face in faces),
                "words": max(face["words"] for face in faces),
            }
        )

    content_text = json.dumps(content, ensure_ascii=False)
    cloze_count = len(re.findall(r"\{\{c\d+::", content_text))
    cloze = [{"note_id": note_id, "cloze_count": cloze_count, "snippet": (content_text[:80] + "...") if len(content_text) > 80 else content_text}] if cloze_count > 5 else []

    front = str(content.get("Front") or content.get("Recto") or content.get("question") or "")
    back = str(content.get("Back") or content.get("Verso") or content.get("reponse") or "")
    wozniak: list[dict[str, Any]] = []
    if front and back and front.strip().lower() == back.strip().lower():
        wozniak.append(
            {
                "note_id": note_id,
                "rule": "Question et Réponse identiques",
                "severity": "Haute",
                "recommendation": "Différencier l'interrogation de la solution",
            }
        )
    elif "\n-" in back or "\n*" in back or "<ul" in back or "<ol" in back:
        wozniak.append(
            {
                "note_id": note_id,
                "rule": "Principe de l'information minimale (liste dans la réponse)",
                "severity": "Moyenne",
                "recommendation": "Scinder en cartes atomiques via propose_card_split",
            }
        )
    return verbose, cloze, wozniak


def _merge_persisted_wozniak_audits(note_ids: ModelSelect[Any], anomalies: list[dict[str, Any]]) -> None:
    existing = list(
        AuditRecordModel.select(AuditRecordModel, NoteModel.id).join(NoteModel).where(AuditRecordModel.note.in_(note_ids), AuditRecordModel.is_compliant == False)  # noqa: E712
    )
    known_note_ids = {item["note_id"] for item in anomalies}
    for record in existing:
        record_note_id = int(record.note.id)
        if record_note_id not in known_note_ids:
            anomalies.append(
                {
                    "note_id": record_note_id,
                    "rule": record.rule_broken or "Règle Wozniak enfreinte",
                    "severity": "Moyenne",
                    "recommendation": record.reason or "Réviser la formulation de la carte",
                }
            )
            known_note_ids.add(record_note_id)


def _weakness_score(leeches: list[CardModel], verbose: list[dict[str, Any]], cloze: list[dict[str, Any]], wozniak: list[dict[str, Any]]) -> tuple[int, str]:
    score = 100 - min(30, len(leeches) * 6) - min(25, len(verbose) * 4) - min(20, len(cloze) * 5) - min(25, len(wozniak) * 4)
    health = max(0, score)
    label = "🟢 Excellent" if health >= 85 else ("🟡 Bon" if health >= 70 else ("🟠 À réviser" if health >= 50 else "🔴 Critique"))
    return health, label


def _weakness_actions(leeches: list[CardModel], verbose: list[dict[str, Any]], cloze: list[dict[str, Any]], wozniak: list[dict[str, Any]]) -> list[str]:
    actions: list[str] = []
    for card in leeches[:4]:
        actions.append(f"  • [URGENT - Sangsue] Note #{card.note_id} ({card.lapses} oublis) : simplifier la question ou ajouter un indice mnémotechnique via propose_card_refactor.")
    for item in verbose[:4]:
        if not any(f"Note #{item['note_id']}" in action for action in actions):
            face_names = ", ".join(f"{face['face']} — {face['template']}" for face in item["faces"])
            actions.append(f"  • [VERBOSITÉ] Note #{item['note_id']} ({face_names} : {item['words']} mots max., {item['chars']} car. max.) : élaguer ou scinder via propose_card_split.")
    for item in cloze[:3]:
        if not any(f"Note #{item['note_id']}" in action for action in actions):
            actions.append(f"  • [DENSITÉ CLOZE] Note #{item['note_id']} ({item['cloze_count']} occlusions) : décomposer en plusieurs notes à 1-2 trous.")
    for item in wozniak[:3]:
        if not any(f"Note #{item['note_id']}" in action for action in actions):
            actions.append(f"  • [RÈGLE WOZNIAK] Note #{item['note_id']} ({item['rule']}) : {item['recommendation']}.")
    return actions


def _format_weakness_report(
    deck_name: str,
    total_cards: int,
    total_notes: int,
    schedule: tuple[int, int, int, int, list[CardModel]],
    health: int,
    status: str,
    verbose: list[dict[str, Any]],
    cloze: list[dict[str, Any]],
    empty_conditional_cards: list[dict[str, Any]],
    wozniak: list[dict[str, Any]],
    actions: list[str],
) -> str:
    learning, young, mature, suspended, leeches = schedule
    all_actions = list(actions)
    if empty_conditional_cards:
        all_actions.append("  • [RECTO CONDITIONNEL VIDE] Vérifier les champs de condition ou le gabarit des cartes listées ; aucune carte n'a été modifiée.")
    action_text = "\n".join(all_actions) if all_actions else "  ✅ Aucune faiblesse majeure détectée. Le paquet est en excellente santé !"
    verbosity_details = "\n".join(
        "  - Note #{} : {}".format(
            item["note_id"],
            "; ".join(f"{face['face']} ({face['template']}, {face['chars']} car., {face['words']} mots)" for face in item["faces"]),
        )
        for item in verbose
    )
    conditional_details = "\n".join(
        f"  - Carte #{item['card_id']} — Note #{item['note_id']} — Paquet '{item['deck']}' — index {item['template_index']} — Gabarit '{item['template_name']}'" for item in empty_conditional_cards
    )
    return (
        f"🩺 Diagnostic Chirurgical du Paquet '{deck_name}' :\n"
        f"- Score de Santé Global : {health}/100 ({status})\n"
        f"- Cartes & Notes : {total_cards} cartes physiques pour {total_notes} notes distinctes\n"
        f"- Distribution SRS : Apprentissage: {learning}, Jeunes: {young}, Matures: {mature}, Suspendues: {suspended}\n"
        f"- Faiblesses détectées :\n"
        f"  • Sangsues critiques (lapses ≥ 4) : {len(leeches)}\n"
        f"  • Surcharge textuelle / Verbosité (>200 car. ou >30 mots) : {len(verbose)}\n"
        f"  • Faces trop longues :\n{verbosity_details or '  (Aucune face au-delà des seuils)'}\n"
        f"  • Densité excessive d'occlusions (>5 clozes) : {len(cloze)}\n"
        f"  • Cartes conditionnelles au recto vide : {len(empty_conditional_cards)}\n"
        f"  • Détail des cartes conditionnelles :\n{conditional_details or '  (Aucune carte conditionnelle au recto vide)'}\n"
        f"  • Non-conformités ergonomiques Wozniak : {len(wozniak)}\n"
        f"- Actions chirurgicales recommandées :\n{action_text}"
    )


class CardsAuditMixin:
    """Regroupe les opérations MCP de ce domaine."""

    @staticmethod
    def audit_deck_wozniak(deck_name: str, recursive: bool = True) -> str:
        """Effectue un audit de qualité Wozniak complet sur un paquet (20 règles de formulation, atomicité, interférences)."""
        try:
            deck_label = deck_name.strip()
            scope = _audit_deck_scope(deck_label, recursive)
            if not deck_label or not scope.exists():
                return f"Erreur : Le paquet '{deck_name}' n'a pas été trouvé."

            note_ids = CardModel.select(CardModel.note_id).where(CardModel.deck_id.in_(scope))
            report = WozniakLinterEngine.audit_deck(scoped_note_ids=note_ids)
            score = report.get("score_global", 100)
            categories = report.get("categories", {})

            cat_summary = []
            total_flagged = 0
            for c_id, c_data in categories.items():
                c_name = c_data.get("title", c_id)
                c_count = c_data.get("count", 0)
                total_flagged += c_count
                if c_count > 0:
                    cat_summary.append(f"  • {c_name} : {c_count} anomalies détectées")

            return (
                f"🛡️ Rapport d'Audit Qualité Wozniak — Paquet '{deck_label}' :\n"
                f"- Score de conformité global : {score}/100\n"
                f"- Anomalies détectées : {total_flagged}\n"
                + ("- 0 notes examinées.\n" if report.get("examined_count") == 0 else "")
                + "- Répartition des anomalies par catégorie :\n"
                + ("\n".join(cat_summary) if cat_summary else "  (Aucune anomalie majeure)")
                + "\n"
            )
        except Exception as e:
            logger.error("Erreur audit_deck_wozniak : %s", e)
            return f"Erreur lors de l'audit Wozniak du paquet : {e}"

    @staticmethod
    def audit_card_wozniak(note_id: int) -> str:
        """Analyse chirurgicale d'une carte spécifique au regard des 20 règles de Piotr Wozniak."""
        try:
            note = NoteModel.get_or_none(NoteModel.id == note_id)
            if not note:
                return f"Erreur : La note #{note_id} n'existe pas."

            active_v = note.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
            if not active_v or not active_v.content:
                return f"Note #{note_id} sans contenu actif."

            try:
                data = json.loads(active_v.content)
            except Exception:
                data = {"Front": active_v.content}

            front = str(data.get("Front", data.get("Recto", data.get("question", ""))))
            back = str(data.get("Back", data.get("Verso", data.get("reponse", ""))))

            # Analyse des heuristiques Wozniak
            issues = []
            score = 100

            # 1. Règle d'atomicité (longueur excessive)
            word_count_front = len(front.split())
            word_count_back = len(back.split())
            if word_count_front > 25:
                issues.append("Règle #4 (Atomicité) : La question est trop verbeuse (>25 mots).")
                score -= 25
            if word_count_back > 35:
                issues.append("Règle #4 (Atomicité) : La réponse contient trop de détails (>35 mots). Envisager une scission.")
                score -= 30

            # 2. Règle de structure (listes à puces)
            if "\n-" in back or "\n*" in back or "<ul" in back or "<ol" in back:
                issues.append("Règle #4 (Minimum Information) : Présence d'une liste dans la réponse (privilégier plusieurs cartes atomiques).")
                score -= 20

            # 3. Règle d'interférence
            if len(front) > 0 and len(back) > 0 and front.lower() == back.lower():
                issues.append("Règle #6 (Clarté) : Question et réponse identiques.")
                score -= 40

            return (
                f"🔬 Audit Wozniak de la Note #{note.id} :\n"
                f"- Modèle : {note.note_type.name if note.note_type else 'Inconnu'}\n"
                f"- Score Qualité : {max(0, score)}/100\n"
                f"- Recto : {front[:80]}...\n"
                f"- Verso : {back[:80]}...\n"
                f"- Diagnostic :\n" + ("\n".join(f"  ⚠️ {iss}" for iss in issues) if issues else "  ✅ Parfait respect des principes d'atomicité et de clarté.")
            )
        except Exception as e:
            logger.error("Erreur audit_card_wozniak : %s", e)
            return f"Erreur lors de l'audit de la note : {e}"

    @staticmethod
    def find_duplicate_cards(deck_name: str = "", threshold: float = 0.75, recursive: bool = True) -> str:
        """Qualifie les doublons et ambiguïtés entre notes distinctes dans la portée demandée."""
        if not math.isfinite(threshold) or not 0.1 <= threshold <= 1.0:
            return "Erreur : le seuil doit être fini et compris entre 0.1 et 1.0 inclus."
        try:
            deck_label = deck_name.strip()
            cards = CardModel.select(CardModel.note_id)
            if deck_label:
                scope = _audit_deck_scope(deck_label, recursive)
                if not scope.exists():
                    return f"Erreur : Le paquet '{deck_name}' n'a pas été trouvé."
                cards = cards.where(CardModel.deck_id.in_(scope))
            notes = NoteModel.select().where(NoteModel.id.in_(cards))
            return _qualify_duplicate_notes(notes, threshold)
        except Exception as e:
            logger.error("Erreur find_duplicate_cards : %s", e)
            return f"Erreur lors de la recherche de doublons : {e}"

    @staticmethod
    def check_card_exists(query: str, deck_name: str = "", threshold: float = 0.8) -> str:
        """Compare une carte candidate aux versions actives des notes du paquet exact ou du profil entier."""
        query = query.strip()
        deck_name = deck_name.strip()
        if not query:
            return json.dumps({"status": "error", "message": "Le paramètre query ne peut pas être vide."}, ensure_ascii=False)
        if not math.isfinite(threshold):
            return json.dumps({"status": "error", "message": "Le paramètre threshold doit être un nombre fini."}, ensure_ascii=False)
        threshold = max(0.1, min(float(threshold), 1.0))

        try:
            # Un paquet déterministe par version, même si plusieurs modèles de carte partagent la note.
            versions = (
                NoteVersionModel.select(
                    NoteVersionModel.content,
                    NoteModel.id,
                    NoteTypeModel.fields_schema,
                    fn.MIN(DeckModel.name).alias("candidate_deck"),
                )
                .join(NoteModel)
                .join(NoteTypeModel)
                .switch(NoteModel)
                .join(CardModel)
                .join(DeckModel)
                .where(NoteVersionModel.is_active)
                .group_by(NoteVersionModel.id)
                .order_by(NoteVersionModel.id)
            )
            if deck_name:
                deck = DeckModel.get_or_none(DeckModel.name == deck_name)
                if deck is None:
                    return json.dumps({"status": "error", "message": f"Paquet introuvable : '{deck_name}'."}, ensure_ascii=False)
                versions = versions.where(CardModel.deck == deck)

            max_similarity = 0.0
            best_match: dict[str, Any] | None = None
            similar_candidates: list[dict[str, Any]] = []
            for version in versions.iterator():
                front = _duplicate_candidate_front(version.content, version.note.note_type)
                if not front:
                    continue
                similarity = get_similarity(query, front)
                candidate = {
                    "note_id": version.note.id,
                    "deck_name": version.candidate_deck,
                    "similarity": similarity,
                    "preview": front[:120],
                }
                if similarity > max_similarity:
                    max_similarity = similarity
                    best_match = candidate
                if similarity >= 0.5:
                    similar_candidates.append(candidate)
                    similar_candidates.sort(key=itemgetter("similarity"), reverse=True)
                    del similar_candidates[5:]
        except PeeweeException:
            logger.exception("Erreur lors de la recherche d'une carte similaire.")
            return json.dumps({"status": "error", "message": "La recherche de carte similaire a échoué."}, ensure_ascii=False)

        exists = max_similarity >= threshold
        if exists:
            recommendation = "DO_NOT_CREATE"
        elif max_similarity >= 0.6:
            recommendation = "REVIEW_BEFORE_CREATE"
        else:
            recommendation = "SAFE_TO_CREATE"
        return json.dumps(
            {
                "status": "success",
                "exists": exists,
                "query": query,
                "deck_name": deck_name,
                "threshold": threshold,
                "max_similarity": max_similarity,
                "recommendation": recommendation,
                "best_match": best_match if exists or max_similarity >= 0.5 else None,
                "similar_candidates": similar_candidates,
            },
            ensure_ascii=False,
        )

    @staticmethod
    def inspect_deck_deep_scan(deck_name: str, recursive: bool = True, leech_limit: int = 5) -> str:
        """Effectue une analyse approfondie d'un paquet spécifique (intervalles, sangsues, modèles)."""
        if leech_limit < 0:
            return "Erreur : leech_limit doit être positif ou nul."

        try:
            deck_label = deck_name.strip()
            scope = _audit_deck_scope(deck_label, recursive)
            if not deck_label or not scope.exists():
                return f"Erreur : Le paquet '{deck_name}' n'existe pas."

            cards = CardModel.select().where(CardModel.deck_id.in_(scope))
            total_cards = len(cards)
            if total_cards == 0:
                return f"Le paquet '{deck_label}' ne contient aucune carte."

            # Distribution des intervalles
            learning = sum(1 for c in cards if (getattr(c, "ivl", 0) or 0) <= 1)
            young = sum(1 for c in cards if 1 < (getattr(c, "ivl", 0) or 0) < 21)
            mature = sum(1 for c in cards if (getattr(c, "ivl", 0) or 0) >= 21)

            # Top sangsues
            report = (
                f"🔬 Deep Scan du Paquet '{deck_label}' ({total_cards} cartes) :\n"
                f"- Apprentissage (≤ 1j) : {learning} ({learning / total_cards * 100:.1f}%)\n"
                f"- Jeunes (2-20j) : {young} ({young / total_cards * 100:.1f}%)\n"
                f"- Matures (≥ 21j) : {mature} ({mature / total_cards * 100:.1f}%)\n"
            )
            if leech_limit == 0:
                return report.rstrip()
            leeches = (
                cards.select(CardModel, NoteVersionModel.content)
                .join(NoteVersionModel, JOIN.LEFT_OUTER, on=(NoteVersionModel.id == _active_audit_version_id(CardModel.note_id)), attr="active_version")
                .where(CardModel.lapses > 0)
                .order_by(CardModel.lapses.desc(), CardModel.id.asc())
                .limit(min(leech_limit, total_cards))
            )
            leech_details = []
            for card in leeches.iterator():
                version = getattr(card, "active_version", None)
                snippet = version.content[:80] if version and version.content else f"Note #{card.note_id}"
                leech_details.append(f"  - Note #{card.note_id} ({card.lapses} oublis, intervalle: {card.ivl}j) : {snippet}")

            details = "\n".join(leech_details) if leech_details else "  (Aucune sangsue détectée)"
            return f"{report}- Top cartes sangsues à refactoriser :\n{details}"
        except Exception as e:
            logger.error("Erreur inspect_deck_deep_scan : %s", e)
            return f"Erreur lors du scan approfondi : {e}"

    @staticmethod
    def diagnose_deck_weaknesses(deck_name: str, recursive: bool = True) -> str:
        """Effectue un audit chirurgical approfondi d'un paquet de cartes pour détecter les faiblesses suivantes.

        - Cartes sangsues (lapses >= 4) et instabilité SRS
        - Surcharge textuelle (> 200 car. ou > 30 mots)
        - Densité excessive d'occlusions (> 5 clozes)
        - Violations des règles de formulation de Piotr Wozniak.
        """
        try:
            deck_label = deck_name.strip()
            scope = _audit_deck_scope(deck_label, recursive)
            if not deck_label or not scope.exists():
                return f"Erreur : Le paquet '{deck_name}' n'a pas été trouvé."

            cards_query = CardModel.select().where(CardModel.deck_id.in_(scope))
            cards = list(cards_query)
            if not cards:
                return f"Le paquet '{deck_label}' ne contient aucune carte."

            note_ids = cards_query.select(CardModel.note_id)
            notes = list(NoteModel.select().where(NoteModel.id.in_(note_ids)))
            note_map = {note.id: note for note in notes}
            cards_by_note: dict[int, list[CardModel]] = {}
            for card in cards:
                cards_by_note.setdefault(int(card.note_id), []).append(card)
            schedule = _classify_card_schedule(cards)
            verbose: list[dict[str, Any]] = []
            cloze: list[dict[str, Any]] = []
            wozniak: list[dict[str, Any]] = []
            for note_id, note in note_map.items():
                note_verbose, note_cloze, note_wozniak = _analyze_note_weaknesses(note_id, note, cards_by_note.get(note_id, []))
                verbose.extend(note_verbose)
                cloze.extend(note_cloze)
                wozniak.extend(note_wozniak)

            empty_conditional_cards = _find_empty_conditional_cards(cards, note_map)
            _merge_persisted_wozniak_audits(note_ids, wozniak)
            health, status = _weakness_score(schedule[4], verbose, cloze, wozniak)
            actions = _weakness_actions(schedule[4], verbose, cloze, wozniak)
            return _format_weakness_report(
                deck_label,
                len(cards),
                len(note_map),
                schedule,
                health,
                status,
                verbose,
                cloze,
                empty_conditional_cards,
                wozniak,
                actions,
            )
        except Exception as e:
            logger.error("Erreur diagnose_deck_weaknesses : %s", e)
            return f"Erreur lors du diagnostic chirurgical du paquet : {e}"
