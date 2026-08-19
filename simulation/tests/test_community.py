import numpy as np
import pytest

from simulation.community import Community, check_community_conservation
from simulation.household_classes import (
    build_community_configs, make_household_config, make_household_config_from_real_load,
)

DT_H = 0.5  # coarse timestep - these tests care about structure, not accuracy
N_STEPS = int(24 / DT_H)


def small_community(seed=1):
    class_mix = {"daytime_worker": 2, "work_from_home": 1, "pv_heavy": 1}
    configs = build_community_configs(class_mix, seed=seed, jitter=0.1)
    return Community(configs), configs


def test_build_community_configs_count_and_unique_names():
    _, configs = small_community()
    assert len(configs) == 4
    names = [c.name for c in configs]
    assert names == ["H1", "H2", "H3", "H4"]
    assert len(set(names)) == len(names)


def test_jitter_makes_same_class_households_differ():
    cfg_a = make_household_config("A", "daytime_worker", jitter=0.15)
    cfg_b = make_household_config("B", "daytime_worker", jitter=0.15)
    # With jitter > 0 and independent RNGs, PV capacity should (almost
    # certainly) differ between two instances of the same class.
    assert cfg_a.pv_capacity_kw != cfg_b.pv_capacity_kw


def test_community_rejects_empty_or_duplicate_names():
    with pytest.raises(ValueError):
        Community([])
    cfg1 = make_household_config("dup", "daytime_worker")
    cfg2 = make_household_config("dup", "pv_heavy")
    with pytest.raises(ValueError):
        Community([cfg1, cfg2])


def test_community_conservation_holds_with_synthetic_pv():
    """Uses the fast synthetic PV path (no pvlib/timezone overhead) - the
    physically-modelled clear-sky path is covered separately in test_pv_model.py."""
    community, configs = small_community()
    result = community.simulate(N_STEPS, DT_H, pv_source="synthetic")
    imbalance = check_community_conservation(result)
    assert imbalance.abs().max() < 1e-6
    assert set(result.per_household.keys()) == {c.name for c in configs}


def test_aggregate_matches_sum_of_households_at_a_sample_step():
    community, configs = small_community()
    result = community.simulate(N_STEPS, DT_H, pv_source="synthetic")
    step = 10
    expected_pv = sum(result.per_household[c.name]["p_pv"].iloc[step] for c in configs)
    assert result.aggregate["p_pv"].iloc[step] == pytest.approx(expected_pv)


def test_unknown_household_class_raises():
    with pytest.raises(ValueError):
        make_household_config("X", "not_a_real_class")


def test_community_accepts_real_load_array_alongside_synthetic():
    """Mixed community: one household driven by a real (here: hand-built
    stand-in for a CSV-derived) load array, the rest synthetic presets."""
    real_load = np.full(N_STEPS, 0.8)  # flat 0.8 kW, e.g. a real metered household
    real_cfg = make_household_config_from_real_load("R1", real_load, pv_capacity_kw=3.0)
    synthetic_cfg = make_household_config("H1", "daytime_worker")

    community = Community([real_cfg, synthetic_cfg])
    result = community.simulate(N_STEPS, DT_H, pv_source="synthetic")

    imbalance = check_community_conservation(result)
    assert imbalance.abs().max() < 1e-6
    np.testing.assert_array_equal(result.per_household["R1"]["p_load"].to_numpy(), real_load)


def test_real_load_array_wrong_length_raises():
    bad_load = np.full(N_STEPS - 1, 0.8)  # deliberately mismatched
    cfg = make_household_config_from_real_load("R1", bad_load, pv_capacity_kw=3.0)
    community = Community([cfg])
    with pytest.raises(ValueError, match="load_array has"):
        community.simulate(N_STEPS, DT_H, pv_source="synthetic")
