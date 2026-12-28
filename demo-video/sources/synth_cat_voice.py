"""使用 QQ 猫猫的 MLX-IndexTTS2（25 步扩散 + 猫猫专属音色）合成 100 秒英文参赛演示配音并重压主片。"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

TTS_DIR = Path("/Users/mac/Library/Application Support/gemini-wecom-bridge/mlx-indextts")
TTS_MODEL_DIR = TTS_DIR / "models" / "mlx-indexTTS-2.0"
SPEAKER_PATH = Path("/Users/mac/Library/Application Support/gemini-wecom-bridge/voice/speaker_v20.npz")

BASE_DIR = Path("/Users/mac/Documents/Codex/evac-grid/demo-video")
SOURCES = BASE_DIR / "sources"
OUTPUT = BASE_DIR / "output"
FFMPEG = "/Users/mac/Library/Application Support/gemini-wecom-bridge/bin/ffmpeg"

# 针对英文语音合成优化的自然口语拼写（数字、缩写读音清晰自然）
CAT_SEGMENTS = [
    {
        "id": "01_open",
        "start": 0.0,
        "end": 10.0,
        "speed": 1.05,
        "text": (
            "Evac Grid is a multi-agent wildfire evacuation command deck. "
            "When sudden roadblocks cut a coastal corridor, commanders must balance scarce capacity under shrinking escape windows."
        ),
    },
    {
        "id": "02_vision",
        "start": 10.0,
        "end": 40.0,
        "speed": 1.04,
        "text": (
            "In this live Cloud Run simulation, we upload a public-domain fallen-tree photo from Newton Drury Parkway, "
            "mapped to the simulated California 192 Foothill corridor. "
            "After trimming the live cloud wait, Gemini 4 Neon flags a full two-lane blockage at 98 percent confidence. "
            "BigQuery GIS queries nearby OpenStreetMap facilities live in 727 milliseconds, while Google ADK runs parallel agents to reroute traffic."
        ),
    },
    {
        "id": "03_approve",
        "start": 40.0,
        "end": 62.0,
        "speed": 1.08,
        "text": (
            "Instead of a black-box answer, our agents surface the exact trade-off. "
            "Plan A takes 113 minutes with 1,467 residents exposed. "
            "Plan B splits corridors and rebalances shelters, clearing everyone in 48 point 3 minutes with zero exposed residents, "
            "saving 23 point 2 minutes and avoiding 265 exposures versus the baseline. "
            "Clicking Approve flips status to Command Approved and unlocks signed official QR cards."
        ),
    },
    {
        "id": "04_iphone",
        "start": 62.0,
        "end": 85.0,
        "speed": 1.05,
        "text": (
            "Here is our verified iPhone scan result for reference evac 7 F 1 1 A D 8 5, paired with its matching issued QR code. "
            "Scanning opens a 3-kilobyte, tile-free offline simulation card directly in Safari, "
            "displaying Issued Plan B, Command Approved, the simulation notice, and exact shelter waypoints. "
            "Cards use stateless signed tokens backed by atomic Cloud Storage approvals across Cloud Run instances."
        ),
    },
    {
        "id": "05_outro",
        "start": 85.0,
        "end": 100.0,
        "speed": 1.05,
        "text": (
            "Scrubbing the 120-minute counterfactual timeline confirms zero residents exposed under Plan B versus 265 under the unadjusted route. "
            "Built with Vertex AI Gemini, Google ADK, BigQuery GIS, and Cloud Run, Evac Grid is live to test online."
        ),
    },
]


def probe_duration(wav_path: Path) -> float:
    probe = subprocess.run([FFMPEG, "-i", str(wav_path)], capture_output=True, text=True)
    dur_line = [ln for ln in probe.stderr.splitlines() if "Duration:" in ln][0]
    dur_str = dur_line.split("Duration:")[1].split(",")[0].strip()
    h, m, s = dur_str.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def main() -> None:
    sys.path.insert(0, str(TTS_DIR))
    from mlx_indextts.generate_v2 import IndexTTSv2

    speaker = SPEAKER_PATH if SPEAKER_PATH.exists() else (TTS_DIR / "ref.wav")
    print(f"Loading MLX-IndexTTS2 from {TTS_MODEL_DIR} with speaker {speaker}...", flush=True)
    tts = IndexTTSv2(str(TTS_MODEL_DIR))

    out_dir = SOURCES / "narration_cat"
    out_dir.mkdir(parents=True, exist_ok=True)
    seg_wavs: list[tuple[float, Path]] = []

    for seg in CAT_SEGMENTS:
        raw_wav = out_dir / f"{seg['id']}_raw.wav"
        norm_wav = out_dir / f"{seg['id']}_48k.wav"
        print(f"Synthesizing {seg['id']}...", flush=True)
        tts.generate(
            text=seg["text"],
            reference_audio=str(speaker),
            output_path=str(raw_wav),
            diffusion_steps=25,
            cfg_rate=0.7,
            temperature=0.72,
            top_p=0.85,
            speed=seg["speed"],
        )
        # 统一采样率 48kHz 立体声并做轻度响度均衡与防削波
        subprocess.run(
            [
                FFMPEG, "-y", "-i", str(raw_wav),
                "-af", "highpass=f=70,loudnorm=I=-16:TP=-1.5:LRA=11",
                "-ar", "48000", "-ac", "2", str(norm_wav),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        dur = probe_duration(norm_wav)
        window = seg["end"] - seg["start"] - 0.4
        print(f"CAT_VO {seg['id']}: {dur:.2f}s / window {window:.2f}s", flush=True)
        use_wav = norm_wav
        if dur > window:
            factor = min(1.30, (dur / window) + 0.02)
            fit_wav = out_dir / f"{seg['id']}_fit.wav"
            subprocess.run(
                [FFMPEG, "-y", "-i", str(norm_wav), "-filter:a", f"atempo={factor:.3f}", str(fit_wav)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            use_wav = fit_wav
        seg_wavs.append((seg["start"] + 0.25, use_wav))

    # 拼成完整 100.0 秒 QQ 猫猫英文配音总轨
    full_cat_wav = out_dir / "full_cat_vo_100s.wav"
    cmd = [FFMPEG, "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=100.0"]
    for _st, wav in seg_wavs:
        cmd.extend(["-i", str(wav)])

    filters = []
    mix_inputs = ["[0:a]"]
    for idx, (start_s, _wav) in enumerate(seg_wavs, start=1):
        delay_ms = int(round(start_s * 1000))
        filters.append(f"[{idx}:a]adelay={delay_ms}|{delay_ms},volume=1.10[a{idx}]")
        mix_inputs.append(f"[a{idx}]")
    filters.append(f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:normalize=0,alimiter=limit=0.95[aout]")
    cmd.extend(["-filter_complex", ";".join(filters), "-map", "[aout]", "-t", "100.0", str(full_cat_wav)])
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # 无损复制现有已通过质检的 1080p 视频轨，仅替换音轨为 QQ 猫猫英文配音！
    main_mp4 = OUTPUT / "EVAC-GRID_Demo_100s_1080p.mp4"
    temp_mp4 = OUTPUT / "EVAC-GRID_Demo_100s_1080p_cat.mp4"
    subprocess.run(
        [
            FFMPEG, "-y",
            "-i", str(main_mp4),
            "-i", str(full_cat_wav),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-movflags", "+faststart",
            "-t", "100.0",
            str(temp_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    temp_mp4.replace(main_mp4)

    probe = subprocess.run([FFMPEG, "-i", str(main_mp4)], capture_output=True, text=True)
    for ln in probe.stderr.splitlines():
        if any(k in ln for k in ("Duration:", "Video:", "Audio:")):
            print("CAT_FINAL:", ln.strip(), flush=True)
    print("CAT_VOICE_DONE:", main_mp4, flush=True)


if __name__ == "__main__":
    main()
