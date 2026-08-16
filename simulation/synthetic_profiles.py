"""
Synthetic PV and load profile generators for Phase 1 demos and unit tests.
These are placeholders — Phase 2 swaps these for real SAURAN/NASA POWER
irradiance and a public residential load dataset (see PROJECT_STRUCTURE.md
section 4.2), plus the synthetic household classes for the ones without a
real-data equivalent.
"""

import numpy as np


def synthetic_pv_profile(n_steps: int, dt_h: float, peak_kw: float = 3.0) -> np.ndarray:
    """
    Bell-shaped generation centred on solar noon, zero outside daylight hours.
    Assumes the series starts at hour 0 (midnight) and spans exactly 24h.
    """
    hours = np.arange(n_steps) * dt_h
    # Sunrise ~06:00, sunset ~18:00, peak at 12:00.
    daylight = (hours >= 6) & (hours <= 18)
    pv = np.zeros(n_steps)
    pv[daylight] = peak_kw * np.sin(np.pi * (hours[daylight] - 6) / 12) ** 2
    return pv


def synthetic_load_profile(n_steps: int, dt_h: float, base_kw: float = 0.3,
                            morning_peak_kw: float = 1.2, evening_peak_kw: float = 2.0) -> np.ndarray:
    """Typical household load: baseline draw + morning bump + evening peak."""
    hours = np.arange(n_steps) * dt_h
    load = np.full(n_steps, base_kw)
    load += morning_peak_kw * np.exp(-((hours - 7.5) ** 2) / (2 * 1.0 ** 2))
    load += evening_peak_kw * np.exp(-((hours - 19) ** 2) / (2 * 1.5 ** 2))
    return load
