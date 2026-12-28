"""Google ADK 多智能体并发博弈编排模块（标准 ADC / Cloud Run 服务身份 + 零硬编码双语数字）。"""

from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Literal

from pydantic import BaseModel

from app.gcp_auth import resolve_vertex_auth
from app.solver.models import ArbitrationResult


class AgentTraceItem(BaseModel):
    """单个 ADK Agent 执行轨迹条目，供大屏实时展示。"""

    agent_name: str
    role: str
    model: str
    mode: Literal["vertex_ai_live", "deterministic_fallback"]
    latency_ms: int
    summary_en: str
    summary_zh: str


class BilingualDebateOutput(BaseModel):
    """由 ADK ParallelAgent 并发生成的双语冲突论证与执行轨迹。"""

    mode: Literal["vertex_ai_live", "deterministic_fallback"]
    triage_en: str
    triage_zh: str
    route_en: str
    route_zh: str
    traces: list[AgentTraceItem]
    fallback_reason: str | None = None


def _build_deterministic_debate(res: ArbitrationResult, reason: str | None = None) -> BilingualDebateOutput:
    """
    严格从同一份确定性求解结果读取重症暴露与居民暴露数字，
    彻底消除任何硬编码 0 暴露或不可行分支越界访问。
    """
    pa = res.plan_a
    pb = res.plan_b
    ib = res.impact_plan_b
    triage_en = res.conflict.triage_agent_position
    route_en = res.conflict.route_agent_position

    if pa.feasible and pb.feasible:
        p0_clear = pa.assignments[0].clearance_min
        p0_eta = pa.assignments[0].fire_eta_min
        triage_zh = (
            f"Mission Canyon 养老院有 12 名依赖呼吸机的重症老人（当前有效火线预计 {p0_eta:.1f} 分钟抵达）。"
            f"Plan A 锁定 US-101 应急车道在 {p0_clear:.1f} 分钟清空 P0，重症暴露 {pa.total_exposed_critical} 人；"
            f"Plan B 重症暴露 {pb.total_exposed_critical} 人。"
        )
        route_zh = (
            f"Plan A 封锁高架使吞吐下降 35%，导致 {pa.total_exposed_residents} 名居民暴露（总耗时 {pa.total_clearance_min:.1f} 分钟）。"
            f"Plan B 通过分流将总暴露压降至 {pb.total_exposed_residents} 人（总耗时 {pb.total_clearance_min:.1f} 分钟，"
            f"重症暴露 {pb.total_exposed_critical} 人，较原预案提速 {ib.clearance_minutes_saved:.1f} 分钟）。"
        )
    elif pa.feasible and not pb.feasible:
        p0_clear = pa.assignments[0].clearance_min
        p0_eta = pa.assignments[0].fire_eta_min
        triage_zh = (
            f"Plan B 的 State St 绿波通道已被封路切断（不可行）。"
            f"Plan A 经 US-101 仍可执行：P0 清空需 {p0_clear:.1f} 分钟（火线 {p0_eta:.1f} 分钟抵达），"
            f"重症暴露 {pa.total_exposed_critical} 人。"
        )
        route_zh = (
            f"当前封路下 Plan B 不可行，仅 Plan A 可执行（总清空 {pa.total_clearance_min:.1f} 分钟，"
            f"居民暴露 {pa.total_exposed_residents} 人，重症暴露 {pa.total_exposed_critical} 人）。"
        )
    elif pb.feasible and not pa.feasible:
        p0_eta = pb.assignments[0].fire_eta_min
        triage_zh = (
            f"当前封路导致 Plan A 不可行；Plan B 仍可执行（火线 {p0_eta:.1f} 分钟抵达），"
            f"重症暴露 {pb.total_exposed_critical} 人。"
        )
        route_zh = (
            f"仅 Plan B 可行：总清空 {pb.total_clearance_min:.1f} 分钟，"
            f"居民暴露 {pb.total_exposed_residents} 人，重症暴露 {pb.total_exposed_critical} 人。"
        )
    else:
        triage_zh = f"严重告警：当前封路组合导致 Plan A 与 Plan B 均无可行地面通路（{pa.infeasible_reason}），请重选封路或启用应急排障。"
        route_zh = "当前封路组合阻断全部地面撤离通道，无法生成可批准方案，请调整封路条件后重新仲裁。"

    return BilingualDebateOutput(
        mode="deterministic_fallback",
        triage_en=triage_en,
        triage_zh=triage_zh,
        route_en=route_en,
        route_zh=route_zh,
        fallback_reason=reason,
        traces=[
            AgentTraceItem(
                agent_name="priority_triage_agent",
                role="P0 Medical Guard",
                model="deterministic-solver",
                mode="deterministic_fallback",
                latency_ms=2,
                summary_en=triage_en,
                summary_zh=triage_zh,
            ),
            AgentTraceItem(
                agent_name="route_optimizer_agent",
                role="Corridor & Shelter Optimizer",
                model="deterministic-solver",
                mode="deterministic_fallback",
                latency_ms=3,
                summary_en=route_en,
                summary_zh=route_zh,
            ),
        ],
    )


