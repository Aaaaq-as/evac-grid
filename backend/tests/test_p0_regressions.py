"""EVAC-GRID 四项 P0 发布阻断专项回归测试（全程本地隔离，零真实云端调用）。"""

from __future__ import annotations

import io
import subprocess
import sys

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.agents import HazardVisionAssessment, build_adk_parallel_debate_agent
from app.gcp_auth import resolve_bigquery_auth, resolve_vertex_auth
from app.gis import query_nearby_facilities
from app.main import _RATE_BUCKETS, app

client = TestClient(app)


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch, tmp_path):
    """每条回归测试均隔离本地云凭据与独立 SQLite 审批库，防止意外访问真实 GCP 或用例间串扰。"""
    _RATE_BUCKETS.clear()
    for key in (
        "VERTEX_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_APPLICATION_CREDENTIALS",
        "APPROVAL_GCS_BUCKET",
        "K_SERVICE",
        "K_REVISION",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("APPROVAL_DB_PATH", str(tmp_path / "approvals.sqlite3"))
    import google.auth
    from google.auth.exceptions import DefaultCredentialsError

    def _no_adc(*_args, **_kwargs):
        raise DefaultCredentialsError("Isolated test: no ADC")

    monkeypatch.setattr(google.auth, "default", _no_adc)
    yield
    _RATE_BUCKETS.clear()


# ==================== P0-1：无路分支与 3 道路 × 3 火速全矩阵 ====================

@pytest.mark.parametrize("edge_id", ["e_192_foothill", "e_riviera_192", "e_state_las_positas"])
@pytest.mark.parametrize("fire_speed", [0.80, 1.00, 1.50])
def test_p0_1_all_9_ui_roadblock_combinations_return_actionable_200(edge_id, fire_speed):
    """界面 3 条封路 × 3 档火速（共 9 组）必须全部返回 200 且无未捕获 500。"""
    res = client.post(
        "/api/arbitrate",
        json={"blocked_edge_ids": [edge_id], "severity": "full", "fire_speed_factor": fire_speed},
    )
    assert res.status_code == 200
    data = res.json()
    arb = data["arbitration"]
    assert arb["has_feasible_plan"] is True

    if edge_id == "e_state_las_positas":
        # 第三条封路切断 Plan B 绿波，Plan B 标记不可行，系统必须自动推荐可行的 Plan A
        assert arb["plan_b"]["feasible"] is False
        assert arb["plan_b"]["infeasible_reason"]
        assert arb["plan_a"]["feasible"] is True
        assert arb["conflict"]["recommended_plan_id"] == "plan_a"

        # 拒绝批准不可行的 Plan B，允许批准可行的 Plan A
        bad_approve = client.post(
            "/api/approve",
            json={"session_id": data["session_id"], "selected_plan_id": "plan_b", "lang": "en"},
        )
        assert bad_approve.status_code == 400
        ok_approve = client.post(
            "/api/approve",
            json={"session_id": data["session_id"], "selected_plan_id": "plan_a", "lang": "en"},
        )
        assert ok_approve.status_code == 200
    else:
        assert arb["plan_a"]["feasible"] is True
        assert arb["plan_b"]["feasible"] is True


def test_p0_1_both_plans_infeasible_returns_200_and_blocks_approval():
    """多路段同时封锁导致 A/B 均无路时，返回 200 + no_feasible_plan 且禁止批准。"""
    res = client.post(
        "/api/arbitrate",
        json={
            "blocked_edge_ids": ["e_101_bridge_west", "e_state_las_positas", "e_bridge_sbcc"],
            "severity": "full",
            "fire_speed_factor": 1.0,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "no_feasible_plan"
    assert data["arbitration"]["has_feasible_plan"] is False
    assert data["arbitration"]["conflict"]["recommended_plan_id"] is None

    for pid in ("plan_a", "plan_b"):
        rej = client.post(
            "/api/approve",
            json={"session_id": data["session_id"], "selected_plan_id": pid, "lang": "en"},
        )
        assert rej.status_code == 400


# ==================== P0-2：英中双语重症数字一致（0 与 3）+ 识图三态分离 ====================

@pytest.mark.parametrize("fire_speed,expected_crit", [(1.00, 0), (1.50, 3)])
def test_p0_2_bilingual_critical_counts_match_solver_exactly(fire_speed, expected_crit):
    """火速 1.00x（重症暴露 0）与 1.50x（重症暴露 3）下，英中双语论点与推荐理由必须与求解数字完全一致。"""
    res = client.post(
        "/api/arbitrate",
        json={"blocked_edge_ids": ["e_192_foothill"], "severity": "full", "fire_speed_factor": fire_speed},
    )
    assert res.status_code == 200
    data = res.json()
    arb = data["arbitration"]
    deb = data["debate"]

    assert arb["plan_a"]["total_exposed_critical"] == expected_crit
    assert arb["plan_b"]["total_exposed_critical"] == expected_crit
    assert str(expected_crit) in deb["triage_en"]
    assert str(expected_crit) in deb["triage_zh"]
    assert str(expected_crit) in deb["route_en"]
    assert str(expected_crit) in deb["route_zh"]
    assert str(expected_crit) in arb["conflict"]["recommendation_reason"]
    assert str(expected_crit) in arb["conflict"]["recommendation_reason_zh"]
    if expected_crit > 0:
        assert "0 critical exposure" not in deb["triage_en"]
        assert "重症 0 暴露" not in deb["triage_zh"]
        assert "zero critical-medical exposure" not in arb["conflict"]["recommendation_reason"]


def test_p0_2_photo_three_states_isolated(monkeypatch):
    """识图三态严格隔离：上游不可用与未发现险情均不触发封路；仅真实检测到险情时才触发仲裁。"""
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(255, 255, 255)).save(buf, format="PNG")
    white_png = buf.getvalue()

    # 态 1：无凭据 / 上游不可用 -> vision_unavailable，不伪造险情，不触发仲裁
    r_unavail = client.post(
        "/api/analyze-photo",
        files={"file": ("white.png", white_png, "image/png")},
        data={"hint_edge_id": "e_192_foothill"},
    )
    assert r_unavail.status_code == 200
    d1 = r_unavail.json()
    assert d1["vision"]["status"] == "vision_unavailable"
    assert d1["vision"]["hazard_detected"] is False
    assert d1["vision"]["confidence"] == 0.0
    assert d1["triggered_arbitration"] is False
    assert d1["session"] is None

    # 态 2：上游正常但未发现险情 -> no_hazard_detected，保持原场景不变
    def _mock_no_hazard(*_args, **_kwargs):
        return HazardVisionAssessment(
            status="no_hazard_detected",
            hazard_detected=False,
            cause_en="Clear roadway with no wildfire or blockage visible.",
            cause_zh="画面道路畅通，未发现路障或山火险情。",
            severity="partial",
            suggested_edge_id="e_192_foothill",
            fire_speed_factor=1.0,
            confidence=0.95,
            inference_mode="vertex_ai_live",
            model_used="gemini-4-neon",
            latency_ms=120,
        )

    monkeypatch.setattr("app.main.analyze_field_photo", _mock_no_hazard)
    r_clear = client.post(
        "/api/analyze-photo",
        files={"file": ("clear.png", white_png, "image/png")},
        data={"hint_edge_id": "e_192_foothill"},
    )
    assert r_clear.status_code == 200
    d2 = r_clear.json()
    assert d2["vision"]["status"] == "no_hazard_detected"
    assert d2["triggered_arbitration"] is False
    assert d2["session"] is None

    # 态 3：真实识别到有效险情 -> hazard_detected，触发新仲裁会话
    def _mock_real_hazard(*_args, **_kwargs):
        return HazardVisionAssessment(
            status="hazard_detected",
            hazard_detected=True,
            cause_en="Fallen oak tree blocking CA-192.",
            cause_zh="倒伏橡树阻断 CA-192 主干道。",
            severity="full",
            suggested_edge_id="e_192_foothill",
            fire_speed_factor=1.15,
            confidence=0.94,
            inference_mode="vertex_ai_live",
            model_used="gemini-4-neon",
            latency_ms=180,
        )

    monkeypatch.setattr("app.main.analyze_field_photo", _mock_real_hazard)
    r_hazard = client.post(
        "/api/analyze-photo",
        files={"file": ("tree.png", white_png, "image/png")},
        data={"hint_edge_id": "e_192_foothill"},
    )
    assert r_hazard.status_code == 200
    d3 = r_hazard.json()
    assert d3["vision"]["status"] == "hazard_detected"
    assert d3["triggered_arbitration"] is True
    assert d3["session"] is not None
    assert d3["session"]["arbitration"]["event"]["blocked_edge_ids"] == ["e_192_foothill"]


# ==================== P0-3：A 仲裁 -> B 拍板 -> C 跨进程改批 409 / 同方案幂等 / 读卡 + 并发 + GCS 原子写 ====================

def test_p0_3_three_process_arbitrate_approve_cross_process_conflict_and_read(tmp_path):
    """
    真实模拟 Cloud Run 3 实例（三个完全独立 Python 子进程共享原子审批记录）：
    - 进程 A：仲裁并拿到 session_id + approval_token
    - 进程 B：无本地会话内存，凭 approval_token 拍板 Plan B 返回 200；重复拍板 Plan B 幂等返回相同 card_url
    - 进程 C：对同一场景尝试改批 Plan A 必须返回 409 Conflict（绝不产生第二套矛盾正式卡）；
              重提 Plan B 幂等返回与 B 完全一致的 card_url；读取正式卡返回 200 且含模拟标识；篡改 token 返回 400
    """
    import json

    shared_db = str(tmp_path / "shared_abc_approvals.sqlite3")
    shared_env = dict(**__import__("os").environ)
    shared_env["CARD_SIGNING_SECRET"] = "test-multi-instance-secret-999"
    shared_env["APPROVAL_DB_PATH"] = shared_db
    for k in (
        "VERTEX_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_APPLICATION_CREDENTIALS",
        "APPROVAL_GCS_BUCKET",
        "K_SERVICE",
        "K_REVISION",
    ):
        shared_env.pop(k, None)

    # 进程 A：仲裁
    code_a = (
        "import json, google.auth\n"
        "from google.auth.exceptions import DefaultCredentialsError\n"
        "google.auth.default = lambda *a, **kw: (_ for _ in ()).throw(DefaultCredentialsError('no adc'))\n"
        "from fastapi.testclient import TestClient\n"
        "from app.main import app\n"
        "r = TestClient(app).post('/api/arbitrate', json={'blocked_edge_ids': ['e_192_foothill']})\n"
        "assert r.status_code == 200\n"
        "d = r.json()\n"
        "print(json.dumps({'session_id': d['session_id'], 'approval_token': d['approval_token']}))\n"
    )
    out_a = subprocess.run([sys.executable, "-c", code_a], capture_output=True, text=True, check=True, env=shared_env)
    payload_a = json.loads(out_a.stdout.strip().splitlines()[-1])

    # 进程 B：跨进程首次拍板 Plan B + 同进程重提 Plan B 幂等
    code_b = (
        "import json\n"
        "from fastapi.testclient import TestClient\n"
        "from app.main import app\n"
        "c = TestClient(app)\n"
        f"req = {{'session_id': {payload_a['session_id']!r}, 'approval_token': {payload_a['approval_token']!r}, 'selected_plan_id': 'plan_b', 'lang': 'en'}}\n"
        "r1 = c.post('/api/approve', json=req)\n"
        "assert r1.status_code == 200, r1.text\n"
        "r2 = c.post('/api/approve', json=req)\n"
        "assert r2.status_code == 200, r2.text\n"
        "u1 = next(x['card_url'] for x in r1.json()['citizen_cards'] if x['zone_id'] == 'zone_riviera_east')\n"
        "u2 = next(x['card_url'] for x in r2.json()['citizen_cards'] if x['zone_id'] == 'zone_riviera_east')\n"
        "assert u1 == u2\n"
        "tok = next(x['card_token'] for x in r1.json()['citizen_cards'] if x['zone_id'] == 'zone_riviera_east')\n"
        "print(json.dumps({'card_url': u1, 'card_token': tok}))\n"
    )
    out_b = subprocess.run([sys.executable, "-c", code_b], capture_output=True, text=True, check=True, env=shared_env)
    payload_b = json.loads(out_b.stdout.strip().splitlines()[-1])

    # 进程 C：跨进程改批 Plan A 必须 409 Conflict；跨进程重提 Plan B 幂等返回相同 URL；读卡 200 且含模拟标识
    code_c = (
        "from fastapi.testclient import TestClient\n"
        "from app.main import app\n"
        "c = TestClient(app)\n"
        f"req_a = {{'session_id': {payload_a['session_id']!r}, 'approval_token': {payload_a['approval_token']!r}, 'selected_plan_id': 'plan_a', 'lang': 'en'}}\n"
        "r_conflict = c.post('/api/approve', json=req_a)\n"
        "assert r_conflict.status_code == 409, f'Expected 409, got {r_conflict.status_code}: {r_conflict.text}'\n"
        f"req_b = {{'session_id': {payload_a['session_id']!r}, 'approval_token': {payload_a['approval_token']!r}, 'selected_plan_id': 'plan_b', 'lang': 'en'}}\n"
        "r_idem = c.post('/api/approve', json=req_b)\n"
        "assert r_idem.status_code == 200, r_idem.text\n"
        "u_c = next(x['card_url'] for x in r_idem.json()['citizen_cards'] if x['zone_id'] == 'zone_riviera_east')\n"
        f"assert u_c == {payload_b['card_url']!r}\n"
        f"r = c.get({payload_b['card_url']!r})\n"
        "assert r.status_code == 200, r.text\n"
        "assert r.headers['x-card-status'] == 'issued'\n"
        "assert 'ISSUED · PLAN_B' in r.text\n"
        "assert 'HACKATHON SIMULATION ONLY' in r.text\n"
        "assert 'SBCC West Campus' in r.text\n"
        f"bad = c.get('/api/issued-card/{payload_b['card_token'][:-1]}X?lang=en')\n"
        "assert bad.status_code == 400\n"
        "print('THREE_PROCESS_ABC_CONFLICT_AND_READ_OK')\n"
    )
    out_c = subprocess.run([sys.executable, "-c", code_c], capture_output=True, text=True, check=True, env=shared_env)
    assert "THREE_PROCESS_ABC_CONFLICT_AND_READ_OK" in out_c.stdout


def test_p0_3_concurrent_approvals_allow_only_one_plan_atomically():
    """多线程并发对同一 session_id 抢批 Plan A 与 Plan B，只能有一个方案胜出，另一方案全部 409。"""
    from concurrent.futures import ThreadPoolExecutor

    arb = client.post("/api/arbitrate", json={"blocked_edge_ids": ["e_192_foothill"]}).json()

    def _attempt(plan_id: str) -> tuple[str, int]:
        r = client.post(
            "/api/approve",
            json={
                "session_id": arb["session_id"],
                "approval_token": arb["approval_token"],
                "selected_plan_id": plan_id,
                "lang": "en",
            },
        )
        return plan_id, r.status_code

    plans = ["plan_a", "plan_b", "plan_a", "plan_b", "plan_a", "plan_b"]
    with ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(_attempt, plans))

    winners = {pid for pid, code in results if code == 200}
    losers = {pid for pid, code in results if code == 409}
    assert len(winners) == 1
    assert len(losers) == 1
    assert winners != losers
    assert all(code in (200, 409) for _, code in results)


def test_p0_3_gcs_atomic_conditional_write_and_managed_bucket_guard(monkeypatch):
    """验证 GCS if_generation_match=0 原子条件写路径（首次成功、同方案幂等、改批 409）与托管缺桶显式报错。"""
    from google.api_core.exceptions import PreconditionFailed
    from app.approval_store import ApprovalConflictError, claim_session_approval

    # 1. 托管环境缺少 APPROVAL_GCS_BUCKET 必须显式报错
    monkeypatch.setenv("K_SERVICE", "evac-grid")
    monkeypatch.delenv("APPROVAL_GCS_BUCKET", raising=False)
    with pytest.raises(RuntimeError, match="APPROVAL_GCS_BUCKET"):
        claim_session_approval("evac-managed-nobucket", "plan_b")

    # 2. 合成 GCS 客户端验证 if_generation_match=0 原子语义
    monkeypatch.setenv("APPROVAL_GCS_BUCKET", "evac-grid-state-bucket")
    store: dict[str, str] = {}

    class _FakeBlob:
        def __init__(self, name: str):
            self.name = name

        def upload_from_string(self, data: str, content_type: str = "", if_generation_match=None):
            assert if_generation_match == 0
            if self.name in store:
                raise PreconditionFailed("Object already exists")
            store[self.name] = data

        def download_as_text(self, encoding: str = "utf-8") -> str:
            return store[self.name]

    class _FakeBucket:
        def blob(self, name: str):
            return _FakeBlob(name)

    class _FakeStorageClient:
        def __init__(self, project=None, credentials=None):
            pass

        def bucket(self, name: str):
            assert name == "evac-grid-state-bucket"
            return _FakeBucket()

    import google.auth
    import google.cloud.storage as gcs_mod

    monkeypatch.setattr(google.auth, "default", lambda scopes=None: (object(), "aqiao-518116"))
    monkeypatch.setattr(gcs_mod, "Client", _FakeStorageClient)

    rec1 = claim_session_approval("evac-gcs-01", "plan_b")
    assert rec1.backend == "gcs_atomic"
    assert rec1.idempotent_replay is False

    rec2 = claim_session_approval("evac-gcs-01", "plan_b")
    assert rec2.idempotent_replay is True
    assert rec2.approved_plan_id == "plan_b"

    with pytest.raises(ApprovalConflictError):
        claim_session_approval("evac-gcs-01", "plan_a")


def test_p0_3_managed_cloud_run_fails_explicitly_without_signing_secret(monkeypatch):
    """Cloud Run 托管环境（存在 K_SERVICE）未注入 CARD_SIGNING_SECRET 时必须显式报错，绝不回退默认密钥。"""
    from app.solver import sign_pending_approval, solve_arbitration

    monkeypatch.setenv("K_SERVICE", "evac-grid")
    monkeypatch.delenv("CARD_SIGNING_SECRET", raising=False)
    res = solve_arbitration()
    with pytest.raises(RuntimeError, match="CARD_SIGNING_SECRET"):
        sign_pending_approval("evac-managed-test", res)

    # 显式注入强密钥后恢复正常
    monkeypatch.setenv("CARD_SIGNING_SECRET", "prod-secret-from-secret-manager-xyz")
    tok = sign_pending_approval("evac-managed-test", res)
    assert "." in tok


def test_p0_4_default_vertex_location_is_global_and_deploy_uses_secret_manager(monkeypatch):
    """验证 Gemini 默认模型端点为 global（与 Cloud Run 区域解耦），且部署脚本使用 Secret Manager 无明文默认密钥。"""
    from pathlib import Path
    from app.agents.vision_scout import analyze_field_photo

    monkeypatch.delenv("GOOGLE_CLOUD_LOCATION", raising=False)
    captured = {}

    class _FakeCreds:
        pass

    import google.auth
    monkeypatch.setattr(google.auth, "default", lambda scopes=None: (_FakeCreds(), "aqiao-518116"))

    class _FakeGenaiClient:
        def __init__(self, **kwargs):
            captured.update(kwargs)
            raise RuntimeError("stop before network")

    import google.genai as genai_mod
    monkeypatch.setattr(genai_mod, "Client", _FakeGenaiClient)
    v = analyze_field_photo(b"fake-img", "image/png")
    assert captured.get("location") == "global"
    assert v.status == "vision_unavailable"

    deploy_sh = (Path(__file__).resolve().parents[2] / "deploy" / "deploy_cloud_run.sh").read_text(encoding="utf-8")
    assert "--set-secrets" in deploy_sh
    assert "CARD_SIGNING_SECRET=" in deploy_sh and "change-me" not in deploy_sh
    assert "VERTEX_LOCATION=\"${GOOGLE_CLOUD_LOCATION:-global}\"" in deploy_sh
    assert "roles/secretmanager.secretAccessor" in deploy_sh
    assert "APPROVAL_GCS_BUCKET" in deploy_sh
    assert "roles/storage.objectUser" in deploy_sh


# ==================== P0-4：合成 Cloud Run Metadata ADC 路径覆盖 ====================

def test_p0_4_metadata_adc_path_for_vertex_and_bigquery_without_local_files(monkeypatch):
    """
    无本地凭据文件、无 API Key 时，只要 google.auth.default() 返回 Cloud Run 元数据身份，
    Vertex AI 与 BigQuery 均必须进入标准 ADC 路径而非提前被本地文件存在性检查屏蔽。
    """
    class _FakeComputeCredentials:
        service_account_email = "evac-grid-sa@aqiao-518116.iam.gserviceaccount.com"

    fake_creds = _FakeComputeCredentials()
    import google.auth

    monkeypatch.setattr(google.auth, "default", lambda scopes=None: (fake_creds, "aqiao-518116"))

    v_auth = resolve_vertex_auth()
    assert v_auth.source == "adc"
    assert v_auth.credentials is fake_creds
    assert v_auth.project == "aqiao-518116"

    bq_auth = resolve_bigquery_auth()
    assert bq_auth.source == "adc"
    assert bq_auth.credentials is fake_creds

    # 验证 BigQuery 客户端确实使用该合成 Metadata ADC 进入 live 查询路径
    captured = {}

    class _FakeRow:
        osm_id = "1001"
        facility_name = "Santa Barbara Cottage Hospital"
        category = "hospital"
        distance_m = 3200.5
        lat = 34.432
        lng = -119.721

    class _FakeJob:
        total_bytes_billed = 10485760

        def result(self, timeout=20):
            return [_FakeRow()]

    class _FakeBQClient:
        def __init__(self, project=None, credentials=None):
            captured["project"] = project
            captured["credentials"] = credentials

        def query(self, sql, job_config=None):
            captured["sql"] = sql
            return _FakeJob()

    import google.cloud.bigquery as bq_mod

    monkeypatch.setattr(bq_mod, "Client", _FakeBQClient)
    trace = query_nearby_facilities(radius_m=8500)
    assert trace.mode == "bigquery_live"
    assert captured["credentials"] is fake_creds
    assert captured["project"] == "aqiao-518116"
    assert trace.facilities[0].name == "Santa Barbara Cottage Hospital"

    # 同时验证 ADK ParallelAgent 实例化正常
    parallel = build_adk_parallel_debate_agent("gemini-4-carbon")
    assert len(parallel.sub_agents) == 2
