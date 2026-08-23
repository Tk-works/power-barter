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
  2. Allocation rule (proportional sharing)              <- this file, so far
  3. Settlement execution (corrected grid import/export)
  4. Points ledger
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


def classify_surplus_deficit(per_household: dict) -> pd.DataFrame:
    """
    Sub-component 1: split each household's already-simulated *independent*
    outcome into what it has available to share with neighbours (surplus_kw)
    vs. what it needs covered (deficit_kw).

    surplus_kw = p_grid_export + p_pv_curtailed
    deficit_kw = p_grid_import + p_unmet

    Curtailed PV and unmet demand are included deliberately, not just grid
    import/export: those are exactly what happens when the grid is down (see
    loadshedding.py). A household with curtailed PV during an outage still
    has real spare power a neighbour could use even though the grid can't
    take it - if this only looked at p_grid_export/p_grid_import, the barter
    engine would go blind at precisely the moment sharing matters most. Under
    the Phase 1 control policy a household is never simultaneously in
    surplus and deficit in the same step, so exactly one of the two columns
    is nonzero per (household, step) - the other is either zero or both are
    zero (nothing happened that step).

    Returns a long-format DataFrame indexed by (step, household) with
    columns surplus_kw, deficit_kw - the input to the allocation rule
    (sub-component 2).
    """
    frames = []
    for name, df in per_household.items():
        surplus = df["p_grid_export"] + df.get("p_pv_curtailed", 0)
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


def rule_based_allocate(classified: pd.DataFrame, priority_weights: dict | None = None) -> pd.DataFrame:
    """
    Sub-component 2: pooled, dynamic, symmetric pro-rata allocation.

    At each timestep t, let S(t) = total surplus, D(t) = total deficit,
    cleared(t) = min(S(t), D(t)) - the amount that can actually change hands
    given what's physically available. Each household's take is proportional
    to its own share of the relevant total:

        given_i(t)    = surplus_i(t) / S(t) * cleared(t)
        received_i(t) = w_i(t) * deficit_i(t) / W(t) * cleared(t)

    where W(t) = sum_j w_j(t) * deficit_j(t), and w_i(t) is an optional
    priority weight (default 1 for everyone, every step - plain pro-rata is
    the w=1 special case, not a different code path).

    priority_weights: optional {household: weight} dict. weight can be a
    scalar (applied to every step for that household) or an array-like with
    one entry per step (to declare elevated need for specific windows).

    Two regimes, handled explicitly rather than as one blended formula -
    this matters for what weight is allowed to affect:

      Full coverage (D(t) <= S(t)): there's enough surplus for everyone, so
      every deficit household simply receives its own full deficit - no
      rationing decision exists, so priority weight has (correctly) no
      effect here. Surplus households each contribute their pro-rata share
      of the (unweighted) total needed, D(t).

      Shortfall (D(t) > S(t)): every surplus household gives everything it
      has (fully absorbed), and the scarce S(t) is rationed across deficit
      households by weighted pro-rata share - this is the only regime where
      priority weight actually matters, which is the correct behaviour: you
      can't "prioritise" your way to more than is physically available.
      received_i(t) is defensively clipped to deficit_i(t) in this branch,
      since an extreme weight ratio could otherwise push a small-deficit,
      high-weight household above its own need; a proper water-filling
      redistribution of the resulting leftover is one of the flagged
      extensions in this module's docstring, not built in here.

    Returns a DataFrame shaped like `classified`, columns p2p_given_kw,
    p2p_received_kw. Invariant (tested): sum_i(given_i(t)) ==
    sum_i(received_i(t)) == cleared(t) at every t, except in the rare
    weight-clipping edge case above.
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

    full_coverage = total_deficit <= total_surplus

    # Full-coverage regime: everyone gets their own deficit exactly; surplus
    # households each contribute their pro-rata share of what's actually needed.
    given_full = _safe_ratio(surplus, total_surplus) * total_deficit
    received_full = deficit

    # Shortfall regime: every surplus household gives everything; the scarce
    # total_surplus is rationed across deficit households by weighted share.
    given_short = surplus
    raw_received_short = _safe_ratio(weighted_deficit, total_weighted_deficit) * total_surplus
    received_short = np.minimum(raw_received_short, deficit)

    given = given_full.where(full_coverage, given_short)
    received = received_full.where(full_coverage, received_short)

    return pd.DataFrame({
        "p2p_given_kw": given,
        "p2p_received_kw": received,
    }, index=df.index)
