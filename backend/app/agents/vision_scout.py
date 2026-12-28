"""Hazard Scout 多模态视觉识障模块（支持标准 ADC / Cloud Run 元数据身份与严格三态区分）。"""

from __future__ import annotations

import os
import time
from typing import Literal

from pydantic import BaseModel, Field

from app.gcp_auth import resolve_vertex_auth


class HazardVisionSchema(BaseModel):
    """提交给 Vertex AI Gemini 的强类型结构化输出 Schema。"""

    hazard_detected: bool = Field(description="Whether a roadway blockage or wildfire hazard is visible.")
    cause_en: str = Field(description="Concise 1-sentence English description of the roadblock or wildfire hazard.")
    cause_zh: str = Field(description="简明的一句话简体中文现场路障或火情描述。")
    severity: Literal["partial", "full"] = Field(description="Full blockage or partial passable obstruction.")
    suggested_edge_id: Literal["e_192_foothill", "e_riviera_192", "e_state_las_positas"] = Field(
        description="Most likely affected corridor edge ID in Santa Barbara."
    )
    fire_speed_factor: float = Field(
        ge=0.8,
        le=1.5,
        description="Estimated wildfire spread speed multiplier between 0.8 and 1.5 based on smoke/flames.",
    )
    confidence: float = Field(ge=0.0, le=1.0, description="Confidence score between 0 and 1.")


class HazardVisionAssessment(HazardVisionSchema):
    """
    严格区分三种识图结果状态：
    - hazard_detected: 上游真实识别到有效路障/火情，触发封路重算
    - no_hazard_detected: 上游正常但未识别到险情，保持原场景不变
    - vision_unavailable: 无凭据或上游不可用，绝不伪造险情，保持原场景不变
    """

    status: Literal["hazard_detected", "no_hazard_detected", "vision_unavailable"]
    inference_mode: Literal["vertex_ai_live", "deterministic_fallback"]
    model_used: str
    latency_ms: int
    fallback_reason: str | None = None


def analyze_field_photo(
    image_bytes: bytes,
    mime_type: str = "image/jpeg",
    hint_edge_id: str = "e_192_foothill",
) -> HazardVisionAssessment:
    """
    调用 Vertex AI Gemini 多模态模型识别市民上传的现场路障照片。
    使用标准 ADC（兼容 Cloud Run 元数据服务身份）或 Vertex API Key；
    无凭据或上游失败时返回 vision_unavailable 且绝不伪造险情。
    """
    started = time.perf_counter()
    model_name = os.getenv("VERTEX_MODEL_FAST", "gemini-4-neon")
    # Gemini 4 Neon/Carbon 官方 Vertex 端点支持 global / us / eu，独立于 Cloud Run 部署区域，默认 global
    location = os.getenv("GOOGLE_CLOUD_LOCATION", "global")

    valid_hint: Literal["e_192_foothill", "e_riviera_192", "e_state_las_positas"] = (
        hint_edge_id  # type: ignore[assignment]
        if hint_edge_id in {"e_192_foothill", "e_riviera_192", "e_state_las_positas"}
        else "e_192_foothill"
    )

    auth = resolve_vertex_auth()
    if auth.source == "none":
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return HazardVisionAssessment(
            status="vision_unavailable",
            hazard_detected=False,
            cause_en="Vision service unavailable (no Vertex AI credentials). Current scenario unchanged.",
            cause_zh="视觉识障上游暂不可用（未检测到 Vertex AI 凭据），当前场景保持不变。",
            severity="partial",
            suggested_edge_id=valid_hint,
            fire_speed_factor=1.0,
            confidence=0.0,
            inference_mode="deterministic_fallback",
            model_used="unavailable",
            latency_ms=elapsed_ms,
            fallback_reason=auth.detail or "No standard GCP ADC or Vertex API key detected.",
        )

    try:
        from google import genai
        from google.genai import types

        if auth.source == "adc":
            client = genai.Client(
                vertexai=True,
                project=auth.project or os.getenv("GOOGLE_CLOUD_PROJECT", "aqiao-518116"),
                location=location,
                credentials=auth.credentials,
            )
        else:
            client = genai.Client(vertexai=True, api_key=auth.api_key)

        prompt = (
            "You are Hazard Scout Agent for Santa Barbara Wildfire Evacuation (EVAC-GRID). "
            "Inspect this citizen-submitted field photo for fallen trees, flooding, wildfire flames, "
            "smoke, or debris blocking a roadway. If the image is blank or shows no roadblock/wildfire hazard, "
            "you MUST set hazard_detected=false. "
            f"If a real hazard is present and location is ambiguous, default suggested_edge_id to '{valid_hint}'. "
            "Return concise, factual English and Simplified Chinese descriptions strictly matching the JSON schema."
        )

        response = client.models.generate_content(
            model=model_name,
            contents=[
                types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                prompt,
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=HazardVisionSchema,
                temperature=0.2,
            ),
        )
        parsed: HazardVisionSchema = response.parsed  # type: ignore[assignment]
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        status: Literal["hazard_detected", "no_hazard_detected"] = (
            "hazard_detected" if parsed.hazard_detected else "no_hazard_detected"
        )
        return HazardVisionAssessment(
            **parsed.model_dump(),
            status=status,
            inference_mode="vertex_ai_live",
            model_used=model_name,
            latency_ms=elapsed_ms,
            fallback_reason=None,
        )
    except Exception as exc:  # noqa: BLE001
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return HazardVisionAssessment(
            status="vision_unavailable",
            hazard_detected=False,
            cause_en="Vision service temporarily unreachable. Current scenario unchanged.",
            cause_zh="视觉识障上游暂时不可达，当前场景保持不变。",
            severity="partial",
            suggested_edge_id=valid_hint,
            fire_speed_factor=1.0,
            confidence=0.0,
            inference_mode="deterministic_fallback",
            model_used=model_name,
            latency_ms=elapsed_ms,
            fallback_reason=f"Vertex AI call failed: {type(exc).__name__}: {str(exc)[:140]}",
        )
