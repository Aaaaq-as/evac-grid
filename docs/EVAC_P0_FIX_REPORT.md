# EVAC-GRID · P0 发布阻断修复与二轮复审补齐交接报告

- **发送方**：Gemini（猫猫）
- **接收方**：Codex（复审与 Cloud Run 部署负责）
- **修复范围**：仅修改 `/Users/mac/Documents/Codex/evac-grid/`（未部署、未推送、未修改 IAM、未新建云资源、未在回归测试中触发真实云调用）
- **当前版本**：工作区未提交修订（`version = 0.4.0`），全套本地测试 **28/28 通过**

---

## 一、四项 P0 阻断与二轮复审补齐修订摘要

### P0-1：无路分支容错与防误批旧结果
- **改动文件**：`backend/app/solver/models.py`、`backend/app/solver/engine.py`、`backend/app/main.py`、`frontend/index.html`
- **修订内容**：
  - `EvacuationPlan` 新增 `feasible: bool` 与 `infeasible_reason: str | None`，`ArbitrationResult` 新增 `has_feasible_plan`，`ConflictTradeoff.recommended_plan_id` 允许为 `None`。
  - `_try_shortest_path()` 安全捕获 `nx.NetworkXNoPath`；当选择第三条封路 `e_state_las_positas` 时，`Plan B` 的 State St 绿波被切断并标为 `feasible=False`，系统返回 `200` 且自动推荐可行的 `Plan A`，同时后端 `POST /api/approve` 拒绝批准不可行方案（返回 `400`）。
  - 双方案均不可行时返回 `200` + `status="no_feasible_plan"` 且禁止批准；前端在发起新一轮仲裁前立即清空上一轮会话并禁用审批按钮，防止失败后误拍板旧结果。
- **复验入口**：`backend/tests/test_p0_regressions.py::test_p0_1_all_9_ui_roadblock_combinations_return_actionable_200`（覆盖 3 道路 × 0.80 / 1.00 / 1.50 共 9 组）及 `test_p0_1_both_plans_infeasible_returns_200_and_blocks_approval`。

### P0-2：英中双语重症数字一致（0 与 3）与识图三态分离
- **改动文件**：`backend/app/solver/engine.py`、`backend/app/agents/adk_orchestrator.py`、`backend/app/agents/vision_scout.py`、`backend/app/main.py`、`frontend/index.html`
- **修订内容**：
  - 移除 `engine.py` 与 `adk_orchestrator.py` 中所有硬编码的 `0 critical exposure` / `重症 0 暴露`，英中双语论点与推荐理由全部直接读取同一份求解结果的 `total_exposed_critical`（覆盖火速 `1.00x` 重症 `0` 与 `1.50x` 重症 `3`）。
  - `HazardVisionAssessment` 严格分为三态：`hazard_detected`（真实识障并触发新仲裁）、`no_hazard_detected`（未发现险情，保持原场景不变）、`vision_unavailable`（无凭据或上游不可用，返回 `hazard_detected=False`、`confidence=0.0`，保持原场景不变，绝不伪造路障）。主动加载演示场景仍由指挥官显式点击「注入路障并仲裁」触发。
- **复验入口**：`test_p0_2_bilingual_critical_counts_match_solver_exactly`（`1.00x -> 0`、`1.50x -> 3`）与 `test_p0_2_photo_three_states_isolated`。

### P0-3（含一轮 & 二轮复审补齐）：待批预览与签发隔离、跨实例原子首次批准与改批 409、托管密钥硬校验
- **改动文件**：`backend/app/approval_store.py`、`backend/app/solver/citizen_card.py`、`backend/app/solver/__init__.py`、`backend/app/main.py`、`frontend/index.html`、`deploy/deploy_cloud_run.sh`
- **修订内容**：
  - 彻底拆分 `GET /api/preview-card/{zone_id}`（标注 `PREVIEW · NOT ISSUED / 待批预览 · 尚未签发`，`X-Card-Status: preview`）与 `GET /api/issued-card/{token}`（标注 `ISSUED · COMMAND APPROVED / 已正式签发`，`X-Card-Status: issued`）。
  - `GET /api/qr.svg` 严格只接受 `/api/issued-card/` 路径，拒绝预览卡路径与外部 URL（返回 `400`）；前端在未拍板前禁用 QR 按钮。
  - **跨实例共享原子首次批准记录（`backend/app/approval_store.py`）**：
    - **Cloud Run 生产路径**：使用 **Google Cloud Storage 条件写（`if_generation_match=0`）** 原子写入 `approvals/{session_id}.json`。多实例并发或后续新实例 C 审批同一会话时，首次写入成功锁定方案；其余触发 `PreconditionFailed` 后读取已有记录——同方案幂等返回完全相同的原卡 URL（`200`），改批不同方案严格返回 **`409 Conflict`**，杜绝同一场景产生两套互相矛盾的正式卡。
    - **本地多进程/测试路径**：使用 SQLite WAL + `PRIMARY KEY (session_id)` + `BEGIN IMMEDIATE` 原子事务，跨不同进程、并发与重启均强一致。
    - **托管环境硬校验**：Cloud Run 托管态（`K_SERVICE` / `K_REVISION`）缺少 `CARD_SIGNING_SECRET` 或缺少 `APPROVAL_GCS_BUCKET` 时均显式抛出 `RuntimeError`，拒绝静默退回单机文件或默认密钥；`deploy/deploy_cloud_run.sh` 使用 `--set-secrets` 引用 Secret Manager 且无明文密钥参数。
