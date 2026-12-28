"""跨实例共享原子审批存储（生产用 GCS if_generation_match=0 条件写，本地用 SQLite 原子锁）。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from typing import Literal

from app.gcp_auth import resolve_adc_credentials
from app.solver.citizen_card import is_managed_cloud_run_env


class ApprovalConflictError(Exception):
    """同一会话已批准过另一套方案时抛出，对应 HTTP 409 Conflict。"""

    def __init__(self, session_id: str, existing_plan_id: str, requested_plan_id: str) -> None:
        self.session_id = session_id
        self.existing_plan_id = existing_plan_id
        self.requested_plan_id = requested_plan_id
        super().__init__(
            f"Session '{session_id}' already approved '{existing_plan_id}'; "
            f"cannot switch to '{requested_plan_id}'."
        )


@dataclass(frozen=True)
class ApprovalRecord:
    """不可变的首次批准记录。"""

    session_id: str
    approved_plan_id: Literal["plan_a", "plan_b"]
    approved_at: str
    backend: Literal["gcs_atomic", "sqlite_atomic"]
    idempotent_replay: bool = False


def _default_sqlite_path() -> Path:
    custom = (os.getenv("APPROVAL_DB_PATH") or "").strip()
    if custom:
        return Path(custom)
    return Path(tempfile.gettempdir()) / "evac_grid_approvals.sqlite3"


def _claim_sqlite(session_id: str, selected_plan_id: Literal["plan_a", "plan_b"]) -> ApprovalRecord:
    """
    基于 SQLite PRIMARY KEY + BEGIN IMMEDIATE 事务的跨进程/高并发原子占位。
    适用于本地多进程与测试环境，重启后依然持久保留。
    """
    db_path = _default_sqlite_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    conn = sqlite3.connect(str(db_path), timeout=15.0, isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=FULL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS session_approvals (
                session_id TEXT PRIMARY KEY,
                approved_plan_id TEXT NOT NULL,
                approved_at TEXT NOT NULL
            )
            """
        )
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT approved_plan_id, approved_at FROM session_approvals WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        if row is not None:
            existing_plan, approved_at = row[0], row[1]
            conn.execute("COMMIT")
            if existing_plan != selected_plan_id:
                raise ApprovalConflictError(session_id, existing_plan, selected_plan_id)
            return ApprovalRecord(
                session_id=session_id,
                approved_plan_id=existing_plan,  # type: ignore[arg-type]
                approved_at=approved_at,
                backend="sqlite_atomic",
                idempotent_replay=True,
            )

        conn.execute(
            "INSERT INTO session_approvals (session_id, approved_plan_id, approved_at) VALUES (?, ?, ?)",
            (session_id, selected_plan_id, now_iso),
        )
        conn.execute("COMMIT")
        return ApprovalRecord(
            session_id=session_id,
            approved_plan_id=selected_plan_id,
            approved_at=now_iso,
            backend="sqlite_atomic",
            idempotent_replay=False,
        )
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:  # noqa: BLE001
            pass
        raise
    finally:
        conn.close()


def _claim_gcs(
    bucket_name: str,
    session_id: str,
    selected_plan_id: Literal["plan_a", "plan_b"],
) -> ApprovalRecord:
    """
    基于 Google Cloud Storage 条件写（if_generation_match=0）的分布式强一致原子占位。
    多实例并发审批同一 session_id 时仅首个写入成功，其余触发 PreconditionFailed 后读取已有记录判幂等或 409。
    """
    from google.api_core.exceptions import PreconditionFailed
    from google.cloud import storage

    auth = resolve_adc_credentials(scopes=["https://www.googleapis.com/auth/devstorage.read_write"])
    if auth.source != "adc":
        raise RuntimeError(
            f"GCS atomic approval store requires standard GCP ADC / Cloud Run service identity: {auth.detail}"
        )

    client = storage.Client(project=auth.project, credentials=auth.credentials)
    bucket = client.bucket(bucket_name)
    blob = bucket.blob(f"approvals/{session_id}.json")
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    payload = json.dumps(
        {
            "session_id": session_id,
            "approved_plan_id": selected_plan_id,
            "approved_at": now_iso,
        }
    )

    try:
        # 原子条件写：仅当对象尚不存在（generation == 0）时允许创建
        blob.upload_from_string(
            payload,
            content_type="application/json",
            if_generation_match=0,
        )
        return ApprovalRecord(
            session_id=session_id,
            approved_plan_id=selected_plan_id,
            approved_at=now_iso,
            backend="gcs_atomic",
            idempotent_replay=False,
        )
    except PreconditionFailed as exc:
        existing_raw = blob.download_as_text(encoding="utf-8")
        existing = json.loads(existing_raw)
        existing_plan = existing["approved_plan_id"]
        if existing_plan != selected_plan_id:
            raise ApprovalConflictError(session_id, existing_plan, selected_plan_id) from exc
        return ApprovalRecord(
            session_id=session_id,
            approved_plan_id=existing_plan,
            approved_at=existing.get("approved_at", now_iso),
            backend="gcs_atomic",
            idempotent_replay=True,
        )


def claim_session_approval(
    session_id: str,
    selected_plan_id: Literal["plan_a", "plan_b"],
) -> ApprovalRecord:
    """
    跨实例原子声明某会话的首次批准方案：
    - 若配置了 APPROVAL_GCS_BUCKET：走 GCS if_generation_match=0 强一致条件写；
    - 若在 Cloud Run 托管环境（K_SERVICE/K_REVISION）且未配置 APPROVAL_GCS_BUCKET：显式失败，拒绝退回单机文件；
    - 本地开发/测试环境：走 SQLite WAL + PRIMARY KEY 原子事务（跨进程/并发/重启持久有效）。
    """
    gcs_bucket = (os.getenv("APPROVAL_GCS_BUCKET") or "").strip()
    if gcs_bucket:
        return _claim_gcs(gcs_bucket, session_id, selected_plan_id)

    if is_managed_cloud_run_env():
        raise RuntimeError(
            "APPROVAL_GCS_BUCKET must be configured in managed Cloud Run environment "
            "to enforce cross-instance atomic session approvals."
        )

    return _claim_sqlite(session_id, selected_plan_id)
