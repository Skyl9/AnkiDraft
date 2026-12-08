"""Mixin du domaine MCP : pipelines."""

from __future__ import annotations

import logging

from ankidraft.services.ai.mcp_tools._dependencies import (
    Any,
    PipelineModel,
    PipelineRunModel,
    PipelineRunState,
    PipelineStepModel,
    ToolService,
    json,
    threading,
)

logger = logging.getLogger(__name__)

_ACTIVE_RUNS: dict[int, tuple[Any, Any]] = {}

_ACTIVE_RUNS_LOCK = threading.Lock()


def _validate_pipeline_target(pipeline_id: int, mode: str, deck_name: str, cards_json: str) -> tuple[PipelineModel | None, list[Any] | None, str | None]:
    from ankidraft.database.models import DeckModel, PipelineModel
    from ankidraft.repositories.deck_repository import DeckRepository
    from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

    pipeline = PipelineModel.get_or_none(PipelineModel.id == int(pipeline_id))
    if not pipeline:
        return None, None, json.dumps({"status": "error", "message": f"Pipeline #{pipeline_id} introuvable en base."}, ensure_ascii=False)
    clean_deck_name = deck_name.strip()
    cards_data: list[Any] | None = None
    if mode == "local":
        if not clean_deck_name:
            return None, None, json.dumps({"status": "error", "message": "Le nom du paquet cible ne peut pas être vide."}, ensure_ascii=False)
        deck_error = _validate_pipeline_deck(clean_deck_name, "local", DeckModel, DeckRepository, StagedPatchRegistry)
        if deck_error:
            return None, None, deck_error
        try:
            cards_data = json.loads(cards_json) if isinstance(cards_json, str) else cards_json
        except Exception as parse_error:
            return None, None, json.dumps({"status": "error", "message": f"Format JSON invalide pour cards_json : {parse_error}"}, ensure_ascii=False)
        if not isinstance(cards_data, list) or not cards_data:
            return None, None, json.dumps({"status": "error", "message": "cards_json doit être une liste JSON non vide de cartes."}, ensure_ascii=False)
    elif clean_deck_name:
        deck_error = _validate_pipeline_deck(clean_deck_name, "mcp_delegated", DeckModel, DeckRepository, StagedPatchRegistry)
        if deck_error:
            return None, None, deck_error
    return pipeline, cards_data, None


def _validate_pipeline_deck(deck_name: str, mode: str, deck_model: Any, repository_type: Any, patch_registry: Any) -> str | None:
    deck = repository_type().get_deck_by_name(deck_name)
    overlay = patch_registry.get_active_overlay()
    if deck or (overlay is not None and overlay.is_deck_available(deck_name)):
        return None
    examples = [item.name for item in deck_model.select().limit(5)]
    suffix = f" Exemples de paquets existants : {examples}." if examples else ""
    if mode == "local":
        message = f"Paquet cible '{deck_name}' introuvable en base.{suffix} Pour prévenir les hallucinations, veuillez utiliser un paquet existant ou le créer au préalable via 'create_deck'."
    else:
        message = f"Paquet cible '{deck_name}' introuvable en base.{suffix} Pour prévenir les hallucinations, utilisez un paquet existant ou créez-le via 'create_deck'."
    return json.dumps({"status": "error", "message": message}, ensure_ascii=False)


def _parse_pipeline_variables(raw_variables: str) -> dict[str, Any] | str:
    try:
        variables = json.loads(raw_variables) if isinstance(raw_variables, str) else raw_variables
        return variables if isinstance(variables, dict) else {}
    except Exception as error:
        return json.dumps({"status": "error", "message": f"Format JSON invalide pour variables_json : {error}"}, ensure_ascii=False)


