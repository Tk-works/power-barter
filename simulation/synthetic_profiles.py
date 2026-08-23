"""
Synthetic PV and load profile generators.

PV: for Phase 1 (single household, no real-data requirement yet) this sine-bump
placeholder is fine. From Phase 2 onward, prefer simulation.pv_model.clearsky_pv_profile
(physically grounded, real Cape Town lat/lon + date, see that module's docstring)
- this file's synthetic_pv_profile stays around as a cheap fallback/sanity check.

Load: synthetic_load_profile is the basis for the household-class presets in
simulation.household_classes (daytime worker, work-from-home, high-energy,
PV-heavy, battery-heavy - see PROJECT_STRUCTURE.md section 4.2). Swapping in a
real public residential load dataset is a drop-in replacement for this
function's output, not an architecture change.

Timing diversity (`peak_shift_h`): both generators take an hour offset that
shifts *when* the profile peaks, separately from how big the peak is. This
exists because of a concrete failure found in Phase 4.2 - without it, every
synthetic household peaked at exactly the same hours (only amplitudes
differed per class), so every household crossed from deficit into surplus
at the same moment and the community moved in lockstep. Pooled barter then
has nothing to trade at any timestep: min(total_surplus, total_deficit) = 0
everywhere. Real households stagger naturally (different work schedules,
routines, appliance timing), and that temporal complementarity is precisely
what makes neighbour-to-neighbour sharing worth anything - Chatel et al.
(2026, RSER 239:117139) make the same point in reverse when they note that
rule-based sharing underperforms when generation and load profiles are
*heterogeneous*, which presupposes they vary in time, not just magnitude.
"""

import numpy as np


def synthetic_pv_profile(n_steps: int, dt_h: float, peak_kw: float = 3.0,
                          peak_shift_h: float = 0.0) -> np.ndarray:
    """
    Bell-shaped generation centred on solar noon, zero outside daylight hours.
    Works for multi-day series (uses hour-of-day, not elapsed hours).

    peak_shift_h shifts the whole daylight window (e.g. -0.5 for a panel with
    an easterly aspect that peaks earlier, +0.5 for a westerly one, or partial
    morning shading). Keep this small - a couple of hours at most; it models
    orientation/shading differences between rooftops, not different suns.
    """
    hours = np.arange(n_steps) * dt_h
    hod = (hours - peak_shift_h) % 24
    # Sunrise ~06:00, sunset ~18:00, peak at 12:00 (before any shift).
    daylight = (hod >= 6) & (hod <= 18)
    pv = np.zeros(n_steps)
    pv[daylight] = peak_kw * np.sin(np.pi * (hod[daylight] - 6) / 12) ** 2
    return pv


def synthetic_load_profile(n_steps: int, dt_h: float, base_kw: float = 0.3,
                            morning_peak_kw: float = 1.2, evening_peak_kw: float = 2.0,
                            daytime_plateau_kw: float = 0.0,
                            daytime_hours: tuple = (9, 17),
                            peak_shift_h: float = 0.0) -> np.ndarray:
    """
    Typical household load: baseline draw + morning bump + evening peak,
    plus an optional smoothed daytime plateau (e.g. for a work-from-home
    household that draws power steadily through the day). Works for
    multi-day series (uses hour-of-day, not elapsed hours).

    peak_shift_h shifts every peak in the profile by that many hours - an
    early riser who eats at 18:00 (-1.0) vs. a late household that gets home
    at 20:00 (+1.0). This is the main source of temporal complementarity
    between households; see this module's docstring for why it matters.
    """
    hours = np.arange(n_steps) * dt_h
    hod = (hours - peak_shift_h) % 24
    load = np.full(n_steps, base_kw)
    load += morning_peak_kw * np.exp(-((hod - 7.5) ** 2) / (2 * 1.0 ** 2))
    load += evening_peak_kw * np.exp(-((hod - 19) ** 2) / (2 * 1.5 ** 2))

    if daytime_plateau_kw > 0:
        start, end = daytime_hours
        centre = (start + end) / 2
        half_width = (end - start) / 2
        # Raised-cosine window: smooth ramp up/down instead of a hard step.
        x = np.clip((hod - centre) / half_width, -1, 1)
        window = 0.5 * (1 + np.cos(np.pi * x))
        window[np.abs(hod - centre) > half_width] = 0.0
        load += daytime_plateau_kw * window

    return load
