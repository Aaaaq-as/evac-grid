"""灾区 3G 弱网/断网环境专用 <15KB 离线高对比黑白矢量市民撤离卡（支持无状态跨实例签发令牌）。"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import hmac
from html import escape
import os
from typing import Literal
import zlib

from pydantic import BaseModel

from .models import ArbitrationResult, EvacuationPlan, ZoneRouteAssignment
from .santa_barbara import NODE_MAP, SHELTER_MAP

MAX_CARD_BYTES = 15 * 1024  # 严格 15KB 红线
_LOCAL_DEV_ONLY_SECRET = "evac-grid-local-dev-only-secret-v1"


class IssuedCardSnapshot(BaseModel):
    """已签发市民卡的不可变快照（经 HMAC-SHA256 签名后可跨实例/跨重启无状态验证）。"""

    session_id: str
    plan_id: Literal["plan_a", "plan_b"]
    zone_id: str
    zone_name: str
    priority: Literal["P0", "P1", "P2"]
    shelter_id: str
    shelter_name: str
    remaining_beds: int
    shelter_capacity: int
    has_medical_power: bool
    path_node_ids: list[str]
    distance_km: float
    clearance_min: float
    issued_at: str


class PendingApprovalPayload(BaseModel):
    """跨实例待批会话不可变载荷：允许实例 A 仲裁、实例 B 无状态拍板、实例 C 读卡。"""

    session_id: str
    created_at: str
    plan_a_feasible: bool
    plan_a_reason: str | None = None
    plan_b_feasible: bool
    plan_b_reason: str | None = None
    plan_a_cards: list[IssuedCardSnapshot]
    plan_b_cards: list[IssuedCardSnapshot]


def is_managed_cloud_run_env() -> bool:
    """检测当前是否运行在 Cloud Run 等托管环境（K_SERVICE / K_REVISION 由平台注入）。"""
    return bool(os.getenv("K_SERVICE") or os.getenv("K_REVISION"))


def _get_signing_secret() -> bytes:
    """
    获取跨实例共享的 HMAC 签名密钥：
    - 托管环境（Cloud Run，存在 K_SERVICE / K_REVISION）必须显式配置 CARD_SIGNING_SECRET（建议通过 Secret Manager 注入），
      缺失或为空时显式抛出 RuntimeError，严禁静默回退默认密钥；
    - 仅纯本地开发/测试环境允许使用本地开发密钥。
    """
    secret = (os.getenv("CARD_SIGNING_SECRET") or "").strip()
    if is_managed_cloud_run_env():
        if not secret or secret == _LOCAL_DEV_ONLY_SECRET or "change-me" in secret.lower():
            raise RuntimeError(
                "CARD_SIGNING_SECRET is missing or insecure in managed Cloud Run environment; "
                "inject a strong secret via Secret Manager (--set-secrets)."
            )
        return secret.encode("utf-8")
    return (secret or _LOCAL_DEV_ONLY_SECRET).encode("utf-8")


def build_issued_snapshot(
    session_id: str,
    plan: EvacuationPlan,
    zone_id: str,
    issued_at: str | None = None,
) -> IssuedCardSnapshot:
    """从指挥官批准的方案中冻结单个社区的不可变签发快照。"""
    if not plan.feasible:
        raise ValueError(f"Cannot issue citizen card for infeasible plan: {plan.plan_id}")
    assignment: ZoneRouteAssignment | None = next(
        (a for a in plan.assignments if a.zone_id == zone_id), None
    )
    if assignment is None:
        raise ValueError(f"Zone not found in plan: {zone_id}")

    shelter = SHELTER_MAP[assignment.shelter_id]
    load = plan.shelter_loads[shelter.id]
    remaining = max(0, shelter.capacity - load)

    return IssuedCardSnapshot(
        session_id=session_id,
        plan_id=plan.plan_id,  # type: ignore[arg-type]
        zone_id=assignment.zone_id,
        zone_name=assignment.zone_name,
        priority=assignment.priority,
        shelter_id=shelter.id,
        shelter_name=assignment.shelter_name,
        remaining_beds=remaining,
        shelter_capacity=shelter.capacity,
        has_medical_power=shelter.has_medical_power,
        path_node_ids=list(assignment.path_node_ids),
        distance_km=assignment.distance_km,
        clearance_min=assignment.clearance_min,
        issued_at=issued_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


def _sign_bytes(raw: bytes) -> str:
    compressed = zlib.compress(raw, level=9)
    payload_b64 = base64.urlsafe_b64encode(compressed).decode("ascii").rstrip("=")
    sig = hmac.new(_get_signing_secret(), payload_b64.encode("ascii"), hashlib.sha256).digest()[:16]
    sig_b64 = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"{payload_b64}.{sig_b64}"


def _verify_bytes(token: str) -> bytes:
    if "." not in token:
        raise ValueError("Malformed signed token.")
    payload_b64, sig_b64 = token.rsplit(".", 1)
    expected = hmac.new(_get_signing_secret(), payload_b64.encode("ascii"), hashlib.sha256).digest()[:16]
    expected_b64 = base64.urlsafe_b64encode(expected).decode("ascii").rstrip("=")
    if not hmac.compare_digest(sig_b64, expected_b64):
        raise ValueError("Invalid token signature.")
    padded = payload_b64 + "=" * (-len(payload_b64) % 4)
    try:
        return zlib.decompress(base64.urlsafe_b64decode(padded.encode("ascii")))
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Corrupted token payload: {exc}") from exc


def sign_pending_approval(session_id: str, arb: ArbitrationResult) -> str:
    """将本次仲裁的候选方案冻结为签名待批令牌，使任意 Cloud Run 实例均可直接完成拍板。"""
    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    plan_a_cards = (
        [build_issued_snapshot(session_id, arb.plan_a, a.zone_id, issued_at=created_at) for a in arb.plan_a.assignments]
        if arb.plan_a.feasible
        else []
    )
    plan_b_cards = (
        [build_issued_snapshot(session_id, arb.plan_b, a.zone_id, issued_at=created_at) for a in arb.plan_b.assignments]
        if arb.plan_b.feasible
        else []
    )
    payload = PendingApprovalPayload(
        session_id=session_id,
        created_at=created_at,
        plan_a_feasible=arb.plan_a.feasible,
        plan_a_reason=arb.plan_a.infeasible_reason,
        plan_b_feasible=arb.plan_b.feasible,
        plan_b_reason=arb.plan_b.infeasible_reason,
        plan_a_cards=plan_a_cards,
        plan_b_cards=plan_b_cards,
    )
    return _sign_bytes(payload.model_dump_json().encode("utf-8"))


def verify_pending_approval_token(token: str) -> PendingApprovalPayload:
    """校验待批会话令牌并还原实例 A 仲裁时的不可变候选方案集合。"""
    raw = _verify_bytes(token)
    try:
        return PendingApprovalPayload.model_validate_json(raw)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Invalid pending approval payload: {exc}") from exc


def sign_issued_card(snapshot: IssuedCardSnapshot) -> str:
    """将不可变签发快照压缩编码并附加 HMAC-SHA256 签名，生成跨进程永久有效的固定令牌。"""
    return _sign_bytes(snapshot.model_dump_json().encode("utf-8"))


def verify_issued_card_token(token: str) -> IssuedCardSnapshot:
    """校验签发令牌完整性并还原不可变快照；任何篡改或伪造均抛出 ValueError。"""
    raw = _verify_bytes(token)
    try:
        return IssuedCardSnapshot.model_validate_json(raw)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Corrupted issued card payload: {exc}") from exc


def _render_card_document(
    *,
    card_status: Literal["preview", "issued"],
    plan_id: str,
    zone_name: str,
    priority: str,
    shelter_id: str,
    shelter_name: str,
    remaining_beds: int,
    shelter_capacity: int,
    has_medical_power: bool,
    path_node_ids: list[str],
    distance_km: float,
    clearance_min: float,
    lang: str = "en",
    session_id: str | None = None,
    issued_at: str | None = None,
) -> tuple[str, int]:
    """统一渲染纯内联高对比黑白 SVG 离线市民卡，严格区分待批预览与正式签发状态。"""
    dest_coord = NODE_MAP[SHELTER_MAP[shelter_id].node_id].coord
    steps_names = [NODE_MAP[nid].name for nid in path_node_ids if nid in NODE_MAP]

    is_zh = lang.lower().startswith("zh")
    is_issued = card_status == "issued"

    if is_issued:
        badge = f"ISSUED · {plan_id.upper()}" if not is_zh else f"已正式签发 · {plan_id.upper()}"
        status_note = (
            f"COMMAND APPROVED · {issued_at or ''} · REF {session_id or ''}"
            if not is_zh
            else f"指挥官已核准 · {issued_at or ''} · 编号 {session_id or ''}"
        )
    else:
        badge = f"PREVIEW · NOT ISSUED ({plan_id.upper()})" if not is_zh else f"待批预览 · 尚未签发（{plan_id.upper()}）"
        status_note = (
            "PENDING COMMANDER APPROVAL · DO NOT DISTRIBUTE"
            if not is_zh
            else "等待指挥官拍板签发 · 仅供指挥台预览"
        )

    title = "紧急撤离指令卡（模拟）" if is_zh else "EMERGENCY EVACUATION CARD (SIMULATION)"
    sim_notice = (
        "参赛模拟演示专用 · 非真实应急疏散指令"
        if is_zh
        else "HACKATHON SIMULATION ONLY · NOT A REAL EMERGENCY ALERT"
    )
    subtitle = "下载后可离线独立呈现 · 零地图瓦片" if is_zh else "STANDALONE AFTER DOWNLOAD · ZERO MAP TILES"
    dest_label = "目标避难所" if is_zh else "ASSIGNED SHELTER"
    beds_label = f"剩余床位 {remaining_beds} / {shelter_capacity}" if is_zh else f"AVAILABLE {remaining_beds} / {shelter_capacity}"
    eta_label = f"预计撤离 {clearance_min:.0f} 分钟" if is_zh else f"EST. CLEARANCE {clearance_min:.0f} MIN"
    dist_label = f"全程 {distance_km:.1f} km" if is_zh else f"DISTANCE {distance_km:.1f} KM"
    power_tag = (
        ("医疗备用电源：有" if is_zh else "MEDICAL POWER: YES")
        if has_medical_power
        else ("医疗备用电源：无" if is_zh else "MEDICAL POWER: NO")
    )

    step_items = "\n".join(
        f"<li><span class='n'>{idx:02d}</span><span>{escape(name)}</span></li>"
        for idx, name in enumerate(steps_names, start=1)
    )

    svg_arrow = (
        "<svg viewBox='0 0 280 52' width='280' height='52' role='img' aria-label='Evacuation direction'>"
        "<rect x='1' y='1' width='278' height='50' fill='#fff' stroke='#000' stroke-width='2'/>"
        "<line x1='20' y1='26' x2='236' y2='26' stroke='#000' stroke-width='4'/>"
        "<polyline points='222,12 244,26 222,40' fill='none' stroke='#000' stroke-width='4'/>"
        "<circle cx='20' cy='26' r='6' fill='#000'/>"
        "<rect x='250' y='16' width='18' height='20' fill='#000'/>"
        "</svg>"
    )

    tag_style = "background:#000;color:#fff" if is_issued else "background:#fff;color:#000;border:2px dashed #000"
    html = f"""<!doctype html>
