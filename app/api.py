from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from app.config import llm_enabled
from app.demos import DEMOS
from app.ir.schema import OptimizationModelIR
from app.ir.validate import validate_ir
from app.modeling.service import modeling_service
from app.platform.delivery import delivery_service
from app.platform.governance import GovernanceError, governance_service
from app.platform.scheduler import SchedulerError, scheduler_service


router = APIRouter(prefix="/api")


def actor_from(header_actor: str | None, body_actor: str | None = None) -> str:
    return (body_actor or header_actor or "访客").strip() or "访客"


class TextModelRequest(BaseModel):
    text: str
    actor: str | None = None
    name: str | None = None


class DemoModelRequest(BaseModel):
    demo_id: str
    params: dict[str, Any] = Field(default_factory=dict)
    actor: str | None = None


class ManualModelRequest(BaseModel):
    ir: dict[str, Any]
    actor: str | None = None
    name: str | None = None


class VersionUpdateRequest(BaseModel):
    ir: dict[str, Any]
    actor: str | None = None
    notes: list[str] = Field(default_factory=list)


class ReviewRequest(BaseModel):
    decision: str
    comment: str = ""
    actor: str | None = None


class SolveRequest(BaseModel):
    time_limit_seconds: float = 10
    actor: str | None = None


class WebhookRequest(BaseModel):
    url: str
    actor: str | None = None


class ValidateRequest(BaseModel):
    ir: dict[str, Any] | None = None
    actor: str | None = None


@router.get("/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "service": "Rose-AI-COP",
        "llm_enabled": llm_enabled(),
        "modeler": modeling_service.status(),
    }


@router.get("/meta")
def meta() -> dict[str, Any]:
    return {
        "responsibility_split": {
            "ai": "理解业务，抽取变量与约束，生成优化模型",
            "cpsat": "对已校验模型做确定性求解",
            "platform": "模型治理、求解调度、结果交付与业务系统集成",
        },
        "modeler": modeling_service.status(),
        "demos": list(DEMOS.values()),
    }


@router.get("/ir/schema")
def ir_schema() -> dict[str, Any]:
    return OptimizationModelIR.model_json_schema()


@router.post("/ir/validate")
def ir_validate(payload: ValidateRequest) -> dict[str, Any]:
    if payload.ir is None:
        raise HTTPException(400, "需要提供 ir")
    return validate_ir(payload.ir).as_dict()


@router.get("/demos")
def list_demos() -> dict[str, Any]:
    return {"items": list(DEMOS.values())}


@router.post("/models/from-text")
def create_from_text(payload: TextModelRequest, x_actor: str | None = Header(default=None)) -> dict[str, Any]:
    actor = actor_from(x_actor, payload.actor)
    if not payload.text.strip():
        raise HTTPException(400, "请输入业务问题")
    draft = modeling_service.from_text(payload.text)
    model = governance_service.create_model(
        ir=draft.ir,
        actor=actor,
        source=draft.source,
        notes=draft.notes,
        name=payload.name,
    )
    return {"model": model, "draft": draft.as_dict()}


@router.post("/models/from-demo")
def create_from_demo(payload: DemoModelRequest, x_actor: str | None = Header(default=None)) -> dict[str, Any]:
    actor = actor_from(x_actor, payload.actor)
    try:
        draft = modeling_service.from_demo(payload.demo_id, payload.params)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    model = governance_service.create_model(
        ir=draft.ir,
        actor=actor,
        source=draft.source,
        notes=draft.notes,
    )
    return {"model": model, "draft": draft.as_dict()}


@router.post("/models")
def create_manual(payload: ManualModelRequest, x_actor: str | None = Header(default=None)) -> dict[str, Any]:
    actor = actor_from(x_actor, payload.actor)
    draft = modeling_service.from_ir(payload.ir, source="manual")
    model = governance_service.create_model(
        ir=draft.ir,
        actor=actor,
        source="manual",
        notes=draft.notes,
        name=payload.name,
    )
    return {"model": model, "draft": draft.as_dict()}


@router.get("/models")
def list_models() -> dict[str, Any]:
    return {"items": governance_service.list_models()}


@router.get("/models/{model_id}")
def get_model(model_id: str) -> dict[str, Any]:
    model = governance_service.get_model(model_id)
    if model is None:
        raise HTTPException(404, "模型不存在")
    return model


@router.get("/models/{model_id}/versions/{version}")
def get_version(model_id: str, version: int) -> dict[str, Any]:
    item = governance_service.get_version(model_id, version)
    if item is None:
        raise HTTPException(404, "模型版本不存在")
    return item


@router.post("/models/{model_id}/versions")
def add_version(
    model_id: str,
    payload: VersionUpdateRequest,
    x_actor: str | None = Header(default=None),
) -> dict[str, Any]:
    actor = actor_from(x_actor, payload.actor)
    draft = modeling_service.from_ir(payload.ir, source="manual")
    try:
        version = governance_service.add_version(
            model_id,
            ir=draft.ir,
            actor=actor,
            source="manual",
            notes=payload.notes or draft.notes,
        )
    except GovernanceError as exc:
        raise HTTPException(404, str(exc)) from exc
    return version


@router.post("/models/{model_id}/versions/{version}/validate")
def validate_version(
    model_id: str,
    version: int,
    payload: ValidateRequest | None = None,
    x_actor: str | None = Header(default=None),
) -> dict[str, Any]:
    actor = actor_from(x_actor, payload.actor if payload else None)
    try:
        return governance_service.validate_version(model_id, version, actor)
    except GovernanceError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/models/{model_id}/versions/{version}/review")
def review_version(
    model_id: str,
    version: int,
    payload: ReviewRequest,
    x_actor: str | None = Header(default=None),
) -> dict[str, Any]:
    actor = actor_from(x_actor, payload.actor)
    try:
        return governance_service.review_version(
            model_id,
            version,
            actor=actor,
            decision=payload.decision,
            comment=payload.comment,
        )
    except GovernanceError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/models/{model_id}/versions/{version}/solve")
def solve_version(
    model_id: str,
    version: int,
    payload: SolveRequest,
    x_actor: str | None = Header(default=None),
) -> dict[str, Any]:
    actor = actor_from(x_actor, payload.actor)
    try:
        return scheduler_service.enqueue(
            model_id=model_id,
            version=version,
            actor=actor,
            time_limit_seconds=payload.time_limit_seconds,
        )
    except SchedulerError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/jobs")
def list_jobs() -> dict[str, Any]:
    return {"items": scheduler_service.list_jobs()}


@router.get("/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    job = scheduler_service.get_job(job_id)
    if job is None:
        raise HTTPException(404, "求解任务不存在")
    return job


@router.get("/audit")
def list_audit(limit: int = 100) -> dict[str, Any]:
    return {"items": governance_service.list_audit(limit=limit)}


@router.post("/webhooks")
def register_webhook(payload: WebhookRequest, x_actor: str | None = Header(default=None)) -> dict[str, Any]:
    actor = actor_from(x_actor, payload.actor)
    if not payload.url.startswith(("http://", "https://")):
        raise HTTPException(400, "Webhook URL 必须以 http:// 或 https:// 开头")
    return delivery_service.register_webhook(payload.url, actor)


@router.get("/webhooks")
def list_webhooks() -> dict[str, Any]:
    return {"items": delivery_service.list_webhooks(), "deliveries": delivery_service.list_deliveries()}
