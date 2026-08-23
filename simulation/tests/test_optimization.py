import warnings
import numpy as np
import pandas as pd
import pytest

from simulation.community import Community
from simulation.household_classes import make_household_config, build_community_configs
from simulation.baseline import scaled_class_mix
from simulation.loadshedding import zone_schedules
from simulation.barter import classify_surplus_deficit, rule_based_allocate, settle, check_settled_conservation
from simulation.optimization import optimized_allocate, _solve_step
from simulation.metrics import household_cost_with_voll

# Small, fast horizon for most tests - correctness doesn't need a full day.
DT_H = 0.5
N_STEPS = 20


def small_mixed_community(seed=1):
    """A community with a genuine market: prosumers and consumers, matching
    the rationale in household_classes.py/baseline.py."""
    configs = [make_household_config(n, c) for n, c in
               [("A", "pv_heavy"), ("B", "consumer_no_pv"), ("C", "consumer_small_pv")]]
    community = Community(configs)
    return community.simulate(N_STEPS, DT_H, pv_source="synthetic"), configs


def greedy_value_maximizing_oracle(deficit: np.ndarray, value: np.ndarray, deliverable: float) -> np.ndarray:
    """Independent reference solution for gamma=0: fill the highest-value
    households first until deliverable is exhausted. Deliberately not using
    scipy, so it's a genuine cross-check on _solve_step's gamma=0 behaviour."""
    received = np.zeros(len(deficit))
    remaining = deliverable
    order = np.argsort(-value)  # highest value first
    for i in order:
        take = min(deficit[i], remaining)
        received[i] = take
        remaining -= take
        if remaining <= 1e-12:
            break
    return received


def test_solve_step_gamma_zero_matches_greedy_oracle():
    """At gamma=0 the solver is a plain LP: maximise total value delivered.
    Two households (index 1, 3) are deliberately tied on value here, which
    makes the *split* between them non-unique (any combination summing to
    the same remainder is equally optimal) - so the correct invariant to
    check is total value delivered, not the exact per-household numbers."""
    deficit = np.array([2.0, 3.0, 1.0, 4.0])
    value = np.array([91.72, 4.14, 91.72, 4.14])
    deliverable = 5.0
    cumulative = np.zeros(4)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        received = _solve_step(deficit, value, deliverable, cumulative, gamma=0.0)
    oracle = greedy_value_maximizing_oracle(deficit, value, deliverable)

    assert received.sum() == pytest.approx(deliverable, abs=1e-4)
    assert np.dot(received, value) == pytest.approx(np.dot(oracle, value), abs=1e-3)
    # Both blackout (high-value) households must be maxed out - that part of
    # the optimum isn't degenerate, unlike the split between the two tied
    # low-value households.
    assert received[0] == pytest.approx(2.0, abs=1e-3)
    assert received[2] == pytest.approx(1.0, abs=1e-3)


def test_solve_step_high_gamma_saturates_fairness_not_degrades():
    """Regression test for the real bug found during development: SLSQP
    with a numerical gradient silently converged to a *worse* (higher
    variance) solution at large gamma than at moderate gamma, because
    nothing checked result.success. trust-constr with an analytic gradient
    must saturate at the fairest achievable split and stay there, never
    get worse, as gamma keeps increasing."""
    deficit = np.array([2.0, 3.0, 1.0, 4.0])
    value = np.array([91.72, 4.14, 91.72, 4.14])
    deliverable = 5.0
    cumulative = np.array([500.0, 0.0, 500.0, 0.0])  # two households already far ahead

    stds = []
    for gamma in [0.0, 1.0, 5.0, 20.0, 100.0, 500.0]:
        received = _solve_step(deficit, value, deliverable, cumulative, gamma)
        stds.append(np.std(cumulative + received * value))

    # Non-increasing as gamma grows (allowing tiny numerical slack), and the
    # high end must not regress above the moderate-gamma achievement.
    for earlier, later in zip(stds, stds[1:]):
        assert later <= earlier + 1e-6
    assert stds[-1] == pytest.approx(min(stds), abs=1e-4)


def test_solve_step_respects_bounds_and_total():
    deficit = np.array([2.0, 3.0, 1.0, 4.0])
    value = np.array([91.72, 4.14, 91.72, 4.14])
    deliverable = 5.0
    cumulative = np.zeros(4)
    for gamma in [0.0, 1.0, 50.0]:
        received = _solve_step(deficit, value, deliverable, cumulative, gamma)
        assert (received >= -1e-9).all()
        assert (received <= deficit + 1e-9).all()
        assert received.sum() == pytest.approx(deliverable, abs=1e-6)


