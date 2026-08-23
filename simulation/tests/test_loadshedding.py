import numpy as np
import pytest

from simulation.loadshedding import loadshedding_schedule, zone_schedules, stage_to_hours_per_day

DT_H = 5 / 60
N_STEPS = int(24 / DT_H)


def test_stage_zero_is_always_available():
    sched = loadshedding_schedule(N_STEPS, DT_H, stage=0)
    assert sched.all()


def test_stage_four_gives_roughly_six_hours_outage_per_day():
    sched = loadshedding_schedule(N_STEPS, DT_H, stage=4)
    outage_hours = (~sched).sum() * DT_H
    assert outage_hours == pytest.approx(6.0, abs=DT_H)


def test_stage_to_hours_per_day_calibration():
    assert stage_to_hours_per_day(4) == pytest.approx(6.0)
    assert stage_to_hours_per_day(6) == pytest.approx(9.0)
    assert stage_to_hours_per_day(0) == 0.0


def test_zone_offset_shifts_the_outage_window():
    sched_a = loadshedding_schedule(N_STEPS, DT_H, stage=1, session_length_h=2.0, zone_offset_h=0.0)
    sched_b = loadshedding_schedule(N_STEPS, DT_H, stage=1, session_length_h=2.0, zone_offset_h=12.0)
    # Same total outage, but not the same hours - the two schedules should differ.
    assert (~sched_a).sum() == (~sched_b).sum()
    assert not np.array_equal(sched_a, sched_b)
    # With a 12h offset and only a 2h session, the two outage windows shouldn't overlap at all.
    assert not (~sched_a & ~sched_b).any()


def test_wraparound_past_midnight_handled():
    # A session starting late enough to cross midnight shouldn't crash or lose hours.
    sched = loadshedding_schedule(N_STEPS, DT_H, stage=1, session_length_h=3.0, zone_offset_h=23.0)
    outage_hours = (~sched).sum() * DT_H
    assert outage_hours == pytest.approx(3.0, abs=DT_H)


def test_zone_schedules_round_robins_households():
    names = ["H1", "H2", "H3", "H4"]
    # stage=4 -> 3 sessions/day (8h gap), which doesn't line up with the 12h
    # zone offset used for n_zones=2 - stage=2 would give 2 sessions/day (12h
    # gap), exactly matching the offset, making zone 1 accidentally identical
    # to zone 0. See the caveat in zone_schedules().
    schedules = zone_schedules(names, N_STEPS, DT_H, stage=4, n_zones=2)
    assert set(schedules.keys()) == set(names)
    # H1/H3 share zone 0, H2/H4 share zone 1 - identical schedules within a zone.
    np.testing.assert_array_equal(schedules["H1"], schedules["H3"])
    np.testing.assert_array_equal(schedules["H2"], schedules["H4"])
    # Different zones should differ from each other.
    assert not np.array_equal(schedules["H1"], schedules["H2"])
