"""
Phase 5 - optimisation engine with a fairness knob (PROJECT_STRUCTURE.md
section 4.3, item 3): minimise C_community + gamma * Phi(net_benefit),
gamma=0 reducing to a pure efficiency benchmark and gamma>0 trading
efficiency off against fairness.

Sits alongside simulation/barter.py's rule_based_allocate(), not on top of
it - see PROJECT_STRUCTURE.md section 9's mechanism interchangeability
convention. optimized_allocate() consumes the same classify_surplus_deficit()
output rule_based_allocate() does (including battery_shareable_kw - nothing
about battery-aware sharing needed to change for this), and produces the
same p2p_given_kw/p2p_received_kw shape, so settle()/points_ledger()/
metrics.py all work on it identically. One genuine interface difference,
stated plainly: optimized_allocate() additionally needs per_household (for
each household's grid_available state) and dt_h (everything here is priced
in Rand, not just kW ratios), where rule_based_allocate() only needs
classified. That's a real, justified difference in what the mechanism needs
to know, not an oversight.

Objective, precisely:

    C_community(t) = sum_i [import_tariff * p_grid_import_i(t)
                             - export_tariff * p_grid_export_i(t)
                             + VoLL * p_unmet_i(t)] * dt_h

    net_benefit_i = baseline_cost_i - actual_cost_i   (both VoLL-priced;
                                                        see metrics.py's
                                                        household_cost_with_voll)

    minimise, over the whole simulated horizon:
        C_community + gamma * Phi(net_benefit_1 ... net_benefit_N)

VoLL (Value of Lost Load) is what makes this different from Phase 4's rule,
not just a different formula for the same thing - see
metrics.DEFAULT_VOLL_R_PER_KWH for the NERSA-sourced figure and the reasoning
for it. Without VoLL, community cost is *split-indifferent* under a flat
tariff whenever every household shares the same grid state at a given
timestep: the total billed cost only depends on total volume cleared
(already maximised by Phase 4's rule), not on which household receives it,
so gamma would have nothing non-trivial to act on outside of edge cases.
VoLL changes that specifically in the scenario this project is about: under
staggered load shedding, different households can be in different grid
states at the *same* timestep - some importing normally (worth
import_tariff), others blacked out (worth VoLL, ~22x more). Routing scarce
surplus toward whoever is actually blacked out, rather than splitting
proportionally regardless of why a household is short, is a genuinely
smarter allocation than Phase 4's rule can express - and it falls out
automatically from cost-minimisation alone, before gamma (interpersonal
fairness) even enters the picture. That's the real gap between the two
tiers, not just "a solver instead of a formula."

Giving side is NOT optimised - it reuses Phase 4's plain pro-rata split
across surplus households, unchanged. Under this tariff model
(export_tariff = 0 by default) giving carries ~no direct Rand benefit to
the giver, so there's nothing for gamma to trade off on that side; a
giving household's reward for participating is the points ledger (barter.py
sub-component 4), a separate non-monetary mechanism this doesn't touch.
Only the *receiving* side - who gets the scarce deliverable(t) - is decided
by the solver.

Fairness scope: cumulative, not per-timestep. A purely memoryless solver
(fairest split of *this instant* only, matching Phase 4's own scope) could
still end up unfair over the whole simulated day - the same households
could "win" every single step and each step would look locally fair. So
each step's solve is conditioned on running per-household cumulative
net_benefit-so-far (state carried forward, same idea as the points ledger's
running balance) and corrects the *cumulative* distribution toward
fairness, not just that step's marginal split. This is a real, deliberate
scope decision (discussed and agreed before implementation) - it costs a
sequential, stateful per-step solve rather than one vectorised pass over
the whole horizon at once, which is why this module's structure looks
different from barter.py's.

Phi, two different roles: the *solver's* internal objective uses variance
of cumulative net_benefit (smooth and quadratic, which scipy.optimize
handles cleanly) - minimising variance points the same direction as
maximising Jain's fairness index for a fixed mean, so nothing is lost
conceptually. The *reported* fairness metrics stay Jain's index and Gini
(metrics.jains_fairness_index / gini_coefficient), for direct comparability
with Phase 3/4's tables. The solver's objective and the number a reader
sees don't have to be the same formula, only pointed the same direction.
"""

