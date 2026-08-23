"""
Phase 3 — no-sharing baseline (PROJECT_STRUCTURE.md build order item 3, and
the "No Sharing" column of the evaluation matrix in section 8).

Community.simulate() already has no coordination between households - each
one independently self-buffers with its own battery and falls back to the
grid (Phase 2). This module doesn't add new simulation behaviour; it turns
that existing no-sharing result into the formal reference case everything
else gets compared against: a household-count scalability sweep, scored with
the shared metrics module, saved to CSV so Phase 4/5 can diff their own
sweeps against it directly instead of eyeballing printed numbers.

Run from the repo root: python -m simulation.baseline
"""

import os
import time
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from simulation.community import Community
from simulation.household_classes import build_community_configs
from simulation.metrics import community_metrics, jains_fairness_index, gini_coefficient

OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))

# Ratio of household classes to scale up towards each target community size.
# Roughly half the community are pure/near-pure consumers with little or no
# PV of their own - the realistic case for a South African community
# microgrid, where rooftop PV ownership is the exception. This matters
# beyond realism: a community of nothing but prosumers has no functioning
# energy market to speak of (see the note on `consumer_no_pv` in
# household_classes.py), so the mix used for the baseline has to be the same
# one the sharing mechanisms are evaluated against for the comparison to
# mean anything.
CLASS_MIX_UNIT = {
    "daytime_worker": 2, "work_from_home": 1, "high_energy": 1,
    "pv_heavy": 1, "battery_heavy": 1,
    "consumer_no_pv": 3, "consumer_small_pv": 2,
}


def scaled_class_mix(n_households: int, unit: dict = CLASS_MIX_UNIT) -> dict:
    """
    Distribute n_households across the unit mix's classes in proportion to
    their weights, using largest-remainder apportionment so the total always
    comes out to exactly n_households - not just the nearest multiple of
    sum(unit.values()), which silently rounded 5/10/20 all down to 8.
    """
    total_weight = sum(unit.values())
    raw = {k: n_households * w / total_weight for k, w in unit.items()}
    floors = {k: int(v) for k, v in raw.items()}
    remainder = n_households - sum(floors.values())
    fracs = sorted(raw.items(), key=lambda kv: kv[1] - floors[kv[0]], reverse=True)
    for k, _ in fracs[:remainder]:
        floors[k] += 1
    return {k: v for k, v in floors.items() if v > 0}


def run_baseline_sweep(household_counts=(5, 10, 20, 50), dt_h: float = 5 / 60,
                        date: str = "2024-06-15", seed: int = 42) -> pd.DataFrame:
    n_steps = int(24 / dt_h)
    rows = []

    for n in household_counts:
        mix = scaled_class_mix(n)
        configs = build_community_configs(mix, seed=seed, jitter=0.15)
        community = Community(configs)

        start = time.perf_counter()
        result = community.simulate(n_steps, dt_h, date=date, pv_source="clearsky")
        elapsed = time.perf_counter() - start

        m = community_metrics(result, dt_h)
        rows.append({
            "n_households": len(configs),
            "grid_import_kwh": m["grid_import_kwh"],
            "grid_export_kwh": m["grid_export_kwh"],
            "pv_self_consumption_pct": m["pv_self_consumption_frac"] * 100,
            "community_cost_r": m["community_cost_r"],
            "fairness_jain_cost": m["fairness_jain"],
            "fairness_gini_cost": m["fairness_gini"],
            "computation_time_s": elapsed,
        })

    return pd.DataFrame(rows)


def main():
    df = run_baseline_sweep()

    print("--- Phase 3: no-sharing baseline, scalability sweep ---")
    print(df.to_string(index=False))
    print("\nFairness is measured over raw per-household grid cost - lower Jain's")
    print("index / higher Gini means the cost burden is more concentrated on some")
    print("households than others, purely from differing PV/battery endowment.")
    print("That inequality (not consumption differences) is the gap Phase 4's")
    print("barter engine and Phase 5's fairness-aware optimisation aim to close.")

    out_csv = os.path.join(OUTPUT_DIR, "phase3_baseline_sweep.csv")
    df.to_csv(out_csv, index=False)
    print(f"\nSaved to {out_csv}")

    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))

    axes[0].plot(df["n_households"], df["grid_import_kwh"], marker="o", label="Grid import")
    axes[0].plot(df["n_households"], df["grid_export_kwh"], marker="o", label="Grid export")
    axes[0].set_xlabel("Households")
    axes[0].set_ylabel("Energy (kWh)")
    axes[0].set_title("Grid exposure vs. community size")
    axes[0].legend()

    axes[1].plot(df["n_households"], df["pv_self_consumption_pct"], marker="o", color="tab:green")
    axes[1].set_xlabel("Households")
    axes[1].set_ylabel("PV self-consumption (%)")
    axes[1].set_title("Self-consumption vs. community size")
    axes[1].set_ylim(0, 100)

    axes[2].plot(df["n_households"], df["fairness_jain_cost"], marker="o", color="tab:purple")
    axes[2].set_xlabel("Households")
    axes[2].set_ylabel("Jain's fairness index (cost)")
    axes[2].set_title("Baseline cost fairness vs. community size")
    axes[2].set_ylim(0, 1.05)

    fig.suptitle("Phase 3 — no-sharing baseline (reference case for Phase 4/5)")
    fig.tight_layout()
    out_png = os.path.join(OUTPUT_DIR, "phase3_baseline_sweep.png")
    fig.savefig(out_png, dpi=130)
    print(f"Plot saved to {out_png}")


if __name__ == "__main__":
    main()