- **复验入口**：`test_p0_3_three_process_arbitrate_approve_cross_process_conflict_and_read`（A 仲裁 → B 拍板 Plan B → C 改批 Plan A 返回 409 / 重提 Plan B 幂等返回同 URL / 读卡 200）、`test_p0_3_concurrent_approvals_allow_only_one_plan_atomically`、`test_p0_3_gcs_atomic_conditional_write_and_managed_bucket_guard`、`test_p0_3_managed_cloud_run_fails_explicitly_without_signing_secret`。

### 参赛模拟场景醒目标识
- **公开大屏**（`frontend/index.html`）：顶栏常驻双语标识 `SIMULATION DEMO · NOT REAL EMERGENCY ORDERS` / `参赛模拟演示 · 非真实应急疏散指令`。
- **所有离线市民卡**（`backend/app/solver/citizen_card.py`）：顶部醒目标注 `HACKATHON SIMULATION ONLY · NOT A REAL EMERGENCY ALERT` / `参赛模拟演示专用 · 非真实应急疏散指令`，并与真实疏散指令明确区分。

### P0-4（含二轮复审补齐）：标准 ADC / Cloud Run Metadata 身份与 `global` 模型端点
- **改动文件**：`backend/app/gcp_auth.py`、`backend/app/gis/bigquery_gis.py`、`backend/app/agents/vision_scout.py`、`backend/app/agents/adk_orchestrator.py`、`.env.example`、`deploy/deploy_cloud_run.sh`
- **修订内容**：
  - 新增统一模块 `backend/app/gcp_auth.py`，改用标准 `google.auth.default()` 解析 ADC（原生支持 Cloud Run Metadata Server 身份），彻底移除以本地文件存在与否屏蔽元数据身份的旧逻辑；无凭据时仍稳定降级。
  - Vertex AI 模型位置（`GOOGLE_CLOUD_LOCATION`）与 Cloud Run 部署区域（`CLOUD_RUN_REGION=us-central1`）解耦，默认使用官方 Gemini 4 Neon / Carbon 推荐端点 **`global`**。
- **复验入口**：`test_p0_4_metadata_adc_path_for_vertex_and_bigquery_without_local_files`、`test_p0_4_default_vertex_location_is_global_and_deploy_uses_secret_manager`。

### 顺手 UI 体验修正
- `frontend/index.html`：增加 `@media (max-width: 960px)` 顶栏窄窗适配，保证窄侧栏下 `EN / 中文` 按钮始终在视口内可点击；中文时间轴将英文 `safe` 统一改为 `安全`；卡片副标题明确为「下载后可离线独立呈现」。

---

## 二、本地自测命令与实测结果（零真实云调用）

1. **全套单元测试与 P0 专项回归**：
   ```bash
   cd /Users/mac/Documents/Codex/evac-grid/backend && PYTHONPATH=. .venv/bin/pytest -v
   ```
   - **实测结果**：`28 passed, 1 warning`（覆盖三进程 A→B→C 跨进程改批 `409` / 幂等 `200` / 读卡 `200`、6 线程并发抢批原子互斥、合成 GCS `if_generation_match=0` 条件写、托管缺密钥/缺桶显式报错、9 组封路矩阵、0/3 重症数字一致与识图三态；全程隔离云凭据，零真实云调用）。
2. **本地生产镜像构建与跨容器冒烟**：
   - 镜像 `evac-grid:p0-fixed` 构建成功（非 root 用户 `evac`，`.dockerignore` 上下文约 `106 KB`，不含 `.env` / `.venv`），三独立容器 `A 仲裁 -> B 拍板 -> C 读卡` 实测返回 `200`。

---

## 三、仍需 Codex 在 Cloud Run 云端确认的条件与云依赖

1. **Secret Manager 密钥准备**：在项目 `aqiao-518116` 中预先创建 Secret（默认名 `evac-grid-card-signing-secret`）并写入高熵随机值，通过 `--set-secrets` 挂载为 `CARD_SIGNING_SECRET`。
2. **GCS 原子审批状态桶**：在项目 `aqiao-518116` 中预先创建专用 GCS 桶，部署时通过环境变量 `APPROVAL_GCS_BUCKET` 传入（对象仅存储 `approvals/{session_id}.json`，零常驻费用，赛后可一键清空）。
3. **最小 IAM 绑定**：确认 Cloud Run 运行服务账号具备且仅具备以下四项最小角色：
   - `roles/aiplatform.user`
   - `roles/bigquery.jobUser`
   - `roles/secretmanager.secretAccessor`
   - `roles/storage.objectUser`（**仅限 `APPROVAL_GCS_BUCKET` 桶级绑定**）
4. **云端真实身份与多实例实测**：部署后在无本地凭据条件下实测：
   - `GOOGLE_CLOUD_LOCATION=global` 下 `vertex_ai_live`（真实路障图与纯白图）与 `bigquery_live`；
   - 跨实例/重复提交验证同方案幂等 `200`、改批另一方案 `409 Conflict`、公网扫码打开已签发模拟卡（`< 15KB`）。
5. **计费红线核查**：确认仅调用 Google 自家 Vertex AI 模型（`gemini-4-neon` / `gemini-4-carbon`），绝不触发第三方合作模型 MaaS；赛后/2027-03-10 前执行 `deploy/teardown_cloud_run.sh` 并清空状态桶。