def _start_pipeline_run(
    pipeline: PipelineModel,
    cards_data: list[Any] | None,
    deck_name: str,
    note_type_name: str,
    document_id: int | None,
    variables: dict[str, Any],
    mode: str,
    timeout_seconds: int,
) -> str:
    from PySide6.QtCore import QThreadPool

    from ankidraft.database.models import DocumentModel, PipelineRunModel, db
    from ankidraft.services.ai.orchestrator import PipelineOrchestrator

    if document_id is not None and int(document_id) > 0 and not DocumentModel.get_or_none(DocumentModel.id == int(document_id)):
        return json.dumps({"status": "error", "message": f"Document #{document_id} introuvable en base."}, ensure_ascii=False)

    state = _build_pipeline_state(cards_data, deck_name, note_type_name, document_id, variables, mode, timeout_seconds)
    with db.atomic():
        run = PipelineRunModel.create(pipeline=pipeline, status="running", current_step_order=1, state_data=json.dumps(state.to_dict()))
    orchestrator_kwargs: dict[str, Any] = {
        "pipeline_id": pipeline.id,
        "initial_state": state,
        "run_id": run.id,
        "execution_mode": mode,
        "timeout_per_step_seconds": timeout_seconds,
    }
    waiter = _configure_delegate_waiter(mode, timeout_seconds, orchestrator_kwargs)
    orchestrator = PipelineOrchestrator(**orchestrator_kwargs)
    QThreadPool.globalInstance().start(orchestrator)
    if waiter is not None:
        with _ACTIVE_RUNS_LOCK:
            _ACTIVE_RUNS[run.id] = (orchestrator, waiter)
    return json.dumps(
        {
            "status": "started",
            "run_id": run.id,
            "pipeline_name": pipeline.name,
            "execution_mode": mode,
            "timeout_per_step_seconds": timeout_seconds,
            "cards_count": len(cards_data) if isinstance(cards_data, list) else 0,
        },
        ensure_ascii=False,
    )


def _build_pipeline_state(
    cards_data: list[Any] | None,
    deck_name: str,
    note_type_name: str,
    document_id: int | None,
    variables: dict[str, Any],
    mode: str,
    timeout_seconds: int,
) -> PipelineRunState:
    state = PipelineRunState()
    if mode == "local":
        state.set_variable("generated_cards", cards_data or [])
        state.set_variable("deck_name", deck_name)
    if note_type_name.strip():
        state.set_variable("note_type_name", note_type_name.strip())
    if document_id is not None and int(document_id) > 0:
        state.set_variable("document_id", int(document_id))
    state.set_variable("execution_mode", mode)
    state.set_variable("timeout_per_step_seconds", timeout_seconds)
    for key, value in variables.items():
        state.set_variable(key, value)
    state.set_variable("auto_stage_bundle", True)
    return state


def _configure_delegate_waiter(mode: str, timeout_seconds: int, kwargs: dict[str, Any]) -> _DelegateWaiter | None:
    if mode != "mcp_delegated":
        return None
    waiter = _DelegateWaiter()

    def provide_content(request: dict[str, Any]) -> dict[str, Any] | None:
        return waiter.await_content(timeout_seconds)

    kwargs["delegate_content_provider"] = provide_content
    return waiter


class _DelegateWaiter:
    """Attente bloquante (avec timeout) du contenu généré par l'agent externe MCP.

    Une instance est créée par run délégué. L'orchestrateur bloque dessus jusqu'à ce
    que `provide_pipeline_step_content` délivre le contenu, ou jusqu'au timeout.
    """

    def __init__(self) -> None:
        self.event = threading.Event()
        self.content: Any = None
        self.status: str = ""
        self.error_message: str = ""

    def await_content(self, timeout_seconds: int) -> dict[str, Any] | None:
        """Bloque jusqu'à réception du contenu ou expiration du timeout.

        Retourne None en cas de timeout (ou d'annulation sans contenu délivré).
        """
        self.event.clear()
        ok = self.event.wait(timeout=max(1, int(timeout_seconds or 300)))
        if not ok:
            return None
        return {
            "content": self.content,
            "status": self.status or "completed",
            "error_message": self.error_message,
        }

    def deliver(self, content: Any, status: str = "completed", error_message: str = "") -> None:
        """Délivre le contenu généré (ou une erreur) et débloque l'orchestrateur."""
        self.content = content
        self.status = status
        self.error_message = error_message
        self.event.set()

    def abort(self) -> None:
        """Annule l'attente en cours (orchestrateur interrompu par l'utilisateur)."""
        self.content = None
        self.status = "aborted"
        self.error_message = "Exécution annulée par l'utilisateur."
        self.event.set()


