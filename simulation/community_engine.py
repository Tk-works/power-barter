"""
Phase 2 demo runner: simulate a mixed-class community over 24h using real
clear-sky PV (Cape Town lat/lon + date), verify community-level energy
conservation, print a per-class and aggregate summary, and save plots.

Run from the repo root: python -m simulation.community_engine
"""

import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from simulation.community import Community, check_community_conservation
from simulation.household_classes import build_community_configs

OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))


def main():
    dt_h = 5 / 60
    n_steps = int(24 / dt_h)
    date = "2024-06-15"  # winter in Cape Town - deliberately not the easy case

    class_mix = {
        "daytime_worker": 3,
        "work_from_home": 2,
        "high_energy": 1,
        "pv_heavy": 1,
        "battery_heavy": 1,
    }
    configs = build_community_configs(class_mix, seed=42, jitter=0.15)
    community = Community(configs)

    result = community.simulate(n_steps, dt_h, date=date, pv_source="clearsky")

    # --- Verification ---
    imbalance = check_community_conservation(result)
    print(f"Community energy conservation OK. Max |imbalance| = "
          f"{imbalance.abs().max():.2e} kW across {len(result.aggregate)} steps, "
          f"{len(configs)} households.")

    # --- Per-household summary ---
    print(f"\n--- Per-household summary ({date}) ---")
    print(f"{'Name':<5}{'Class':<16}{'PV kWh':>8}{'Load kWh':>10}{'Import kWh':>12}"
          f"{'Export kWh':>12}{'Self-cons %':>13}")
    for cfg in configs:
        df = result.per_household[cfg.name]
        e_pv = (df["p_pv"] * dt_h).sum()
        e_load = (df["p_load"] * dt_h).sum()
        e_import = (df["p_grid_import"] * dt_h).sum()
        e_export = (df["p_grid_export"] * dt_h).sum()
        self_cons = (1 - e_export / e_pv) * 100 if e_pv > 0 else 0.0
        print(f"{cfg.name:<5}{cfg.household_class:<16}{e_pv:8.2f}{e_load:10.2f}"
              f"{e_import:12.2f}{e_export:12.2f}{self_cons:13.1f}")

    # --- Community aggregate ---
    agg = result.aggregate
    e_pv = (agg["p_pv"] * dt_h).sum()
    e_load = (agg["p_load"] * dt_h).sum()
    e_import = (agg["p_grid_import"] * dt_h).sum()
    e_export = (agg["p_grid_export"] * dt_h).sum()
    self_cons = (1 - e_export / e_pv) * 100 if e_pv > 0 else 0.0

    print(f"\n--- Community aggregate (no sharing between households yet) ---")
    print(f"PV generated:        {e_pv:7.2f} kWh")
    print(f"Load consumed:       {e_load:7.2f} kWh")
    print(f"Grid import:         {e_import:7.2f} kWh")
    print(f"Grid export:         {e_export:7.2f} kWh")
    print(f"PV self-consumption: {self_cons:6.1f}%")
    print("(This community-level import/export pair is exactly what Phase 3's")
    print(" no-sharing baseline reports, and what Phase 4's barter engine will")
    print(" try to shrink by trading surplus/deficit between households first.)")

    # --- Plots ---
    hours = agg.index * dt_h
    fig, axes = plt.subplots(2, 1, figsize=(11, 8), sharex=True)

    axes[0].plot(hours, agg["p_pv"], label="Community PV", color="tab:orange")
    axes[0].plot(hours, agg["p_load"], label="Community load", color="tab:red")
    axes[0].plot(hours, agg["p_grid_import"], label="Grid import", color="tab:gray", linestyle="--")
    axes[0].plot(hours, -agg["p_grid_export"], label="Grid export", color="tab:green", linestyle="--")
    axes[0].set_ylabel("Power (kW)")
    axes[0].legend(loc="upper right")
    axes[0].set_title(f"Community ({len(configs)} households) — 24h, {date}, no sharing")

    for cfg in configs:
        df = result.per_household[cfg.name]
        axes[1].plot(hours, df["soc_frac"] * 100, label=f"{cfg.name} ({cfg.household_class})")
    axes[1].set_ylabel("Battery SOC (%)")
    axes[1].set_xlabel("Hour of day")
    axes[1].set_ylim(0, 100)
    axes[1].legend(loc="lower right", fontsize=8, ncol=2)

    fig.tight_layout()
    out_path = os.path.join(OUTPUT_DIR, "phase2_community_demo.png")
    fig.savefig(out_path, dpi=130)
    print(f"\nPlot saved to {out_path}")


if __name__ == "__main__":
    main()
