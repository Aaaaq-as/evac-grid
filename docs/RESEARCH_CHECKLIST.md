# 开源组件与公开数据调研清单（已完成一手核验）

> 核验日期：`2026-12-28`
> 目标：锁死可直接复用的开源库、Google 官方 ADK/Vertex AI 写法、BigQuery GIS 公开表与避坑点，零商业 API Key 依赖，直接进入开发。

---

## 1. Google 官方栈与工程避坑（已核验）
- [x] **Google ADK (Python)**：`github.com/google/adk-python`（Apache-2.0）与 `github.com/google/adk-samples`（Apache-2.0）。
  - **支持原生编排**：`ParallelAgent`（并发跑 `priority_triage` 与 `route_optimizer`）、`SequentialAgent` 及新版 Graph Workflows。
  - **关键避坑点**：在嵌套 `SequentialAgent` 内直接使用 `ctx.request_confirmation()` 做 Human-in-the-Loop 时，异步事件流暂停/恢复冒泡容易出边界问题。
  - **推荐架构解**：在自定义 FastAPI（`lifespan` 托管 ADK `Runner`）中显式管理两段式状态机——第一段由 ADK `ParallelAgent` 产出结构化冲突方案（`Plan A / Plan B`）并进入 `awaiting_approval`；指挥官在前端点击拍板后，调 `/api/approve` 触发 `field_comms` 生成 `<15KB` 市民卡。既 100% 符合真 ADK 编排，又彻底规避框架嵌套审批 Bug。
- [x] **Vertex AI 统一 SDK（`google-genai`）**：
  - 必须配置官方标准环境变量：`GOOGLE_GENAI_USE_VERTEXAI=1`、`GOOGLE_CLOUD_PROJECT=aqiao-518116`、`GOOGLE_CLOUD_LOCATION=us-central1`。
  - 原生支持 `types.Image.from_file()` / `types.Part.from_bytes()` 多模态路障识图 + Pydantic `response_schema` 强类型 JSON 输出（`temperature=0.2` 控稳）。
- [ ] **Agents for Impact Phase III 官方最终细则**：2027 年 1 月上线后第一时间在 `agents4impact.com` 核对最终提交表单与必选标签。

---

## 2. 真实公开数据集与示范城市选型（已核验）
- [x] **示范城市建议**：**加州圣巴巴拉（Santa Barbara）或洛杉矶沿海山火走廊（Pacific Palisades / Malibu）**。
  - 理由：背山面海、天然只有极少数沿海/山口主干道（如 US-101 / PCH），一旦山火蔓延或单条主干道倒树/塌方封路，立刻形成高度真实的“养老院重症运力 vs 社区主干道疏散”资源死锁，演示张力拉满。
- [x] **BigQuery GIS 公开地理数据（零成本、直接吃官方栈加分）**：
  - 核心表：`bigquery-public-data.geo_openstreetmap.planet_features`（原生 `GEOGRAPHY` 类型）。
  - 性能规范：一律使用空间索引谓词 `ST_DWITHIN(osm.geometry, incident_geom, 5000)` 筛选 5km 内医院（`feature_type = 'hospital'`）、养老院与避难所，**严禁**写成 `ST_Distance(...) <= 5000`。
- [x] **气象/灾害与避难所补充数据**：
  - 气象/灾害：BigQuery `bigquery-public-data.noaa_*` 公开气象事件表 / NASA FIRMS 公开山火边界 GeoJSON。
  - 避难所与高危设施（避坑记录）：原 DHS `hifld-geoplatform.opendata.arcgis.com` 已下线；改用社区归档镜像（HIFLD Next / Public Environmental Data Partners）及加州 **Cal OES / WIFIRE Commons** 公开的 FEMA National Shelter System (NSS) GeoJSON（Esri REST 接口附 `f=geojson` 即可直拉）。

---

## 3. GitHub 可复用开源轮子选型表（零商业 Key）

