"""EVAC-GRID 100 秒英文参赛演示片一键合成脚本（1080p MP4 + 英文配音 + SRT/硬字幕）。"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path("/Users/mac/Documents/Codex/evac-grid/demo-video")
SOURCES = BASE_DIR / "sources"
OUTPUT = BASE_DIR / "output"
PREVIEW = BASE_DIR / "preview"
FFMPEG = "/Users/mac/Library/Application Support/gemini-wecom-bridge/bin/ffmpeg"

W, H = 1920, 1080
FPS = 30

# 严格对齐 100 秒制作单时间窗的 5 段英文旁白与字幕
SEGMENTS = [
    {
        "id": "01_open",
        "start": 0.0,
        "end": 10.0,
        "rate": 172,
        "text": (
            "EVAC-GRID is a multi-agent wildfire evacuation command deck. "
            "When sudden roadblocks cut a coastal corridor, commanders must balance scarce capacity under shrinking escape windows."
        ),
        "subs": [
            (0.3, 4.8, "EVAC-GRID: a multi-agent wildfire evacuation command deck."),
            (4.9, 9.7, "When sudden roadblocks strike, commanders must balance scarce capacity fast."),
        ],
    },
    {
        "id": "02_vision",
        "start": 10.0,
        "end": 40.0,
        "rate": 172,
        "text": (
            "In this live Cloud Run simulation, we upload a public-domain fallen-tree photo from Newton Drury Parkway, "
            "mapped to the simulated CA-192 Foothill corridor. "
            "After trimming the live cloud wait, Gemini 4 Neon flags a full two-lane blockage at 98 percent confidence. "
            "BigQuery GIS queries nearby OpenStreetMap facilities live in 727 milliseconds, while Google ADK runs parallel agents to reroute traffic."
        ),
        "subs": [
            (10.3, 16.5, "Uploading a public-domain fallen-tree photo (Newton Drury Pkwy) to simulated CA-192."),
            (16.6, 22.8, "Live Vertex AI, ADK, and BigQuery GIS run on Cloud Run (wait time trimmed)."),
            (22.9, 31.2, "Gemini 4 Neon detects a full two-lane blockage at 98% confidence."),
            (31.3, 39.5, "BigQuery GIS runs live in 727ms while Google ADK reroutes corridors in parallel."),
        ],
    },
    {
        "id": "03_approve",
        "start": 40.0,
        "end": 62.0,
        "rate": 184,
        "text": (
            "Instead of a black-box answer, our agents surface the exact trade-off. "
            "Plan A takes 113 minutes with 1,467 residents exposed. "
            "Plan B splits corridors and rebalances shelters, clearing everyone in 48.3 minutes with zero exposed residents, "
            "saving 23.2 minutes and avoiding 265 exposures versus the baseline. "
            "Clicking Approve flips status to Command Approved and unlocks signed official QR cards."
        ),
        "subs": [
            (40.3, 45.2, "Adversarial agents surface the exact trade-off: Plan A vs Plan B."),
            (45.3, 51.0, "Plan A: 113 min, 1,467 exposed. Plan B: 48.3 min, 0 exposed, 0 critical exposed."),
            (51.1, 56.5, "Plan B saves 23.2 min and avoids 265 exposures vs unadjusted baseline."),
            (56.6, 61.7, "Human approval flips to COMMAND APPROVED and unlocks signed official QR cards."),
        ],
    },
    {
        "id": "04_iphone",
        "start": 62.0,
        "end": 85.0,
        "rate": 176,
        "text": (
            "Here is our verified iPhone scan result for reference evac-7f11ad85, paired with its matching issued QR code. "
            "Scanning opens a 3-kilobyte, tile-free offline simulation card directly in Safari, "
            "displaying Issued Plan B, Command Approved, the simulation notice, and exact shelter waypoints. "
            "Cards use stateless signed tokens backed by atomic Cloud Storage approvals across Cloud Run instances."
        ),
        "subs": [
            (62.3, 68.5, "Verified iPhone scan result (Ref: evac-7f11ad85) paired with its issued QR code."),
            (68.6, 74.8, "Opens a 3.0 KB tile-free simulation card in Safari with ISSUED & simulation notices."),
            (74.9, 80.2, "Displays exact shelter waypoints and GPS — standalone after download."),
            (80.3, 84.7, "Stateless signed tokens + atomic GCS approvals stay consistent across instances."),
        ],
    },
    {
        "id": "05_outro",
        "start": 85.0,
        "end": 100.0,
        "rate": 172,
        "text": (
            "Scrubbing the 120-minute counterfactual timeline confirms zero residents exposed under Plan B versus 265 under the unadjusted route. "
            "Built with Vertex AI Gemini, Google ADK, BigQuery GIS, and Cloud Run, EVAC-GRID is live to test online."
        ),
        "subs": [
            (85.3, 92.2, "120-minute counterfactual timeline: 0 exposed (Plan B) vs 265 exposed (Ghost)."),
            (92.3, 99.6, "Powered by Vertex AI, Google ADK, BigQuery GIS & Cloud Run · Live public demo."),
        ],
    },
]


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        "/System/Library/Fonts/SFNSMono.ttf",
        "/System/Library/Fonts/Menlo.ttc",
        "/System/Library/Fonts/HelveticaNeue.ttc",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def fmt_srt_time(sec: float) -> str:
    ms = int(round(sec * 1000))
    h, rem = divmod(ms, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def draw_swiss_bg(im: Image.Image) -> ImageDraw.ImageDraw:
    d = ImageDraw.Draw(im)
    # 极细工业测控网格背景
    for x in range(0, W, 80):
        d.line([(x, 0), (x, H)], fill=(20, 23, 28), width=1)
    for y in range(0, H, 80):
        d.line([(0, y), (W, y)], fill=(20, 23, 28), width=1)
    # 顶部常驻参赛模拟声明栏
    d.rectangle([0, 0, W, 56], fill=(13, 15, 18))
    d.line([(0, 56), (W, 56)], fill=(45, 50, 58), width=2)
    f_top = load_font(20, bold=True)
    d.rectangle([36, 18, 52, 34], fill=(229, 249, 54))
    d.text((66, 15), "EVAC-GRID // AGENTS FOR IMPACT · GOOGLE CLOUD", fill=(242, 244, 247), font=f_top)
    d.rectangle([1260, 12, 1884, 44], fill=(35, 38, 18), outline=(229, 249, 54), width=1)
    d.text((1280, 17), "SIMULATION DEMO · NOT REAL EMERGENCY ORDERS", fill=(229, 249, 54), font=load_font(18, bold=True))
    return d


def build_static_cards() -> dict[str, Path]:
    cards_dir = SOURCES / "cards"
    cards_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    # 1. 片头卡（0–3.5s）
    im = Image.new("RGB", (W, H), (10, 11, 13))
    d = draw_swiss_bg(im)
    d.text((120, 260), "01 // EMERGENCY EVACUATION MULTI-AGENT COMMAND DECK", fill=(139, 147, 161), font=load_font(24))
    d.text((120, 320), "EVAC-GRID", fill=(242, 244, 247), font=load_font(120, bold=True))
    d.rectangle([120, 470, 540, 476], fill=(229, 249, 54))
    d.text((120, 515), "Live Multimodal Roadblock Detection · Adversarial Trade-Off Arbitration", fill=(229, 249, 54), font=load_font(34))
    d.text((120, 575), "Human-in-the-Loop Approval · 3.0 KB Tile-Free Offline Citizen Cards", fill=(210, 216, 224), font=load_font(30))
    d.text((120, 740), "STACK: Vertex AI (Gemini 4 Neon/Carbon) · Google ADK · BigQuery GIS · Cloud Run", fill=(139, 147, 161), font=load_font(24))
    p_open = cards_dir / "card_open.png"
    im.save(p_open)
    paths["open"] = p_open

    # 2. 真实倒树照片介绍叠加卡（10–19s）
    im = Image.new("RGB", (W, H), (10, 11, 13))
    d = draw_swiss_bg(im)
    photo = Image.open(SOURCES / "redwood-road.jpg").convert("RGB")
    photo.thumbnail((680, 720))
    px, py = 120, 150
    d.rectangle([px - 4, py - 4, px + photo.width + 4, py + photo.height + 4], outline=(229, 249, 54), width=3)
    im.paste(photo, (px, py))

    rx = 860
    d.text((rx, 165), "02 // CITIZEN FIELD PHOTO INPUT (PUBLIC DOMAIN)", fill=(229, 249, 54), font=load_font(24, bold=True))
    d.text((rx, 225), "Real Fallen-Tree Roadblock Photo", fill=(242, 244, 247), font=load_font(44, bold=True))
    d.rectangle([rx, 295, rx + 920, 480], fill=(16, 19, 24), outline=(55, 62, 72), width=2)
    d.text((rx + 28, 320), "PHOTO ORIGIN: Newton Drury Parkway, Redwood National Park", fill=(215, 220, 228), font=load_font(24))
    d.text((rx + 28, 365), "LICENSE: Public Domain (Wikimedia Commons)", fill=(139, 147, 161), font=load_font(22))
    d.text((rx + 28, 415), "SIMULATED CORRIDOR HINT: CA-192 Foothill Rd (Santa Barbara)", fill=(229, 249, 54), font=load_font(24, bold=True))

    d.rectangle([rx, 520, rx + 920, 760], fill=(16, 19, 24), outline=(255, 59, 48), width=2)
    d.text((rx + 28, 548), "LIVE PIPELINE TRIGGERED ON CLOUD RUN (/api/analyze-photo):", fill=(255, 115, 108), font=load_font(22, bold=True))
    d.text((rx + 28, 596), "1. Vertex AI Gemini 4 Neon inspects blockage & severity", fill=(235, 238, 242), font=load_font(22))
    d.text((rx + 28, 642), "2. BigQuery GIS queries nearby OpenStreetMap facilities", fill=(235, 238, 242), font=load_font(22))
    d.text((rx + 28, 688), "3. Deterministic solver + Google ADK ParallelAgent", fill=(235, 238, 242), font=load_font(22))
    p_photo = cards_dir / "card_photo_input.png"
    im.save(p_photo)
    paths["photo"] = p_photo

    # 3. 剪去云端等待过渡卡（19–22s）
    im = Image.new("RGB", (W, H), (10, 11, 13))
    d = draw_swiss_bg(im)
    d.rectangle([280, 320, 1640, 680], fill=(15, 18, 22), outline=(229, 249, 54), width=2)
    d.text((340, 370), "LIVE CLOUD EXECUTION · WAIT TIME TRIMMED FOR 100s DEMO", fill=(229, 249, 54), font=load_font(30, bold=True))
    d.text((340, 445), "Vertex AI Gemini 4 Neon Vision:  9.8s  (vertex_ai_live · 98% conf)", fill=(242, 244, 247), font=load_font(28))
    d.text((340, 505), "BigQuery GIS ST_DWITHIN Query:  0.73s  (bigquery_live)", fill=(242, 244, 247), font=load_font(28))
    d.text((340, 565), "Google ADK ParallelAgent Debate:  live (vertex_ai_live · gemini-4-carbon)", fill=(242, 244, 247), font=load_font(28))
    p_trim = cards_dir / "card_trim.png"
    im.save(p_trim)
    paths["trim"] = p_trim

    # 4. 经核实的真实 iPhone 扫码结果卡（62–85s，底部留出 200px 字幕安全区）
    im = Image.new("RGB", (W, H), (10, 11, 13))
    d = draw_swiss_bg(im)
    d.text((100, 82), "04 // VERIFIED IPHONE SCAN RESULT · REF evac-7f11ad85", fill=(229, 249, 54), font=load_font(28, bold=True))
    d.text((100, 120), "Verified iPhone Camera -> Safari scan opening the public Cloud Run issued card", fill=(165, 173, 186), font=load_font(21))

    # 左侧：正式签发二维码卡片（底部收在 y=830，避开底部字幕区）
    d.rectangle([100, 170, 760, 830], fill=(16, 19, 24), outline=(65, 72, 82), width=2)
    d.text((140, 200), "ISSUED PUBLIC QR CODE", fill=(242, 244, 247), font=load_font(26, bold=True))
    d.text((140, 236), "Bound to approved Plan B · Ref evac-7f11ad85", fill=(139, 147, 161), font=load_font(19))
    qr_im = Image.open(SOURCES / "EVAC-issued-qr.png").convert("RGB").resize((340, 340), Image.Resampling.NEAREST)
    d.rectangle([250, 282, 610, 642], fill=(255, 255, 255))
    im.paste(qr_im, (260, 292))
    d.text((140, 672), "PAYLOAD: 3,028 bytes (2.96 KB < 15 KB)", fill=(52, 211, 153), font=load_font(21, bold=True))
    d.text((140, 710), "X-Card-Status: issued · Zero map tiles", fill=(210, 216, 224), font=load_font(19))
    d.text((140, 746), "Signed HMAC token · Cross-instance atomic GCS", fill=(139, 147, 161), font=load_font(18))

    # 中间连接箭头
    d.line([(790, 495), (915, 495)], fill=(229, 249, 54), width=5)
    d.polygon([(930, 495), (900, 479), (900, 511)], fill=(229, 249, 54))
    d.text((792, 455), "iPhone Camera", fill=(229, 249, 54), font=load_font(18, bold=True))

    # 右侧：裁剪去状态栏隐私元素的真实 iPhone 实扫截图（整体上移微缩，底部停在 y=835，彻底远离字幕）
    phone = Image.open(SOURCES / "iphone-scan-proof-clean.png").convert("RGB")
    phone.thumbnail((330, 650))
    ph_x, ph_y = 985, 175
    d.rounded_rectangle([ph_x - 14, ph_y - 14, ph_x + phone.width + 14, ph_y + phone.height + 14], radius=24, fill=(24, 27, 32), outline=(229, 249, 54), width=3)
    im.paste(phone, (ph_x, ph_y))

    # 右侧要点标注（纯英文防缺字）
    ax = 1380
    d.rectangle([ax, 190, 1840, 320], fill=(16, 19, 24), outline=(52, 211, 153), width=2)
    d.text((ax + 20, 212), "CAMERA ORIGIN PRESERVED", fill=(52, 211, 153), font=load_font(20, bold=True))
    d.text((ax + 20, 248), "Top-left Camera back-link", fill=(225, 230, 236), font=load_font(20))
    d.text((ax + 20, 278), "confirms live iPhone scan.", fill=(225, 230, 236), font=load_font(20))

    d.rectangle([ax, 355, 1840, 515], fill=(16, 19, 24), outline=(229, 249, 54), width=2)
    d.text((ax + 20, 377), "ISSUED + SIMULATION CLEAR", fill=(229, 249, 54), font=load_font(20, bold=True))
    d.text((ax + 20, 413), "ISSUED · PLAN_B", fill=(242, 244, 247), font=load_font(20))
    d.text((ax + 20, 443), "HACKATHON SIMULATION ONLY", fill=(242, 244, 247), font=load_font(19))
    d.text((ax + 20, 473), "REF evac-7f11ad85 verified.", fill=(180, 186, 196), font=load_font(19))

    d.rectangle([ax, 550, 1840, 710], fill=(16, 19, 24), outline=(65, 72, 82), width=2)
    d.text((ax + 20, 572), "CLOUD RUN PUBLIC ENDPOINT", fill=(242, 244, 247), font=load_font(20, bold=True))
    d.text((ax + 20, 608), "Opened directly in Safari on", fill=(205, 212, 220), font=load_font(20))
    d.text((ax + 20, 638), "us-central1.run.app with", fill=(205, 212, 220), font=load_font(20))
    d.text((ax + 20, 668), "pure inline SVG waypoints.", fill=(205, 212, 220), font=load_font(20))

    p_iphone = cards_dir / "card_iphone_proof.png"
    im.save(p_iphone)
    paths["iphone"] = p_iphone

    # 5. 片尾架构与公开演示入口卡（94–100s）
    im = Image.new("RGB", (W, H), (10, 11, 13))
    d = draw_swiss_bg(im)
    d.text((120, 140), "05 // GOOGLE CLOUD ARCHITECTURE · AGENTS FOR IMPACT", fill=(229, 249, 54), font=load_font(26, bold=True))
    d.text((120, 192), "EVAC-GRID", fill=(242, 244, 247), font=load_font(84, bold=True))

    boxes = [
        ("VERTEX AI", "Gemini 4 Neon (Vision) &\nGemini 4 Carbon (Debate)"),
        ("GOOGLE ADK", "ParallelAgent adversarial\ntrade-off & HITL gate"),
        ("BIGQUERY GIS", "Live ST_DWITHIN spatial\nqueries on OSM public data"),
        ("CLOUD RUN + GCS", "Serverless hosting +\natomic approval storage"),
    ]
    for idx, (title, desc) in enumerate(boxes):
        bx = 120 + idx * 430
        d.rectangle([bx, 340, bx + 400, 560], fill=(16, 19, 24), outline=(60, 66, 76), width=2)
        d.rectangle([bx, 340, bx + 400, 348], fill=(229, 249, 54))
        d.text((bx + 24, 376), title, fill=(229, 249, 54), font=load_font(26, bold=True))
        d.text((bx + 24, 432), desc, fill=(230, 234, 240), font=load_font(22))

    d.rectangle([120, 630, 1800, 770], fill=(16, 19, 24), outline=(52, 211, 153), width=2)
    d.text((156, 658), "LIVE PUBLIC DEMO (SIMULATION):", fill=(52, 211, 153), font=load_font(22, bold=True))
    d.text((156, 700), "https://evac-grid-287137254106.us-central1.run.app/", fill=(242, 244, 247), font=load_font(32, bold=True))
    d.text((120, 815), "Fallen-tree photo: Public Domain (Redwood National & State Parks / Wikimedia Commons) · All evacuation routes are simulated.", fill=(139, 147, 161), font=load_font(19))

    p_outro = cards_dir / "card_outro.png"
    im.save(p_outro)
    paths["outro"] = p_outro
    return paths


def generate_voiceover() -> Path:
    audio_dir = SOURCES / "narration"
    audio_dir.mkdir(parents=True, exist_ok=True)
    seg_wavs: list[tuple[float, Path]] = []

    for seg in SEGMENTS:
        aiff = audio_dir / f"{seg['id']}.aiff"
        wav = audio_dir / f"{seg['id']}.wav"
        subprocess.run(
            ["say", "-v", "Samantha", "-r", str(seg["rate"]), "-o", str(aiff), seg["text"]],
            check=True,
        )
        subprocess.run(
            [FFMPEG, "-y", "-i", str(aiff), "-ar", "48000", "-ac", "2", str(wav)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        # 校验每段配音不超过该段窗口时长
        probe = subprocess.run(
            [FFMPEG, "-i", str(wav)],
            capture_output=True,
            text=True,
        )
        dur_line = [ln for ln in probe.stderr.splitlines() if "Duration:" in ln][0]
        dur_str = dur_line.split("Duration:")[1].split(",")[0].strip()
        h, m, s = dur_str.split(":")
        dur = int(h) * 3600 + int(m) * 60 + float(s)
        window = seg["end"] - seg["start"] - 0.4
        print(f"VO {seg['id']}: {dur:.2f}s / window {window:.2f}s")
        if dur > window:
            # 微调 tempo 确保严格落在时间窗内不串段
            factor = min(1.25, (dur / window) + 0.02)
            fixed_wav = audio_dir / f"{seg['id']}_fit.wav"
            subprocess.run(
                [FFMPEG, "-y", "-i", str(wav), "-filter:a", f"atempo={factor:.3f}", str(fixed_wav)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            wav = fixed_wav
        seg_wavs.append((seg["start"] + 0.25, wav))

    # 精确合成 100.0 秒完整英文配音轨
    cmd = [FFMPEG, "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=100.0"]
    for _start, wav in seg_wavs:
        cmd.extend(["-i", str(wav)])

    filters = []
    mix_inputs = ["[0:a]"]
    for idx, (start_s, _wav) in enumerate(seg_wavs, start=1):
        delay_ms = int(round(start_s * 1000))
        filters.append(f"[{idx}:a]adelay={delay_ms}|{delay_ms},volume=1.15[a{idx}]")
        mix_inputs.append(f"[a{idx}]")
    filters.append(f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:normalize=0,alimiter=limit=0.95[aout]")

    out_wav = audio_dir / "full_vo_100s.wav"
    cmd.extend(["-filter_complex", ";".join(filters), "-map", "[aout]", "-t", "100.0", str(out_wav)])
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out_wav


def write_srt() -> Path:
    srt_path = OUTPUT / "EVAC-GRID_Demo_100s.srt"
    lines: list[str] = []
    idx = 1
    for seg in SEGMENTS:
        for st, ed, txt in seg["subs"]:
            lines.append(str(idx))
            lines.append(f"{fmt_srt_time(st)} --> {fmt_srt_time(ed)}")
            lines.append(txt)
            lines.append("")
            idx += 1
    srt_path.write_text("\n".join(lines), encoding="utf-8")
    return srt_path


def render_video(cards: dict[str, Path], vo_wav: Path, srt_path: Path) -> Path:
    clips_dir = SOURCES / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    raw = SOURCES / "raw_public_demo.mp4"

    # 按 100.0s 精确分段生成标准 1920x1080 30fps 视频片段
    plan = [
        ("c01_open_card", "img", cards["open"], 0.0, 3.5),
        ("c02_standby", "vid", raw, 2.0, 6.5),          # 03.5 - 10.0s
        ("c03_photo_card", "img", cards["photo"], 0.0, 9.0),  # 10.0 - 19.0s
        ("c04_trim_card", "img", cards["trim"], 0.0, 3.0),    # 19.0 - 22.0s
        ("c05_vision_live", "vid", raw, 39.0, 18.0),    # 22.0 - 40.0s (识图结果 + ADK + BQ LIVE)
        ("c06_approve", "vid", raw, 55.0, 14.0),        # 40.0 - 54.0s (Plan A vs B + 点击批准 -> COMMAND APPROVED)
        ("c07_qr_sql", "vid", raw, 83.5, 8.0),          # 54.0 - 62.0s (弹出正式二维码 + ST_DWITHIN SQL)
        ("c08_iphone", "img", cards["iphone"], 0.0, 23.0),    # 62.0 - 85.0s (Verified iPhone scan proof)
        ("c09_timeline", "vid", raw, 113.0, 9.0),       # 85.0 - 94.0s (120m 反事实时间轴播放)
        ("c10_outro", "img", cards["outro"], 0.0, 6.0), # 94.0 - 100.0s (架构与公网地址收尾)
    ]

    clip_files: list[Path] = []
    for name, kind, src, start, dur in plan:
        out_clip = clips_dir / f"{name}.mp4"
        if kind == "img":
            cmd = [
                FFMPEG, "-y", "-loop", "1", "-t", f"{dur:.2f}", "-i", str(src),
                "-vf", f"scale={W}:{H},fps={FPS},format=yuv420p",
                "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                str(out_clip),
            ]
        else:
            cmd = [
                FFMPEG, "-y", "-ss", f"{start:.2f}", "-t", f"{dur:.2f}", "-i", str(src),
                "-vf", f"scale={W}:{H}:flags=lanczos,fps={FPS},format=yuv420p",
                "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-an",
                str(out_clip),
            ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        clip_files.append(out_clip)

    concat_list = clips_dir / "concat.txt"
    concat_list.write_text("\n".join(f"file '{p}'" for p in clip_files) + "\n", encoding="utf-8")

    # 拼接视频 + 压入英文字幕 + 合并 100.0s 英文配音
    final_mp4 = OUTPUT / "EVAC-GRID_Demo_100s_1080p.mp4"
    escaped_srt = str(srt_path).replace(":", "\\:")
    sub_style = (
        "FontName=Helvetica Neue,FontSize=17,PrimaryColour=&H00FFFFFF,"
        "OutlineColour=&H00000000,BackColour=&H180A0B0D,BorderStyle=4,Outline=1,Shadow=0,"
        "MarginV=20,Alignment=2"
    )
    subprocess.run(
        [
            FFMPEG, "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-i", str(vo_wav),
            "-vf", f"subtitles='{escaped_srt}':force_style='{sub_style}'",
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-movflags", "+faststart",
            "-t", "100.0",
            str(final_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return final_mp4


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    PREVIEW.mkdir(parents=True, exist_ok=True)
    cards = build_static_cards()
    vo_wav = generate_voiceover()
    srt_path = write_srt()
    final_mp4 = render_video(cards, vo_wav, srt_path)

    # 输出最终技术参数与 6 帧自检抽帧
    probe = subprocess.run([FFMPEG, "-i", str(final_mp4)], capture_output=True, text=True)
    for ln in probe.stderr.splitlines():
        if any(k in ln for k in ("Duration:", "Video:", "Audio:")):
            print("FINAL:", ln.strip())
    for sec in (2, 14, 28, 48, 72, 96):
        thumb = PREVIEW / f"check_{sec:02d}s.png"
        subprocess.run(
            [FFMPEG, "-y", "-ss", str(sec), "-i", str(final_mp4), "-frames:v", "1", str(thumb)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    print("DONE:", final_mp4)


if __name__ == "__main__":
    main()
