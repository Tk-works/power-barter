import numpy as np
import pytest

from simulation.cloud_model import (
    REGIMES, SCENARIOS, synthesize_clearsky_index, ramp_statistics,
    cloudy_pv_profile,
)
from simulation.pv_model import clearsky_pv_profile

DT_H = 5 / 60
N_STEPS = 288


def test_reproducible_with_seed():
    """The emulator has to be able to replay the same day on demand, so that
    a hardware measurement can be compared against the simulated expectation
    for that exact profile."""
    a = synthesize_clearsky_index(N_STEPS, DT_H, seed=7)
    b = synthesize_clearsky_index(N_STEPS, DT_H, seed=7)
    np.testing.assert_array_equal(a, b)


def test_different_seeds_give_different_weather():
    a = synthesize_clearsky_index(N_STEPS, DT_H, seed=1)
    b = synthesize_clearsky_index(N_STEPS, DT_H, seed=2)
    assert not np.allclose(a, b)


def test_index_stays_within_physical_bounds():
    for seed in range(8):
        k = synthesize_clearsky_index(N_STEPS, DT_H, seed=seed)
        assert k.min() >= 0.0
        # Ceiling is the largest k_max across regimes; nothing may exceed it.
        assert k.max() <= max(r["k_max"] for r in REGIMES.values()) + 1e-9


def test_length_and_empty_handling():
    assert len(synthesize_clearsky_index(50, DT_H, seed=1)) == 50
    assert len(synthesize_clearsky_index(0, DT_H, seed=1)) == 0


def test_unknown_scenario_rejected():
    with pytest.raises(ValueError, match="unknown scenario"):
        synthesize_clearsky_index(N_STEPS, DT_H, scenario="hurricane")


# --- Scenario behaviour --------------------------------------------------

def test_clear_day_stays_bright():
    k = synthesize_clearsky_index(N_STEPS, DT_H, seed=3, scenario="clear_day")
    assert k.mean() > 0.90
    assert k.min() > 0.80


def test_overcast_day_stays_dim():
    k = synthesize_clearsky_index(N_STEPS, DT_H, seed=3, scenario="overcast_day")
    assert k.mean() < 0.45
    assert k.max() < 0.60


def test_clear_day_is_brighter_and_calmer_than_broken_cloud():
    """The scenarios must be distinguishable in exactly the way their names
    claim - otherwise a demo that switches between them shows nothing."""
    clear = synthesize_clearsky_index(N_STEPS, DT_H, seed=5, scenario="clear_day")
    broken = synthesize_clearsky_index(N_STEPS, DT_H, seed=5, scenario="broken_cloud")
    assert clear.mean() > broken.mean()
    assert clear.std() < broken.std()


