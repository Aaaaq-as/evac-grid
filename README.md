# EVAC-GRID

**Real-time Disaster Evacuation Multi-Agent Command Deck** — built for the Google Cloud *Agents for Impact* Phase III Digital Hackathon (Jan–Mar 2027).

English · [简体中文](README.zh-CN.md)

## Overview

EVAC-GRID replaces generic disaster-response chatbots with a deterministic + multi-agent command system powered by Google Cloud (**Google ADK**, **Vertex AI Gemini**, **BigQuery GIS**, and **Cloud Run**):

1. **Adversarial Resource Arbitration (Human-in-the-Loop)**: When roadblocks or ambulance shortages create resource deadlocks, `priority_triage` and `route_optimizer` surface explicit trade-offs (`Plan A` vs `Plan B`) with deterministic cost metrics for human commander sign-off.
2. **Low-Bandwidth `<15KB` Offline Citizen Card**: Generates ultra-compact, tile-free high-contrast SVG evacuation cards that survive degraded disaster-zone cellular networks.
3. **Counterfactual Timeline (`T+0` → `T+120m`)**: Overlays the unadjusted baseline route (ghost line) against the ADK-rerouted trajectory (active line) to quantify avoided exposure and clearance time saved.

## Project Structure

```text
evac-grid/
├── backend/
│   ├── app/
│   │   ├── main.py         # FastAPI + ADK orchestration entrypoint
│   │   ├── agents/         # hazard_scout, priority_triage, route_optimizer, field_comms
│   │   └── solver/         # Deterministic routing, capacity, and timeline stepping
│   ├── tests/
│   └── requirements.txt
├── frontend/               # Command deck UI + <15KB citizen card preview (EN / 中文)
├── deploy/                 # Cloud Run Dockerfile & deployment configs
└── docs/
    ├── BLUEPRINT.md        # Architecture, demo script & budget guardrails
    └── RESEARCH_CHECKLIST.md
```

## Live Public Demo & 100s Video

- **Live Cloud Run Deployment (Simulation)**: https://evac-grid-287137254106.us-central1.run.app/
- **100-Second English Demo Video (1080p MP4)**: [`demo-video/output/EVAC-GRID_Demo_100s_1080p.mp4`](demo-video/output/EVAC-GRID_Demo_100s_1080p.mp4) ([SRT Subtitles](demo-video/output/EVAC-GRID_Demo_100s.srt) · [Script](demo-video/script/voiceover_script.md))
- **Disclaimer**: *Hackathon simulation demo only — not real emergency evacuation orders.*

## Status

- [x] V2.0 Architecture & Demo Blueprint finalized
- [x] Open-source & BigQuery public dataset research (`docs/RESEARCH_CHECKLIST.md`)
- [x] Deterministic solver + Google ADK `ParallelAgent` + Vertex AI Gemini (`global`) + BigQuery GIS (`ST_DWITHIN`) + GCS atomic approvals (`28/28` tests passing)
- [x] Deployed to Google Cloud Run (`v0.4.0`), verified live fallen-tree photo rerouting & real iPhone QR scan (`3.0 KB` tile-free card)
- [x] 100-second 1080p English demo video, subtitles, and reproducible build scripts delivered
