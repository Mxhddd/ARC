"""FastAPI application exposing the GhostHand automation engine."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Tuple

from fastapi import Body, Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from . import crud, schemas
from .config import APP_NAME, semantic_model_path
from .database import get_session_factory, init_db
from .services.anchors import (
    AnchorCandidate,
    AnchorEvidence,
    masks_from_configs,
    score_candidate,
    select_top_candidates,
)
from .services.describer import DescribeDraftEngine
from .services.overlay import OverlayBox, OverlayRenderer
from .services.perception import PerceptionInput, PerceptionPipeline
from .services.planner import ActionGraph, DEFAULT_REGISTRY
from .services.recorder import Recorder, RecipeDraft
from .services.purge import purge_all_data
from .services.scheduler import Scheduler, ScheduledJob
from .services.recipes import RecipeManager
from .services.refinement import Correction, RefinementEngine, RunFeedback
from .services.semantic import SemanticClient
from .services.settings import Settings, SettingsStore

app = FastAPI(title=f"{APP_NAME} Local Service", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["app://tauri.localhost", "http://127.0.0.1"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)


SessionLocal = get_session_factory()
overlay_renderer = OverlayRenderer()
scheduler = Scheduler()
semantic_path = semantic_model_path()
semantic_client = SemanticClient(model_path=str(semantic_path) if semantic_path else None, enabled=bool(semantic_path))
perception_pipeline = PerceptionPipeline(semantic_client=semantic_client)
recipe_manager = RecipeManager()
settings_store = SettingsStore()
describe_engine = DescribeDraftEngine(registry=DEFAULT_REGISTRY, semantic_client=semantic_client)
refinement_engine = RefinementEngine()


def create_recorder() -> Recorder:
    return Recorder(perception=perception_pipeline)


def _draft_to_schema(path: str | Path, draft: RecipeDraft) -> schemas.RecipeDraftRead:
    return schemas.RecipeDraftRead(
        name=draft.name,
        version=draft.version,
        path=str(path),
        created_at=draft.created_at,
        parameters=draft.parameters,
        steps=draft.steps,
    )


def _draft_from_dict(data: dict) -> RecipeDraft:
    created_raw = data.get("created_at")
    try:
        created_at = datetime.fromisoformat(created_raw) if created_raw else datetime.utcnow()
    except Exception:
        created_at = datetime.utcnow()
    return RecipeDraft(
        name=data.get("name", ""),
        version=data.get("version", "1.0"),
        steps=data.get("steps", []),
        created_at=created_at,
        parameters=data.get("parameters", {}),
        metadata=data.get("metadata", {}),
    )


def _graph_from_recipe_json(raw: str) -> Tuple[ActionGraph, List[str]]:
    try:
        payload = json.loads(raw)
    except Exception:
        return ActionGraph(), ["recipe json is not valid JSON"]
    warnings: List[str] = []
    if isinstance(payload, dict):
        if "actions" in payload:
            graph = ActionGraph.from_actions(payload.get("actions", []))
            return graph, warnings
        if "steps" in payload:
            graph, compile_warnings = ActionGraph.from_steps(payload.get("steps", []), registry=DEFAULT_REGISTRY)
            return graph, compile_warnings
    warnings.append("recipe json missing 'actions' or 'steps' keys; returned empty graph")
    return ActionGraph(), warnings


def _graph_to_recipe_payload(graph: ActionGraph) -> dict:
    payload = graph.to_dict()
    payload["version"] = "dsl_v1"
    return payload


def _graph_to_schema_actions(graph: ActionGraph) -> List[schemas.ActionPlanNode]:
    actions: List[schemas.ActionPlanNode] = []
    for node in graph.actions:
        actions.append(
            schemas.ActionPlanNode(
                step_id=node.step_id,
                type=node.type.value,
                params=node.params,
                preconditions=[schemas.ConditionSchema(name=condition.name, description=condition.description) for condition in node.preconditions],
                postconditions=[schemas.ConditionSchema(name=condition.name, description=condition.description) for condition in node.postconditions],
                timeout=node.timeout,
                risk=node.risk.value,
            )
        )
    return actions


def _schema_actions_to_graph(actions: List[schemas.ActionPlanNode]) -> ActionGraph:
    payload = [
        {
            "step_id": action.step_id,
            "type": action.type,
            "params": action.params,
            "preconditions": [condition.dict() for condition in action.preconditions],
            "postconditions": [condition.dict() for condition in action.postconditions],
            "timeout": action.timeout,
            "risk": action.risk,
        }
        for action in actions
    ]
    return ActionGraph.from_actions(payload)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.on_event("startup")
def startup_event() -> None:
    init_db()


@app.get("/health")
def healthcheck() -> dict[str, str]:
    return {"status": "ok", "timestamp": datetime.utcnow().isoformat()}


@app.get("/settings", response_model=schemas.SettingsRead)
def read_settings():
    settings = settings_store.load()
    return schemas.SettingsRead(auto_update_enabled=settings.auto_update_enabled)


@app.post("/settings", response_model=schemas.SettingsRead)
def update_settings(payload: schemas.SettingsUpdate):
    settings = settings_store.save(Settings(auto_update_enabled=payload.auto_update_enabled))
    return schemas.SettingsRead(auto_update_enabled=settings.auto_update_enabled)


@app.post("/recipes", response_model=schemas.RecipeRead)
def create_recipe(payload: schemas.RecipeCreate, db: Session = Depends(get_db)):
    if crud.get_recipe_by_name(db, payload.name):
        raise HTTPException(status_code=409, detail="Recipe name already exists")
    recipe = crud.create_recipe(db, name=payload.name, version=payload.version, json=payload.json)
    if payload.anchors:
        for anchor in payload.anchors:
            crud.add_anchor(
                db,
                recipe,
                step_id=anchor.step_id,
                kind=anchor.kind,
                data_blob=anchor.data_blob,
                quality_score=anchor.quality_score,
            )
    if payload.params:
        for param in payload.params:
            crud.add_parameter(db, recipe, key=param.key, default_value=param.default_value)
    db.commit()
    db.refresh(recipe)
    _ = list(recipe.anchors)
    _ = list(recipe.params)
    return recipe


@app.get("/recipes", response_model=List[schemas.RecipeRead])
def list_recipes(db: Session = Depends(get_db)):
    return crud.list_recipes(db)


@app.get("/recipes/search", response_model=List[schemas.RecipeSearchResponse])
def search_recipes(query: str = Query(..., min_length=2), db: Session = Depends(get_db)):
    results = recipe_manager.search(db, query)
    return [schemas.RecipeSearchResponse(id=item.id, name=item.name, version=item.version, score=item.score) for item in results]


@app.get("/recipes/{recipe_id}", response_model=schemas.RecipeRead)
def get_recipe(recipe_id: int, db: Session = Depends(get_db)):
    recipe = crud.get_recipe_by_id(db, recipe_id)
    if not recipe:
        raise HTTPException(status_code=404, detail="Recipe not found")
    return recipe


@app.post("/recipes/{recipe_id}/duplicate", response_model=schemas.RecipeRead)
def duplicate_recipe(recipe_id: int, payload: schemas.RecipeDuplicateRequest, db: Session = Depends(get_db)):
    if crud.get_recipe_by_name(db, payload.name):
        raise HTTPException(status_code=409, detail="Recipe name already exists")
    try:
        clone = recipe_manager.duplicate(db, recipe_id, name=payload.name)
    except ValueError:
        raise HTTPException(status_code=404, detail="Recipe not found")
    return clone


@app.get("/recipes/{recipe_id}/export", response_model=schemas.RecipeExportResponse)
def export_recipe(recipe_id: int, db: Session = Depends(get_db)):
    try:
        bundle = recipe_manager.export_recipe(db, recipe_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Recipe not found")
    return schemas.RecipeExportResponse(
        name=bundle["name"],
        version=bundle["version"],
        json=bundle["json"],
        anchors=[schemas.AnchorCreate(**anchor) for anchor in bundle["anchors"]],
        params=[schemas.ParameterCreate(**param) for param in bundle["params"]],
    )


@app.post("/recipes/import", response_model=schemas.RecipeRead)
def import_recipe(payload: schemas.RecipeImportRequest, db: Session = Depends(get_db)):
    if crud.get_recipe_by_name(db, payload.name):
        raise HTTPException(status_code=409, detail="Recipe name already exists")
    recipe = recipe_manager.import_recipe(
        db,
        {
            "name": payload.name,
            "version": payload.version,
            "json": payload.json,
            "anchors": [anchor.dict() for anchor in payload.anchors],
            "params": [param.dict() for param in payload.params],
        },
    )
    return recipe


@app.patch("/recipes/{recipe_id}", response_model=schemas.RecipeRead)
def update_recipe(recipe_id: int, payload: schemas.RecipeUpdate, db: Session = Depends(get_db)):
    recipe = crud.get_recipe_by_id(db, recipe_id)
    if not recipe:
        raise HTTPException(status_code=404, detail="Recipe not found")
    crud.update_recipe(db, recipe, **payload.dict(exclude_unset=True))
    db.commit()
    db.refresh(recipe)
    return recipe


@app.delete("/recipes/{recipe_id}", status_code=204)
def delete_recipe(recipe_id: int, db: Session = Depends(get_db)):
    recipe = crud.get_recipe_by_id(db, recipe_id)
    if not recipe:
        raise HTTPException(status_code=404, detail="Recipe not found")
    crud.delete_recipe(db, recipe)
    db.commit()
    return None


@app.post("/recipes/{recipe_id}/runs", response_model=schemas.RunRead)
def log_run(recipe_id: int, payload: schemas.RunCreate, db: Session = Depends(get_db)):
    recipe = crud.get_recipe_by_id(db, recipe_id)
    if not recipe:
        raise HTTPException(status_code=404, detail="Recipe not found")
    run = crud.create_run(
        db,
        recipe,
        mode=payload.mode,
        status=payload.status,
        duration_ms=payload.duration_ms,
        steps_ok=payload.steps_ok,
        steps_fail=payload.steps_fail,
        log_path=payload.log_path,
    )
    db.commit()
    db.refresh(run)
    return run


@app.get("/recipes/{recipe_id}/runs", response_model=List[schemas.RunRead])
def list_runs(recipe_id: int, db: Session = Depends(get_db)):
    recipe = crud.get_recipe_by_id(db, recipe_id)
    if not recipe:
        raise HTTPException(status_code=404, detail="Recipe not found")
    return crud.list_runs(db, recipe)


@app.post("/anchors/score", response_model=schemas.ScoreResponse)
def score_anchor(payload: schemas.ScoreRequest):
    evidence = AnchorEvidence(
        tree=payload.tree,
        text=payload.text,
        icon=payload.icon,
        semantic=payload.semantic,
        geometry_bonus=payload.geometry_bonus,
    )
    candidate = AnchorCandidate(
        candidate_id="adhoc",
        bounds=tuple(payload.bounds or (0, 0, 0, 0)),
        evidence=evidence,
        sources=set(payload.sources),
        metadata={"texts": []},
    )
    masks = masks_from_configs(payload.masks or [])
    scored = score_candidate(candidate, masks=masks)
    return schemas.ScoreResponse(
        score=scored.score,
        vote_passed=scored.vote_passed,
        rejected_by_mask=scored.rejected_by_mask,
        messages=scored.messages,
    )


@app.post("/recorder/steps")
def build_steps(events: list[dict]):
    recorder = create_recorder()
    for event in events:
        recorder.record(event.get("type", "unknown"), **event.get("payload", {}))
    steps = recorder.flush()
    return {"steps": [step.serialize() for step in steps]}


@app.get("/recorder/drafts", response_model=List[schemas.RecipeDraftRead])
def list_drafts():
    drafts: List[schemas.RecipeDraftRead] = []
    for path in recipe_manager.list_drafts():
        data = recipe_manager.load_draft(path)
        draft = _draft_from_dict(data)
        drafts.append(_draft_to_schema(path, draft))
    return drafts


@app.post("/recorder/drafts", response_model=schemas.RecorderDraftResponse)
def create_draft(payload: schemas.RecorderDraftRequest):
    recorder = create_recorder()
    for event in payload.events:
        recorder.record(event.get("type", "unknown"), **event.get("payload", {}))
    draft = recorder.build_draft(
        payload.name,
        version=payload.version,
        metadata=payload.metadata,
        parameters=payload.parameters,
    )
    path = recorder.persist_draft(
        payload.name,
        version=payload.version,
        metadata=payload.metadata,
        parameters=payload.parameters,
        draft=draft,
    )
    return schemas.RecorderDraftResponse(path=str(path), draft=_draft_to_schema(path, draft))


@app.post("/planner/compile", response_model=schemas.CompilePlanResponse)
def compile_plan(payload: schemas.CompilePlanRequest):
    graph, warnings = ActionGraph.from_steps(payload.steps, registry=DEFAULT_REGISTRY, prefix=payload.prefix)
    return schemas.CompilePlanResponse(actions=_graph_to_schema_actions(graph), warnings=warnings)


@app.post("/planner/describe", response_model=schemas.DescribePlanResponse)
def describe_plan(payload: schemas.DescribePlanRequest):
    result = describe_engine.describe(payload.goal, context=payload.context or {})
    return schemas.DescribePlanResponse(
        actions=_graph_to_schema_actions(result.graph),
        commentary=result.commentary.messages,
        confidence=result.confidence,
        assumptions=result.assumptions,
    )


@app.post("/planner/refine", response_model=schemas.RefinementFeedbackResponse)
def refine_plan(payload: schemas.RefinementFeedbackRequest, db: Session = Depends(get_db)):
    recipe = crud.get_recipe_by_id(db, payload.recipe_id)
    if not recipe:
        raise HTTPException(status_code=404, detail="Recipe not found")
    corrections = [Correction(step_id=item.step_id, message=item.message, applied=item.applied) for item in payload.corrections]
    feedback = RunFeedback(
        recipe_id=payload.recipe_id,
        status=payload.status,
        steps_ok=payload.steps_ok,
        steps_fail=payload.steps_fail,
        corrections=corrections,
    )
    refinement_engine.record(feedback)
    graph, warnings = _graph_from_recipe_json(recipe.json)
    updated_graph, notes = refinement_engine.propose_updates(graph, payload.recipe_id)
    summary = refinement_engine.summary(payload.recipe_id)
    return schemas.RefinementFeedbackResponse(
        summary=summary,
        notes=warnings + notes,
        actions=_graph_to_schema_actions(updated_graph),
    )


@app.get("/recipes/{recipe_id}/plan", response_model=schemas.CompilePlanResponse)
def get_recipe_plan(recipe_id: int, db: Session = Depends(get_db)):
    recipe = crud.get_recipe_by_id(db, recipe_id)
    if not recipe:
        raise HTTPException(status_code=404, detail="Recipe not found")
    graph, warnings = _graph_from_recipe_json(recipe.json)
    return schemas.CompilePlanResponse(actions=_graph_to_schema_actions(graph), warnings=warnings)


@app.post("/recipes/{recipe_id}/plan", response_model=schemas.CompilePlanResponse)
def update_recipe_plan(recipe_id: int, payload: schemas.UpdatePlanRequest, db: Session = Depends(get_db)):
    recipe = crud.get_recipe_by_id(db, recipe_id)
    if not recipe:
        raise HTTPException(status_code=404, detail="Recipe not found")
    graph = _schema_actions_to_graph(payload.actions)
    serialized = json.dumps(_graph_to_recipe_payload(graph))
    crud.update_recipe(db, recipe, json=serialized)
    db.commit()
    db.refresh(recipe)
    return schemas.CompilePlanResponse(actions=_graph_to_schema_actions(graph), warnings=[])


@app.get("/recipes/{recipe_id}/refinement", response_model=schemas.RefinementFeedbackResponse)
def get_refinement_summary(recipe_id: int, db: Session = Depends(get_db)):
    recipe = crud.get_recipe_by_id(db, recipe_id)
    if not recipe:
        raise HTTPException(status_code=404, detail="Recipe not found")
    graph, warnings = _graph_from_recipe_json(recipe.json)
    updated_graph, notes = refinement_engine.propose_updates(graph, recipe_id)
    summary = refinement_engine.summary(recipe_id)
    return schemas.RefinementFeedbackResponse(
        summary=summary,
        notes=warnings + notes,
        actions=_graph_to_schema_actions(updated_graph),
    )


def _to_overlay_boxes(boxes: List[schemas.OverlayBoxPayload]) -> List[OverlayBox]:
    converted: List[OverlayBox] = []
    for box in boxes:
        color = tuple(box.color) if box.color else (22, 163, 74)
        converted.append(OverlayBox(label=box.label, bounds=box.bounds, score=box.score, color=color))
    return converted


@app.post("/overlay/start")
def start_overlay(payload: schemas.OverlayRequest = Body(default=schemas.OverlayRequest())):
    if payload.capture_modifier:
        overlay_renderer.set_passthrough_modifier(payload.capture_modifier)
    if payload.dimmed:
        overlay_renderer.panic(payload.banner)
    elif payload.boxes:
        overlay_renderer.show_boxes(_to_overlay_boxes(payload.boxes), banner=payload.banner)
    elif payload.banner:
        overlay_renderer.show_banner(payload.banner)
    else:
        overlay_renderer.clear()
    return {"status": "visible"}


@app.post("/overlay/stop")
def stop_overlay():
    overlay_renderer.clear()
    return {"status": "stopped"}


@app.post("/executor/fix-step", response_model=schemas.FixStepResponse)
def fix_step(payload: schemas.FixStepRequest):
    info = PerceptionInput(
        handle=payload.handle,
        position=tuple(payload.position) if payload.position else None,
        screenshot=payload.payload.get("screenshot"),
        templates=payload.templates,
        languages=payload.languages,
        prompts=payload.prompts,
        payload=payload.payload,
    )
    candidates = perception_pipeline.observe(info)
    masks = masks_from_configs(payload.payload.get("masks", []))
    scored = select_top_candidates(candidates, min_score=0.3, masks=masks)
    response = [
        schemas.FixStepCandidate(
            label=candidate.candidate.candidate_id,
            score=candidate.score,
            sources=sorted(candidate.candidate.sources),
            anchor=candidate.candidate.metadata,
            messages=candidate.messages,
        )
        for candidate in scored
    ]
    return schemas.FixStepResponse(candidates=response)


@app.get("/locales", response_model=List[schemas.LocalePackRead])
def list_locales(db: Session = Depends(get_db)):
    return crud.list_locale_packs(db)


@app.post("/locales", response_model=schemas.LocalePackRead)
def create_locale(payload: schemas.LocalePackCreate, db: Session = Depends(get_db)):
    pack = crud.add_locale_pack(db, lang=payload.lang, synonyms_json=payload.synonyms_json)
    db.commit()
    db.refresh(pack)
    return pack


@app.get("/recipes/{recipe_id}/params", response_model=List[schemas.ParameterRead])
def list_parameters(recipe_id: int, db: Session = Depends(get_db)):
    recipe = crud.get_recipe_by_id(db, recipe_id)
    if not recipe:
        raise HTTPException(status_code=404, detail="Recipe not found")
    return crud.list_parameters(db, recipe)


@app.get("/recipes/{recipe_id}/anchors", response_model=List[schemas.AnchorRead])
def list_recipe_anchors(recipe_id: int, db: Session = Depends(get_db)):
    recipe = crud.get_recipe_by_id(db, recipe_id)
    if not recipe:
        raise HTTPException(status_code=404, detail="Recipe not found")
    return crud.list_anchors(db, recipe)


@app.get("/recipes/{recipe_id}/deny-masks", response_model=List[schemas.DenyMaskRead])
def list_recipe_deny_masks(recipe_id: int, db: Session = Depends(get_db)):
    recipe = crud.get_recipe_by_id(db, recipe_id)
    if not recipe:
        raise HTTPException(status_code=404, detail="Recipe not found")
    return crud.list_deny_masks(db, recipe)


@app.post("/recipes/{recipe_id}/deny-masks", response_model=schemas.DenyMaskRead)
def create_recipe_deny_mask(recipe_id: int, payload: schemas.DenyMaskCreate, db: Session = Depends(get_db)):
    recipe = crud.get_recipe_by_id(db, recipe_id)
    if not recipe:
        raise HTTPException(status_code=404, detail="Recipe not found")
    mask = crud.add_deny_mask(db, recipe, name=payload.name, config_json=payload.config_json)
    db.commit()
    db.refresh(mask)
    return mask


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


@app.post("/scheduler/jobs", response_model=schemas.SchedulerJobRead)
def schedule_job(payload: schemas.SchedulerJobCreate):
    run_at = _ensure_utc(payload.run_at)
    job = ScheduledJob(id="", recipe_id=payload.recipe_id, run_at=run_at, mode=payload.mode)
    job_id = scheduler.schedule(job)
    if payload.register_task:
        try:
            scheduler.register_with_windows(job)
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    return schemas.SchedulerJobRead(id=job_id, recipe_id=job.recipe_id, run_at=job.run_at, mode=job.mode)


@app.get("/scheduler/jobs", response_model=List[schemas.SchedulerJobRead])
def list_jobs():
    jobs = [schemas.SchedulerJobRead(id=job.id, recipe_id=job.recipe_id, run_at=job.run_at, mode=job.mode) for job in scheduler.jobs.values()]
    return sorted(jobs, key=lambda job: job.run_at)


@app.delete("/scheduler/jobs/{job_id}", status_code=204)
def cancel_job(job_id: str):
    scheduler.cancel(job_id)
    return None


@app.post("/admin/purge")
def purge_endpoint():
    purge_all_data()
    init_db()
    return {"status": "purged"}


__all__ = ["app"]