import warnings

import numpy as np
import pandas as pd
from scipy.optimize import minimize, LinearConstraint, Bounds

from simulation.metrics import (
    CT_DOMESTIC_IMPORT_TARIFF_R_PER_KWH, DEFAULT_EXPORT_TARIFF_R_PER_KWH,
    DEFAULT_VOLL_R_PER_KWH,
)
from simulation.barter import DEFAULT_TRANSFER_EFFICIENCY, _safe_ratio


def benefit_scale(per_household: dict, classified: pd.DataFrame, dt_h: float,
                   import_tariff: float = CT_DOMESTIC_IMPORT_TARIFF_R_PER_KWH,
                   voll: float = DEFAULT_VOLL_R_PER_KWH,
                   transfer_efficiency: float = DEFAULT_TRANSFER_EFFICIENCY) -> float:
    """
    Characteristic per-household benefit magnitude, in Rand, for this run.

    Exists to make gamma dimensionless. In the raw objective

        -sum(benefit) + gamma_raw * Var(cumulative benefit)

    the first term is Rand and the second is Rand^2, so gamma_raw carries
    units of 1/Rand - meaning "gamma = 0.02" has no transferable meaning on
    its own, and its useful range shifts with community size, horizon length
    and tariff. Empirically the whole efficiency/fairness transition for a
    20-household day sat in gamma_raw in [0.003, 0.05], which is both awkward
    to plot and impossible to interpret.

    Dividing by a Rand-valued scale fixes the units: gamma_raw = gamma / S,
    so the penalty term becomes gamma * Var/S, which is Rand like the first
    term, and gamma itself is dimensionless. S here is the total value of all
    energy the community could possibly deliver over the horizon, per
    household:

        S = sum_t [ deliverable(t) * dt_h * mean(value of a kWh to households
                                                 in deficit at t) ] / N

    i.e. the per-household Rand benefit if the mechanism cleared everything
    it possibly could and shared it evenly - a natural yardstick for "how
    much benefit is even on the table here". Computed in a cheap pre-pass
    (no solver calls). With this scale the transition lands near gamma ~ 1
    and, because S converges as the community grows (R25.6/R34.5/R39.0/R39.5
    at N = 5/10/20/50), a given gamma means approximately the same trade-off
    stance across community sizes - which is what makes a gamma sweep
    comparable across the Phase 5.5 household counts at all.
    """
    households = list(per_household)
    n = len(households)
    if n == 0:
        return 1.0
    eta = float(transfer_efficiency)
    grid_up = {
        name: (per_household[name]["grid_available"].to_numpy()
               if "grid_available" in per_household[name]
               else np.ones(len(per_household[name]), dtype=bool))
        for name in households
    }
    steps = classified.index.get_level_values("step").unique().sort_values()
    total = 0.0
    for t in steps:
        step_df = classified.xs(t, level="step").reindex(households).fillna(0.0)
        deficit = step_df["deficit_kw"].to_numpy()
        deliverable = min(eta * step_df["surplus_kw"].sum(), deficit.sum())
        if deliverable <= 0:
            continue
        active = deficit > 0
        if not active.any():
            continue
        values = np.array([_value_rate(grid_up[h][t], import_tariff, voll) for h in households])
        total += deliverable * dt_h * values[active].mean()
    scale = total / n
    # A run with no trading opportunity at all has nothing to normalise
    # against; fall back to 1.0 so gamma stays finite and the (empty)
    # allocation is unaffected either way.
    return scale if scale > 1e-9 else 1.0


def _value_rate(grid_up: bool, import_tariff: float, voll: float) -> float:
    """What one kWh of received energy is worth to a household this step:
    the import tariff it avoids paying if the grid is up, or VoLL if it's
    the difference between a blackout and not."""
    return import_tariff if grid_up else voll


