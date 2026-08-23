import numpy as np

from simulation.households import Household, BatteryParams, check_energy_conservation
from simulation.synthetic_profiles import synthetic_pv_profile, synthetic_load_profile

DT_H = 5 / 60
N_STEPS = int(24 / DT_H)


def make_household(**battery_kwargs):
    return Household(name="test", battery=BatteryParams(**battery_kwargs))


def test_conservation_holds_over_full_day():
    pv = synthetic_pv_profile(N_STEPS, DT_H)
    load = synthetic_load_profile(N_STEPS, DT_H)
    hh = make_household()
    df = hh.simulate(pv, load, DT_H)
    imbalance = check_energy_conservation(df)
    assert imbalance.abs().max() < 1e-6


def test_soc_never_exceeds_bounds():
    pv = synthetic_pv_profile(N_STEPS, DT_H, peak_kw=6.0)   # oversized PV to force ceiling
    load = synthetic_load_profile(N_STEPS, DT_H, base_kw=0.1, morning_peak_kw=0.2, evening_peak_kw=0.2)
    hh = make_household(capacity_kwh=2.0)  # small battery to force ceiling/floor quickly
    df = hh.simulate(pv, load, DT_H)
    assert (df["soc_kwh"] >= hh.battery.soc_min_kwh - 1e-6).all()
    assert (df["soc_kwh"] <= hh.battery.soc_max_kwh + 1e-6).all()


def test_battery_power_limits_respected():
    pv = synthetic_pv_profile(N_STEPS, DT_H, peak_kw=10.0)
    load = synthetic_load_profile(N_STEPS, DT_H)
    hh = make_household(max_charge_kw=1.0, max_discharge_kw=1.0)
    df = hh.simulate(pv, load, DT_H)
    assert (df["p_batt_charge"] <= 1.0 + 1e-6).all()
    assert (df["p_batt_discharge"] <= 1.0 + 1e-6).all()


def test_no_pv_all_load_from_battery_then_grid():
    """Pure deficit case: no PV at all, constant load, half-full battery."""
    import numpy as np
    n = 10
    pv = np.zeros(n)
    load = np.full(n, 1.0)
    hh = make_household(capacity_kwh=1.0, max_discharge_kw=5.0, soc_init_frac=0.5)
    df = hh.simulate(pv, load, dt_h=1.0)

    assert (df["p_grid_export"] == 0).all()
    assert df["p_batt_discharge"].iloc[0] > 0
    at_floor = df["soc_kwh"] <= hh.battery.soc_min_kwh + 1e-6
    if at_floor.any():
        first_floor_idx = at_floor.idxmax()
        later = df.loc[first_floor_idx + 1:]
        if len(later):
            assert (later["p_batt_discharge"] < 1e-6).all()
            assert (later["p_grid_import"] > 0.99).all()


def test_pure_surplus_all_pv_no_load_charges_then_exports():
    """Pure surplus case: PV only, no load, empty-ish battery."""
    import numpy as np
    n = 10
    pv = np.full(n, 2.0)
    load = np.zeros(n)
    hh = make_household(capacity_kwh=1.0, max_charge_kw=5.0, soc_init_frac=0.1)
    df = hh.simulate(pv, load, dt_h=1.0)

    assert (df["p_grid_import"] == 0).all()
    assert df["p_batt_charge"].iloc[0] > 0
    at_ceiling = df["soc_kwh"] >= hh.battery.soc_max_kwh - 1e-6
    if at_ceiling.any():
        first_ceiling_idx = at_ceiling.idxmax()
        later = df.loc[first_ceiling_idx + 1:]
        if len(later):
            assert (later["p_batt_charge"] < 1e-6).all()
            assert (later["p_grid_export"] > 1.99).all()


def test_zero_timestep_is_safe():
    hh = make_household()
    result = hh.step(p_pv=2.0, p_load=1.0, dt_h=0.0)
    assert result["p_batt_charge"] == 0.0
    assert result["p_batt_discharge"] == 0.0


