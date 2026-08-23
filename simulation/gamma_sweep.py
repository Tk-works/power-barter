"""
Phase 5.4 - the efficiency/fairness trade-off curve (PROJECT_STRUCTURE.md
section 4.3, item 3: "the project's central result").

Sweeps gamma, the fairness weight in optimization.py's objective, from 0
(pure efficiency) through saturation, and records what the community pays
for each step toward a more equal distribution of benefit. Where Phase 4.5's
barter_sweep.py answers "does sharing help at all?", this answers "given that
it helps, who gets the help - and what does spreading it more evenly cost?"

Methodology, same principle as barter_sweep.py: the community is simulated
ONCE per (household count, grid scenario) pair and every gamma is then scored
off that same simulated run. Simulating per gamma would let random variation
between runs masquerade as a gamma effect, which would invalidate the whole
curve. benefit_scale() is likewise computed once per run and passed to every
gamma, so all points on a curve share an identical normalisation (and it
avoids repeating an identical pre-pass).

gamma is dimensionless here - see optimization.benefit_scale() for the
normalisation and why the raw 1/Rand coefficient was not usable directly.
GAMMA_GRID is concentrated in [0, 1.5] because that is where the entire
transition happens; the points past saturation are kept deliberately as
evidence that the curve has flattened rather than merely been truncated.

Two scenarios are swept, and the contrast between them is itself a result:
under "normal" (grid up everywhere, all households valued at the same import
tariff) community cost is split-indifferent, so fairness costs nothing;
under "stage4_outage" the VoLL gap between blacked-out and merely-importing
households is what makes efficiency and fairness genuinely pull apart.

Run from the repo root: python -m simulation.gamma_sweep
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
from simulation.barter import classify_surplus_deficit, settle, transfer_loss_kw
from simulation.optimization import optimized_allocate, benefit_scale
from simulation.metrics import (
    household_cost_with_voll, household_cost, unmet_demand_kwh,
    jains_fairness_index, gini_coefficient,
)

OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))

# Dimensionless gamma. Dense through the transition, sparse past saturation -
# the tail points exist to show the curve genuinely flattens.
GAMMA_GRID = (0.0, 0.1, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 5.0)

GRID_SCENARIOS = ("normal", "stage4_outage")


def _build_grid_schedule(scenario: str, configs, n_steps: int, dt_h: float):
    if scenario == "normal":
        return None
    if scenario == "stage4_outage":
        names = [c.name for c in configs]
        return zone_schedules(names, n_steps, dt_h, stage=4, n_zones=2)
    raise ValueError(f"Unknown grid scenario '{scenario}'")


def _receiver_mask(per_household: dict, classified: pd.DataFrame) -> dict:
    """
    Which households were ever in deficit, and so could ever have received.

    Fixed once from the baseline simulation and held constant across every
    gamma, deliberately: defining "receiver" from each gamma's own outcome
    would change the population being measured at every point on the curve,
    and a fairness index computed over a shifting population isn't a curve
    at all. Net givers (never in deficit) earn points rather than Rand under
    export_tariff = 0, so a Rand-denominated fairness index counts them as
    zero-benefit - true, but a statement about community composition rather
    than about how well the mechanism allocated. Reporting both populations
    keeps that distinction visible instead of burying it.
    """
    totals = classified.groupby("household")["deficit_kw"].sum()
    return {name: float(totals.get(name, 0.0)) > 0 for name in per_household}


def run_gamma_sweep(n_households: int = 20, dt_h: float = 5 / 60,
                     date: str = "2024-06-15", seed: int = 42,
                     gamma_grid=GAMMA_GRID, scenarios=GRID_SCENARIOS) -> pd.DataFrame:
    n_steps = int(24 / dt_h)
    rows = []

    mix = scaled_class_mix(n_households)
    configs = build_community_configs(mix, seed=seed, jitter=0.15)
    community = Community(configs)
    names = [c.name for c in configs]

    for scenario in scenarios:
        grid_schedule = _build_grid_schedule(scenario, configs, n_steps, dt_h)
        result = community.simulate(n_steps, dt_h, date=date, pv_source="clearsky",
                                    grid_schedule=grid_schedule)
        classified = classify_surplus_deficit(result.per_household)

        # Baseline (no sharing) is what "net benefit" is measured against, so
        # it's computed once from the untouched simulation.
        baseline_voll = {n: household_cost_with_voll(df, dt_h)
                         for n, df in result.per_household.items()}
        is_receiver = _receiver_mask(result.per_household, classified)
        scale = benefit_scale(result.per_household, classified, dt_h)

        for gamma in gamma_grid:
            start = time.perf_counter()
            allocated = optimized_allocate(result.per_household, classified,
                                           gamma=gamma, dt_h=dt_h, gamma_scale=scale)
            settled = settle(result.per_household, allocated)
            elapsed = time.perf_counter() - start

            actual_voll = {n: household_cost_with_voll(df, dt_h) for n, df in settled.items()}
            benefit = np.array([baseline_voll[n] - actual_voll[n] for n in names])
            recv_benefit = np.array([baseline_voll[n] - actual_voll[n]
                                     for n in names if is_receiver[n]])

            rows.append({
                "n_households": n_households,
                "grid_scenario": scenario,
                "gamma": gamma,
                "gamma_raw": gamma / scale,
                "benefit_scale_r": scale,
                # Efficiency side. community_cost_r is the real Rand bill
                # (comparable with Phase 3/4 tables); community_cost_voll_r is
                # what the optimiser actually minimises.
                "community_cost_r": sum(household_cost(df, dt_h) for df in settled.values()),
                "community_cost_voll_r": sum(actual_voll.values()),
                "unmet_demand_kwh": sum(unmet_demand_kwh(df, dt_h) for df in settled.values()),
                "transfer_loss_kwh": float(transfer_loss_kw(settled).sum() * dt_h),
                "shared_kwh": float(allocated["p2p_received_kw"].sum() * dt_h),
                # Fairness side, over net benefit vs. the no-sharing baseline.
                "benefit_total_r": float(benefit.sum()),
                "benefit_std_r": float(benefit.std()),
                "fairness_jain_benefit": jains_fairness_index(benefit),
                "fairness_gini_benefit": gini_coefficient(benefit),
                "n_receivers": int(sum(is_receiver.values())),
                "fairness_jain_benefit_receivers": jains_fairness_index(recv_benefit),
                "fairness_gini_benefit_receivers": gini_coefficient(recv_benefit),
                "solve_time_s": elapsed,
            })

    return pd.DataFrame(rows)


def _plot(df: pd.DataFrame, out_png: str):
    scenarios = list(df["grid_scenario"].unique())
    fig, axes = plt.subplots(len(scenarios), 3, figsize=(15, 4.5 * len(scenarios)),
                             squeeze=False)

    for i, scenario in enumerate(scenarios):
        sub = df[df["grid_scenario"] == scenario].sort_values("gamma")

        cost = sub["community_cost_voll_r"]
        # Under a uniform grid state every household values a kWh identically,
        # so community cost is mathematically independent of *who* receives -
        # it comes out constant to ~8 significant figures, varying only by
        # solver round-off. Left alone, matplotlib would autoscale onto that
        # round-off and draw an offset axis (1e-8 + 8.0848e2), turning pure
        # numerical noise into a convincing-looking upward trend. Detect that
        # case and plot it as the flat line it actually is.
        cost_invariant = (cost.max() - cost.min()) <= 1e-6 * max(abs(cost.mean()), 1.0)

        # 1: the trade-off curve itself - cost and inequality against gamma,
        # twin-axed because they're in different units (Rand vs Rand).
        ax = axes[i][0]
        ax.plot(sub["gamma"], cost, marker="o", color="tab:red",
                label="community cost (VoLL-priced)")
        ax.set_xlabel("gamma (fairness weight, dimensionless)")
        ax.set_ylabel("Community cost (R)", color="tab:red")
        ax.tick_params(axis="y", labelcolor="tab:red")
        if cost_invariant:
            mid = cost.mean()
            ax.set_ylim(mid - max(0.05 * mid, 1.0), mid + max(0.05 * mid, 1.0))
            ax.ticklabel_format(axis="y", style="plain", useOffset=False)
            ax.annotate(f"cost invariant to gamma (R{mid:.2f})",
                        xy=(0.5, 0.12), xycoords="axes fraction", ha="center",
                        fontsize=8, color="tab:red")
        ax2 = ax.twinx()
        ax2.plot(sub["gamma"], sub["benefit_std_r"], marker="s", color="tab:blue",
                 label="benefit std dev")
        ax2.set_ylabel("Std dev of net benefit (R)", color="tab:blue")
        ax2.tick_params(axis="y", labelcolor="tab:blue")
        ax.set_title(f"Efficiency vs. fairness — {scenario}")

        # 2: the Pareto view - what each Rand of extra cost buys in equality.
        # Meaningless when cost doesn't move (the frontier degenerates to a
        # vertical line), so that case gets an explicit statement instead of
        # a plot that invites reading noise as a trade-off.
        ax = axes[i][1]
        if cost_invariant:
            ax.plot(sub["gamma"], sub["benefit_std_r"], marker="o", color="tab:purple")
            ax.set_xlabel("gamma (fairness weight, dimensionless)")
            ax.set_ylabel("Std dev of net benefit (R)")
            ax.set_title(f"No trade-off exists — {scenario}")
            ax.annotate("community cost is independent of the split here,\n"
                        "so fairness is obtained at zero efficiency cost",
                        xy=(0.5, 0.75), xycoords="axes fraction", ha="center", fontsize=8)
        else:
            ax.plot(cost, sub["benefit_std_r"], marker="o", color="tab:purple")
            # Only label the points before saturation - past it they pile up
            # on top of each other and the labels become unreadable.
            labelled = sub[sub["benefit_std_r"] > sub["benefit_std_r"].min() * 1.001]
            for _, r in labelled.iterrows():
                ax.annotate(f"{r['gamma']:g}", (r["community_cost_voll_r"], r["benefit_std_r"]),
                            textcoords="offset points", xytext=(4, 4), fontsize=7)
            sat = sub.iloc[-1]
            ax.annotate(f"saturated (gamma>={labelled['gamma'].max():g})",
                        (sat["community_cost_voll_r"], sat["benefit_std_r"]),
                        textcoords="offset points", xytext=(-92, 6), fontsize=7)
            ax.set_xlabel("Community cost, VoLL-priced (R)")
            ax.set_ylabel("Std dev of net benefit (R)")
            ax.set_title(f"Trade-off frontier (labelled by gamma) — {scenario}")

        # 3: fairness indices, both populations.
        ax = axes[i][2]
        ax.plot(sub["gamma"], sub["fairness_jain_benefit"], marker="o",
                label="Jain (all households)")
        ax.plot(sub["gamma"], sub["fairness_jain_benefit_receivers"], marker="s",
                label="Jain (receivers only)")
        ax.plot(sub["gamma"], sub["fairness_gini_benefit"], marker="^", linestyle="--",
                label="Gini (all households)")
        ax.set_xlabel("gamma (fairness weight, dimensionless)")
        ax.set_ylabel("Fairness index")
        ax.set_ylim(0, 1.05)
        ax.legend(fontsize=8)
        ax.set_title(f"Fairness vs. gamma — {scenario}")

    fig.suptitle("Phase 5.4 — efficiency/fairness trade-off (gamma sweep)")
    fig.tight_layout()
    fig.savefig(out_png, dpi=130)


def main():
    df = run_gamma_sweep()

    print("--- Phase 5.4: efficiency/fairness trade-off (gamma sweep) ---")
    cols = ["grid_scenario", "gamma", "community_cost_voll_r", "community_cost_r",
            "unmet_demand_kwh", "benefit_std_r", "fairness_jain_benefit",
            "fairness_jain_benefit_receivers", "fairness_gini_benefit", "solve_time_s"]
    print(df[cols].to_string(index=False))

    for scenario in df["grid_scenario"].unique():
        sub = df[df["grid_scenario"] == scenario].sort_values("gamma")
        base, sat = sub.iloc[0], sub.iloc[-1]
        d_cost = 100 * (sat["community_cost_voll_r"] - base["community_cost_voll_r"]) / base["community_cost_voll_r"]
        d_std = 100 * (sat["benefit_std_r"] - base["benefit_std_r"]) / base["benefit_std_r"]
        print(f"\n{scenario}: gamma 0 -> {sat['gamma']:g} costs {d_cost:+.2f}% in "
              f"VoLL-priced community cost and changes benefit inequality by {d_std:+.2f}% "
              f"(std R{base['benefit_std_r']:.2f} -> R{sat['benefit_std_r']:.2f}).")

    out_csv = os.path.join(OUTPUT_DIR, "phase5_gamma_sweep.csv")
    df.to_csv(out_csv, index=False)
    print(f"\nSaved to {out_csv}")

    out_png = os.path.join(OUTPUT_DIR, "phase5_gamma_sweep.png")
    _plot(df, out_png)
    print(f"Plot saved to {out_png}")


if __name__ == "__main__":
    main()
