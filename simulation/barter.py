"""
Phase 4 — rule-based barter engine (PROJECT_STRUCTURE.md section 4.3, item 2).

Literature grounding: Sousa et al. (2019, Renewable and Sustainable Energy
Reviews) split community energy markets into "pooled" (community-based) and
full peer-to-peer (bilateral) designs. What's built here is the pooled kind -
each household still covers its own load from its own PV/battery first
(exactly the Phase 1-3 behaviour, completely unchanged), and only the
*residual* surplus or deficit enters a shared pool that gets redistributed by
a fixed proportional rule rather than price discovery. This mirrors the
static/dynamic "allocation key" concept used for real renewable-energy-
community billing (see the review at arxiv:2009.05411), and it's the standard
simple baseline that more sophisticated P2P mechanisms get benchmarked
against in the literature - e.g. the supply-demand-ratio dynamic pricing in
Long et al. (2017 IEEE PES General Meeting; 2018, Applied Energy), and the
double-auction market design in Mengelkamp et al. (2018, Applied Energy,
"Designing microgrid energy markets: A case study: The Brooklyn Microgrid").
Bilateral price-based trading is left as a lit-review discussion point /
future extension - the rule-based tier is deliberately kept simple so the
real sophistication lives in Phase 5's optimisation engine instead.

Built incrementally, sub-component by sub-component:
  1. Surplus/deficit classification  <- done
  2. Allocation rule (proportional sharing)  <- done
  3. Settlement execution (corrected grid import/export)  <- done
  4. Points ledger  <- this file, so far
  5. Comparison sweep vs. the Phase 3 baseline

Sub-component 2 is a *pooled, dynamic, symmetric pro-rata* allocation rule.
The dynamic pro-rata key on the deficit side - each participant's share of
a shared pool proportional to its own metered need at that timestep - is
lifted directly from how real European renewable energy communities settle
shared production (see Chatel et al. 2026, Renewable and Sustainable Energy
Reviews 239:117139, section 2.5 "RB energy sharing"; also arxiv:2009.05411).
That literature models one shared producer and many consumers. Our system
has many simultaneous producers (any household in surplus) and many
simultaneous consumers (any household in deficit) at once, so the same key
is applied *symmetrically* on both sides - this symmetric two-sided
extension is our own adaptation, not lifted from a single source.

Known limitation, inherited from the mechanism itself (Chatel et al.
section 2.5.3): plain proportional rules are not welfare-optimal and can
concentrate benefit on households with favourable load/generation timing
or larger capacity (section 2.5.5) - this is exactly why Phase 5's
optimisation engine exists as a separate, later tier, not a replacement.
`rule_based_allocate()` below stays a fixed, transparent baseline rule.

Flagged for later (deliberately NOT built into rule_based_allocate() now,
to keep this sub-component's baseline literature-faithful and simple -
revisit in sub-component 5's comparison sweep, or Phase 5, as a named
"fairness-adjusted" variant if time allows):
  - Minimum-service floor before pro-rata (two-stage max-min fairness)
  - History-aware weighting (boost households with high cumulative unmet
    demand so the same households don't lose out every time)
  - A per-household share cap on the pool
The `priority_weights` hook on `rule_based_allocate()` is the one fairness
lever that *is* built in now - it lets a household declare elevated need
for a specific window (e.g. "I have a party Tuesday evening") without
requiring a full bidding/auction mechanism a la Zhang et al. (2018, Applied
Energy, the "Elecbay" paper) - that's genuine strategic bidding solved via
Nash equilibrium, out of scope for a rule-based tier.
"""

import numpy as np
import pandas as pd

from simulation.community import CommunityResult, AGGREGATE_COLUMNS

# Round-trip efficiency of moving energy from one household to another over
# the local DC link: bidirectional DC-DC converter efficiency (real COTS
# units sit around 92-96%) plus cable losses. Sharing is not free, and this
# is what makes that concrete. Set to 1.0 for lossless energy accounting,
# which is what the allocation-key literature implicitly assumes (those are
# billing mechanisms, not power-flow models).
DEFAULT_TRANSFER_EFFICIENCY = 0.95