def test_default_grid_available_true_is_unchanged_behaviour():
    """Regression check: not passing grid_available at all must behave
    exactly like grid_available=True everywhere (Phase 1-3 compatibility)."""
    pv = synthetic_pv_profile(N_STEPS, DT_H)
    load = synthetic_load_profile(N_STEPS, DT_H)
    hh_a = make_household()
    hh_b = make_household()
    df_default = hh_a.simulate(pv, load, DT_H)
    df_explicit = hh_b.simulate(pv, load, DT_H, grid_available=np.ones(N_STEPS, dtype=bool))
    for col in ["p_grid_import", "p_grid_export", "p_pv_curtailed", "p_unmet", "soc_kwh"]:
        np.testing.assert_allclose(df_default[col].to_numpy(), df_explicit[col].to_numpy())
    assert (df_default["p_pv_curtailed"] == 0).all()
    assert (df_default["p_unmet"] == 0).all()


def test_grid_unavailable_surplus_becomes_curtailed_not_exported():
    n = 10
    pv = np.full(n, 2.0)
    load = np.zeros(n)
    # Small, already-full battery so surplus has nowhere to go but the grid/curtailment.
    hh = make_household(capacity_kwh=1.0, max_charge_kw=5.0, soc_init_frac=1.0)
    grid_available = np.zeros(n, dtype=bool)
    df = hh.simulate(pv, load, dt_h=1.0, grid_available=grid_available)

    assert (df["p_grid_export"] == 0).all()
    assert (df["p_grid_import"] == 0).all()
    assert (df["p_pv_curtailed"] > 1.9).all()   # ~full PV curtailed, battery already full
    assert (df["p_unmet"] == 0).all()


def test_grid_unavailable_deficit_becomes_unmet_not_imported():
    n = 10
    pv = np.zeros(n)
    load = np.full(n, 1.0)
    # Small, already-empty battery so deficit has nowhere to go but the grid/blackout.
    hh = make_household(capacity_kwh=1.0, max_discharge_kw=5.0, soc_init_frac=0.0)
    grid_available = np.zeros(n, dtype=bool)
    df = hh.simulate(pv, load, dt_h=1.0, grid_available=grid_available)

    assert (df["p_grid_import"] == 0).all()
    assert (df["p_grid_export"] == 0).all()
    assert (df["p_unmet"] > 0.9).all()   # ~full load unmet, battery already empty
    assert (df["p_pv_curtailed"] == 0).all()


def test_battery_still_operates_normally_when_grid_unavailable():
    """The battery shouldn't care whether the grid is up - only the leftover
    after battery self-buffering should be affected by grid_available."""
    n = 10
    pv = np.full(n, 1.0)
    load = np.full(n, 0.5)   # small surplus, battery has plenty of room
    hh_grid_up = make_household(capacity_kwh=10.0, max_charge_kw=5.0, soc_init_frac=0.1)
    hh_grid_down = make_household(capacity_kwh=10.0, max_charge_kw=5.0, soc_init_frac=0.1)
    df_up = hh_grid_up.simulate(pv, load, dt_h=1.0, grid_available=np.ones(n, dtype=bool))
    df_down = hh_grid_down.simulate(pv, load, dt_h=1.0, grid_available=np.zeros(n, dtype=bool))
    np.testing.assert_allclose(df_up["p_batt_charge"].to_numpy(), df_down["p_batt_charge"].to_numpy())
    np.testing.assert_allclose(df_up["soc_kwh"].to_numpy(), df_down["soc_kwh"].to_numpy())


def test_conservation_holds_during_outage():
    pv = synthetic_pv_profile(N_STEPS, DT_H)
    load = synthetic_load_profile(N_STEPS, DT_H)
    hh = make_household()
    # Grid down for the second half of the day.
    grid_available = np.array([i < N_STEPS // 2 for i in range(N_STEPS)])
    df = hh.simulate(pv, load, DT_H, grid_available=grid_available)
    imbalance = check_energy_conservation(df)
    assert imbalance.abs().max() < 1e-6
    # An outage that long should actually produce some curtailment and/or unmet demand -
    # otherwise this test would be vacuously true (battery covering everything).
    assert (df["p_pv_curtailed"].sum() + df["p_unmet"].sum()) > 0
