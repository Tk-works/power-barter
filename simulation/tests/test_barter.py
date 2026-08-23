import numpy as np
import pytest

from simulation.community import Community
from simulation.household_classes import make_household_config
from simulation.barter import classify_surplus_deficit, step_totals


def small_community_result(n_steps=20, dt_h=0.5):
    cfg1 = make_household_config("A", "pv_heavy")       # likely surplus
    cfg2 = make_household_config("B", "high_energy")     # likely deficit
    community = Community([cfg1, cfg2])
    return community.simulate(n_steps, dt_h, pv_source="synthetic"), n_steps


def test_classify_has_expected_shape_and_columns():
    result, n_steps = small_community_result()
    classified = classify_surplus_deficit(result.per_household)
    assert list(classified.columns) == ["surplus_kw", "deficit_kw"]
    assert len(classified) == n_steps * 2  # 2 households x n_steps
    assert set(classified.index.get_level_values("household")) == {"A", "B"}


def test_never_simultaneously_surplus_and_deficit():
    result, _ = small_community_result()
    classified = classify_surplus_deficit(result.per_household)
    both_nonzero = (classified["surplus_kw"] > 1e-9) & (classified["deficit_kw"] > 1e-9)
    assert not both_nonzero.any()


def test_classify_matches_source_columns_exactly():
    result, _ = small_community_result()
    classified = classify_surplus_deficit(result.per_household)
    for name, df in result.per_household.items():
        sub = classified.xs(name, level="household")
        assert (sub["surplus_kw"].to_numpy() == pytest.approx(df["p_grid_export"].to_numpy()))
        assert (sub["deficit_kw"].to_numpy() == pytest.approx(df["p_grid_import"].to_numpy()))


def test_step_totals_sums_across_households():
    result, n_steps = small_community_result()
    classified = classify_surplus_deficit(result.per_household)
    totals = step_totals(classified)
    assert len(totals) == n_steps
    step0_expected_surplus = sum(df["p_grid_export"].iloc[0] for df in result.per_household.values())
    assert totals["surplus_kw"].iloc[0] == pytest.approx(step0_expected_surplus)


def test_classify_picks_up_curtailment_and_unmet_during_outage():
    """The critical case: when the grid is down, surplus/deficit show up as
    curtailment/unmet instead of export/import - classify_surplus_deficit
    must still see them, or the barter engine would go blind exactly when
    sharing matters most (see loadshedding.py)."""
    n_steps, dt_h = 20, 0.5
    cfg_surplus = make_household_config("PV", "pv_heavy")
    cfg_deficit = make_household_config("HE", "high_energy")
    community = Community([cfg_surplus, cfg_deficit])

    grid_down = np.zeros(n_steps, dtype=bool)
    result = community.simulate(n_steps, dt_h, pv_source="synthetic", grid_schedule=grid_down)

    # Confirm the setup: grid columns are all zero (that's the whole point of the outage).
    for df in result.per_household.values():
        assert (df["p_grid_import"] == 0).all()
        assert (df["p_grid_export"] == 0).all()

    classified = classify_surplus_deficit(result.per_household)
    totals = step_totals(classified)
    # Despite zero grid activity, real surplus/deficit should still be visible
    # via curtailment/unmet - otherwise there'd be nothing here to barter.
    assert totals["surplus_kw"].sum() > 0
    assert totals["deficit_kw"].sum() > 0
