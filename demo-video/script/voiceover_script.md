# EVAC-GRID · 100-Second English Hackathon Demo Script

- **Target Duration**: `100.0s` (1920×1080 @ 30fps, H.264 + AAC English voiceover + burned-in & `.srt` subtitles)
- **Live URL Recorded**: `https://evac-grid-287137254106.us-central1.run.app/` (Cloud Run, `v0.4.0`, `SIMULATION DEMO · NOT REAL EMERGENCY ORDERS` visible throughout)
- **Live Recording Metrics Used** (recorded `2026-12-28`, session `evac-4a66c4a4`):
  - Vision: `gemini-4-neon` (`vertex_ai_live`, `9819ms`, `98%` confidence) — *"A massive fallen tree completely blocks both lanes of the paved roadway."*
  - Photo Source Attribution: Public-domain fallen redwood photo (*Redwood Closes Road*, Newton Drury Parkway, Redwood National and State Parks, Wikimedia Commons) used as field input; simulated corridor hint is `CA-192 Foothill Rd` (`e_192_foothill`).
  - Debate & GIS: `ADK · VERTEX LIVE` (`gemini-4-carbon`) + `BQ LIVE · 727ms` (`bigquery-public-data.geo_openstreetmap.planet_features`).
  - Trade-off Numbers: Plan A (`113.0 min`, `1,467` residents exposed, `0` P0 critical exposed) vs Plan B (`48.3 min`, `0` residents exposed, `0` P0 critical exposed); vs unadjusted Ghost Baseline: `265` residents avoided exposure, `23.2 min` clearance saved; shelters balanced (`85.1%` / `92.4%` / `4.5%`).
  - Verified iPhone Scan Proof: `iphone-scan-proof.png` (status bar privacy elements cropped, retaining `◀ 相机` camera source, `ISSUED · PLAN_B`, `HACKATHON SIMULATION ONLY`, `COMMAND APPROVED · REF evac-7f11ad85`, `Earl Warren Showgrounds`, Safari `run.app` bar), paired with matching `EVAC-issued-qr.png`. Continuous handheld camera-to-screen clip explicitly noted as pending.

---

## Segment Breakdown

### [00:00 – 00:10] Opening & Challenge
> **Voiceover**: "EVAC-GRID is a multi-agent wildfire evacuation command deck. When sudden roadblocks cut a coastal corridor, commanders must balance scarce capacity under shrinking escape windows."

### [00:10 – 00:40] Real Fallen-Tree Photo → Live Vision, BigQuery GIS & ADK Reroute
> **Voiceover**: "In this live Cloud Run simulation, we upload a public-domain fallen-tree photo taken on Newton Drury Parkway, mapped to the simulated CA-192 Foothill corridor. After trimming the live cloud wait, Gemini 4 Neon flags a full two-lane blockage at 98 percent confidence. BigQuery GIS queries nearby OpenStreetMap facilities live in 727 milliseconds, while Google ADK runs parallel agents to reroute traffic."

### [00:40 – 00:62] Plan A vs Plan B Trade-Off, Human Approval & Official QR
> **Voiceover**: "Instead of a black-box answer, our agents surface the exact trade-off. Plan A locks the viaduct, taking 113 minutes and leaving 1,467 residents exposed. Plan B splits corridors and rebalances shelters, clearing everyone in 48.3 minutes with zero exposed residents, saving 23.2 minutes and avoiding 265 exposures versus the unadjusted baseline. Once the human commander clicks Approve, the status flips to Command Approved and unlocks signed official QR cards."

### [00:62 – 00:85] Verified iPhone Scan Result (Low-Bandwidth Simulation Card)
> **Voiceover**: "Here is our verified iPhone scan result for reference evac-7f11ad85, paired with its matching issued QR code. Scanning opens a 3-kilobyte, tile-free offline simulation card directly in Safari, displaying Issued Plan B, Command Approved, the simulation notice, and exact turn-by-turn shelter waypoints. Cards use stateless signed tokens backed by atomic Cloud Storage approvals across Cloud Run instances."

### [00:85 – 01:40] Counterfactual Timeline & Google Cloud Stack Outro
> **Voiceover**: "Scrubbing the 120-minute counterfactual timeline confirms zero residents exposed under Plan B versus 265 under the unadjusted route. Built with Vertex AI Gemini, Google ADK, BigQuery GIS, and Cloud Run, EVAC-GRID is live to test online."
