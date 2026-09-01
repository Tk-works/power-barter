"""
Phase 5.5 - the full evaluation matrix (PROJECT_STRUCTURE.md section 8):
no sharing vs. rule-based barter vs. the optimisation engine, the last one
entered twice, at gamma=0 (pure efficiency) and gamma=1.5 (saturated
fairness).

This is the comparison the whole project builds toward, so the point is that
all four columns are produced by ONE sweep loop over ONE simulated community
per (household count, scenario) cell. Nothing here re-implements the sweep:
it extends barter_sweep.MECHANISMS with two more entries and calls
barter_sweep.run_barter_sweep() with the extended registry. That is exactly
the interchangeability convention in PROJECT_STRUCTURE.md section 9 being
cashed in - Phase 4's file is not edited to make Phase 5 work, and it keeps
emitting its own phase4 artifact unchanged, while this file emits a separate
phase5 one.

Why gamma=1.5: the Phase 5.4 sweep showed the efficiency/fairness transition
saturating at about gamma=1.5, past which the allocation stops changing
because it has reached the fairest split the deficits and grid states
physically permit. Using the saturation endpoint rather than a tuned interior
value keeps the "fairness on" column from looking cherry-picked - it is the
limit of the mechanism, not a value chosen because it flattered the numbers.

gamma is dimensionless (see optimization.benefit_scale()), and the scale is
recomputed per cell, which is what makes one gamma comparable across the
household counts swept here.

Run from the repo root: python -m simulation.optimization_sweep
"""

import os

import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from simulation.barter import (
    classify_surplus_deficit, settle, settled_to_community_result,
    points_ledger, final_points_balance, transfer_loss_kw,
)
from simulation.barter_sweep import MECHANISMS, run_barter_sweep
from simulation.optimization import optimized_allocate, benefit_scale
from simulation.metrics import jains_fairness_index, gini_coefficient

OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))

SATURATED_GAMMA = 1.5


def _make_optimized_pipeline(gamma: float):
    """
    Build a MECHANISMS-compatible pipeline (result, dt_h) -> (result, extra)
    for one fixed gamma.

    A closure rather than a registry of pre-built objects because gamma is
    the only thing that varies, and because benefit_scale() has to be
    computed per simulated community - it cannot be hoisted to import time.
    """
    def pipeline(result, dt_h):
        classified = classify_surplus_deficit(result.per_household)
        scale = benefit_scale(result.per_household, classified, dt_h)
        allocated = optimized_allocate(result.per_household, classified,
                                       gamma=gamma, dt_h=dt_h, gamma_scale=scale)
        settled = settle(result.per_household, allocated)
        settled_result = settled_to_community_result(settled)

        ledger = points_ledger(settled, dt_h)
        points = final_points_balance(ledger)
        # |balance|, matching _rule_based_pipeline's reasoning exactly - see
        # barter_sweep.py. Kept identical on purpose: if the two mechanisms
        # measured points fairness differently the columns wouldn't compare.
        fairness_input = points.abs()

        extra = {
            "transfer_loss_kwh": float(transfer_loss_kw(settled).sum() * dt_h),
            "fairness_jain_points": jains_fairness_index(fairness_input),
            "fairness_gini_points": gini_coefficient(fairness_input),
        }
        return settled_result, extra

    return pipeline


# The evaluation matrix's four columns. Ordering is deliberate: it reads
# left to right as increasing coordination.
ALL_MECHANISMS = {
    **MECHANISMS,
    "optimized_eff": _make_optimized_pipeline(0.0),
    "optimized_fair": _make_optimized_pipeline(SATURATED_GAMMA),
}

MECHANISM_ORDER = ("no_sharing", "rule_based", "optimized_eff", "optimized_fair")
MECHANISM_MARKERS = {"no_sharing": "o", "rule_based": "s",
                     "optimized_eff": "^", "optimized_fair": "D"}


