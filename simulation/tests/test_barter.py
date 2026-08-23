import numpy as np
import pandas as pd
import pytest

from simulation.community import Community
from simulation.household_classes import make_household_config
from simulation.barter import (
    classify_surplus_deficit, step_totals, rule_based_allocate,
    settle, check_settled_conservation, transfer_loss_kw,
    points_ledger, final_points_balance,
)


def small_community_result(n_steps=20, dt_h=0.5):
    cfg1 = make_household_config("A", "pv_heavy")       # likely surplus
    cfg2 = make_household_config("B", "high_energy")     # likely deficit
    community = Community([cfg1, cfg2])
    return community.simulate(n_steps, dt_h, pv_source="synthetic"), n_steps


def test_classify_has_expected_shape_and_columns():
    result, n_steps = small_community_result()
    classified = classify_surplus_deficit(result.per_household)
    assert list(classified.columns) == ["surplus_kw", "deficit_kw"]
    assert len(classified) == n_steps * 2  # 2 households x n_steps
    assert set(classified.index.get_level_values("household")) == {"A", "B"}


def test_never_simultaneously_surplus_and_deficit():
    result, _ = small_community_result()
    classified = classify_surplus_deficit(result.per_household)
    both_nonzero = (classified["surplus_kw"] > 1e-9) & (classified["deficit_kw"] > 1e-9)
    assert not both_nonzero.any()


def test_classify_matches_source_columns_exactly():
    result, _ = small_community_result()
    classified = classify_surplus_deficit(result.per_household)
    for name, df in result.per_household.items():
        sub = classified.xs(name, level="household")
        assert (sub["surplus_kw"].to_numpy() == pytest.approx(df["p_grid_export"].to_numpy()))
        assert (sub["deficit_kw"].to_numpy() == pytest.approx(df["p_grid_import"].to_numpy()))


def test_step_totals_sums_across_households():
    result, n_steps = small_community_result()
    classified = classify_surplus_deficit(result.per_household)
    totals = step_totals(classified)
    assert len(totals) == n_steps
    step0_expected_surplus = sum(df["p_grid_export"].iloc[0] for df in result.per_household.values())
    assert totals["surplus_kw"].iloc[0] == pytest.approx(step0_expected_surplus)


def test_classify_picks_up_curtailment_and_unmet_during_outage():
    """The critical case: when the grid is down, surplus/deficit show up as
    curtailment/unmet instead of export/import - classify_surplus_deficit
    must still see them, or the barter engine would go blind exactly when
    sharing matters most (see loadshedding.py)."""
    n_steps, dt_h = 20, 0.5
    cfg_surplus = make_household_config("PV", "pv_heavy")
    cfg_deficit = make_household_config("HE", "high_energy")
    community = Community([cfg_surplus, cfg_deficit])

    grid_down = np.zeros(n_steps, dtype=bool)
    result = community.simulate(n_steps, dt_h, pv_source="synthetic", grid_schedule=grid_down)

    # Confirm the setup: grid columns are all zero (that's the whole point of the outage).
    for df in result.per_household.values():
        assert (df["p_grid_import"] == 0).all()
        assert (df["p_grid_export"] == 0).all()

    classified = classify_surplus_deficit(result.per_household)
    totals = step_totals(classified)
    # Despite zero grid activity, real surplus/deficit should still be visible
    # via curtailment/unmet - otherwise there'd be nothing here to barter.
    assert totals["surplus_kw"].sum() > 0
    assert totals["deficit_kw"].sum() > 0


def make_classified(rows):
    """rows: {step: {household: (surplus_kw, deficit_kw)}} -> classified-shaped df."""
    records = []
    for step, households in rows.items():
        for name, (surplus, deficit) in households.items():
            records.append((step, name, surplus, deficit))
    df = pd.DataFrame(records, columns=["step", "household", "surplus_kw", "deficit_kw"])
    return df.set_index(["step", "household"]).sort_index()


def test_full_coverage_all_deficit_met():
    # One step, surplus (10) exceeds total deficit (3 + 2 = 5). Lossless, so
    # this isolates the allocation ratios from the transfer-loss maths.
    classified = make_classified({0: {"A": (10.0, 0.0), "B": (0.0, 3.0), "C": (0.0, 2.0)}})
    result = rule_based_allocate(classified, transfer_efficiency=1.0)
    assert result.loc[(0, "B"), "p2p_received_kw"] == pytest.approx(3.0)
    assert result.loc[(0, "C"), "p2p_received_kw"] == pytest.approx(2.0)
    # Surplus household A only gives away what was actually needed (5 of its 10).
    assert result.loc[(0, "A"), "p2p_given_kw"] == pytest.approx(5.0)