def test_solve_step_handles_zero_deliverable_and_empty():
    assert _solve_step(np.array([1.0, 2.0]), np.array([1.0, 1.0]), 0.0, np.zeros(2), 1.0).sum() == 0.0
    assert len(_solve_step(np.array([]), np.array([]), 5.0, np.array([]), 1.0)) == 0


def test_optimized_allocate_output_shape_matches_rule_based():
    result, _ = small_mixed_community()
    classified = classify_surplus_deficit(result.per_household)
    rb = rule_based_allocate(classified)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        opt = optimized_allocate(result.per_household, classified, gamma=0.0, dt_h=DT_H)
    assert list(opt.columns) == list(rb.columns)
    assert opt.index.equals(rb.index)


def test_optimized_allocate_gamma_zero_matches_giving_side_pro_rata():
    """The giving side isn't optimised - it should reproduce
    rule_based_allocate()'s formula exactly regardless of gamma."""
    result, _ = small_mixed_community()
    classified = classify_surplus_deficit(result.per_household)
    rb = rule_based_allocate(classified)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        opt = optimized_allocate(result.per_household, classified, gamma=3.0, dt_h=DT_H)
    np.testing.assert_allclose(
        opt["p2p_given_kw"].to_numpy(), rb["p2p_given_kw"].to_numpy(), atol=1e-6
    )


def test_optimized_allocate_preserves_max_efficiency_volume():
    """Total delivered volume must match rule_based_allocate's regardless of
    gamma - gamma only redistributes who receives it, never sacrifices
    total cleared volume for fairness."""
    result, _ = small_mixed_community()
    classified = classify_surplus_deficit(result.per_household)
    rb_total = rule_based_allocate(classified)["p2p_received_kw"].sum()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for gamma in [0.0, 1.0, 10.0]:
            opt = optimized_allocate(result.per_household, classified, gamma=gamma, dt_h=DT_H)
            assert opt["p2p_received_kw"].sum() == pytest.approx(rb_total, abs=1e-3)


def test_settlement_conserves_energy_with_optimized_allocation():
    result, _ = small_mixed_community()
    classified = classify_surplus_deficit(result.per_household)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        opt = optimized_allocate(result.per_household, classified, gamma=2.0, dt_h=DT_H)
    settled = settle(result.per_household, opt)
    imbalance = check_settled_conservation(settled)
    assert imbalance.abs().max() < 1e-6


def test_invalid_transfer_efficiency_raises():
    result, _ = small_mixed_community()
    classified = classify_surplus_deficit(result.per_household)
    with pytest.raises(ValueError, match="transfer_efficiency"):
        optimized_allocate(result.per_household, classified, gamma=0.0, dt_h=DT_H,
                           transfer_efficiency=0.0)


def test_higher_gamma_reduces_net_benefit_variance_end_to_end():
    """The actual point of Phase 5: a bigger gamma should produce a more
    equal distribution of net benefit (savings vs. no-sharing) across the
    community, at a real efficiency cost. Uses a small outage scenario to
    keep runtime reasonable while still exercising VoLL-driven prioritisation."""
    n_steps, dt_h = 12, 0.5
    mix = scaled_class_mix(6)
    configs = build_community_configs(mix, seed=3, jitter=0.15)
    community = Community(configs)
    names = [c.name for c in configs]
    sch = zone_schedules(names, n_steps, dt_h, stage=4, n_zones=2)
    result = community.simulate(n_steps, dt_h, date="2024-06-15", pv_source="clearsky",
                                grid_schedule=sch)
    classified = classify_surplus_deficit(result.per_household)
    baseline_cost = {n: household_cost_with_voll(df, dt_h) for n, df in result.per_household.items()}

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        stds = []
        for gamma in [0.0, 50.0]:
            opt = optimized_allocate(result.per_household, classified, gamma=gamma, dt_h=dt_h)
            settled = settle(result.per_household, opt)
            actual_cost = {n: household_cost_with_voll(df, dt_h) for n, df in settled.items()}
            benefit = np.array([baseline_cost[n] - actual_cost[n] for n in names])
            stds.append(benefit.std())

    assert stds[1] <= stds[0], "higher gamma should not increase net-benefit inequality"
