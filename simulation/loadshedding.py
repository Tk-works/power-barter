"""
Grid availability / load-shedding schedule generator.

Simplified model of South African rotational load shedding: `stage` outage
sessions of `session_length_h` hours each, evenly spaced across the day,
optionally shifted by `zone_offset_h` so different suburbs/blocks can be on
offset schedules - real Eskom/municipal schedules stagger blocks exactly this
way, which is precisely what makes neighbour-to-neighbour sharing potentially
useful (your zone can be down while a neighbouring zone's isn't).

This is a stylised approximation, not a replica of any specific published
Eskom schedule (those are block-specific, rotate over a multi-day cycle, and
change whenever the stage changes) - calibrated against two publicly
reported reference points: Stage 4 is commonly reported as ~6 hours/day
(3 sessions of 2 hours), and Stage 6 as ~8-10 hours/day. STAGE_HOURS_PER_DAY
below uses a simple linear approximation (1.5h per stage) that lands on both:
stage 4 -> 6h, stage 6 -> 9h. Swapping in a real published schedule (e.g. via
the EskomSePush API) is a drop-in replacement for loadshedding_schedule()'s
output - a boolean array - without touching anything downstream, same
pattern as pv_model's clear-sky-vs-real-data split.

Note (for the report): as of the sources checked during development, Eskom's
own 2025/26 summer outlook projected no load shedding, and none had been
implemented since May 2025. That doesn't make this pointless to model - grid
stability in South Africa has been volatile year to year, and evaluating the
system's behaviour *under stress* is the point, not a claim that shedding is
currently happening.
"""

import numpy as np

HOURS_PER_STAGE = 1.5  # calibration: stage 4 -> 6h/day, stage 6 -> 9h/day


def stage_to_hours_per_day(stage: int) -> float:
    return max(0, stage) * HOURS_PER_STAGE


def loadshedding_schedule(n_steps: int, dt_h: float, stage: int = 0,
                           session_length_h: float = 2.0, zone_offset_h: float = 0.0) -> np.ndarray:
    """
    Boolean array, length n_steps: True = grid available, False = load
    shedding in effect. stage=0 (default) means the grid is always
    available - a clean toggle for baseline-vs-shedding comparisons. Repeats
    the same daily pattern across a multi-day horizon.
    """
    if stage <= 0:
        return np.ones(n_steps, dtype=bool)

    hours_per_day = stage_to_hours_per_day(stage)
    n_sessions = max(1, round(hours_per_day / session_length_h))
    session_gap_h = 24 / n_sessions

    hours = (np.arange(n_steps) * dt_h + zone_offset_h) % 24
    available = np.ones(n_steps, dtype=bool)
    for i in range(n_sessions):
        window_start = (i * session_gap_h) % 24
        window_end = window_start + session_length_h
        if window_end <= 24:
            in_window = (hours >= window_start) & (hours < window_end)
        else:
            wrapped_end = window_end - 24
            in_window = (hours >= window_start) | (hours < wrapped_end)
        available &= ~in_window
    return available


def zone_schedules(household_names, n_steps: int, dt_h: float, stage: int,
                    n_zones: int = 2, session_length_h: float = 2.0) -> dict:
    """
    Assign households round-robin to n_zones, each with an evenly-spaced
    offset (so zones don't overlap where possible), and return a
    {household_name: schedule} dict ready to pass to Community.simulate's
    grid_schedule argument.

    Caveat: the offset (24 / n_zones) can coincide with the outage pattern's
    own repetition period (24 / n_sessions) for some stage/n_zones
    combinations, in which case two "different" zones end up with identical
    schedules despite the offset (e.g. stage=2 with n_zones=2: both the zone
    offset and the session gap are 12h). Pick n_zones/stage combinations
    where 24/n_zones isn't a multiple of the session gap if distinct zones
    matter for what you're demonstrating.
    """
    schedules = {}
    for i, name in enumerate(household_names):
        zone = i % n_zones
        offset_h = zone * (24 / n_zones)
        schedules[name] = loadshedding_schedule(
            n_steps, dt_h, stage=stage, session_length_h=session_length_h, zone_offset_h=offset_h
        )
    return schedules
