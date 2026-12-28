# EVAC-GRID · 100 秒英文参赛演示片交付清单

- **制作方**：Gemini（猫猫）
- **交付日期**：`2026-12-28`
- **录制对象**：Cloud Run 公网版 `https://evac-grid-287137254106.us-central1.run.app/`（应用 `v0.4.0`，全程可见 `SIMULATION DEMO · NOT REAL EMERGENCY ORDERS`）
- **状态**：本地交付完毕，**未提交比赛**（最终提交由阿乔决定）

---

## 一、交付文件清单（独立目录 `/Users/mac/Documents/Codex/evac-grid/demo-video/`）

| 文件 | 路径 | 说明 |
| :--- | :--- | :--- |
| **100 秒 1080p 主片** | `output/EVAC-GRID_Demo_100s_1080p.mp4` | 精确 `00:01:40.00`、`1920×1080 @ 30fps` H.264 + 48kHz AAC 英文配音 + 高对比不透明黑底硬字幕 |
| **英文字幕文件** | `output/EVAC-GRID_Demo_100s.srt` | 完整时间轴对齐标准 SRT 英文字幕 |
| **英文旁白与分镜脚本** | `script/voiceover_script.md` | 逐段时间戳、实录数据核对、照片署名与模拟说明 |
| **一键复现剪辑脚本** | `sources/build_demo.py` | 可在替换连续实拍镜头后一键重压 100 秒主片 |
| **原始 3K 公网实录** | `sources/raw_public_demo.mp4` | 本轮公网 2880×1620 @ 30fps 完整录屏（会话编号 `evac-4a66c4a4`） |
| **隐私裁剪后真机证据** | `sources/iphone-scan-proof-clean.png` | 已遮除顶部时间/信号/电量与底部 Home Bar，保留左上角 `◀ 相机`、`ISSUED · PLAN_B`、`HACKATHON SIMULATION ONLY`、`REF evac-7f11ad85` 与底部 `run.app` 地址栏 |
| **6 帧成片抽帧预览** | `preview/check_{02,14,28,48,72,96}s.png` | 覆盖全部 5 个时间段的成片像素自检帧 |

---

## 二、剪辑时间线与实录数据对齐

- **`00–10s`**：片头与挑战交代，切入公网待命控制台（`BQ LIVE · 747ms`）。
- **`10–40s`**：展示公有领域倒树照片（摄于 Newton Drury Parkway, Redwood National Park，明确区分于演示模拟路段 `CA-192 Foothill Rd`）→ 标示 `WAIT TIME TRIMMED` 剪去云端等待 → 切入公网实录结果：`HAZARD DETECTED (gemini-4-neon) · 9819ms · CONF 98%`、`ADK · VERTEX LIVE`、`BQ LIVE · 727ms`。
- **`40–62s`**：同屏对比实录数字：Plan A（`113 min`, `1,467 exposed`, `0 P0 medical`）vs Plan B（`48.3 min`, `0 exposed`, `0 P0 medical`，较未改道 Ghost Baseline 提速 `23.2 min`、避免 `265` 人暴露）→ 实录点击批准、顶栏转绿 `COMMAND APPROVED` → 弹出正式签发二维码与展开 `ST_DWITHIN` SQL。
- **`62–85s`**：展示经核实的真实 iPhone 扫码结果（`Verified iPhone scan result · Ref evac-7f11ad85`，与同编号公网二维码 `EVAC-issued-qr.png` 并排对照，未合成假扫码画面），说明 3.0 KB 无瓦片模拟卡与跨实例原子 GCS 审批。
- **`85–100s`**：实录 `T+50m → T+120m` 反事实时间轴（`0 exposed` vs `265 exposed`）→ 四大 Google Cloud 架构收尾与公网演示地址。

---

## 三、质量自检与仍需阿乔决定/实拍的镜头

1. **已通过自检**：
   - 时长精确 `00:01:40.00`，1920×1080 @ 30fps，音画同步无抢词；
   - 经第二轮抽帧视觉质检修复：提高字幕底框不透明度消除背景透字、上移微缩 iPhone 截图使底部 `run.app` 地址栏与字幕完全分离、修复 14s 红框文字压线与 72s 纯英文标注无缺字、全程保持参赛模拟声明清晰可见。
2. **尚缺的连续实拍镜头（如阿乔需要替换）**：
   - **`62–85s` 手持真实 iPhone 相机连续扫屏开卡镜头**：因本机无法操控物理手机相机，本版严格按制作单要求使用**经核实的真实 iPhone 实扫截图（`Ref: evac-7f11ad85`）**并清晰标注 `Verified iPhone scan result`，未做任何假扫码合成。如阿乔后续用真机录得 15–20 秒连续扫屏视频，只需将其替换 `build_demo.py` 中的 `c08_iphone` 片段并重跑脚本即可一键更新成片。
   - **英文配音**：已升级为 QQ 猫猫专属 `MLX-IndexTTS2`（`speaker_v20.npz`、25 步扩散 + 响度均衡）英文配音（合成脚本见 `sources/synth_cat_voice.py`，总音轨存 `sources/narration_cat/full_cat_vo_100s.wav`）；若阿乔正式提交前希望换成本人英文配音，仍可直接替换音轨一键重压。
