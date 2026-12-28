"""Google Cloud 统一凭据解析模块（支持标准 ADC / Cloud Run Metadata Server / Vertex API Key）。"""

from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Any, Literal


@dataclass(frozen=True)
class AuthResolution:
    """凭据解析结果，绝不以本地文件存在与否屏蔽 Cloud Run 元数据服务身份。"""

    source: Literal["adc", "vertex_api_key", "none"]
    credentials: Any | None = None
    project: str | None = None
    api_key: str | None = None
    detail: str | None = None


def resolve_adc_credentials(scopes: list[str] | None = None) -> AuthResolution:
    """
    通过标准 google.auth.default() 解析 ADC。
    兼容本地 ADC 文件、GOOGLE_APPLICATION_CREDENTIALS 以及 Cloud Run / GCE Metadata Server 身份。
    """
    try:
        import google.auth
        from google.auth.exceptions import DefaultCredentialsError

        creds, detected_project = google.auth.default(scopes=scopes)
        project = os.getenv("GOOGLE_CLOUD_PROJECT") or detected_project or "aqiao-518116"
        return AuthResolution(
            source="adc",
            credentials=creds,
            project=project,
            detail="Resolved via standard google.auth.default() ADC (supports Cloud Run metadata identity).",
        )
    except DefaultCredentialsError as exc:
        return AuthResolution(source="none", detail=f"ADC unavailable: {str(exc)[:140]}")
    except Exception as exc:  # noqa: BLE001
        return AuthResolution(
            source="none",
            detail=f"ADC resolution error: {type(exc).__name__}: {str(exc)[:140]}",
        )


def resolve_vertex_auth() -> AuthResolution:
    """
    解析 Vertex AI 鉴权：
    1. 优先检查标准 ADC（Cloud Run 服务身份 / 本地 SA / 本地 ADC）；
    2. 若无标准 ADC，再回退到 VERTEX_API_KEY / GOOGLE_API_KEY（Express Mode）；
    3. 均不可用时返回 source='none' 供上游安全降级。
    """
    adc = resolve_adc_credentials()
    if adc.source == "adc":
        return adc

    api_key = (os.getenv("VERTEX_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if api_key:
        return AuthResolution(
            source="vertex_api_key",
            api_key=api_key,
            project=os.getenv("GOOGLE_CLOUD_PROJECT", "aqiao-518116"),
            detail="Resolved via Vertex AI Express API key.",
        )
    return adc


def resolve_bigquery_auth() -> AuthResolution:
    """BigQuery 必须走标准 ADC（含 Cloud Run Metadata Server 服务身份）。"""
    return resolve_adc_credentials(scopes=["https://www.googleapis.com/auth/bigquery"])
