import pytest

from simulation.baseline import scaled_class_mix, run_baseline_sweep, CLASS_MIX_UNIT


@pytest.mark.parametrize("n", [5, 8, 10, 20, 48, 50])
def test_scaled_class_mix_totals_exactly_n(n):
    mix = scaled_class_mix(n)
    assert sum(mix.values()) == n


def test_scaled_class_mix_preserves_unit_ratio_when_n_equals_unit_total():
    unit_total = sum(CLASS_MIX_UNIT.values())
    assert scaled_class_mix(unit_total) == CLASS_MIX_UNIT


def test_scaled_class_mix_no_negative_or_zero_entries():
    mix = scaled_class_mix(5)
    assert all(v > 0 for v in mix.values())


def test_baseline_sweep_hits_requested_household_counts():
    df = run_baseline_sweep(household_counts=(5, 10, 20), dt_h=0.5)
    assert list(df["n_households"]) == [5, 10, 20]
    # No two rows should be identical just because of a rounding bug.
    assert df["grid_import_kwh"].nunique() == 3