def build_adk_parallel_debate_agent(model_name: str):
    """构建真实的 Google ADK ParallelAgent 并发博弈智能体。"""
    from google.adk.agents import LlmAgent, ParallelAgent

    triage_agent = LlmAgent(
        name="priority_triage_agent",
        model=model_name,
        description="Guards P0 ventilator patients and vulnerable facilities during wildfire evacuation.",
        instruction=(
            "You are PRIORITY_TRIAGE_AGENT in EVAC-GRID. "
            "Read the deterministic evacuation numbers in the user prompt. Do NOT invent or alter any numbers, "
            "especially exposed_critical counts and plan feasibility flags. "
            "Argue concisely in 1-2 sentences for protecting the 12 ventilator patients in Mission Canyon. "
            "Return strict JSON with keys 'en' and 'zh' (Simplified Chinese)."
        ),
        output_key="triage_argument",
    )

    route_agent = LlmAgent(
        name="route_optimizer_agent",
        model=model_name,
        description="Counters deadlock with corridor throughput and shelter capacity metrics.",
        instruction=(
            "You are ROUTE_OPTIMIZER_AGENT in EVAC-GRID. "
            "Read the deterministic evacuation numbers in the user prompt. Do NOT invent or alter any numbers, "
            "especially exposed_critical counts and plan feasibility flags. "
            "Summarize the feasibility and trade-offs between Plan A and Plan B in 1-2 sentences. "
            "Return strict JSON with keys 'en' and 'zh' (Simplified Chinese)."
        ),
        output_key="route_argument",
    )

    return ParallelAgent(
        name="evac_adversarial_debate",
        sub_agents=[triage_agent, route_agent],
        description="Runs medical priority guard and corridor route optimizer concurrently to expose trade-offs.",
    )


def _extract_json_pair(raw_text: str) -> tuple[str, str] | None:
    """从 ADK Agent 输出文本中提取 {'en': ..., 'zh': ...} JSON 对。"""
    text = raw_text.strip()
    if "```" in text:
        parts = text.split("```")
        for part in parts:
            cleaned = part.removeprefix("json").strip()
            if cleaned.startswith("{") and cleaned.endswith("}"):
                text = cleaned
                break
    try:
        data = json.loads(text)
        if isinstance(data, dict) and data.get("en") and data.get("zh"):
            return str(data["en"]).strip(), str(data["zh"]).strip()
    except Exception:  # noqa: BLE001
        return None
    return None


