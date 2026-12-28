"""EVAC-GRID FastAPI 指挥中台服务（单容器托管 /api/*、跨实例无状态签发卡与静态前端）。"""

from __future__ import annotations

from collections import defaultdict, deque
import io
import os
from pathlib import Path
import time
from typing import Literal
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, Field
import segno

from app.agents import (
    BilingualDebateOutput,
    HazardVisionAssessment,
    analyze_field_photo,
    run_adk_debate,
)
from app.approval_store import ApprovalConflictError, claim_session_approval
from app.gis import BigQueryGisTrace, query_nearby_facilities
from app.solver import (
    ArbitrationResult,
    RoadblockEvent,
    build_issued_snapshot,
    render_citizen_card_html,
    render_issued_card_from_snapshot,
    sign_issued_card,
    sign_pending_approval,
    solve_arbitration,
    verify_issued_card_token,
    verify_pending_approval_token,
)
from app.solver.santa_barbara import (
    EDGES,
    FIRE_ORIGIN,
    NODES,
    SCENARIO_ID,
    SCENARIO_NAME,
    SHELTERS,
    ZONES,
)

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

FRONTEND_INDEX = Path(__file__).resolve().parents[2] / "frontend" / "index.html"
MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 单张现场照片上限 5MB

app = FastAPI(
    title="EVAC-GRID Command API",
    version="0.4.0",
    description="Real-time disaster evacuation multi-agent orchestration (Google ADK + Vertex AI + BigQuery GIS).",
)


class SessionState(BaseModel):
    """两段式指挥审批会话状态（待批预览与已签发严格隔离，附跨实例审批令牌）。"""

    session_id: str
    approval_token: str
    status: Literal["awaiting_commander_approval", "no_feasible_plan", "approved"]
    approved_plan_id: Literal["plan_a", "plan_b"] | None = None
    arbitration: ArbitrationResult
    debate: BilingualDebateOutput
    vision: HazardVisionAssessment | None = None
    gis_trace: BigQueryGisTrace | None = None


class PhotoAnalysisResponse(BaseModel):
    """现场照片识别响应：严格区分检测到真实险情、未发现险情与上游不可用三种状态。"""

    vision: HazardVisionAssessment
    triggered_arbitration: bool
    session: SessionState | None = None


class ApproveRequest(BaseModel):
    """指挥官拍板请求（支持跨实例传入 approval_token 无状态完成审批）。"""

    session_id: str
    selected_plan_id: Literal["plan_a", "plan_b"]
    lang: Literal["en", "zh"] = "en"
    approval_token: str | None = None


class CitizenCardMeta(BaseModel):
    """已签发的单社区不可变离线市民卡元数据（跨进程/多实例永久有效）。"""

    zone_id: str
    zone_name: str
    shelter_name: str
    card_token: str
    card_url: str
    qr_url: str
    payload_bytes: int = Field(..., lt=15360)


class ApproveResponse(BaseModel):
    """指挥官拍板响应，附全社区不可变签发卡固定 URL 与二维码链接。"""

    session_id: str
    status: Literal["approved"]
    approved_plan_id: Literal["plan_a", "plan_b"]
    citizen_cards: list[CitizenCardMeta]


_SESSIONS: dict[str, SessionState] = {}
_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


