import numpy as np
import pandas as pd
import pytest

from simulation.baseline import run_baseline_sweep
from simulation.barter_sweep import run_barter_sweep, MECHANISMS


SWEEP_COUNTS = (5, 10)  # small, keeps the test suite fast; full sweep is (5,10,20,50)


@pytest.fixture(scope="module")
def sweep_df():
    return run_barter_sweep(household_counts=SWEEP_COUNTS)


def test_mechanisms_registry_has_no_sharing_and_rule_based():
    assert set(MECHANISMS) == {"no_sharing", "rule_based"}


def test_sweep_shape_and_columns(sweep_df):
    # household counts x grid scenarios x mechanisms
    assert len(sweep_df) == len(SWEEP_COUNTS) * 2 * 2
    expected_cols = {
        "n_households", "grid_scenario", "mechanism",
        "grid_import_kwh", "grid_export_kwh", "pv_self_consumption_pct",
        "unmet_demand_kwh", "service_level_pct", "community_cost_r",
        "fairness_jain_cost", "fairness_gini_cost",
        "transfer_loss_kwh", "fairness_jain_points", "fairness_gini_points",
        "computation_time_s",
    }
    assert expected_cols.issubset(sweep_df.columns)
    assert set(sweep_df["grid_scenario"].unique()) == {"normal", "stage4_outage"}
    assert set(sweep_df["mechanism"].unique()) == {"no_sharing", "rule_based"}


def test_no_sharing_rows_match_phase3_baseline_exactly(sweep_df):
    """The methodological cross-check: since the no-sharing row reuses
    Phase 3's exact settings and seed, it must reproduce phase3_baseline_sweep
    numbers exactly under the normal grid scenario. If this ever drifts,
    something about how the community is built or simulated has diverged
    between baseline.py and barter_sweep.py."""
    baseline_df = run_baseline_sweep(household_counts=SWEEP_COUNTS).set_index("n_households")
    no_sharing_normal = (
        sweep_df[(sweep_df["mechanism"] == "no_sharing") & (sweep_df["grid_scenario"] == "normal")]
        .set_index("n_households")
    )
    for n in SWEEP_COUNTS:
        assert no_sharing_normal.loc[n, "grid_import_kwh"] == pytest.approx(
            baseline_df.loc[n, "grid_import_kwh"])
        assert no_sharing_normal.loc[n, "community_cost_r"] == pytest.approx(
            baseline_df.loc[n, "community_cost_r"])
        assert no_sharing_normal.loc[n, "fairness_jain_cost"] == pytest.approx(
            baseline_df.loc[n, "fairness_jain_cost"])


def test_rule_based_never_increases_grid_import(sweep_df):
    """Barter can only redirect surplus that would otherwise have been
    exported/curtailed towards deficit that would otherwise have been
    imported/unmet - it should never make grid exposure worse."""
    for n in SWEEP_COUNTS:
        for scenario in ("normal", "stage4_outage"):
            no_sharing = sweep_df[(sweep_df.n_households == n) & (sweep_df.grid_scenario == scenario)
                                  & (sweep_df.mechanism == "no_sharing")].iloc[0]
            rule_based = sweep_df[(sweep_df.n_households == n) & (sweep_df.grid_scenario == scenario)
                                  & (sweep_df.mechanism == "rule_based")].iloc[0]
            assert rule_based["grid_import_kwh"] <= no_sharing["grid_import_kwh"] + 1e-9


def test_rule_based_reduces_unmet_demand_under_outage(sweep_df):
    for n in SWEEP_COUNTS:
        no_sharing = sweep_df[(sweep_df.n_households == n) & (sweep_df.grid_scenario == "stage4_outage")
                              & (sweep_df.mechanism == "no_sharing")].iloc[0]
        rule_based = sweep_df[(sweep_df.n_households == n) & (sweep_df.grid_scenario == "stage4_outage")
                              & (sweep_df.mechanism == "rule_based")].iloc[0]
        assert no_sharing["unmet_demand_kwh"] > 0, "scenario setup check: outage should cause unmet demand"
        assert rule_based["unmet_demand_kwh"] < no_sharing["unmet_demand_kwh"]
        assert rule_based["service_level_pct"] > no_sharing["service_level_pct"]


def test_no_sharing_has_no_transfer_loss_and_trivial_points_fairness(sweep_df):
    no_sharing = sweep_df[sweep_df.mechanism == "no_sharing"]
    assert (no_sharing["transfer_loss_kwh"] == 0.0).all()
    assert (no_sharing["fairness_jain_points"] == 1.0).all()
    assert (no_sharing["fairness_gini_points"] == 0.0).all()


def test_rule_based_has_nonzero_transfer_loss_when_trading_occurred(sweep_df):
    rule_based = sweep_df[sweep_df.mechanism == "rule_based"]
    # At least one scenario/size combination should show actual trading.
    assert (rule_based["transfer_loss_kwh"] > 0).any()