def test_partial_coverage_scales_pro_rata():
    # Genuine shortfall: surplus 2, deficit 3 + 1 = 4. Lossless.
    classified = make_classified({0: {"A": (2.0, 0.0), "B": (0.0, 3.0), "C": (0.0, 1.0)}})
    result = rule_based_allocate(classified, transfer_efficiency=1.0)
    # B has 3/4 of total deficit, C has 1/4 - cleared = 2, split pro-rata.
    assert result.loc[(0, "B"), "p2p_received_kw"] == pytest.approx(1.5)
    assert result.loc[(0, "C"), "p2p_received_kw"] == pytest.approx(0.5)
    assert result.loc[(0, "A"), "p2p_given_kw"] == pytest.approx(2.0)


def test_full_coverage_givers_absorb_transfer_losses():
    """Under full coverage the receivers still get exactly their deficit -
    the givers supply extra to cover what's lost in transit."""
    classified = make_classified({0: {"A": (10.0, 0.0), "B": (0.0, 3.0), "C": (0.0, 2.0)}})
    result = rule_based_allocate(classified, transfer_efficiency=0.5)
    assert result.loc[(0, "B"), "p2p_received_kw"] == pytest.approx(3.0)
    assert result.loc[(0, "C"), "p2p_received_kw"] == pytest.approx(2.0)
    # 5 kW must arrive, at 50% efficiency, so 10 kW has to be supplied.
    assert result.loc[(0, "A"), "p2p_given_kw"] == pytest.approx(10.0)


def test_shortfall_receivers_bear_transfer_losses():
    """Under shortfall the givers are already giving everything, so the
    losses come out of what arrives."""
    classified = make_classified({0: {"A": (2.0, 0.0), "B": (0.0, 3.0), "C": (0.0, 1.0)}})
    result = rule_based_allocate(classified, transfer_efficiency=0.5)
    assert result.loc[(0, "A"), "p2p_given_kw"] == pytest.approx(2.0)  # everything
    # Only 1.0 kW arrives, split 3:1 by deficit share.
    assert result.loc[(0, "B"), "p2p_received_kw"] == pytest.approx(0.75)
    assert result.loc[(0, "C"), "p2p_received_kw"] == pytest.approx(0.25)


def test_efficiency_shifts_the_regime_boundary():
    """Surplus 5, deficit 4.5: full coverage when lossless, but a shortfall
    once only 80% of it arrives."""
    classified = make_classified({0: {"A": (5.0, 0.0), "B": (0.0, 4.5)}})
    lossless = rule_based_allocate(classified, transfer_efficiency=1.0)
    assert lossless.loc[(0, "B"), "p2p_received_kw"] == pytest.approx(4.5)
    assert lossless.loc[(0, "A"), "p2p_given_kw"] == pytest.approx(4.5)

    lossy = rule_based_allocate(classified, transfer_efficiency=0.8)
    assert lossy.loc[(0, "A"), "p2p_given_kw"] == pytest.approx(5.0)   # all of it
    assert lossy.loc[(0, "B"), "p2p_received_kw"] == pytest.approx(4.0)  # 0.8 * 5


@pytest.mark.parametrize("eta", [0.0, -0.1, 1.5])
def test_invalid_transfer_efficiency_raises(eta):
    classified = make_classified({0: {"A": (1.0, 0.0), "B": (0.0, 1.0)}})
    with pytest.raises(ValueError, match="transfer_efficiency"):
        rule_based_allocate(classified, transfer_efficiency=eta)


def mixed_community_result(n_steps=48, dt_h=0.5):
    """A community that actually has a market: prosumers *and* consumers."""
    configs = [make_household_config(n, c) for n, c in
               [("A", "pv_heavy"), ("B", "battery_heavy"), ("C", "daytime_worker"),
                ("D", "consumer_no_pv"), ("E", "consumer_small_pv")]]
    community = Community(configs)
    return community.simulate(n_steps, dt_h, pv_source="synthetic"), n_steps


def test_conservation_invariant_across_random_community():
    result, _ = mixed_community_result()
    classified = classify_surplus_deficit(result.per_household)
    allocated = rule_based_allocate(classified, transfer_efficiency=1.0)
    totals = step_totals(classified)
    cleared = np.minimum(totals["surplus_kw"], totals["deficit_kw"])
    assert cleared.sum() > 0  # guard: a degenerate community would pass vacuously
    given_per_step = allocated["p2p_given_kw"].groupby(level="step").sum()
    received_per_step = allocated["p2p_received_kw"].groupby(level="step").sum()
    np.testing.assert_allclose(given_per_step.to_numpy(), cleared.to_numpy(), atol=1e-9)
    np.testing.assert_allclose(received_per_step.to_numpy(), cleared.to_numpy(), atol=1e-9)