def test_clearing_scenario_ends_brighter_than_it_starts():
    k = synthesize_clearsky_index(N_STEPS, DT_H, seed=11, scenario="clearing")
    first_third = k[: N_STEPS // 3].mean()
    last_third = k[-N_STEPS // 3:].mean()
    assert last_third > first_third


def test_deteriorating_scenario_ends_dimmer_than_it_starts():
    k = synthesize_clearsky_index(N_STEPS, DT_H, seed=11, scenario="deteriorating")
    assert k[-N_STEPS // 3:].mean() < k[: N_STEPS // 3].mean()


# --- Physical realism ----------------------------------------------------

def test_cloud_enhancement_occurs_in_broken_cloud():
    """Irradiance genuinely exceeds clear-sky at cloud edges. A model that
    only ever attenuates would understate peak current and ramp rate, so this
    asserts the effect is actually present rather than merely permitted."""
    seen = False
    for seed in range(20):
        k = synthesize_clearsky_index(N_STEPS, DT_H, seed=seed, scenario="broken_cloud")
        if k.max() > 1.0:
            seen = True
            break
    assert seen, "no cloud-edge enhancement produced in 20 broken-cloud days"


def test_no_enhancement_on_a_clear_day():
    """A cloudless sky has nothing to reflect extra light off, so k should not
    meaningfully exceed 1."""
    for seed in range(5):
        k = synthesize_clearsky_index(N_STEPS, DT_H, seed=seed, scenario="clear_day")
        assert k.max() <= REGIMES["clear"]["k_max"] + 1e-9


def test_series_is_temporally_correlated_not_white_noise():
    """Cloud is not per-step random: consecutive samples must be strongly
    correlated, or the profile would be physically meaningless flicker and
    would demand impossible slew rates from the hardware.

    Tested at 1-minute resolution, which is the regime the emulator profile
    actually runs in. Correlation necessarily falls as the sampling interval
    approaches the process time constant, so the threshold is stated per
    resolution rather than as a single universal number."""
    k = synthesize_clearsky_index(1440, 1 / 60, seed=4, scenario="broken_cloud")
    lag1 = np.corrcoef(k[:-1], k[1:])[0, 1]
    assert lag1 > 0.7, f"lag-1 autocorrelation {lag1:.2f} is too low at 1-min"


def test_correlation_persists_at_simulation_resolution():
    """Still correlated at the 5-minute simulation timestep, though more
    weakly - averaging preserves structure that naive sampling would destroy."""
    k = synthesize_clearsky_index(288, 5 / 60, seed=4, scenario="broken_cloud")
    lag1 = np.corrcoef(k[:-1], k[1:])[0, 1]
    assert lag1 > 0.4, f"lag-1 autocorrelation {lag1:.2f} is too low at 5-min"


def test_coarser_timestep_is_smoother_than_finer():
    """A 5-minute figure is a 5-minute *average*, so it must be less variable
    than 1-minute data of the same weather. This is the observable consequence
    of integrating finely and averaging down rather than sampling coarsely -
    and it is what real measured irradiance does."""
    coarse = synthesize_clearsky_index(288, 5 / 60, seed=9, scenario="broken_cloud")
    fine = synthesize_clearsky_index(1440, 1 / 60, seed=9, scenario="broken_cloud")
    assert coarse.std() < fine.std()
    # But not so much smoother that the weather has been averaged away.
    assert coarse.std() > 0.5 * fine.std()


def test_finer_timestep_resolves_faster_ramps():
    """A 1-minute profile must expose ramps that 5-minute averaging hides -
    this is the whole reason the emulator profile is generated at high
    resolution rather than at the simulation timestep."""
    coarse = ramp_statistics(
        synthesize_clearsky_index(288, 5 / 60, seed=2, scenario="broken_cloud"), 5 / 60)
    fine = ramp_statistics(
        synthesize_clearsky_index(1440, 1 / 60, seed=2, scenario="broken_cloud"), 1 / 60)
    assert fine["max_ramp_per_min"] > coarse["max_ramp_per_min"]


def test_ramp_statistics_reports_sane_values():
    k = synthesize_clearsky_index(N_STEPS, DT_H, seed=6, scenario="partly_cloudy")
    s = ramp_statistics(k, DT_H)
    assert 0.0 <= s["mean_k"] <= 1.3
    assert s["min_k"] <= s["mean_k"] <= s["max_k"]
    assert s["max_ramp_per_min"] >= s["p95_ramp_per_min"] >= 0
    assert 0.0 <= s["enhancement_fraction"] <= 1.0


def test_ramp_statistics_handles_degenerate_input():
    assert ramp_statistics(np.array([]), DT_H)["max_ramp_per_min"] == 0.0
    assert ramp_statistics(np.array([0.5]), DT_H)["mean_k"] == 0.5


# --- Integration with the PV model ---------------------------------------

def test_clearsky_index_defaults_leave_pv_model_unchanged():
    """The critical regression guard. Every committed Phase 3/4/5 artifact was
    produced under clear sky; if adding this parameter altered the default
    path, those results would silently stop reproducing."""
    a = clearsky_pv_profile(N_STEPS, DT_H, "2024-06-15", 3.0)
    b = clearsky_pv_profile(N_STEPS, DT_H, "2024-06-15", 3.0, clearsky_index=None)
    np.testing.assert_array_equal(a, b)


def test_scalar_index_of_one_is_identity():
    a = clearsky_pv_profile(N_STEPS, DT_H, "2024-06-15", 3.0)
    b = clearsky_pv_profile(N_STEPS, DT_H, "2024-06-15", 3.0, clearsky_index=1.0)
    np.testing.assert_allclose(a, b, rtol=1e-9)


def test_cloud_reduces_generation():
    clear = clearsky_pv_profile(N_STEPS, DT_H, "2024-06-15", 3.0)
    cloudy = clearsky_pv_profile(N_STEPS, DT_H, "2024-06-15", 3.0, clearsky_index=0.4)
    assert cloudy.sum() < clear.sum()


def test_halving_irradiance_slightly_more_than_halves_efficiency_benefit():
    """Applying cloud to irradiance rather than to output power means the cell
    also runs cooler, which slightly raises efficiency. Cloudy output should
    therefore be a little MORE than half of clear - if it were exactly half,
    the multiplier would be getting applied in the wrong place."""
    clear = clearsky_pv_profile(N_STEPS, DT_H, "2024-01-15", 3.0).sum()
    half = clearsky_pv_profile(N_STEPS, DT_H, "2024-01-15", 3.0,
                                clearsky_index=0.5).sum()
    assert half > 0.5 * clear
    assert half < 0.55 * clear


def test_index_length_mismatch_is_rejected():
    with pytest.raises(ValueError, match="expected"):
        clearsky_pv_profile(N_STEPS, DT_H, "2024-06-15", 3.0,
                            clearsky_index=np.ones(N_STEPS - 1))


def test_negative_index_is_rejected():
    with pytest.raises(ValueError, match="non-negative"):
        clearsky_pv_profile(N_STEPS, DT_H, "2024-06-15", 3.0,
                            clearsky_index=-0.5)


def test_cloudy_pv_profile_wrapper():
    p = cloudy_pv_profile(N_STEPS, DT_H, "2024-06-15", 3.0, seed=1,
                          scenario="partly_cloudy")
    assert len(p) == N_STEPS
    assert (p >= 0).all()
    assert p.sum() < clearsky_pv_profile(N_STEPS, DT_H, "2024-06-15", 3.0).sum()


def test_night_stays_dark_under_cloud():
    """Cloud must not manufacture generation where there is no sun - including
    where cloud enhancement pushes k above 1."""
    k = np.full(N_STEPS, 1.3)
    p = clearsky_pv_profile(N_STEPS, DT_H, "2024-06-15", 3.0, clearsky_index=k)
    hours = np.arange(N_STEPS) * DT_H
    night = (hours < 4) | (hours > 21)
    assert np.allclose(p[night], 0.0)
