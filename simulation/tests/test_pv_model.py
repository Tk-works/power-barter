from unittest.mock import patch, MagicMock
import numpy as np
import pandas as pd
import pytest

from simulation.pv_model import clearsky_pv_profile, fetch_nasa_power_ghi

DT_H = 5 / 60
N_STEPS = int(24 / DT_H)


def test_clearsky_zero_at_night_positive_at_midday():
    pv = clearsky_pv_profile(N_STEPS, DT_H, "2024-06-15", capacity_kw=3.0)
    midnight_idx = 0
    noon_idx = int(12 / DT_H)
    assert pv[midnight_idx] == 0.0
    assert pv[noon_idx] > 0.5  # comfortably generating at solar noon


def test_clearsky_never_exceeds_capacity_by_much():
    pv = clearsky_pv_profile(N_STEPS, DT_H, "2024-12-15", capacity_kw=3.0)
    # PVWatts can slightly exceed nameplate under high irradiance + cool cells;
    # it should never wildly blow past it.
    assert pv.max() <= 3.0 * 1.1


def test_clearsky_deterministic():
    pv1 = clearsky_pv_profile(N_STEPS, DT_H, "2024-06-15", capacity_kw=3.0)
    pv2 = clearsky_pv_profile(N_STEPS, DT_H, "2024-06-15", capacity_kw=3.0)
    np.testing.assert_array_equal(pv1, pv2)


def test_clearsky_summer_beats_winter_peak():
    """Cape Town: December (summer) clear-sky peak should exceed June (winter)."""
    winter = clearsky_pv_profile(N_STEPS, DT_H, "2024-06-15", capacity_kw=3.0)
    summer = clearsky_pv_profile(N_STEPS, DT_H, "2024-12-15", capacity_kw=3.0)
    assert summer.max() > winter.max()


def test_fetch_nasa_power_ghi_parses_mocked_response():
    """No live network call - mocks requests.get with NASA POWER's documented schema."""
    fake_payload = {
        "properties": {
            "parameter": {
                "ALLSKY_SFC_SW_DWN": {
                    "2024011500": 0.0,
                    "2024011512": 650.5,
                    "2024011523": 0.0,
                }
            }
        }
    }
    mock_resp = MagicMock()
    mock_resp.json.return_value = fake_payload
    mock_resp.raise_for_status.return_value = None

    with patch("requests.get", return_value=mock_resp) as mock_get:
        ghi = fetch_nasa_power_ghi("20240115", "20240115")

    assert mock_get.called
    assert isinstance(ghi, pd.Series)
    assert len(ghi) == 3
    assert ghi.iloc[1] == 650.5
    assert (ghi >= 0).all()


def test_fetch_nasa_power_ghi_uses_cache(tmp_path):
    cache_file = tmp_path / "ghi_cache.csv"
    cached = pd.DataFrame({"ghi": [100.0, 200.0]},
                           index=pd.to_datetime(["2024-01-15 10:00", "2024-01-15 11:00"]))
    cached.to_csv(cache_file)

    with patch("requests.get") as mock_get:
        ghi = fetch_nasa_power_ghi("20240115", "20240115", cache_path=str(cache_file))

    mock_get.assert_not_called()
    assert list(ghi.values) == [100.0, 200.0]


def test_fetch_nasa_power_ghi_raises_clear_error_on_network_failure():
    with patch("requests.get", side_effect=ConnectionError("blocked")):
        with pytest.raises(RuntimeError, match="Could not reach NASA POWER"):
            fetch_nasa_power_ghi("20240115", "20240115")