def test_never_allocates_more_than_own_deficit_or_surplus():
    result, _ = small_community_result(n_steps=48, dt_h=0.5)
    classified = classify_surplus_deficit(result.per_household)
    allocated = rule_based_allocate(classified)
    assert (allocated["p2p_received_kw"] <= classified["deficit_kw"] + 1e-9).all()
    assert (allocated["p2p_given_kw"] <= classified["surplus_kw"] + 1e-9).all()


def test_priority_weight_shifts_share_under_shortfall():
    # Shortfall: surplus 2, equal deficits of 2 each for B and C.
    classified = make_classified({0: {"A": (2.0, 0.0), "B": (0.0, 2.0), "C": (0.0, 2.0)}})
    plain = rule_based_allocate(classified, transfer_efficiency=1.0)
    assert plain.loc[(0, "B"), "p2p_received_kw"] == pytest.approx(1.0)
    assert plain.loc[(0, "C"), "p2p_received_kw"] == pytest.approx(1.0)

    weighted = rule_based_allocate(classified, priority_weights={"B": 3.0}, transfer_efficiency=1.0)
    # B now claims a larger share of the same cleared(t) = 2.0 total.
    assert weighted.loc[(0, "B"), "p2p_received_kw"] > weighted.loc[(0, "C"), "p2p_received_kw"]
    total = weighted.loc[(0, "B"), "p2p_received_kw"] + weighted.loc[(0, "C"), "p2p_received_kw"]
    assert total == pytest.approx(2.0)


def test_priority_weight_no_effect_when_surplus_fully_covers_deficit():
    # Full coverage: surplus 10 covers deficit 2 + 2 easily - weight can't matter.
    classified = make_classified({0: {"A": (10.0, 0.0), "B": (0.0, 2.0), "C": (0.0, 2.0)}})
    weighted = rule_based_allocate(classified, priority_weights={"B": 5.0})
    assert weighted.loc[(0, "B"), "p2p_received_kw"] == pytest.approx(2.0)
    assert weighted.loc[(0, "C"), "p2p_received_kw"] == pytest.approx(2.0)


def test_default_weight_matches_unweighted_pro_rata():
    classified = make_classified({0: {"A": (2.0, 0.0), "B": (0.0, 3.0), "C": (0.0, 1.0)}})
    default = rule_based_allocate(classified)
    explicit = rule_based_allocate(classified, priority_weights={"B": 1.0, "C": 1.0})
    pd.testing.assert_frame_equal(default, explicit)


def test_priority_weight_wrong_length_raises():
    classified = make_classified({
        0: {"A": (2.0, 0.0), "B": (0.0, 1.0)},
        1: {"A": (2.0, 0.0), "B": (0.0, 1.0)},
    })
    with pytest.raises(ValueError, match="expected 2"):
        rule_based_allocate(classified, priority_weights={"B": [1.0, 2.0, 3.0]})


def test_rule_based_allocate_during_outage():
    """Sharing should still clear when the grid is down all day. Note the mix:
    a prosumer *and* a pure consumer. A community of prosumers only has
    nothing to trade at any timestep - with a battery-first control policy
    a household with its own PV is never in deficit while the sun is up,
    and at night nobody has surplus. See the note on `consumer_no_pv` in
    household_classes.py."""
    n_steps, dt_h = 48, 0.5
    cfg_surplus = make_household_config("PV", "pv_heavy")
    cfg_deficit = make_household_config("C", "consumer_no_pv")
    community = Community([cfg_surplus, cfg_deficit])

    grid_down = np.zeros(n_steps, dtype=bool)
    result = community.simulate(n_steps, dt_h, pv_source="synthetic", grid_schedule=grid_down)

    classified = classify_surplus_deficit(result.per_household)
    allocated = rule_based_allocate(classified)
    # Some genuine peer-to-peer clearing should happen despite the grid being
    # down the whole time - this is the whole point of the outage-aware fix.
    assert allocated["p2p_given_kw"].sum() > 0
    assert allocated["p2p_received_kw"].sum() > 0