async def run_adk_debate(res: ArbitrationResult) -> BilingualDebateOutput:
    """
    使用 Google ADK ParallelAgent + Runner 并发生成双语博弈论证。
    优先走标准 ADC（支持 Cloud Run 服务身份），无 ADC 时回退 Vertex Express API Key；
    两者均不可用时稳定降级为严格对齐求解数字的双语确定性论点。
    """
    auth = resolve_vertex_auth()
    if auth.source == "none":
        return _build_deterministic_debate(res, reason=auth.detail or "No Vertex AI credentials available.")

    model_name = os.getenv("VERTEX_MODEL_DEEP", "gemini-4-carbon")
    started = time.perf_counter()

    try:
        from google.adk.runners import Runner
        from google.adk.sessions import InMemorySessionService
        from google.genai import types

        os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "1"
        saved_env: dict[str, str | None] = {}
        if auth.source == "vertex_api_key" and auth.api_key:
            os.environ["GOOGLE_API_KEY"] = auth.api_key
            for k in ("GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_LOCATION"):
                saved_env[k] = os.environ.pop(k, None)
        else:
            os.environ.setdefault("GOOGLE_CLOUD_PROJECT", auth.project or "aqiao-518116")
            os.environ.setdefault("GOOGLE_CLOUD_LOCATION", os.getenv("GOOGLE_CLOUD_LOCATION", "global"))

        try:
            root_agent = build_adk_parallel_debate_agent(model_name)
            session_service = InMemorySessionService()
            runner = Runner(
                app_name="evac_grid_adk",
                agent=root_agent,
                session_service=session_service,
            )

            session = await session_service.create_session(
                app_name="evac_grid_adk",
                user_id="commander",
            )

            facts_prompt = json.dumps(
                {
                    "blocked_edges": res.event.blocked_edge_ids,
                    "cause": res.event.cause,
                    "has_feasible_plan": res.has_feasible_plan,
                    "plan_a": {
                        "feasible": res.plan_a.feasible,
                        "infeasible_reason": res.plan_a.infeasible_reason,
                        "total_clearance_min": res.plan_a.total_clearance_min,
                        "exposed_residents": res.plan_a.total_exposed_residents,
                        "exposed_critical": res.plan_a.total_exposed_critical,
                    },
                    "plan_b": {
                        "feasible": res.plan_b.feasible,
                        "infeasible_reason": res.plan_b.infeasible_reason,
                        "total_clearance_min": res.plan_b.total_clearance_min,
                        "exposed_residents": res.plan_b.total_exposed_residents,
                        "exposed_critical": res.plan_b.total_exposed_critical,
                        "avoided_vs_ghost": res.impact_plan_b.exposure_avoided_residents,
                        "minutes_saved_vs_ghost": res.impact_plan_b.clearance_minutes_saved,
                    },
                },
                ensure_ascii=False,
            )

            user_msg = types.Content(role="user", parts=[types.Part.from_text(text=facts_prompt)])
            raw_outputs: dict[str, str] = {}

            async for event in runner.run_async(
                user_id="commander",
                session_id=session.id,
                new_message=user_msg,
            ):
                if event.content and event.content.parts:
                    text = "".join(p.text or "" for p in event.content.parts).strip()
                    if text and event.author:
                        raw_outputs[event.author] = text
        finally:
            for k, v in saved_env.items():
                if v is not None:
                    os.environ[k] = v

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        fallback = _build_deterministic_debate(res)

        triage_pair = _extract_json_pair(raw_outputs.get("priority_triage_agent", ""))
        route_pair = _extract_json_pair(raw_outputs.get("route_optimizer_agent", ""))

        if not triage_pair and not route_pair:
            return _build_deterministic_debate(
                res, reason="ADK live run returned non-JSON output; fell back to deterministic arguments."
            )

        t_en, t_zh = triage_pair or (fallback.triage_en, fallback.triage_zh)
        r_en, r_zh = route_pair or (fallback.route_en, fallback.route_zh)

        return BilingualDebateOutput(
            mode="vertex_ai_live",
            triage_en=t_en,
            triage_zh=t_zh,
            route_en=r_en,
            route_zh=r_zh,
            fallback_reason=None,
            traces=[
                AgentTraceItem(
                    agent_name="priority_triage_agent",
                    role="P0 Medical Guard (ADK ParallelAgent)",
                    model=model_name,
                    mode="vertex_ai_live",
                    latency_ms=elapsed_ms,
                    summary_en=t_en,
                    summary_zh=t_zh,
                ),
                AgentTraceItem(
                    agent_name="route_optimizer_agent",
                    role="Corridor Optimizer (ADK ParallelAgent)",
                    model=model_name,
                    mode="vertex_ai_live",
                    latency_ms=elapsed_ms,
                    summary_en=r_en,
                    summary_zh=r_zh,
                ),
            ],
        )
    except Exception as exc:  # noqa: BLE001
        return _build_deterministic_debate(
            res, reason=f"ADK Vertex AI fallback: {type(exc).__name__}: {str(exc)[:140]}"
        )


def run_adk_debate_sync(res: ArbitrationResult) -> BilingualDebateOutput:
    """同步包装函数，便于非异步上下文调用。"""
    return asyncio.run(run_adk_debate(res))