def classify_surplus_deficit(per_household: dict) -> pd.DataFrame:
    """
    Sub-component 1: split each household's already-simulated *independent*
    outcome into what it has available to share with neighbours (surplus_kw)
    vs. what it needs covered (deficit_kw).

    surplus_kw = p_grid_export + p_pv_curtailed + battery_shareable_kw
    deficit_kw = p_grid_import + p_unmet

    Curtailed PV and unmet demand are included deliberately, not just grid
    import/export: those are exactly what happens when the grid is down (see
    loadshedding.py). A household with curtailed PV during an outage still
    has real spare power a neighbour could use even though the grid can't
    take it - if this only looked at p_grid_export/p_grid_import, the barter
    engine would go blind at precisely the moment sharing matters most. Under
    the Phase 1 control policy a household is never simultaneously in
    surplus and deficit in the same step, so p_grid_export/p_pv_curtailed and
    p_grid_import/p_unmet are never both nonzero.

    battery_shareable_kw (see households.py) is a genuinely separate source,
    not just more of the same: it's energy a household is choosing to lend
    from its own battery, above its own reserve, capped at a third of
    current charge - not an involuntary surplus like curtailed PV. It's
    additive here because nothing about *classifying* surplus needs to
    distinguish the two sources; settle() is what has to tell them apart,
    since drawing on a battery has a different bookkeeping consequence
    (increases p_batt_discharge) than drawing on curtailed PV (reduces
    p_pv_curtailed) - see settle()'s docstring.

    Returns a long-format DataFrame indexed by (step, household) with
    columns surplus_kw, deficit_kw - the input to the allocation rule
    (sub-component 2).
    """
    frames = []
    for name, df in per_household.items():
        surplus = df["p_grid_export"] + df.get("p_pv_curtailed", 0) + df.get("battery_shareable_kw", 0)
        deficit = df["p_grid_import"] + df.get("p_unmet", 0)
        frames.append(pd.DataFrame({
            "household": name,
            "surplus_kw": surplus.to_numpy() if hasattr(surplus, "to_numpy") else surplus,
            "deficit_kw": deficit.to_numpy() if hasattr(deficit, "to_numpy") else deficit,
        }, index=df.index))
    long = pd.concat(frames)
    long.index.name = "step"
    return long.reset_index().set_index(["step", "household"]).sort_index()


def step_totals(classified: pd.DataFrame) -> pd.DataFrame:
    """Total community-wide surplus and deficit available at each timestep."""
    return classified.groupby(level="step")[["surplus_kw", "deficit_kw"]].sum()


