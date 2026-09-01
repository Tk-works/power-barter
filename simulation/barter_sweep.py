"""
Phase 4.5 — comparison sweep: rule-based barter vs. the Phase 3 no-sharing
baseline (PROJECT_STRUCTURE.md section 8 evaluation matrix, "No Sharing" vs.
"Rule-Based" columns).

Methodology: for each (household count, grid scenario) pair, the community is
simulated *once* - both mechanisms are then scored off that same simulated
run (raw for no-sharing, put through classify -> allocate -> settle -> ledger
for rule-based). This matters: if the two mechanisms were simulated
independently, any difference in the result could be random-seed noise rather
than the mechanism itself. Scoring the same underlying households twice is
what makes the comparison mean anything.

Mechanism interchangeability (PROJECT_STRUCTURE.md section 9): MECHANISMS
below is the registry that convention promised. Phase 5's optimisation engine
adds an "optimized" entry here and nothing else in this file needs to change -
the sweep loop, the CSV schema, and the plots are all mechanism-agnostic.

Run from the repo root: python -m simulation.barter_sweep
"""

import os
import time
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from simulation.community import Community
from simulation.household_classes import build_community_configs
from simulation.baseline import scaled_class_mix
from simulation.loadshedding import zone_schedules
from simulation.metrics import (
    community_metrics, jains_fairness_index, gini_coefficient,
    household_cost_with_voll,
)
from simulation.barter import (
    classify_surplus_deficit, rule_based_allocate, settle,
    settled_to_community_result, points_ledger, final_points_balance,
    transfer_loss_kw,
)

OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))


def _no_sharing_pipeline(result, dt_h):
    """Identity mechanism: score the community exactly as simulated, no
    coordination. No p2p activity happened, so the barter-specific extras
    are trivially "perfectly fair" (nobody traded, nothing to be unfair
    about) rather than undefined."""
    extra = {"transfer_loss_kwh": 0.0, "fairness_jain_points": 1.0, "fairness_gini_points": 0.0}
    return result, extra


def _rule_based_pipeline(result, dt_h):
    """Runs sub-components 1-4 (classify -> allocate -> settle -> ledger) on
    an already-simulated community and wraps the settled outcome back into a
    CommunityResult so community_metrics() scores it identically to the
    no-sharing case."""
    classified = classify_surplus_deficit(result.per_household)
    allocated = rule_based_allocate(classified)
    settled = settle(result.per_household, allocated)
    settled_result = settled_to_community_result(settled)

    ledger = points_ledger(settled, dt_h)
    points = final_points_balance(ledger)
    # Fairness over |points_balance|, not the raw signed balance: net points
    # trend positive for givers and negative for receivers by design (that's
    # the whole point of the ledger), so Jain's/Gini on the signed values
    # would conflate "gave a lot" and "took a lot" as both being far from
    # equal, which isn't a fairness statement. Fairness here means: is
    # reliance on the pool (in either direction) evenly spread across the
    # community, or concentrated in a few households?
    fairness_input = points.abs()

    extra = {
        "transfer_loss_kwh": float(transfer_loss_kw(settled).sum() * dt_h),
        "fairness_jain_points": jains_fairness_index(fairness_input),
        "fairness_gini_points": gini_coefficient(fairness_input),
    }
    return settled_result, extra


# Registered by name so a sweep, a test, or (eventually) a dashboard can pick
# a mechanism without touching this file - see the module docstring.
MECHANISMS = {
    "no_sharing": _no_sharing_pipeline,
    "rule_based": _rule_based_pipeline,
}

# Kept deliberately small and fixed rather than swept over multiple stages -
# Stage 4 (2 zones) is a representative, already-validated case (see
# loadshedding.py). Sweeping stage/zone count is a stretch extension, not
# needed for the core Phase 4 vs. Phase 3 comparison.
GRID_SCENARIOS = ("normal", "stage4_outage")


def _build_grid_schedule(scenario: str, configs, n_steps: int, dt_h: float):
    if scenario == "normal":
        return None
    if scenario == "stage4_outage":
        names = [c.name for c in configs]
        return zone_schedules(names, n_steps, dt_h, stage=4, n_zones=2)
    raise ValueError(f"Unknown grid scenario '{scenario}'")


