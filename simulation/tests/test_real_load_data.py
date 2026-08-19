import pandas as pd
import pytest

from simulation.real_load_data import load_low_carbon_london, resample_to_dt_h, real_load_profile


def make_fixture_csv(tmp_path):
    """
    A tiny CSV mimicking Low Carbon London's real schema (LCLid, DateTime,
    'KWH/hh (per half hour) ') for two households over 4 half-hour steps.
    Values are deliberately easy to check by hand: household A draws a
    constant 0.5 kWh/half-hour (=1 kW average), household B draws 1.0 kWh
    (=2 kW average).
    """
    rows = []
    times = pd.date_range("2024-01-15 00:00", periods=4, freq="30min")
    for t in times:
        rows.append({"LCLid": "MAC0001", "stdorToU": "Std", "DateTime": t,
                     "KWH/hh (per half hour) ": 0.5})
        rows.append({"LCLid": "MAC0002", "stdorToU": "Std", "DateTime": t,
                     "KWH/hh (per half hour) ": 1.0})
    df = pd.DataFrame(rows)
    path = tmp_path / "lcl_fixture.csv"
    df.to_csv(path, index=False)
    return str(path)


def test_load_low_carbon_london_parses_and_converts_to_kw(tmp_path):
    path = make_fixture_csv(tmp_path)
    wide = load_low_carbon_london(path)

    assert set(wide.columns) == {"MAC0001", "MAC0002"}
    assert len(wide) == 4
    # 0.5 kWh over 30 minutes = 1 kW average; 1.0 kWh = 2 kW average.
    assert wide["MAC0001"].iloc[0] == pytest.approx(1.0)
    assert wide["MAC0002"].iloc[0] == pytest.approx(2.0)


def test_load_low_carbon_london_household_filter(tmp_path):
    path = make_fixture_csv(tmp_path)
    wide = load_low_carbon_london(path, household_ids=["MAC0001"])
    assert list(wide.columns) == ["MAC0001"]


def test_resample_upsamples_by_forward_fill(tmp_path):
    path = make_fixture_csv(tmp_path)
    wide = load_low_carbon_london(path)
    fine = resample_to_dt_h(wide, dt_h=5 / 60)  # 30min -> 5min
    assert len(fine) > len(wide)
    assert fine["MAC0001"].iloc[0] == pytest.approx(1.0)


def test_real_load_profile_returns_expected_length_and_values(tmp_path):
    path = make_fixture_csv(tmp_path)
    wide = load_low_carbon_london(path)
    dt_h = 0.5
    arr = real_load_profile(wide, "MAC0001", n_steps=4, dt_h=dt_h, start="2024-01-15 00:00")
    assert len(arr) == 4
    assert arr[0] == pytest.approx(1.0)


def test_real_load_profile_unknown_household_raises(tmp_path):
    path = make_fixture_csv(tmp_path)
    wide = load_low_carbon_london(path)
    with pytest.raises(KeyError):
        real_load_profile(wide, "NOT_A_HOUSEHOLD", n_steps=4, dt_h=0.5)


def test_real_load_profile_raises_on_excessive_missing_data(tmp_path):
    path = make_fixture_csv(tmp_path)
    wide = load_low_carbon_london(path)
    # Ask for a window that starts well after the fixture's data ends.
    with pytest.raises(ValueError, match="missing"):
        real_load_profile(wide, "MAC0001", n_steps=48, dt_h=0.5, start="2024-01-16 00:00")
