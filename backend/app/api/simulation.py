"""
Serves the already-computed Phase 3/4/5 sweep results (plain CSVs on disk)
as JSON, so the dashboard's comparison charts (mechanism comparison, the
gamma efficiency/fairness trade-off curve) are just another fetch() against
this backend rather than a separate static-file arrangement.

Deliberately read-only and re-read from disk on every request rather than
cached at startup: these files only change when someone reruns a sweep
script from simulation/, which happens rarely and manually, and a stale
in-memory copy surviving a rerun would be a worse failure mode than the
trivial cost of re-parsing a <15,000-row CSV per request.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from fastapi import APIRouter, HTTPException

router = APIRouter()

SIMULATION_DIR = Path(__file__).resolve().parents[3] / "simulation"

PHASES = {
    "phase3": "phase3_baseline_sweep.csv",
    "phase4": "phase4_barter_sweep.csv",
    "phase5-gamma": "phase5_gamma_sweep.csv",
    "phase5-optimization": "phase5_optimization_sweep.csv",
}


@router.get("/simulation/phases")
def list_phases():
    return {name: (SIMULATION_DIR / filename).exists() for name, filename in PHASES.items()}


@router.get("/simulation/{phase}")
def get_phase(phase: str):
    if phase not in PHASES:
        raise HTTPException(404, f"unknown phase '{phase}', choose from {sorted(PHASES)}")
    path = SIMULATION_DIR / PHASES[phase]
    if not path.exists():
        raise HTTPException(404, f"{path.name} has not been generated yet - rerun the sweep script")
    df = pd.read_csv(path)
    return df.to_dict(orient="records")