<html lang="{'zh-CN' if is_zh else 'en'}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} · EVAC-GRID</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;background:#fff;color:#000;padding:12px;max-width:390px;margin:0 auto;line-height:1.35}}
.hdr{{border-bottom:3px solid #000;padding-bottom:8px;margin-bottom:10px}}
.tag{{font-size:10px;letter-spacing:.06em;font-weight:700;{tag_style};display:inline-block;padding:2px 6px;margin-bottom:4px}}
.st{{font-size:10px;font-weight:700;margin-bottom:4px}}
h1{{font-size:17px;letter-spacing:-.01em}}
.sub{{font-size:10.5px;margin-top:2px}}
.box{{border:2px solid #000;padding:9px;margin-bottom:9px}}
.k{{font-size:10px;text-transform:uppercase;letter-spacing:.08em}}
.v{{font-size:15px;font-weight:700;margin-top:2px}}
.row{{display:flex;justify-content:space-between;gap:8px;margin-top:6px;font-size:11.5px;border-top:1px solid #000;padding-top:6px}}
ol{{list-style:none;margin-top:6px}}
li{{display:flex;gap:8px;padding:4px 0;border-bottom:1px dashed #000;font-size:11.5px}}
li:last-child{{border-bottom:none}}
.n{{font-weight:700}}
.ft{{font-size:10px;display:flex;justify-content:space-between;margin-top:6px}}
</style>
</head>
<body>
<header class="hdr">
  <div class="tag">{escape(badge)}</div>
  <div class="st">{escape(sim_notice)}</div>
  <div class="st">{escape(status_note)}</div>
  <h1>{escape(title)}</h1>
  <div class="sub">{escape(subtitle)}</div>
</header>
<section class="box">
  <div class="k">{escape(dest_label)}</div>
  <div class="v">{escape(shelter_name)}</div>
  <div class="row"><span>{escape(beds_label)}</span><span>{escape(power_tag)}</span></div>
  <div class="row"><span>{escape(dist_label)}</span><span>{escape(eta_label)}</span></div>
</section>
<section class="box" style="text-align:center">{svg_arrow}</section>
<section class="box">
  <div class="k">{'撤离节点顺序' if is_zh else 'ROUTE WAYPOINTS'} ({escape(zone_name)})</div>
  <ol>{step_items}</ol>
</section>
<footer class="ft">
  <span>GPS {dest_coord.lat:.4f}, {dest_coord.lng:.4f}</span>
  <span>PRIORITY {escape(priority)}</span>
</footer>
</body>
</html>"""

    byte_size = len(html.encode("utf-8"))
    if byte_size >= MAX_CARD_BYTES:
        raise ValueError(f"Citizen card exceeded 15KB budget: {byte_size} bytes")
    return html, byte_size


def render_citizen_card_html(
    plan: EvacuationPlan,
    zone_id: str,
    lang: str = "en",
    card_status: Literal["preview", "issued"] = "preview",
) -> tuple[str, int]:
    """根据内存中的 EvacuationPlan 渲染预览或签发态离线市民卡。"""
    if not plan.feasible:
        raise ValueError(f"Plan {plan.plan_id} is infeasible.")
    assignment = next((a for a in plan.assignments if a.zone_id == zone_id), None)
    if assignment is None:
        raise ValueError(f"Zone not found in plan: {zone_id}")
    shelter = SHELTER_MAP[assignment.shelter_id]
    remaining = max(0, shelter.capacity - plan.shelter_loads[shelter.id])
    return _render_card_document(
        card_status=card_status,
        plan_id=plan.plan_id,
        zone_name=assignment.zone_name,
        priority=assignment.priority,
        shelter_id=shelter.id,
        shelter_name=assignment.shelter_name,
        remaining_beds=remaining,
        shelter_capacity=shelter.capacity,
        has_medical_power=shelter.has_medical_power,
        path_node_ids=assignment.path_node_ids,
        distance_km=assignment.distance_km,
        clearance_min=assignment.clearance_min,
        lang=lang,
    )


def render_issued_card_from_snapshot(snapshot: IssuedCardSnapshot, lang: str = "en") -> tuple[str, int]:
    """根据验签通过的不可变快照渲染正式已签发市民卡（完全无状态，跨进程/多实例永久有效）。"""
    return _render_card_document(
        card_status="issued",
        plan_id=snapshot.plan_id,
        zone_name=snapshot.zone_name,
        priority=snapshot.priority,
        shelter_id=snapshot.shelter_id,
        shelter_name=snapshot.shelter_name,
        remaining_beds=snapshot.remaining_beds,
        shelter_capacity=snapshot.shelter_capacity,
        has_medical_power=snapshot.has_medical_power,
        path_node_ids=snapshot.path_node_ids,
        distance_km=snapshot.distance_km,
        clearance_min=snapshot.clearance_min,
        lang=lang,
        session_id=snapshot.session_id,
        issued_at=snapshot.issued_at,
    )