def test_community_of_prosumers_only_has_nothing_to_trade():
    """Regression guard for the Phase 4.2 finding: this is the *expected*
    degenerate case, not a bug in the allocation rule. If this ever starts
    trading, the household control policy has changed and the class-mix
    rationale in household_classes.py needs revisiting."""
    n_steps, dt_h = 48, 0.5
    configs = [make_household_config(n, c) for n, c in
               [("A", "pv_heavy"), ("B", "battery_heavy"), ("C", "daytime_worker")]]
    community = Community(configs)
    result = community.simulate(n_steps, dt_h, pv_source="synthetic")
    classified = classify_surplus_deficit(result.per_household)
    totals = step_totals(classified)
    cleared = np.minimum(totals["surplus_kw"], totals["deficit_kw"])
    assert cleared.sum() == pytest.approx(0.0)


def test_mixed_prosumer_consumer_community_trades():
    """The counterpart to the test above: add pure consumers and a real
    market appears."""
    n_steps, dt_h = 48, 0.5
    configs = [make_household_config(n, c) for n, c in
               [("A", "pv_heavy"), ("B", "battery_heavy"), ("C", "daytime_worker"),
                ("D", "consumer_no_pv"), ("E", "consumer_small_pv")]]
    community = Community(configs)
    result = community.simulate(n_steps, dt_h, pv_source="synthetic")
    classified = classify_surplus_deficit(result.per_household)
    allocated = rule_based_allocate(classified, transfer_efficiency=1.0)
    assert allocated["p2p_given_kw"].sum() > 0
    # And the pool invariant still holds across a realistic community.
    given = allocated["p2p_given_kw"].groupby(level="step").sum()
    received = allocated["p2p_received_kw"].groupby(level="step").sum()
    np.testing.assert_allclose(given.to_numpy(), received.to_numpy(), atol=1e-9)


# --- Sub-component 3: settlement execution ------------------------------


def settled_mixed_community(eta=1.0, grid_schedule=None, n_steps=48, dt_h=0.5):
    configs = [make_household_config(n, c) for n, c in
               [("A", "pv_heavy"), ("B", "battery_heavy"), ("C", "daytime_worker"),
                ("D", "consumer_no_pv"), ("E", "consumer_small_pv")]]
    community = Community(configs)
    result = community.simulate(n_steps, dt_h, pv_source="synthetic",
                                grid_schedule=grid_schedule)
    classified = classify_surplus_deficit(result.per_household)
    allocated = rule_based_allocate(classified, transfer_efficiency=eta)
    return settle(result.per_household, allocated), result, allocated


def test_settlement_preserves_energy_balance():
    settled, _, _ = settled_mixed_community(eta=1.0)
    imbalance = check_settled_conservation(settled)
    assert imbalance.abs().max() < 1e-9


def test_settlement_preserves_energy_balance_with_losses():
    settled, _, _ = settled_mixed_community(eta=0.9)
    imbalance = check_settled_conservation(settled)
    assert imbalance.abs().max() < 1e-9


def test_settlement_reduces_grid_import_and_export():
    settled, raw, allocated = settled_mixed_community(eta=1.0)
    total_import_before = sum(df["p_grid_import"].sum() for df in raw.per_household.values())
    total_import_after = sum(df["p_grid_import"].sum() for df in settled.values())
    total_export_before = sum(df["p_grid_export"].sum() for df in raw.per_household.values())
    total_export_after = sum(df["p_grid_export"].sum() for df in settled.values())
    assert total_import_after < total_import_before
    assert total_export_after < total_export_before


def test_settlement_never_produces_negative_flows():
    settled, _, _ = settled_mixed_community(eta=0.95)
    for df in settled.values():
        for col in ("p_grid_import", "p_grid_export", "p_unmet", "p_pv_curtailed"):
            assert (df[col] >= -1e-12).all(), f"{col} went negative"


def test_transfer_loss_is_zero_when_lossless():
    settled, _, _ = settled_mixed_community(eta=1.0)
    assert transfer_loss_kw(settled).abs().max() < 1e-9


def test_transfer_loss_matches_efficiency():
    eta = 0.9
    settled, _, _ = settled_mixed_community(eta=eta)
    given = sum(df["p2p_given_kw"].sum() for df in settled.values())
    loss = transfer_loss_kw(settled).sum()
    assert given > 0
    assert loss == pytest.approx((1 - eta) * given)