def _solve_step(deficit: np.ndarray, value: np.ndarray, deliverable: float,
                 cumulative: np.ndarray, gamma: float) -> np.ndarray:
    """
    One timestep's receiving-side allocation: split `deliverable` kW across
    households (bounded by each one's own deficit) to minimise

        -sum(received_i * value_i) + gamma * Var(cumulative_i + received_i * value_i)

    subject to sum(received_i) == deliverable, 0 <= received_i <= deficit_i.

    At gamma=0 this is a pure linear program (maximise value delivered,
    i.e. prioritise whoever is worth the most to serve - typically anyone
    currently blacked out, given VoLL >> import_tariff); gamma>0 adds the
    quadratic fairness term. Handled as one code path via scipy rather than
    a separate closed-form gamma=0 case, so there's only one implementation
    to trust - a test checks gamma=0 against an independent greedy oracle.

    Uses trust-constr with an explicit analytic gradient, not SLSQP's
    default finite-difference one. This isn't a stylistic choice - it was
    found necessary during development: SLSQP with a numerical gradient
    silently converged to a worse-than-gamma=0 local solution at large
    gamma (confirmed via result.success == False, which nothing was
    checking), because the objective's two terms differ hugely in scale
    once cumulative benefit has grown over many steps of a day, and
    finite-difference gradients degrade under that. trust-constr with the
    exact gradient converges reliably (checked directly: success=True
    across gamma spanning six orders of magnitude) and correctly saturates
    at the fairest achievable split as gamma grows, instead of degrading.
    """
    n = len(deficit)
    if n == 0 or deliverable <= 1e-12:
        return np.zeros(n)
    if n == 1:
        return np.array([min(deliverable, deficit[0])])

    def objective(r):
        benefit = r * value
        cum_after = cumulative + benefit
        return -np.sum(benefit) + gamma * np.var(cum_after)

    def objective_grad(r):
        benefit = r * value
        cum_after = cumulative + benefit
        # d/dr_i [gamma * var(cum_after)] = gamma * (2/n) * (cum_after_i - mean) * value_i
        dvar = (2.0 / n) * (cum_after - cum_after.mean()) * value
        return -value + gamma * dvar

    total_deficit = deficit.sum()
    x0 = (deficit / total_deficit) * deliverable if total_deficit > 0 else np.zeros(n)

    linear_constraint = LinearConstraint(np.ones((1, n)), deliverable, deliverable)
    bounds = Bounds(np.zeros(n), deficit)

    result = minimize(objective, x0, jac=objective_grad, method="trust-constr",
                      bounds=bounds, constraints=[linear_constraint],
                      options={"maxiter": 500, "gtol": 1e-10, "xtol": 1e-12})
    if not result.success:
        warnings.warn(
            f"optimized_allocate: trust-constr did not converge (gamma={gamma}, n={n}) - "
            f"falling back to pro-rata for this step. status: {result.message}"
        )
        return x0
    return np.clip(result.x, 0.0, deficit)


