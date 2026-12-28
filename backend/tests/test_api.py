"""EVAC-GRID FastAPI 全链路接口测试（全程隔离云凭据，零真实云端调用）。"""

from __future__ import annotations

import io

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.main import _RATE_BUCKETS, app

client = TestClient(app)


@pytest.fixture(autouse=True)
def _isolate_cloud_credentials(monkeypatch):
    """默认阻断真实云端凭据，确保本地自动化回归零外部调用、稳定可复现。"""
    _RATE_BUCKETS.clear()
    for key in ("VERTEX_API_KEY", "GOOGLE_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS"):
        monkeypatch.delenv(key, raising=False)
    import google.auth
    from google.auth.exceptions import DefaultCredentialsError

    def _no_adc(*_args, **_kwargs):
        raise DefaultCredentialsError("Isolated test environment: no ADC")

    monkeypatch.setattr(google.auth, "default", _no_adc)
    yield
    _RATE_BUCKETS.clear()


def test_health_and_scenario_endpoints():
    """健康检查、favicon 零 404 与圣巴巴拉地理底座接口应返回完整结构。"""
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    fav = client.get("/favicon.ico")
    assert fav.status_code == 200

    scenario = client.get("/api/scenario")
    assert scenario.status_code == 200
    data = scenario.json()
    assert data["scenario_id"] == "sb-coastal-wildfire-01"
    assert len(data["zones"]) == 3
    assert len(data["shelters"]) == 3


def test_two_stage_arbitration_and_issued_card_flow():
    """完整两段式流转：仲裁暂停 -> 拍板 Plan B -> 签发不可变正式卡 -> QR 只认正式卡。"""
    arb_res = client.post(
        "/api/arbitrate",
        json={
            "blocked_edge_ids": ["e_192_foothill"],
            "cause": "Fallen trees blocking CA-192",
            "severity": "full",
            "fire_speed_factor": 1.0,
        },
    )
    assert arb_res.status_code == 200
    session = arb_res.json()
    assert session["status"] == "awaiting_commander_approval"
    session_id = session["session_id"]

    approve_res = client.post(
        "/api/approve",
        json={"session_id": session_id, "selected_plan_id": "plan_b", "lang": "en"},
    )
    assert approve_res.status_code == 200
    approved = approve_res.json()
    assert approved["status"] == "approved"
    assert len(approved["citizen_cards"]) == 3

    first_card = approved["citizen_cards"][0]
    assert first_card["card_url"].startswith("/api/issued-card/")
    assert first_card["payload_bytes"] < 15360

    card_res = client.get(first_card["card_url"])
    assert card_res.status_code == 200
    assert card_res.headers["x-card-status"] == "issued"
    assert "ISSUED" in card_res.text
    assert "<svg" in card_res.text

    qr_res = client.get(f"/api/qr.svg?path={first_card['card_url']}")
    assert qr_res.status_code == 200
    assert "image/svg+xml" in qr_res.headers["content-type"]


def test_preview_card_marked_preview_and_rejected_by_qr():
    """待批预览卡必须明确标明 PREVIEW/待批预览，且 QR 接口严格拒绝预览路径和外部 URL。"""
    for lang, marker in [("en", "PREVIEW"), ("zh", "待批预览")]:
        res = client.get(f"/api/preview-card/zone_mission_care?plan=plan_b&lang={lang}")
        assert res.status_code == 200
        assert res.headers["x-card-status"] == "preview"
        assert marker in res.text
        assert int(res.headers["x-payload-bytes"]) < 5000

    bad_preview_qr = client.get("/api/qr.svg?path=/api/preview-card/zone_mission_care?plan=plan_b")
    assert bad_preview_qr.status_code == 400

    bad_external_qr = client.get("/api/qr.svg?path=https://evil.example.com/phish")
    assert bad_external_qr.status_code == 400


def test_bigquery_gis_nearby_endpoint():
    """验证 /api/gis/nearby 返回可审计的 ST_DWITHIN SQL 与圣巴巴拉周边设施。"""
    res = client.get("/api/gis/nearby?radius_m=9000")
    assert res.status_code == 200
    data = res.json()
    assert data["dataset"] == "bigquery-public-data.geo_openstreetmap.planet_features"
    assert "ST_DWITHIN" in data["sql_preview"]
    assert len(data["facilities"]) >= 3


def test_rate_limit_protects_paid_endpoints(monkeypatch):
    """验证单 IP 滑动窗口限流超限时返回 429 与 Retry-After 头。"""
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "1")
    r1 = client.post("/api/arbitrate", json={"blocked_edge_ids": ["e_192_foothill"]})
    assert r1.status_code == 200
    r2 = client.post("/api/arbitrate", json={"blocked_edge_ids": ["e_192_foothill"]})
    assert r2.status_code == 429
    assert r2.headers.get("retry-after") == "60"
