# EVAC-GRID（简体中文）

**实时灾害应急疏散多智能体指挥台** —— Google Cloud「Agents for Impact」Phase III 线上黑客松（2027.01–2027.03）参赛项目。

[English](README.md) · 简体中文

## 核心特性

1. **资源死锁博弈与指挥官一票拍板**：由 Google ADK 驱动的 `priority_triage` 与 `route_optimizer` 在运力/通道冲突时输出带精确量化代价的 `Plan A / Plan B`，拒绝伪多智能体串行流水线。
2. **灾区弱网 `<15KB` 离线矢量市民卡**：无需加载地图瓦片，指挥官拍板后实时向右下角市民端推送高对比黑白 SVG 疏散卡与多语种极简指令。
3. **`T+0 → T+120m` 反事实因果时间轴**：同屏对比原方案虚线与改道实线，直观量化避免暴露人数与撤离提速分钟数。

## 在线公开演示与 100 秒演示片

- **Cloud Run 公网演示地址（参赛模拟）**：https://evac-grid-287137254106.us-central1.run.app/
- **100 秒英文配音 1080p 演示片**：[`demo-video/output/EVAC-GRID_Demo_100s_1080p.mp4`](demo-video/output/EVAC-GRID_Demo_100s_1080p.mp4)（[英文字幕 SRT](demo-video/output/EVAC-GRID_Demo_100s.srt) · [旁白脚本](demo-video/script/voiceover_script.md)）
- **免责声明**：*本项目为参赛模拟演示，所有疏散路线与指令卡均非真实应急疏散命令。*

详细立项架构与演示脚本见 [`docs/BLUEPRINT.md`](docs/BLUEPRINT.md)，开源与公开数据集调研清单见 [`docs/RESEARCH_CHECKLIST.md`](docs/RESEARCH_CHECKLIST.md)，全套 P0 独立复审与回归证据见 [`docs/EVAC_P0_FIX_REPORT.md`](docs/EVAC_P0_FIX_REPORT.md)。