def optimized_allocate(per_household: dict, classified: pd.DataFrame, gamma: float, dt_h: float,
                        import_tariff: float = CT_DOMESTIC_IMPORT_TARIFF_R_PER_KWH,
                        export_tariff: float = DEFAULT_EXPORT_TARIFF_R_PER_KWH,
                        voll: float = DEFAULT_VOLL_R_PER_KWH,
                        transfer_efficiency: float = DEFAULT_TRANSFER_EFFICIENCY,
                        gamma_scale: float = None) -> pd.DataFrame:
    """
    Sub-component 2 (Phase 5's counterpart to rule_based_allocate): solve
    each timestep's receiving-side split to minimise community cost (VoLL-
    priced) plus gamma times a fairness penalty on cumulative net benefit,
    sequentially, carrying running state forward. See this module's
    docstring for the full formulation and the reasoning behind each choice.

    `gamma` is DIMENSIONLESS: gamma=0 is pure efficiency, and the
    efficiency/fairness transition runs roughly over gamma in [0, 2],
    saturating near gamma ~ 1-2 (beyond which the allocation stops
    changing because it has reached the fairest split the deficits and
    grid states physically allow). It is converted internally to the raw
    1/Rand coefficient the objective actually needs via
    gamma_raw = gamma / benefit_scale(...) - see benefit_scale()'s
    docstring for why this normalisation exists and what the scale means.
    Pass gamma_scale explicitly to reuse a precomputed scale across several
    gamma values on the same simulated community (worth doing in a sweep:
    it avoids recomputing an identical pre-pass per gamma), or to hold the
    scale fixed deliberately when comparing across runs.

    Returns a DataFrame shaped exactly like rule_based_allocate()'s output -
    (step, household) index, columns p2p_given_kw/p2p_received_kw - so it's
    a drop-in MECHANISMS entry (see barter_sweep.py).
    """
    households = list(per_household)
    eta = float(transfer_efficiency)
    if not 0 < eta <= 1:
        raise ValueError(f"transfer_efficiency must be in (0, 1], got {eta}")

    if gamma_scale is None:
        gamma_scale = benefit_scale(per_household, classified, dt_h,
                                    import_tariff, voll, transfer_efficiency)
    gamma_raw = float(gamma) / gamma_scale

    grid_up_by_step = {
        name: (per_household[name]["grid_available"].to_numpy()
              if "grid_available" in per_household[name]
              else np.ones(len(per_household[name]), dtype=bool))
        for name in households
    }

    steps = classified.index.get_level_values("step").unique().sort_values()
    cumulative = pd.Series(0.0, index=households)

    given_out = {}
    received_out = {}

    for t in steps:
        step_df = classified.xs(t, level="step").reindex(households).fillna(0.0)
        surplus = step_df["surplus_kw"]
        deficit = step_df["deficit_kw"]
        total_surplus = surplus.sum()
        total_deficit = deficit.sum()
        deliverable = min(eta * total_surplus, total_deficit)

        # Giving side: unoptimised, same pro-rata formula as rule_based_allocate
        # (see barter.py - given_i = surplus_i/S * (deliverable/eta) is the
        # single-formula equivalent of that function's two-regime split).
        given = _safe_ratio(surplus, pd.Series(total_surplus, index=surplus.index)) * (
            deliverable / eta if eta > 0 else 0.0)

        value = pd.Series(
            [_value_rate(grid_up_by_step[h][t], import_tariff, voll) for h in households],
            index=households,
        )

        # Only households actually short this step matter to the solver -
        # anyone with deficit_kw == 0 contributes nothing to the sum and
        # can only ever receive 0 (bounded above by their own deficit), so
        # excluding them shrinks the solver's dimensionality without
        # changing the result. In a staggered-outage scenario this is
        # normally a small fraction of the community per timestep, and
        # trust-constr's cost grows with problem size, so this matters for
        # runtime at community scale.
        deficit_arr = deficit.to_numpy()
        active_mask = deficit_arr > 1e-12
        received_arr = np.zeros(len(households))
        if active_mask.any() and deliverable > 1e-12:
            received_arr[active_mask] = _solve_step(
                deficit_arr[active_mask],
                value.to_numpy()[active_mask],
                deliverable,
                cumulative.to_numpy()[active_mask],
                gamma_raw,
            )
        received = pd.Series(received_arr, index=households)

        cumulative = cumulative + received * value

        given_out[t] = given
        received_out[t] = received

    given_df = pd.DataFrame(given_out).T
    received_df = pd.DataFrame(received_out).T
    given_df.index.name = "step"
    received_df.index.name = "step"

    given_long = given_df.stack()
    received_long = received_df.stack()
    given_long.index.names = ["step", "household"]
    received_long.index.names = ["step", "household"]

    return pd.DataFrame({
        "p2p_given_kw": given_long,
        "p2p_received_kw": received_long,
    }).sort_index()
