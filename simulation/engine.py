"""
Phase 1 demo runner: simulate a single household over 24h, verify energy
conservation, print a summary, and save a plot.

Run from the repo root: python -m simulation.engine
(In PyCharm: mark the repo root as a Sources Root once, then right-click ->
Run works directly too.)
"""

import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from simulation.households import Household, BatteryParams, check_energy_conservation
from simulation.synthetic_profiles import synthetic_pv_profile, synthetic_load_profile

OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))


def main():
    dt_h = 5 / 60  # 5-minute resolution
    n_steps = int(24 / dt_h)

    pv = synthetic_pv_profile(n_steps, dt_h, peak_kw=3.0)
    load = synthetic_load_profile(n_steps, dt_h)

    hh = Household(name="H1", battery=BatteryParams(capacity_kwh=5.0, max_charge_kw=3.0,
                                                      max_discharge_kw=3.0, soc_init_frac=0.5))
    df = hh.simulate(pv, load, dt_h)

    # --- Verification ---
    imbalance = check_energy_conservation(df)
    print(f"Energy conservation OK. Max |imbalance| = {imbalance.abs().max():.2e} kW "
          f"across {len(df)} steps.")

    soc_min = hh.battery.soc_min_kwh
    soc_max = hh.battery.soc_max_kwh
    assert (df["soc_kwh"] >= soc_min - 1e-6).all(), "SOC dropped below floor"
    assert (df["soc_kwh"] <= soc_max + 1e-6).all(), "SOC exceeded cap"
    assert (df["p_batt_charge"] <= hh.battery.max_charge_kw + 1e-6).all(), "Charge power limit violated"
    assert (df["p_batt_discharge"] <= hh.battery.max_discharge_kw + 1e-6).all(), "Discharge power limit violated"
    print("SOC bounds and power limits respected across the full run.")

    # --- Summary ---
    e_pv = (df["p_pv"] * dt_h).sum()
    e_load = (df["p_load"] * dt_h).sum()
    e_import = (df["p_grid_import"] * dt_h).sum()
    e_export = (df["p_grid_export"] * dt_h).sum()
    self_consumption = 1 - e_export / e_pv if e_pv > 0 else 0.0

    print("\n--- 24h summary (household H1) ---")
    print(f"PV generated:       {e_pv:6.2f} kWh")
    print(f"Load consumed:      {e_load:6.2f} kWh")
    print(f"Grid import:        {e_import:6.2f} kWh")
    print(f"Grid export:        {e_export:6.2f} kWh")
    print(f"PV self-consumption: {self_consumption*100:5.1f}%")
    print(f"Final SOC:           {df['soc_frac'].iloc[-1]*100:5.1f}%")

    # --- Plot ---
    hours = df.index * dt_h
    fig, axes = plt.subplots(2, 1, figsize=(10, 7), sharex=True)

    axes[0].plot(hours, df["p_pv"], label="PV", color="tab:orange")
    axes[0].plot(hours, df["p_load"], label="Load", color="tab:red")
    axes[0].plot(hours, df["p_grid_import"], label="Grid import", color="tab:gray", linestyle="--")
    axes[0].plot(hours, -df["p_grid_export"], label="Grid export", color="tab:green", linestyle="--")
    axes[0].set_ylabel("Power (kW)")
    axes[0].legend(loc="upper right")
    axes[0].set_title("Household H1 — 24h power flows (Phase 1, no barter)")

    axes[1].plot(hours, df["soc_frac"] * 100, color="tab:blue")
    axes[1].set_ylabel("Battery SOC (%)")
    axes[1].set_xlabel("Hour of day")
    axes[1].set_ylim(0, 100)

    fig.tight_layout()
    out_path = os.path.join(OUTPUT_DIR, "phase1_household_demo.png")
    fig.savefig(out_path, dpi=130)
    print(f"\nPlot saved to {out_path}")


if __name__ == "__main__":
    main()