class PipelinesMixin:
    """Regroupe les opérations MCP de ce domaine."""

    @staticmethod
    def execute_python_tool(tool_name: str, args_json: str = "{}") -> str:
        """Exécute un outil Python déterministe depuis ToolService."""
        try:
            parsed_args = json.loads(args_json) if isinstance(args_json, str) else args_json
            state = PipelineRunState(initial_prompt="Consultant Execution")
            res = ToolService.execute_tool(tool_name, state=state, args=parsed_args)
            return json.dumps(res, ensure_ascii=False, default=str)
        except Exception as e:
            return f"Erreur lors de l'exécution de l'outil Python '{tool_name}' : {e}"

    @staticmethod
    def list_pipelines(limit: int = 50, offset: int = 0) -> str:
        """Liste les pipelines DAG configurés dans AnkiDraft avec leurs étapes ordonnées, leurs comportements de branchement et le statut de leur dernière exécution."""
        try:
            eff_limit = max(1, min(int(limit), 200))
            eff_offset = max(0, int(offset))

            query = PipelineModel.select().order_by(PipelineModel.id.asc())
            total_count = query.count()
            if total_count == 0:
                return "Aucun pipeline DAG configuré dans la collection."

            pipelines = list(query.offset(eff_offset).limit(eff_limit))

            res_list: list[dict[str, Any]] = []
            for pipe in pipelines:
                steps_query = PipelineStepModel.select().where(PipelineStepModel.pipeline == pipe).order_by(PipelineStepModel.step_order.asc())
                steps_data: list[dict[str, Any]] = []
                for s in steps_query:
                    persona_name = s.persona.name if s.persona else None
                    on_success_order = s.on_success_step.step_order if s.on_success_step else None
                    on_failure_order = s.on_failure_step.step_order if s.on_failure_step else None

                    cfg_summary: dict[str, Any] = {}
                    if s.config_data:
                        try:
                            parsed_cfg = json.loads(s.config_data)
                            if isinstance(parsed_cfg, dict):
                                for k, v in parsed_cfg.items():
                                    if k in ("token_budget", "max_tokens_budget", "max_step_executions", "script_name", "model_id", "top_k") or isinstance(v, (str | int | float | bool)):
                                        cfg_summary[k] = v
                        except Exception:
                            pass

                    steps_data.append(
                        {
                            "step_order": s.step_order,
                            "step_type": s.step_type,
                            "persona_name": persona_name,
                            "failure_behavior": s.failure_behavior,
                            "on_success_step_order": on_success_order,
                            "on_failure_step_order": on_failure_order,
                            "config": cfg_summary,
                        }
                    )

                latest_run = PipelineRunModel.select().where(PipelineRunModel.pipeline == pipe).order_by(PipelineRunModel.id.desc()).first()
                run_summary = None
                if latest_run:
                    run_summary = {
                        "run_id": latest_run.id,
                        "status": latest_run.status,
                        "current_step_order": latest_run.current_step_order,
                        "updated_at": latest_run.updated_at.isoformat() if latest_run.updated_at else None,
                        "error_message": latest_run.error_message,
                    }

                res_list.append(
                    {
                        "id": pipe.id,
                        "name": pipe.name,
                        "description": pipe.description or "",
                        "steps_count": len(steps_data),
                        "steps": steps_data,
                        "latest_run": run_summary,
                    }
                )

            start_num = eff_offset + 1 if res_list else 0
            end_num = min(eff_offset + len(res_list), total_count)
            header = f"⚡ {total_count} pipeline(s) DAG configuré(s) (Affichage {start_num}-{end_num}, limit={eff_limit}, offset={eff_offset}) :"
            output = header + "\n" + json.dumps(res_list, ensure_ascii=False, indent=2)
            if end_num < total_count:
                output += f"\n... ({total_count - end_num} autres pipelines disponibles. Spécifie offset={end_num} pour la suite)"
            return output
        except Exception as e:
            logger.error("Erreur list_pipelines : %s", e)
            return f"Erreur lors du listage des pipelines DAG : {e}"

    @staticmethod
    def get_pipeline_run(run_id: int = 0, pipeline_id: int = 0) -> str:
        """Consulte l'état détaillé d'une exécution de pipeline DAG (statut, étape courante, tokens consommés, étapes achevées, erreurs, variables clés)."""
        try:
            run: PipelineRunModel | None = None
            if run_id and int(run_id) > 0:
                run = PipelineRunModel.get_or_none(PipelineRunModel.id == int(run_id))
                if not run:
                    return f"Erreur : Aucun run de pipeline trouvé avec l'id {run_id}."
            elif pipeline_id and int(pipeline_id) > 0:
                run = PipelineRunModel.select().where(PipelineRunModel.pipeline == int(pipeline_id)).order_by(PipelineRunModel.id.desc()).first()
                if not run:
                    return f"Erreur : Aucun run trouvé pour le pipeline #{pipeline_id}."
            else:
                run = PipelineRunModel.select().order_by(PipelineRunModel.id.desc()).first()
                if not run:
                    return "Erreur : Aucun run de pipeline enregistré dans la collection."

            state_dict: dict[str, Any] = {}
            if run.state_data:
                try:
                    state_dict = json.loads(run.state_data)
                except Exception:
                    state_dict = {}

            variables = state_dict.get("variables", {})
            var_summary: dict[str, Any] = {}
            if isinstance(variables, dict):
                for k, v in variables.items():
                    if isinstance(v, list):
                        var_summary[k] = f"liste de {len(v)} éléments"
                    elif isinstance(v, dict):
                        var_summary[k] = f"dictionnaire de {len(v)} clés"
                    elif isinstance(v, (str | int | float | bool)):
                        var_summary[k] = (str(v)[:100] + "...") if len(str(v)) > 100 else v

            pipe_id = int(run.pipeline.id) if hasattr(run.pipeline, "id") else int(getattr(run, "pipeline_id", 0))
            bundle_id = state_dict.get("bundle_id") or variables.get("bundle_id")
            run_dict = {
                "run_id": run.id,
                "pipeline_id": pipe_id,
                "pipeline_name": run.pipeline.name if hasattr(run, "pipeline") and run.pipeline else "",
                "status": run.status,
                "current_step_order": run.current_step_order,
                "error_message": run.error_message,
                "created_at": run.created_at.isoformat() if run.created_at else None,
                "updated_at": run.updated_at.isoformat() if run.updated_at else None,
                "bundle_id": bundle_id,
                "state_summary": {
                    "total_tokens": state_dict.get("total_tokens", 0),
                    "completed_steps": state_dict.get("completed_steps", []),
                    "step_execution_counts": state_dict.get("step_execution_counts", {}),
                    "step_tokens": state_dict.get("step_tokens", {}),
                    "errors": state_dict.get("errors", []),
                    "variables": var_summary,
                },
            }

            status_label = run.status.upper()
            if bundle_id:
                header = f"📊 Détails du Run DAG #{run.id} — Pipeline '{run_dict['pipeline_name']}' [{status_label}] (Bundle: {bundle_id}) :"
            else:
                header = f"📊 Détails du Run DAG #{run.id} — Pipeline '{run_dict['pipeline_name']}' [{status_label}] :"
            return header + "\n" + json.dumps(run_dict, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error("Erreur get_pipeline_run : %s", e)
            return f"Erreur lors de la récupération du run de pipeline : {e}"

    @staticmethod
    def trigger_pipeline_run(
        pipeline_id: int,
        deck_name: str = "",
        cards_json: str = "",
        note_type_name: str = "",
        document_id: int | None = None,
        variables_json: str = "{}",
        execution_mode: str = "local",
        timeout_per_step_seconds: int = 300,
    ) -> str:
        """Déclenche l'exécution asynchrone d'un pipeline DAG.

        Deux voies coexistent :
        - ``local`` (défaut) : exécution in-app inchangée sur un lot de cartes pré-générées, sortie Staged.
        - ``mcp_delegated`` : l'agent externe génère le contenu de chaque étape IA ; le résultat transite
          par le Garde-Fou MCP (staging / Two-Phase Commit), sans écriture directe en BDD.
        """
        try:
            mode = (execution_mode or "local").strip().lower()
            if mode not in ("local", "mcp_delegated"):
                return json.dumps(
                    {"status": "error", "message": f"execution_mode invalide '{execution_mode}'. Valeurs attendues: 'local' ou 'mcp_delegated'."},
                    ensure_ascii=False,
                )
            timeout_seconds = int(timeout_per_step_seconds or 300)
            if timeout_seconds < 1:
                timeout_seconds = 300
            pipeline, cards_data, error = _validate_pipeline_target(pipeline_id, mode, deck_name, cards_json)
            if error or pipeline is None:
                return error or json.dumps({"status": "error", "message": f"Pipeline #{pipeline_id} introuvable en base."}, ensure_ascii=False)
            variables = _parse_pipeline_variables(variables_json)
            if isinstance(variables, str):
                return variables
            return _start_pipeline_run(pipeline, cards_data, deck_name.strip(), note_type_name, document_id, variables, mode, timeout_seconds)
        except Exception as e:
            logger.exception("Erreur lors du déclenchement du pipeline via MCP : %s", e)
            return json.dumps({"status": "error", "message": f"Erreur inattendue : {e}"}, ensure_ascii=False)

    @staticmethod
    def provide_pipeline_step_content(
        run_id: int,
        step_order: int,
        generated_content: str = "",
        status: str = "completed",
        error_message: str = "",
    ) -> str:
        """Délivre le contenu généré par l'agent externe pour une étape déléguée bloquée.

        Débloque l'orchestrateur en attente sur l'étape correspondante du run.
        """
        try:
            run_id_int = int(run_id)
            step_order_int = int(step_order)
        except (TypeError, ValueError):
            return json.dumps(
                {"status": "error", "message": "Identifiants de run et d'étape invalides."},
                ensure_ascii=False,
            )
        with _ACTIVE_RUNS_LOCK:
            entry = _ACTIVE_RUNS.get(run_id_int)
        if entry is None:
            return json.dumps(
                {"status": "error", "message": f"Aucune exécution déléguée active pour le run #{run_id_int}."},
                ensure_ascii=False,
            )
        _orchestrator, waiter = entry
        pending = _orchestrator.state.get_variable("delegated_pending") or {}
        if int(pending.get("step_order", -1)) != step_order_int:
            return json.dumps(
                {
                    "status": "error",
                    "message": f"L'étape {step_order_int} n'est pas l'étape en attente ({pending.get('step_order')}) du run #{run_id_int}.",
                },
                ensure_ascii=False,
            )
        waiter.deliver(generated_content, status, error_message)
        return json.dumps(
            {
                "status": "delivered",
                "run_id": run_id_int,
                "step_order": step_order_int,
                "message": f"Contenu de l'étape {step_order_int} délivré au run #{run_id_int}.",
            },
            ensure_ascii=False,
        )

    @staticmethod
    def abort_pipeline_run(run_id: int, reason: str = "") -> str:
        """Annule une exécution de pipeline en cours (mode délégué ou local)."""
        try:
            run_id_int = int(run_id)
        except (TypeError, ValueError):
            return json.dumps(
                {"status": "error", "message": "Identifiant de run invalide."},
                ensure_ascii=False,
            )
        with _ACTIVE_RUNS_LOCK:
            entry = _ACTIVE_RUNS.pop(run_id_int, None)
        if entry is None:
            return json.dumps(
                {"status": "error", "message": f"Aucune exécution active pour le run #{run_id_int}."},
                ensure_ascii=False,
            )
        orchestrator, waiter = entry
        try:
            orchestrator._is_cancelled = True
        except AttributeError:
            pass
        waiter.abort()
        return json.dumps(
            {
                "status": "aborted",
                "run_id": run_id_int,
                "reason": reason or "Annulation demandée.",
                "message": f"Exécution du run #{run_id_int} annulée.",
            },
            ensure_ascii=False,
        )