def run_barter_sweep(household_counts=(5, 10, 20, 50), dt_h: float = 5 / 60,
                      date: str = "2024-06-15", seed: int = 42,
                      mechanisms=None) -> pd.DataFrame:
    """
    `mechanisms` defaults to the MECHANISMS registry above. Phase 5.5 passes
    an extended registry (see optimization_sweep.py) rather than mutating
    MECHANISMS, so this file keeps producing exactly the Phase 4 artifact it
    always did while the same sweep loop serves both phases - the
    interchangeability convention in PROJECT_STRUCTURE.md section 9.
    """
    if mechanisms is None:
        mechanisms = MECHANISMS
    n_steps = int(24 / dt_h)
    rows = []

    for n in household_counts:
        mix = scaled_class_mix(n)
        configs = build_community_configs(mix, seed=seed, jitter=0.15)
        community = Community(configs)

        for scenario in GRID_SCENARIOS:
            grid_schedule = _build_grid_schedule(scenario, configs, n_steps, dt_h)

            start = time.perf_counter()
            result = community.simulate(n_steps, dt_h, date=date, pv_source="clearsky",
                                        grid_schedule=grid_schedule)
            sim_elapsed = time.perf_counter() - start

            # Baseline for "net benefit": every mechanism is measured against
            # the same untouched simulation, so the benefit columns below are
            # comparable across mechanisms and not just within one.
            baseline_voll = {n: household_cost_with_voll(df, dt_h)
                             for n, df in result.per_household.items()}

            for mechanism, pipeline in mechanisms.items():
                start = time.perf_counter()
                mech_result, extra = pipeline(result, dt_h)
                mech_elapsed = time.perf_counter() - start

                # Net benefit vs. no-sharing, VoLL-priced - the quantity
                # Phase 5's optimiser actually equalises, computed here for
                # every mechanism so the evaluation matrix compares them on
                # one fairness basis. For no_sharing this is identically zero
                # (nothing happened), which reads as perfectly "equal" - true
                # but vacuous, and worth reading as "no benefit to distribute"
                # rather than as a fairness win.
                benefit = np.array([
                    baseline_voll[n] - household_cost_with_voll(df, dt_h)
                    for n, df in mech_result.per_household.items()
                ])

                m = community_metrics(mech_result, dt_h)
                rows.append({
                    "n_households": len(configs),
                    "grid_scenario": scenario,
                    "mechanism": mechanism,
                    "grid_import_kwh": m["grid_import_kwh"],
                    "grid_export_kwh": m["grid_export_kwh"],
                    "pv_self_consumption_pct": m["pv_self_consumption_frac"] * 100,
                    "unmet_demand_kwh": m["unmet_demand_kwh"],
                    "service_level_pct": m["service_level_frac"] * 100,
                    "community_cost_r": m["community_cost_r"],
                    "fairness_jain_cost": m["fairness_jain"],
                    "fairness_gini_cost": m["fairness_gini"],
                    "transfer_loss_kwh": extra["transfer_loss_kwh"],
                    "fairness_jain_points": extra["fairness_jain_points"],
                    "fairness_gini_points": extra["fairness_gini_points"],
                    "community_cost_voll_r": sum(
                        household_cost_with_voll(df, dt_h)
                        for df in mech_result.per_household.values()),
                    "benefit_total_r": float(benefit.sum()),
                    "benefit_std_r": float(benefit.std()),
                    "fairness_jain_benefit": jains_fairness_index(benefit),
                    "fairness_gini_benefit": gini_coefficient(benefit),
                    "computation_time_s": sim_elapsed + mech_elapsed,
                })

    return pd.DataFrame(rows)


def main():
    df = run_barter_sweep()

    print("--- Phase 4.5: rule-based barter vs. no-sharing baseline ---")
    print(df.to_string(index=False))
    print("\nunmet_demand_kwh / service_level_pct under stage4_outage is the headline")
    print("comparison: barter should recover some of what load shedding would")
    print("otherwise leave unserved, by moving curtailed PV to a neighbour with unmet")
    print("demand over the local DC link (see barter.py's settle() docstring for the")
    print("assumption that link's existence rests on).")
    print("\nfairness_*_points is measured over |final points balance| - evenness of")
    print("reliance on the pool in either direction, not equality of net balance")
    print("(which is definitionally impossible: someone gives, someone receives).")

    out_csv = os.path.join(OUTPUT_DIR, "phase4_barter_sweep.csv")
    df.to_csv(out_csv, index=False)
    print(f"\nSaved to {out_csv}")

    scenarios = df["grid_scenario"].unique()
    fig, axes = plt.subplots(len(scenarios), 3, figsize=(15, 4.5 * len(scenarios)), squeeze=False)

    for row_i, scenario in enumerate(scenarios):
        sub = df[df["grid_scenario"] == scenario]
        for mechanism, marker in (("no_sharing", "o"), ("rule_based", "s")):
            mech_sub = sub[sub["mechanism"] == mechanism]
            axes[row_i][0].plot(mech_sub["n_households"], mech_sub["grid_import_kwh"],
                                marker=marker, label=f"{mechanism} import")
            axes[row_i][1].plot(mech_sub["n_households"], mech_sub["unmet_demand_kwh"],
                                marker=marker, label=mechanism)
            axes[row_i][2].plot(mech_sub["n_households"], mech_sub["fairness_jain_cost"],
                                marker=marker, label=mechanism)

        axes[row_i][0].set_xlabel("Households")
        axes[row_i][0].set_ylabel("Grid import (kWh)")
        axes[row_i][0].set_title(f"Grid import — {scenario}")
        axes[row_i][0].legend()

        axes[row_i][1].set_xlabel("Households")
        axes[row_i][1].set_ylabel("Unmet demand (kWh)")
        axes[row_i][1].set_title(f"Unmet demand — {scenario}")
        axes[row_i][1].legend()

        axes[row_i][2].set_xlabel("Households")
        axes[row_i][2].set_ylabel("Jain's fairness index (cost)")
        axes[row_i][2].set_title(f"Cost fairness — {scenario}")
        axes[row_i][2].set_ylim(0, 1.05)
        axes[row_i][2].legend()

    fig.suptitle("Phase 4.5 — rule-based barter vs. no-sharing baseline")
    fig.tight_layout()
    out_png = os.path.join(OUTPUT_DIR, "phase4_barter_sweep.png")
    fig.savefig(out_png, dpi=130)
    print(f"Plot saved to {out_png}")


if __name__ == "__main__":
    main()
