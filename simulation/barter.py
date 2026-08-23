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
  1. Surplus/deficit classification  <- this file, so far
  2. Allocation rule (proportional sharing)
  3. Settlement execution (corrected grid import/export)
  4. Points ledger
  5. Comparison sweep vs. the Phase 3 baseline
"""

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
