# Power Barter

LoRa-Based Distributed PV Monitoring and "Power Barter" Management System for Community Microgrids — BSE4022 final year project.

Full architecture, scope, tech stack, and the phase-by-phase build order live in [`docs/PROJECT_STRUCTURE.md`](docs/PROJECT_STRUCTURE.md) — that's the canonical reference. Local environment setup is in [`docs/SETUP.md`](docs/SETUP.md).

## Quick start

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -v
python simulation\engine.py
```

## Status

- [x] Phase 1 — single-household energy model (PV/load/battery/grid, DC bus, energy conservation verified)
- [ ] Phase 2 — community simulation engine
- [ ] Phase 3 — no-sharing baseline
- [ ] Phase 4 — rule-based barter engine
- [ ] Phase 5 — optimisation engine with fairness knob
- [ ] Phase 6 — dashboard
- [ ] Phase 7 — ESP32-S3 sensing node firmware
- [ ] Phase 8 — LoRa gateway/server/database
- [ ] Phase 9 — hardware/comms validation
- [ ] Phase 10 — comparative results write-up

## Layout

```
simulation/   household + community energy models, coordination engine (Python)
backend/      FastAPI server, ledger, forecasting (Phase 5+)
firmware/     ESP32-S3 sensing node (Phase 7)
gateway/      LoRa gateway service (Phase 8)
dashboard/    community/household/barter UI (Phase 6)
data/         irradiance, load profiles, synthetic generators
docs/         project structure, setup notes, supervisor meeting notes
```

## Supervisor

Scope agreed with supervisor: simulation-first, no inverter/UPS/switch-box hardware development, DC-side sensing and sharing. See `docs/supervisor_meeting_notes.md` for the full record.
