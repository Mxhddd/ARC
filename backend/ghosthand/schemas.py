"""Pydantic schemas exposed via the API."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field


class ParameterBase(BaseModel):
    key: str
    default_value: Optional[str] = None


class ParameterCreate(ParameterBase):
    pass


class ParameterRead(ParameterBase):
    id: int

    class Config:
        orm_mode = True


class AnchorBase(BaseModel):
    step_id: str
    kind: str
    data_blob: Dict[str, Any]
    quality_score: int = Field(ge=0, le=100)


class AnchorCreate(AnchorBase):
    pass


class AnchorRead(AnchorBase):
    id: int
    updated_at: datetime

    class Config:
        orm_mode = True


class RecipeBase(BaseModel):
    name: str
    version: str = "1.0.0"
    json: str


class RecipeCreate(RecipeBase):
    anchors: Optional[List[AnchorCreate]] = None
    params: Optional[List[ParameterCreate]] = None


class RecipeUpdate(BaseModel):
    name: Optional[str] = None
    version: Optional[str] = None
    json: Optional[str] = None


class RecipeRead(RecipeBase):
    id: int
    created_at: datetime
    updated_at: datetime
    anchors: List[AnchorRead] = []
    params: List[ParameterRead] = []

    class Config:
        orm_mode = True


class RunBase(BaseModel):
    mode: str
    status: str
    duration_ms: int
    steps_ok: int
    steps_fail: int
    log_path: Optional[str] = None


class RunCreate(RunBase):
    pass


class RunRead(RunBase):
    id: int
    started_at: datetime

    class Config:
        orm_mode = True


class ConditionSchema(BaseModel):
    name: str
    description: str


class ActionPlanNode(BaseModel):
    step_id: str
    type: str
    params: Dict[str, Any] = Field(default_factory=dict)
    preconditions: List[ConditionSchema] = Field(default_factory=list)
    postconditions: List[ConditionSchema] = Field(default_factory=list)
    timeout: Optional[float] = None
    risk: str = "medium"


class CompilePlanRequest(BaseModel):
    steps: List[Dict[str, Any]]
    prefix: str = "step"


class CompilePlanResponse(BaseModel):
    actions: List[ActionPlanNode]
    warnings: List[str] = Field(default_factory=list)


class DescribePlanRequest(BaseModel):
    goal: str
    context: Optional[Dict[str, Any]] = None


class DescribePlanResponse(BaseModel):
    actions: List[ActionPlanNode]
    commentary: List[str] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    assumptions: List[str] = Field(default_factory=list)


class UpdatePlanRequest(BaseModel):
    actions: List[ActionPlanNode]


class LocalePackBase(BaseModel):
    lang: str
    synonyms_json: Dict[str, Any]


class LocalePackCreate(LocalePackBase):
    pass


class LocalePackRead(LocalePackBase):
    id: int

    class Config:
        orm_mode = True


class DenyMaskBase(BaseModel):
    name: str
    config_json: Dict[str, Any]


class DenyMaskCreate(DenyMaskBase):
    pass


class DenyMaskRead(DenyMaskBase):
    id: int

    class Config:
        orm_mode = True


class ScoreRequest(BaseModel):
    tree: float
    text: float
    icon: float
    semantic: float
    geometry_bonus: float = 0.0
    sources: List[str] = Field(default_factory=list)
    bounds: Optional[Tuple[int, int, int, int]] = None
    masks: Optional[List[Dict[str, Any]]] = None


class ScoreResponse(BaseModel):
    score: float
    vote_passed: bool
    rejected_by_mask: bool
    messages: List[str]


class OverlayBoxPayload(BaseModel):
    label: str
    bounds: Tuple[int, int, int, int]
    score: float = 1.0
    color: Optional[Tuple[int, int, int]] = None


class OverlayRequest(BaseModel):
    banner: Optional[str] = None
    boxes: List[OverlayBoxPayload] = Field(default_factory=list)
    dimmed: bool = False
    capture_modifier: Optional[str] = None


class SchedulerJobCreate(BaseModel):
    recipe_id: int
    run_at: datetime
    mode: str = "assist"
    register_task: bool = False


class SchedulerJobRead(BaseModel):
    id: str
    recipe_id: int
    run_at: datetime
    mode: str


class RecipeSearchResponse(BaseModel):
    id: int
    name: str
    version: str
    score: float


class RecipeDuplicateRequest(BaseModel):
    name: str


class RecipeImportRequest(BaseModel):
    name: str
    version: str
    json: str
    anchors: List[AnchorCreate] = Field(default_factory=list)
    params: List[ParameterCreate] = Field(default_factory=list)


class RecipeExportResponse(BaseModel):
    name: str
    version: str
    json: str
    anchors: List[AnchorCreate]
    params: List[ParameterCreate]


class RecipeDraftRead(BaseModel):
    name: str
    version: str
    path: str
    created_at: datetime
    parameters: Dict[str, Any]
    steps: List[Dict[str, Any]]


class SettingsRead(BaseModel):
    auto_update_enabled: bool = False


class SettingsUpdate(BaseModel):
    auto_update_enabled: bool


class FixStepCandidate(BaseModel):
    label: str
    score: float
    sources: List[str]
    anchor: Dict[str, Any]
    messages: List[str] = Field(default_factory=list)


class FixStepRequest(BaseModel):
    step_id: str
    payload: Dict[str, Any] = Field(default_factory=dict)
    handle: Optional[int] = None
    position: Optional[Tuple[int, int]] = None
    templates: List[Tuple[str, Any]] = Field(default_factory=list)
    languages: List[str] = Field(default_factory=lambda: ["eng"])
    prompts: List[str] = Field(default_factory=list)


class FixStepResponse(BaseModel):
    candidates: List[FixStepCandidate]


class RecorderDraftRequest(BaseModel):
    name: str
    version: str = "0.1"
    events: List[Dict[str, Any]]
    metadata: Dict[str, Any] = Field(default_factory=dict)
    parameters: Dict[str, str] = Field(default_factory=dict)


class RecorderDraftResponse(BaseModel):
    path: str
    draft: RecipeDraftRead


class RefinementCorrection(BaseModel):
    step_id: str
    message: str
    applied: bool = False


class RefinementFeedbackRequest(BaseModel):
    recipe_id: int
    status: str
    steps_ok: int
    steps_fail: int
    corrections: List[RefinementCorrection] = Field(default_factory=list)


class RefinementFeedbackResponse(BaseModel):
    summary: Dict[str, Any]
    notes: List[str]
    actions: List[ActionPlanNode]


__all__ = [
    "ActionPlanNode",
    "AnchorCreate",
    "AnchorRead",
    "CompilePlanRequest",
    "CompilePlanResponse",
    "ConditionSchema",
    "DenyMaskCreate",
    "DenyMaskRead",
    "DescribePlanRequest",
    "DescribePlanResponse",
    "FixStepCandidate",
    "FixStepRequest",
    "FixStepResponse",
    "LocalePackCreate",
    "LocalePackRead",
    "OverlayBoxPayload",
    "OverlayRequest",
    "ParameterCreate",
    "ParameterRead",
    "RecipeCreate",
    "RecipeDraftRead",
    "RecipeDuplicateRequest",
    "RecipeExportResponse",
    "RecipeImportRequest",
    "RecipeRead",
    "RecipeSearchResponse",
    "RecipeUpdate",
    "RecorderDraftRequest",
    "RecorderDraftResponse",
    "RefinementCorrection",
    "RefinementFeedbackRequest",
    "RefinementFeedbackResponse",
    "RunCreate",
    "RunRead",
    "SchedulerJobCreate",
    "SchedulerJobRead",
    "ScoreRequest",
    "ScoreResponse",
    "SettingsRead",
    "SettingsUpdate",
    "UpdatePlanRequest",
]