def run_optimization_sweep(household_counts=(5, 10, 20, 50), dt_h: float = 5 / 60,
                            date: str = "2024-06-15", seed: int = 42) -> pd.DataFrame:
    return run_barter_sweep(household_counts=household_counts, dt_h=dt_h,
                            date=date, seed=seed, mechanisms=ALL_MECHANISMS)


def _plot(df: pd.DataFrame, out_png: str):
    scenarios = list(df["grid_scenario"].unique())
    fig, axes = plt.subplots(len(scenarios), 4, figsize=(20, 4.5 * len(scenarios)),
                             squeeze=False)

    panels = [
        ("community_cost_voll_r", "Community cost, VoLL-priced (R)", "Cost"),
        ("unmet_demand_kwh", "Unmet demand (kWh)", "Unmet demand"),
        ("benefit_std_r", "Std dev of net benefit (R)", "Benefit inequality"),
        ("fairness_jain_benefit", "Jain's index (net benefit)", "Benefit fairness"),
    ]

    # no_sharing distributes no benefit at all, so its benefit std is 0 and
    # its Jain index is 1.0 - i.e. it plots as the *most equal* mechanism on
    # both fairness panels. That's arithmetically true and completely
    # vacuous: it's the fairness of giving everyone nothing. Left on the
    # chart it invites exactly the wrong reading, so it's dropped from the
    # benefit panels and the reason is stated on the axes instead.
    benefit_cols = {"benefit_std_r", "fairness_jain_benefit"}

    for i, scenario in enumerate(scenarios):
        sub = df[df["grid_scenario"] == scenario]
        for j, (col, ylabel, title) in enumerate(panels):
            ax = axes[i][j]
            shown = [m for m in MECHANISM_ORDER
                     if not (col in benefit_cols and m == "no_sharing")]
            for mech in shown:
                ms = sub[sub["mechanism"] == mech].sort_values("n_households")
                if ms.empty:
                    continue
                ax.plot(ms["n_households"], ms[col], marker=MECHANISM_MARKERS[mech],
                        label=mech)
            ax.set_xlabel("Households")
            ax.set_ylabel(ylabel)
            ax.set_title(f"{title} — {scenario}")
            if col in benefit_cols:
                ax.annotate("no_sharing omitted: distributes no benefit,\n"
                            "so it is trivially 'equal'",
                            xy=(0.5, 0.03), xycoords="axes fraction", ha="center",
                            fontsize=7, color="gray")
            if col == "fairness_jain_benefit":
                ax.set_ylim(0, 1.05)
            # Under a healthy grid nothing is ever unserved, so this panel is
            # a flat line of zeros; say so rather than autoscaling onto an
            # empty axis that looks like missing data.
            if col == "unmet_demand_kwh" and float(sub[col].abs().max()) == 0.0:
                ax.set_ylim(-1, 1)
                ax.annotate("no unmet demand in this scenario",
                            xy=(0.5, 0.5), xycoords="axes fraction", ha="center",
                            fontsize=9, color="gray")
            ax.legend(fontsize=7)

    fig.suptitle("Phase 5.5 — evaluation matrix: no sharing vs. rule-based vs. optimised")
    fig.tight_layout()
    fig.savefig(out_png, dpi=130)


def main():
    df = run_optimization_sweep()

    print("--- Phase 5.5: full evaluation matrix ---")
    cols = ["n_households", "grid_scenario", "mechanism", "community_cost_r",
            "community_cost_voll_r", "unmet_demand_kwh", "service_level_pct",
            "benefit_total_r", "benefit_std_r", "fairness_jain_benefit",
            "computation_time_s"]
    print(df[cols].to_string(index=False))

    out_csv = os.path.join(OUTPUT_DIR, "phase5_optimization_sweep.csv")
    df.to_csv(out_csv, index=False)
    print(f"\nSaved to {out_csv}")

    out_png = os.path.join(OUTPUT_DIR, "phase5_optimization_sweep.png")
    _plot(df, out_png)
    print(f"Plot saved to {out_png}")


if __name__ == "__main__":
    main()