def _enforce_rate_limit(request: Request) -> None:
    """单 IP 滑动窗口限流（专护 Vertex AI 付费接口，适配 Cloud Run X-Forwarded-For）。"""
    limit = int(os.getenv("RATE_LIMIT_PER_MINUTE", "20"))
    if limit <= 0:
        return
    xff = request.headers.get("x-forwarded-for", "")
    client_ip = (xff.split(",")[0].strip() if xff else "") or (
        request.client.host if request.client else "unknown"
    )
    now = time.monotonic()
    bucket = _RATE_BUCKETS[client_ip]
    while bucket and now - bucket[0] > 60.0:
        bucket.popleft()
    if len(bucket) >= limit:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded ({limit} requests/min per IP).",
            headers={"Retry-After": "60"},
        )
    bucket.append(now)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Cloud Run 存活探针接口。"""
    return {"status": "ok", "service": "evac-grid", "version": "0.4.0"}


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    """返回极简 SVG 图标，消除浏览器默认 /favicon.ico 404 控制台报错。"""
    svg = "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'><rect width='16' height='16' fill='#0a0b0d'/><rect x='3' y='3' width='10' height='10' fill='#e5f936'/></svg>"
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/")
def serve_frontend() -> FileResponse:
    """单容器直接托管指挥大屏前端入口。"""
    if not FRONTEND_INDEX.exists():
        raise HTTPException(status_code=404, detail="Frontend index.html not found")
    return FileResponse(FRONTEND_INDEX)


@app.get("/api/scenario")
def get_scenario() -> dict:
    """返回圣巴巴拉沿海山火走廊的真实地理底座，供前端地图初始化。"""
    return {
        "scenario_id": SCENARIO_ID,
        "scenario_name": SCENARIO_NAME,
        "fire_origin": FIRE_ORIGIN.model_dump(),
        "nodes": [n.model_dump() for n in NODES],
        "edges": [e.model_dump() for e in EDGES],
        "zones": [z.model_dump() for z in ZONES],
        "shelters": [s.model_dump() for s in SHELTERS],
    }


@app.get("/api/gis/nearby", response_model=BigQueryGisTrace)
def get_gis_nearby(radius_m: int = Query(8500, ge=1000, le=25000)) -> BigQueryGisTrace:
    """执行 BigQuery GIS ST_DWITHIN 空间查询并返回可审计的 GoogleSQL 与设施列表。"""
    return query_nearby_facilities(lat=FIRE_ORIGIN.lat, lng=FIRE_ORIGIN.lng, radius_m=radius_m)


@app.post("/api/arbitrate", response_model=SessionState)
async def arbitrate_roadblock(
    request: Request,
    event: RoadblockEvent | None = None,
) -> SessionState:
    """
    第一段：注入突发封路 -> BigQuery GIS 空间核查 + 确定性求解器计算 Ghost / Plan A / Plan B
    -> Google ADK ParallelAgent 并发生成双语冲突论点 -> 暂停等待指挥官拍板。
    """
    _enforce_rate_limit(request)
    result = solve_arbitration(event)
    gis_trace = query_nearby_facilities(lat=FIRE_ORIGIN.lat, lng=FIRE_ORIGIN.lng, radius_m=8500)
    debate = await run_adk_debate(result)
    session_id = f"evac-{uuid4().hex[:8]}"
    approval_token = sign_pending_approval(session_id, result)
    state = SessionState(
        session_id=session_id,
        approval_token=approval_token,
        status="awaiting_commander_approval" if result.has_feasible_plan else "no_feasible_plan",
        approved_plan_id=None,
        arbitration=result,
        debate=debate,
        vision=None,
        gis_trace=gis_trace,
    )
    _SESSIONS[session_id] = state
    return state


@app.post("/api/analyze-photo", response_model=PhotoAnalysisResponse)
async def analyze_photo_and_arbitrate(
    request: Request,
    file: UploadFile = File(...),
    hint_edge_id: str = Form("e_192_foothill"),
) -> PhotoAnalysisResponse:
    """
    市民现场照片多模态入口：
    - 仅当 Vertex AI 真实识别到有效路障（status='hazard_detected'）时才触发封路重算与 ADK 博弈；
    - 未发现险情（no_hazard_detected）或上游不可用（vision_unavailable）均保持原场景不变，绝不伪造封路。
    """
    _enforce_rate_limit(request)
    mime = file.content_type or "image/jpeg"
    if not mime.startswith("image/"):
        raise HTTPException(status_code=400, detail="Only image uploads are supported.")

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded image is empty.")
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Image exceeds 5MB limit.")

    vision = analyze_field_photo(raw_bytes, mime_type=mime, hint_edge_id=hint_edge_id)
    if vision.status != "hazard_detected":
        return PhotoAnalysisResponse(
            vision=vision,
            triggered_arbitration=False,
            session=None,
        )

    event = RoadblockEvent(
        blocked_edge_ids=[vision.suggested_edge_id],
        cause=vision.cause_en,
        severity=vision.severity,
        fire_speed_factor=vision.fire_speed_factor,
    )
    result = solve_arbitration(event)
    gis_trace = query_nearby_facilities(lat=FIRE_ORIGIN.lat, lng=FIRE_ORIGIN.lng, radius_m=8500)
    debate = await run_adk_debate(result)

    session_id = f"evac-{uuid4().hex[:8]}"
    approval_token = sign_pending_approval(session_id, result)
    state = SessionState(
        session_id=session_id,
        approval_token=approval_token,
        status="awaiting_commander_approval" if result.has_feasible_plan else "no_feasible_plan",
        approved_plan_id=None,
        arbitration=result,
        debate=debate,
        vision=vision,
        gis_trace=gis_trace,
    )
    _SESSIONS[session_id] = state
    return PhotoAnalysisResponse(
        vision=vision,
        triggered_arbitration=True,
        session=state,
    )


@app.post("/api/approve", response_model=ApproveResponse)
def approve_plan(req: ApproveRequest) -> ApproveResponse:
    """
    第二段：指挥官一键拍板生效方案（跨实例无状态 approval_token + 共享原子首次批准记录）。
    - 同会话重复拍板同一方案（任意实例/重启后）：幂等返回完全相同的已签发不可变卡 URL；
    - 同会话尝试改批不同方案（任意实例/并发/重启后）：返回 409 Conflict 保护旧方案唯一性；
    - 拒绝批准不可行方案（400）。
    """
    snapshots = []
    if req.approval_token:
        try:
            pending = verify_pending_approval_token(req.approval_token)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if pending.session_id != req.session_id:
            raise HTTPException(status_code=400, detail="Approval token session_id mismatch.")

        if req.selected_plan_id == "plan_a":
            if not pending.plan_a_feasible:
                raise HTTPException(status_code=400, detail=f"Cannot approve infeasible plan 'plan_a': {pending.plan_a_reason}")
            snapshots = pending.plan_a_cards
        else:
            if not pending.plan_b_feasible:
                raise HTTPException(status_code=400, detail=f"Cannot approve infeasible plan 'plan_b': {pending.plan_b_reason}")
            snapshots = pending.plan_b_cards
    else:
        state = _SESSIONS.get(req.session_id)
        if state is None:
            raise HTTPException(
                status_code=404,
                detail=f"Session not found in this instance: {req.session_id}. Supply approval_token for stateless cross-instance approval.",
            )
        pending = verify_pending_approval_token(state.approval_token)
        if req.selected_plan_id == "plan_a":
            if not pending.plan_a_feasible:
                raise HTTPException(status_code=400, detail=f"Cannot approve infeasible plan 'plan_a': {pending.plan_a_reason}")
            snapshots = pending.plan_a_cards
        else:
            if not pending.plan_b_feasible:
                raise HTTPException(status_code=400, detail=f"Cannot approve infeasible plan 'plan_b': {pending.plan_b_reason}")
            snapshots = pending.plan_b_cards

    # 跨实例共享原子记录：首次批准锁定方案，同方案幂等，不同方案返回 409 Conflict
    try:
        claim_session_approval(req.session_id, req.selected_plan_id)
    except ApprovalConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    if req.session_id in _SESSIONS:
        _SESSIONS[req.session_id].status = "approved"
        _SESSIONS[req.session_id].approved_plan_id = req.selected_plan_id

    cards: list[CitizenCardMeta] = []
    for snapshot in snapshots:
        token = sign_issued_card(snapshot)
        _html, size_bytes = render_issued_card_from_snapshot(snapshot, lang=req.lang)
        card_url = f"/api/issued-card/{token}?lang={req.lang}"
        cards.append(
            CitizenCardMeta(
                zone_id=snapshot.zone_id,
                zone_name=snapshot.zone_name,
                shelter_name=snapshot.shelter_name,
                card_token=token,
                card_url=card_url,
                qr_url=f"/api/qr.svg?path={card_url}",
                payload_bytes=size_bytes,
            )
        )

    return ApproveResponse(
        session_id=req.session_id,
        status="approved",
        approved_plan_id=req.selected_plan_id,
        citizen_cards=cards,
    )


@app.get("/api/preview-card/{zone_id}", response_class=HTMLResponse)
def get_preview_citizen_card(
    zone_id: str,
    plan: Literal["plan_a", "plan_b"] = Query("plan_b"),
    blocked: str = Query("e_192_foothill"),
    fire_speed: float = Query(1.0, ge=0.5, le=2.0),
    lang: Literal["en", "zh"] = Query("en"),
) -> HTMLResponse:
    """待批预览市民卡入口：明确显示 PREVIEW / 待批预览状态，不代表已签发。"""
    blocked_ids = [b.strip() for b in blocked.split(",") if b.strip()]
    res = solve_arbitration(
        RoadblockEvent(blocked_edge_ids=blocked_ids, severity="full", fire_speed_factor=fire_speed)
    )
    target_plan = res.plan_a if plan == "plan_a" else res.plan_b
    if not target_plan.feasible:
        raise HTTPException(
            status_code=409,
            detail=f"Selected plan '{plan}' is infeasible under current blockages.",
        )

    try:
        html, size_bytes = render_citizen_card_html(
            target_plan, zone_id, lang=lang, card_status="preview"
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return HTMLResponse(
        content=html,
        headers={
            "X-Payload-Bytes": str(size_bytes),
            "X-Card-Status": "preview",
        },
    )


@app.get("/api/issued-card/{token}", response_class=HTMLResponse)
def get_issued_citizen_card(
    token: str,
    lang: Literal["en", "zh"] = Query("en"),
) -> HTMLResponse:
    """
    正式已签发市民卡入口（完全无状态 HMAC 验签）：
    跨新 Python 进程、Cloud Run 多实例与重启永久返回 200，严格绑定批准时的方案与路径。
    """
    try:
        snapshot = verify_issued_card_token(token)
        html, size_bytes = render_issued_card_from_snapshot(snapshot, lang=lang)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return HTMLResponse(
        content=html,
        headers={
            "X-Payload-Bytes": str(size_bytes),
            "X-Card-Status": "issued",
            "Cache-Control": "public, max-age=3600",
        },
    )


@app.get("/api/qr.svg")
def generate_citizen_card_qr(
    request: Request,
    path: str = Query(..., description="Relative issued citizen card path starting with /api/issued-card/"),
) -> Response:
    """为正式已签发的 <15KB 离线市民卡生成纯黑白矢量 QR 二维码（严格拒绝待批预览与外部 URL）。"""
    if not path.startswith("/api/issued-card/") or "://" in path:
        raise HTTPException(
            status_code=400,
            detail="QR codes may only point to issued citizen cards (/api/issued-card/...).",
        )
    base = str(request.base_url).rstrip("/")
    target_url = f"{base}{path}"
    qr = segno.make(target_url, error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="svg", scale=4, border=2, dark="#000000", light="#ffffff", xmldecl=False)
    return Response(content=buf.getvalue(), media_type="image/svg+xml")