def test_settlement_during_outage_reduces_unmet_and_curtailment():
    """The load-shedding case: with the grid down there is no import or
    export to adjust, so settlement has to act on unmet demand and
    curtailed PV instead."""
    n_steps, dt_h = 48, 0.5
    grid_down = np.zeros(n_steps, dtype=bool)
    settled, raw, _ = settled_mixed_community(eta=1.0, grid_schedule=grid_down)

    unmet_before = sum(df["p_unmet"].sum() for df in raw.per_household.values())
    unmet_after = sum(df["p_unmet"].sum() for df in settled.values())
    curtailed_before = sum(df["p_pv_curtailed"].sum() for df in raw.per_household.values())
    curtailed_after = sum(df["p_pv_curtailed"].sum() for df in settled.values())

    assert unmet_after < unmet_before, "sharing should cover some unmet demand during an outage"
    assert curtailed_after < curtailed_before, "sharing should put curtailed PV to use"
    # Grid columns stay untouched at zero - nothing to adjust there.
    for df in settled.values():
        assert (df["p_grid_import"] == 0).all()
        assert (df["p_grid_export"] == 0).all()
    assert check_settled_conservation(settled).abs().max() < 1e-9


def test_settlement_is_a_copy_not_a_mutation():
    """settle() must not modify the caller's simulation output in place -
    the Phase 3 baseline comparison depends on the unsettled run staying
    intact."""
    _, raw, allocated = settled_mixed_community(eta=1.0)
    before = {name: df.copy() for name, df in raw.per_household.items()}
    settle(raw.per_household, allocated)
    for name, df in raw.per_household.items():
        pd.testing.assert_frame_equal(df, before[name])


# --- Sub-component 4: points ledger --------------------------------------


def test_ledger_zero_sum_when_lossless():
    settled, _, _ = settled_mixed_community(eta=1.0)
    ledger = points_ledger(settled, dt_h=0.5)
    per_step_total = ledger["points_delta"].groupby(level="step").sum()
    np.testing.assert_allclose(per_step_total.to_numpy(), 0.0, atol=1e-9)


def test_ledger_drifts_positive_with_transfer_losses():
    eta = 0.9
    settled, _, _ = settled_mixed_community(eta=eta)
    ledger = points_ledger(settled, dt_h=0.5)
    total_final_balance = final_points_balance(ledger).sum()
    given = sum(df["p2p_given_kw"].sum() for df in settled.values()) * 0.5
    received = sum(df["p2p_received_kw"].sum() for df in settled.values()) * 0.5
    assert total_final_balance == pytest.approx(given - received)
    assert total_final_balance > 0


def test_ledger_balance_is_running_sum_of_deltas():
    settled, _, _ = settled_mixed_community(eta=0.95)
    ledger = points_ledger(settled, dt_h=0.5)
    for name in settled:
        sub = ledger.xs(name, level="household")
        np.testing.assert_allclose(
            sub["points_balance"].to_numpy(), sub["points_delta"].cumsum().to_numpy()
        )


def test_ledger_pure_giver_ends_positive_pure_receiver_ends_negative():
    # A gives everything, never receives; B only ever receives.
    settled = {
        "A": pd.DataFrame({
            "p2p_given_kw": [2.0, 2.0, 2.0], "p2p_received_kw": [0.0, 0.0, 0.0],
        }),
        "B": pd.DataFrame({
            "p2p_given_kw": [0.0, 0.0, 0.0], "p2p_received_kw": [1.5, 1.5, 1.5],
        }),
    }
    ledger = points_ledger(settled, dt_h=1.0)
    final = final_points_balance(ledger)
    assert final["A"] > 0
    assert final["B"] < 0


def test_points_scale_linearly_with_k():
    settled, _, _ = settled_mixed_community(eta=1.0)
    ledger_1x = points_ledger(settled, dt_h=0.5, k=1.0)
    ledger_3x = points_ledger(settled, dt_h=0.5, k=3.0)
    np.testing.assert_allclose(
        ledger_3x["points_balance"].to_numpy(), 3.0 * ledger_1x["points_balance"].to_numpy()
    )


def test_default_k_is_one_point_per_kwh():
    settled = {"A": pd.DataFrame({"p2p_given_kw": [2.0], "p2p_received_kw": [0.0]})}
    ledger = points_ledger(settled, dt_h=0.5)
    # 2 kW for 0.5 h = 1 kWh given -> 1 point at the default rate.
    assert ledger.loc[(0, "A"), "points_delta"] == pytest.approx(1.0)


def test_final_points_balance_reads_last_step():
    settled, _, _ = settled_mixed_community(eta=1.0, n_steps=10)
    ledger = points_ledger(settled, dt_h=0.5)
    final = final_points_balance(ledger)
    assert set(final.index) == set(settled.keys())
    for name in settled:
        expected = ledger.xs(name, level="household")["points_balance"].iloc[-1]
        assert final[name] == pytest.approx(expected)