def _safe_ratio(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    """numerator / denominator, defined as 0 wherever denominator is 0."""
    denom = denominator.replace(0, np.nan)
    return (numerator / denom).fillna(0.0)


def rule_based_allocate(classified: pd.DataFrame, priority_weights: dict | None = None,
                         transfer_efficiency: float = DEFAULT_TRANSFER_EFFICIENCY) -> pd.DataFrame:
    """
    Sub-component 2: pooled, dynamic, symmetric pro-rata allocation.

    At each timestep t, let S(t) = total surplus, D(t) = total deficit, and
    eta = transfer_efficiency. Energy is lost in transit, so what receivers
    can actually be given is capped by what survives the transfer:

        deliverable(t) = min(eta * S(t), D(t))     # what arrives
        drawn(t)       = deliverable(t) / eta      # what givers supply

        given_i(t)    = surplus_i(t) / S(t) * drawn(t)
        received_i(t) = w_i(t) * deficit_i(t) / W(t) * deliverable(t)

    where W(t) = sum_j w_j(t) * deficit_j(t), and w_i(t) is an optional
    priority weight (default 1 for everyone, every step - plain pro-rata is
    the w=1 special case, not a different code path). At eta = 1 this
    reduces exactly to lossless min(S, D) clearing.

    priority_weights: optional {household: weight} dict. weight can be a
    scalar (applied to every step for that household) or an array-like with
    one entry per step (to declare elevated need for specific windows).

    Two regimes, handled explicitly rather than as one blended formula -
    this matters for what weight is allowed to affect:

      Full coverage (eta * S(t) >= D(t)): enough surplus reaches everyone,
      so every deficit household simply receives its own full deficit - no
      rationing decision exists, so priority weight has (correctly) no
      effect here. Surplus households each contribute their pro-rata share
      of D(t)/eta - slightly more than the raw deficit, because the givers
      collectively cover the transfer losses too.

      Shortfall (eta * S(t) < D(t)): every surplus household gives
      everything it has (fully absorbed), and the scarce eta * S(t) that
      arrives is rationed across deficit households by weighted pro-rata
      share - this is the only regime where priority weight actually
      matters, which is the correct behaviour: you can't "prioritise" your
      way to more than is physically available. received_i(t) is
      defensively clipped to deficit_i(t) in this branch, since an extreme
      weight ratio could otherwise push a small-deficit, high-weight
      household above its own need; a proper water-filling redistribution
      of the resulting leftover is one of the flagged extensions in this
      module's docstring, not built in here.

    Returns a DataFrame shaped like `classified`, columns p2p_given_kw,
    p2p_received_kw. Invariant (tested): eta * sum_i(given_i(t)) ==
    sum_i(received_i(t)) at every t, except in the rare weight-clipping
    edge case above. The shortfall, (1 - eta) * sum_i(given_i(t)), is
    energy genuinely lost in conversion/transmission - it is not
    bookkeeping slack, and it is what makes sharing physically costly.
    """
    df = classified
    weight = pd.Series(1.0, index=df.index, name="weight")
    if priority_weights:
        for name, w in priority_weights.items():
            idx = df.xs(name, level="household", drop_level=False).index
            if np.isscalar(w):
                weight.loc[idx] = float(w)
            else:
                w_arr = np.asarray(w, dtype=float)
                if len(w_arr) != len(idx):
                    raise ValueError(
                        f"priority_weights[{name!r}] has length {len(w_arr)}, "
                        f"expected {len(idx)} (one entry per simulated step)"
                    )
                weight.loc[idx] = w_arr

    surplus = df["surplus_kw"]
    deficit = df["deficit_kw"]
    weighted_deficit = weight * deficit

    by_step = df.groupby(level="step")
    total_surplus = by_step["surplus_kw"].transform("sum")
    total_deficit = by_step["deficit_kw"].transform("sum")
    total_weighted_deficit = weighted_deficit.groupby(level="step").transform("sum")

    eta = float(transfer_efficiency)
    if not 0 < eta <= 1:
        raise ValueError(f"transfer_efficiency must be in (0, 1], got {eta}")

    full_coverage = (eta * total_surplus) >= total_deficit

    # Full-coverage regime: everyone gets their own deficit exactly; surplus
    # households each contribute their pro-rata share of D/eta - the extra
    # 1/eta is the transfer loss the givers collectively absorb.
    given_full = _safe_ratio(surplus, total_surplus) * (total_deficit / eta)
    received_full = deficit

    # Shortfall regime: every surplus household gives everything; the
    # eta * total_surplus that actually arrives is rationed across deficit
    # households by weighted share.
    given_short = surplus
    raw_received_short = _safe_ratio(weighted_deficit, total_weighted_deficit) * (eta * total_surplus)
    received_short = np.minimum(raw_received_short, deficit)

    given = given_full.where(full_coverage, given_short)
    received = received_full.where(full_coverage, received_short)

    return pd.DataFrame({
        "p2p_given_kw": given,
        "p2p_received_kw": received,
    }, index=df.index)


def settle(per_household: dict, allocated: pd.DataFrame) -> dict:
    """
    Sub-component 3: apply an allocation back onto each household's
    timeseries, producing corrected post-barter outcomes.

    Mechanically: energy a household *received* displaces what it would
    otherwise have taken from the grid (p_grid_import), or - if its grid was
    down that step - reduces what it simply had to go without (p_unmet).
    Energy a household *gave* comes from two possible sources, drawn in this
    order: first whatever was otherwise going to be exported or wasted
    (p_grid_export / p_pv_curtailed - "free" in the sense that it would have
    gone unused by the household either way), and only once that's used up,
    the household's own battery_shareable_kw (see households.py). The
    battery portion is recorded as an increase to p_batt_discharge (a
    household discharging its battery specifically to help a neighbour is a
    real, additional discharge event, distinct from p_batt_charge/discharge
    already used for its own load) and separately in p_batt_shared_kw, so
    it's visible how much of any given step's sharing came from batteries
    vs. instantaneous PV. There's never any ambiguity about which grid
    column to reduce: a household either has a grid connection that step
    (import, no unmet) or doesn't (unmet, no import), never both.

    Sharing works during a grid outage. This assumes the households are
    joined by a local DC interconnect they own, independent of the utility
    network - consistent with the DC-bus framing throughout this project and
    with the bidirectional DC-DC converters specified for the hardware demo.
    It IS an assumption with a physical cost (that link has to exist and be
    paid for), and the load-shedding results depend on it, so it belongs in
    the report's assumptions section rather than buried in code.

    Simplification, stated plainly: this is an *ex-post* settlement layer.
    Households are simulated independently first, and the allocation is
    applied afterwards, so received energy offsets grid import / unmet
    demand but is never stored in the receiver's battery - battery
    trajectories are exactly those of the independent simulation. This is
    not a shortcut around the literature, it is what the literature
    actually does: Chatel et al. (2026, RSER 239:117139, s2.5.2) describe
    Virtual Net Billing as the DSO recording individual production and
    consumption and applying allocation coefficients "ex post for
    settlement purposes". A fully integrated co-simulation, clearing the
    pool inside each timestep so households can bank what they receive, is
    a natural thing for Phase 5 to do differently.

    The same ex-post limitation applies, deliberately, to battery-derived
    giving: p_batt_discharge is increased for the step in which sharing
    happens (so that step's own bus balance is exact - see
    check_settled_conservation), but soc_kwh itself is not retroactively
    reduced, so this household's *own* later steps in the record still see
    the SOC as if the battery had never lent anything. See the longer note
    on this in households.py's module docstring.

    Returns a new {name: DataFrame} dict with the same columns as the input
    plus p2p_given_kw / p2p_received_kw, so metrics.py and every downstream
    consumer work on it unchanged - that's what makes the Phase 4 vs.
    Phase 3 comparison apples-to-apples.
    """
    settled = {}
    for name, df in per_household.items():
        alloc = allocated.xs(name, level="household")
        given = alloc["p2p_given_kw"].to_numpy()
        received = alloc["p2p_received_kw"].to_numpy()

        out = df.copy()
        grid_up = out["grid_available"].to_numpy() if "grid_available" in out else np.ones(len(out), dtype=bool)

        # Receivers: displace grid import when connected, unmet demand when not.
        out["p_grid_import"] = np.where(grid_up, out["p_grid_import"] - received, out["p_grid_import"])
        if "p_unmet" in out:
            out["p_unmet"] = np.where(grid_up, out["p_unmet"], out["p_unmet"] - received)

        # Givers: draw down PV-derived surplus first (otherwise wasted either
        # way), then whatever's left comes from the battery.
        pv_surplus = np.where(grid_up, out["p_grid_export"].to_numpy(),
                              out["p_pv_curtailed"].to_numpy() if "p_pv_curtailed" in out
                              else np.zeros(len(out)))
        given_from_pv = np.minimum(given, pv_surplus)
        given_from_battery = given - given_from_pv

        out["p_grid_export"] = np.where(grid_up, out["p_grid_export"] - given_from_pv, out["p_grid_export"])
        if "p_pv_curtailed" in out:
            out["p_pv_curtailed"] = np.where(grid_up, out["p_pv_curtailed"], out["p_pv_curtailed"] - given_from_pv)
        if "p_batt_discharge" in out:
            out["p_batt_discharge"] = out["p_batt_discharge"] + given_from_battery
        out["p_batt_shared_kw"] = given_from_battery

        # Guard against tiny negative residues from floating-point subtraction.
        for col in ("p_grid_import", "p_grid_export", "p_unmet", "p_pv_curtailed"):
            if col in out:
                out[col] = out[col].clip(lower=0.0)

        out["p2p_given_kw"] = given
        out["p2p_received_kw"] = received
        settled[name] = out

    return settled


def check_settled_conservation(settled: dict) -> pd.Series:
    """
    Post-settlement energy balance, per household summed across the
    community. Received energy is an inflow at the household's bus and
    given energy an outflow, so the Phase 1 identity picks up two terms:

        p_pv + p_grid_import + p_batt_discharge + p_unmet + p2p_received
          = p_load + p_grid_export + p_batt_charge + p_pv_curtailed + p2p_given

    Returns the per-timestep imbalance (should be ~0 everywhere). Note this
    balances at the *household* bus: the transfer losses live between buses,
    so community-wide sum(given) - sum(received) = (1 - eta) * sum(given)
    is a genuine physical loss, not an imbalance - see
    transfer_loss_kw() below.
    """
    imbalance = None
    for df in settled.values():
        lhs = (df["p_pv"] + df["p_grid_import"] + df["p_batt_discharge"]
               + df.get("p_unmet", 0) + df["p2p_received_kw"])
        rhs = (df["p_load"] + df["p_grid_export"] + df["p_batt_charge"]
               + df.get("p_pv_curtailed", 0) + df["p2p_given_kw"])
        diff = lhs - rhs
        imbalance = diff if imbalance is None else imbalance + diff
    return imbalance


def settled_to_community_result(settled: dict) -> CommunityResult:
    """
    Wrap settle()'s output the same way Community.simulate() wraps its own -
    a CommunityResult with a summed `aggregate` frame - so metrics.py's
    community_metrics() and every other consumer works on a barter-settled
    community identically to a no-sharing one. Same AGGREGATE_COLUMNS as
    community.py, plus the two p2p columns (relevant at community level too:
    total given/received is the pool's own turnover for that step).
    """
    names = list(settled)
    agg = sum(settled[name][AGGREGATE_COLUMNS] for name in names)
    agg["p2p_given_kw"] = sum(settled[name]["p2p_given_kw"] for name in names)
    agg["p2p_received_kw"] = sum(settled[name]["p2p_received_kw"] for name in names)
    return CommunityResult(per_household=settled, aggregate=agg)


def transfer_loss_kw(settled: dict) -> pd.Series:
    """Community-wide power lost in transfer at each timestep: what givers
    supplied minus what receivers actually got."""
    given = sum(df["p2p_given_kw"] for df in settled.values())
    received = sum(df["p2p_received_kw"] for df in settled.values())
    return given - received


DEFAULT_POINTS_PER_KWH = 1.0


def points_ledger(settled: dict, dt_h: float, k: float = DEFAULT_POINTS_PER_KWH) -> pd.DataFrame:
    """
    Sub-component 4: non-monetary running credit per household, from
    PROJECT_STRUCTURE.md section 4.4:

        Points_i(t) = k * (E_given_i(t) - E_received_i(t))

    with E in kWh (settle() works in kW, so this converts via dt_h) and a
    running balance kept per household - Points_i(T) = sum_{t<=T} Points_i(t)
    - since a household's standing in the community is about accumulated
    reciprocity over time, not any single step. k defaults to 1 point per
    kWh: the simplest possible unit, deliberately not tied to Rand so it
    reads as a community-internal credit rather than a second currency.

    Not exactly zero-sum when transfer_efficiency < 1 (see barter.py's
    rule_based_allocate): sum_i(Points_i) accumulates to k * total transfer
    loss, which is always >= 0. This is not a bug to correct - a household
    that gives is credited for the energy it actually supplied, including
    the portion lost in transit, and a receiving household is only ever
    debited for what it actually got. The community's total point balance
    drifting slowly positive is an honest reflection of the fact that
    sharing has a real physical cost, paid disproportionately by whichever
    side happened to be covering the loss that step. At transfer_efficiency
    = 1 (see rule_based_allocate) the ledger is exactly zero-sum instead,
    which is a useful sanity check in itself (see test_barter.py).

    Returns a DataFrame indexed the same way as `settled`'s per-household
    frames stacked long - (step, household) - with columns points_delta
    (this step's award/debit) and points_balance (running total).
    """
    frames = []
    for name, df in settled.items():
        delta = k * (df["p2p_given_kw"] - df["p2p_received_kw"]) * dt_h
        frames.append(pd.DataFrame({
            "household": name,
            "points_delta": delta.to_numpy(),
            "points_balance": delta.cumsum().to_numpy(),
        }, index=df.index))
    long = pd.concat(frames)
    long.index.name = "step"
    return long.reset_index().set_index(["step", "household"]).sort_index()


def final_points_balance(ledger: pd.DataFrame) -> pd.Series:
    """Each household's points balance at the end of the simulated horizon -
    the number that would actually show on a household's dashboard/app."""
    last_step = ledger.index.get_level_values("step").max()
    return ledger.xs(last_step, level="step")["points_balance"]
