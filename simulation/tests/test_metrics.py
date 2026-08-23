import numpy as np
import pandas as pd
import pytest

from simulation.metrics import (
    energy_kwh, grid_import_kwh, grid_export_kwh, pv_self_consumption_frac,
    household_cost, jains_fairness_index, gini_coefficient, community_metrics,
    unmet_demand_kwh, curtailed_pv_kwh, service_level_frac,
)
from simulation.community import Community
from simulation.household_classes import make_household_config

DT_H = 1.0


def make_df(p_pv, p_grid_import, p_grid_export, p_load=0.0, p_unmet=0.0, p_pv_curtailed=0.0):
    n = len(p_pv)
    return pd.DataFrame({
        "p_pv": p_pv, "p_grid_import": p_grid_import, "p_grid_export": p_grid_export,
        "p_load": [p_load] * n if not hasattr(p_load, "__len__") else p_load,
        "p_batt_charge": 0.0, "p_batt_discharge": 0.0,
        "p_unmet": [p_unmet] * n if not hasattr(p_unmet, "__len__") else p_unmet,
        "p_pv_curtailed": [p_pv_curtailed] * n if not hasattr(p_pv_curtailed, "__len__") else p_pv_curtailed,
    })


def test_energy_kwh_integrates_power_over_time():
    assert energy_kwh([1.0, 1.0, 1.0, 1.0], dt_h=0.5) == pytest.approx(2.0)


def test_grid_import_export_kwh():
    df = make_df(p_pv=[0, 0], p_grid_import=[2.0, 3.0], p_grid_export=[0.0, 1.0])
    assert grid_import_kwh(df, DT_H) == pytest.approx(5.0)
    assert grid_export_kwh(df, DT_H) == pytest.approx(1.0)


def test_pv_self_consumption_zero_pv_is_zero():
    df = make_df(p_pv=[0, 0], p_grid_import=[1, 1], p_grid_export=[0, 0])
    assert pv_self_consumption_frac(df, DT_H) == 0.0


def test_pv_self_consumption_no_export_is_full():
    df = make_df(p_pv=[2, 2], p_grid_import=[0, 0], p_grid_export=[0, 0])
    assert pv_self_consumption_frac(df, DT_H) == pytest.approx(1.0)


def test_pv_self_consumption_half_exported():
    df = make_df(p_pv=[4, 4], p_grid_import=[0, 0], p_grid_export=[2, 2])
    assert pv_self_consumption_frac(df, DT_H) == pytest.approx(0.5)


def test_household_cost_uses_tariffs():
    df = make_df(p_pv=[0], p_grid_import=[10.0], p_grid_export=[2.0])
    cost = household_cost(df, DT_H, import_tariff=2.0, export_tariff=0.5)
    assert cost == pytest.approx(10.0 * 2.0 - 2.0 * 0.5)


def test_household_cost_default_export_tariff_is_zero():
    df = make_df(p_pv=[0], p_grid_import=[10.0], p_grid_export=[5.0])
    cost = household_cost(df, DT_H, import_tariff=1.0)
    assert cost == pytest.approx(10.0)  # export earns nothing by default


def test_jains_fairness_index_perfectly_equal_is_one():
    assert jains_fairness_index([5, 5, 5, 5]) == pytest.approx(1.0)


def test_jains_fairness_index_fully_concentrated_is_one_over_n():
    assert jains_fairness_index([1, 0, 0, 0]) == pytest.approx(0.25)


def test_jains_fairness_index_empty_is_one():
    assert jains_fairness_index([]) == 1.0


def test_gini_coefficient_perfectly_equal_is_zero():
    assert gini_coefficient([3, 3, 3, 3]) == pytest.approx(0.0)


def test_gini_coefficient_fully_concentrated_matches_n_minus_1_over_n():
    assert gini_coefficient([0, 0, 0, 4]) == pytest.approx(3 / 4)


def test_unmet_demand_kwh():
    df = make_df(p_pv=[0, 0], p_grid_import=[0, 0], p_grid_export=[0, 0], p_unmet=[1.5, 0.5])
    assert unmet_demand_kwh(df, DT_H) == pytest.approx(2.0)


def test_curtailed_pv_kwh():
    df = make_df(p_pv=[3, 3], p_grid_import=[0, 0], p_grid_export=[0, 0], p_pv_curtailed=[1.0, 2.0])
    assert curtailed_pv_kwh(df, DT_H) == pytest.approx(3.0)


def test_service_level_full_when_no_unmet():
    df = make_df(p_pv=[0, 0], p_grid_import=[1, 1], p_grid_export=[0, 0], p_load=[1, 1])
    assert service_level_frac(df, DT_H) == pytest.approx(1.0)


def test_service_level_drops_with_unmet_demand():
    df = make_df(p_pv=[0, 0], p_grid_import=[0, 0], p_grid_export=[0, 0], p_load=[1, 1], p_unmet=[1, 1])
    assert service_level_frac(df, DT_H) == pytest.approx(0.0)


def test_service_level_zero_load_is_defined_as_full_service():
    df = make_df(p_pv=[0, 0], p_grid_import=[0, 0], p_grid_export=[0, 0], p_load=[0, 0])
    assert service_level_frac(df, DT_H) == 1.0


def test_community_metrics_end_to_end_on_tiny_community():
    cfg1 = make_household_config("A", "daytime_worker")
    cfg2 = make_household_config("B", "pv_heavy")
    community = Community([cfg1, cfg2])
    result = community.simulate(n_steps=48, dt_h=0.5, pv_source="synthetic")

    m = community_metrics(result, dt_h=0.5)
    assert set(m["per_household_cost_r"].keys()) == {"A", "B"}
    assert m["community_cost_r"] == pytest.approx(sum(m["per_household_cost_r"].values()))
    assert 0 <= m["pv_self_consumption_frac"] <= 1
    assert 0 < m["fairness_jain"] <= 1.0
    assert 0 <= m["fairness_gini"] < 1.0
