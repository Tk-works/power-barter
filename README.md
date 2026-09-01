# Power Barter

LoRa-Based Distributed PV Monitoring and "Power Barter" Management System for Community Microgrids — BSE4022 final year project.

Full architecture, scope, tech stack, and the phase-by-phase build order live in [`docs/PROJECT_STRUCTURE.md`](docs/PROJECT_STRUCTURE.md) — that's the canonical reference. Local environment setup is in [`docs/SETUP.md`](docs/SETUP.md).

## Quick start

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -v
python -m simulation.engine
python -m simulation.community_engine
python -m simulation.baseline
```

Run demos with `-m` from the repo root (not `python simulation\engine.py`) so the package imports resolve. In PyCharm, right-click the repo root once → **Mark Directory as → Sources Root**, and then right-click → Run on any file works too.

### Run the backend

```powershell
python -m uvicorn backend.app.main:app --reload
```

No LoRa hardware exists yet, so by default the backend generates its own realistic telemetry (three simulated nodes, real PV/battery physics) and feeds it through the exact same decode-and-store path a real gateway will use — see `backend/app/ingest/replay.py`. Set `POWERBARTER_REPLAY=0` once a real gateway is posting to `/ingest/frame` instead.

## Status

- [x] Phase 1 — single-household energy model (PV/load/battery/grid, DC bus, energy conservation verified)
- [x] Phase 2 — community simulation engine (mixed household classes, real Cape Town clear-sky PV via pvlib)
- [x] Phase 3 — no-sharing baseline (shared metrics module, scalability sweep 5→50 households, cost + fairness reference case)
- [x] Phase 4 — rule-based barter engine
- [x] Phase 5 — optimisation engine with fairness knob (gamma sweep + full mechanism comparison; not yet committed/tagged)
- [ ] Phase 6 — dashboard
- [ ] Phase 7 — ESP32-S3 sensing node firmware (written and unit-tested against a byte fixture; never flashed — no board yet)
- [x] Phase 8 — LoRa gateway/server/database (FastAPI + SQLite + WebSocket built and tested; running against replay-generated data until real hardware exists)
- [ ] Phase 9 — hardware/comms validation (blocked on hardware)
- [ ] Phase 10 — comparative results write-up (sweep data exists; chapter not written — the literature review is a separate, already-drafted chapter)

## Layout

```
simulation/   household + community energy models, coordination engine (Python)
backend/      FastAPI server, SQLite storage, packet ingest, replay generator (Phase 8)
firmware/     ESP32-S3 sensing node (Phase 7)
gateway/      LoRa packet codec, shared by the firmware and the backend (Phase 7/8)
dashboard/    community/household/barter UI (Phase 6)
data/         irradiance, load profiles, synthetic generators
docs/         project structure, setup notes, supervisor meeting notes
```

## Supervisor

Scope agreed with supervisor: simulation-first, no inverter/UPS/switch-box hardware development, DC-side sensing and sharing. See `docs/supervisor_meeting_notes.md` for the full record.