| 类别 | 选定开源项目 / 数据源 | 协议 | 用途与选型理由 |
| :--- | :--- | :--- | :--- |
| **多智能体编排** | `google/adk-python` + `google/adk-samples` | Apache-2.0 | 官方必选栈；`ParallelAgent` 并发博弈 + FastAPI `Runner` 显式审批态 |
| **大模型 SDK** | `googleapis/python-genai` (`google-genai`) | Apache-2.0 | 统一 Vertex AI 调用，支持多模态识图与 Pydantic 结构化输出 |
| **空间查询与数仓** | BigQuery GIS (`geo_openstreetmap` / `noaa_*`) | Public Data | 实时空间过滤医院/养老院/避难所与风险多边形交集 |
| **确定性路网求解** | `networkx` + `shapely` | BSD-3 | 离线导出示范城市主干道拓扑 JSON，Cloud Run 内 `<20ms` 确定性重算与时间步进推演，零幻觉 |
| **前端暗色矢量底图** | `maplibre/maplibre-gl-js` + `openfreemap/openfreemap` | BSD-3 / MIT | `https://tiles.openfreemap.org/styles/dark` **零 API Key、免费无速率限制**，极速出暗色工业测控底图 |
| **轨迹动效与时间轴** | MapLibre 原生 GeoJSON 双线 / `visgl/deck.gl` (`TripsLayer`) | BSD-3 / MIT | 支撑 `T+0 → T+120m` 灰色虚线（Ghost）vs 高亮实线（Active）同屏反事实推演 |
| **离线市民生存卡** | 纯内联 HTML + SVG（零外部依赖） | 自研 MIT | 零地图瓦片、零外部字体，严格控在 `6KB–10KB`（`<15KB` 红线），灾区 3G 弱网秒开 |

---

## 4. GitHub & YouTube 精选可借鉴项目清单（优先拆解）

### A. YouTube 官方竞赛与实战演示（必看，摸清评委口味与节奏）
1. **Google Cloud Agents for Impact 官方频道**：`https://www.youtube.com/@agentsforimpacthackathon`
   - **看什么**：直接看 Phase I 线下赛（多伦多、纽约、森尼维尔等）的真实现场路演与获奖 Demo！重点观察评委最喜欢哪种叙事节奏、以及绝大多数参赛作品的真实水平（确认我们的降维打击空间）。
2. **Google Cloud Agents for Impact 官方资源中心**：`https://cloud.google.com/resources/agents-for-impact-2026`
   - **看什么**：官方推荐的 Starter Kit、数据接入规范与评分侧重点。
3. **Google Cloud Tech —《Build a BigQuery AI Agent with ADK & Cloud Run (Serverless Expeditions)》**（YouTube 搜标题直达）
   - **学什么**：官方布道师演示如何把 BigQuery 数据仓库接进 Google ADK 并丝滑部署到 Cloud Run，直接抄它的工程连接范式。
4. **Google Cloud Tech —《Automate Project Intake with Multi-Agent AI using MCP, Google ADK, Cloud Run, and BigQuery》**（YouTube 搜标题直达）
   - **学什么**：多智能体 + MCP + BigQuery + Cloud Run 端到端完整串联架构。

### B. GitHub 优质开源项目（拆架构、借视觉、学代码）
1. **`google/adk-recipes`**（`https://github.com/google/adk-recipes`）— 重点看 `ambient-quality-agent` 模式
   - **借什么**：学习怎么在 `google-adk` 外面包一层自定义 FastAPI + 前端 Control Tower 实时控制台（`/api/*` 路由 + 会话状态与实时轨迹追踪），而不是只交默认的 `adk web` 丑界面。
2. **`google/adk-python`**（`https://github.com/google/adk-python`）
   - **借什么**：参考 `ParallelAgent`、`FunctionTool(require_confirmation=...)` 与 Graph Workflow 的最新写法。
3. **`sisl/PyroRL`**（`https://github.com/sisl/PyroRL`，斯坦福智能系统实验室）
   - **借什么**：专门针对**山火疏散（Wildfire Evacuation）**建模的开源仿真仓！学习它如何抽象「受灾人口网格、疏散路径瓶颈与动态逃生概率」，让我们的 `T+0 → T+120m` 确定性时间步进模型更有学术与专业说服力。
4. **`visgl/deck.gl` + `@deck.gl/maplibre`**（`https://github.com/visgl/deck.gl`）与 **`openfreemap/openfreemap`**（`https://github.com/openfreemap/openfreemap`）
   - **借什么**：拆解 `MapLibreOverlay` + `TripsLayer` / `GeoJsonLayer` 叠加在 OpenFreeMap 免费暗色底图上的写法，以及 `awesome-maplibre` 生态里的 **Kanari**（山火热点追踪）和 **Lifeline**（人道主义疏散路由与人口点云可视化）的地图视觉表现。

---

## 5. 下一阶段最小验证动作（看完参考项目后立刻开工）
1. **拉取示范城市真实快照**：从 BigQuery `geo_openstreetmap.planet_features` 导出 1 份加州沿海示范城市的医院、养老院、避难所与主干道节点 JSON（缓存为确定性求解器底座，同时保留实时 BigQuery GIS 查询接口供评委验明正身）。
2. **跑通 Vertex AI 冒烟测试**：用本机 Python 调通 `GOOGLE_GENAI_USE_VERTEXAI=1` 下的 `gemini-4-neon`（传 1 张倒树封路测试图返回结构化路障 JSON）和 `gemini-4-carbon`。
3. **验证 `<15KB` 弱网卡模板**：写一个静态 SVG 生存卡原型，实测字节数并手机扫码预览效果。
