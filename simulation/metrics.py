"""
Phase 3 — shared evaluation metrics (PROJECT_STRUCTURE.md section 8).

These functions operate on a CommunityResult (see community.py) and are
deliberately mechanism-agnostic: the no-sharing baseline (Phase 3), rule-based
barter (Phase 4), and the optimisation engine (Phase 5) all get scored with
the same functions, so the final comparison is apples-to-apples instead of
each phase inventing its own summary numbers.

Tariff assumption: City of Cape Town Domestic tariff, effective 1 July 2026 -
413.79 c/kWh (R4.1379/kWh) for the first 600 units/month, 493.90 c/kWh above
that (source: capetown.gov.za 2026/27 tariff schedule). This module defaults
to the first-block rate as a flat rate, which is a reasonable simplification
for a <=24h simulation horizon since the monthly block threshold only matters
over a full billing month - worth revisiting if the simulation horizon grows
to weeks/months.

No export/feed-in credit is assumed by default (DEFAULT_EXPORT_TARIFF_R_PER_KWH
= 0): the City of Cape Town does not credit residential export without
separate Small-Scale Embedded Generation (SSEG) registration, which most
households don't have. That's not just a simplification of convenience - it's
part of the project's motivation: if exporting surplus to the grid earns
nothing, bartering it to a neighbour for points is strictly better for the
household with surplus, which is exactly the gap Phase 4's barter engine
exists to close.

Fairness metrics (jains_fairness_index, gini_coefficient) are applied to raw
household cost, not cost-per-kWh - dividing by consumption would make every
household's baseline cost-per-kWh identical (everyone pays the same flat
tariff), which would hide the actual inequality: two households with similar
consumption can end up paying very different amounts today purely because of
who happens to own PV/battery hardware. That endowment-driven inequality is
the thing a barter/allocation mechanism could address, so it's what gets
measured.
"""

import numpy as np
import pandas as pd

CT_DOMESTIC_IMPORT_TARIFF_R_PER_KWH = 4.1379    # first-block rate, City of Cape Town 2026/27
CT_DOMESTIC_TOP_BLOCK_TARIFF_R_PER_KWH = 4.9390  # above 600 units/month - not applied by default
CT_DOMESTIC_BLOCK_THRESHOLD_KWH_PER_MONTH = 600
DEFAULT_EXPORT_TARIFF_R_PER_KWH = 0.0


def energy_kwh(power_kw_series, dt_h: float) -> float:
    """Integrate a kW time series to kWh given a fixed timestep."""
    return float(np.sum(np.asarray(power_kw_series)) * dt_h)


def grid_import_kwh(df: pd.DataFrame, dt_h: float) -> float:
    return energy_kwh(df["p_grid_import"], dt_h)


def grid_export_kwh(df: pd.DataFrame, dt_h: float) -> float:
    return energy_kwh(df["p_grid_export"], dt_h)


def unmet_demand_kwh(df: pd.DataFrame, dt_h: float) -> float:
    """Load that couldn't be covered by battery or grid (blackout during an outage)."""
    return energy_kwh(df.get("p_unmet", 0), dt_h)


def curtailed_pv_kwh(df: pd.DataFrame, dt_h: float) -> float:
    """Available PV generation that couldn't be used (grid down, battery full)."""
    return energy_kwh(df.get("p_pv_curtailed", 0), dt_h)


def service_level_frac(df: pd.DataFrame, dt_h: float) -> float:
    """Fraction of wanted load actually served. 1.0 = no outages experienced."""
    load = energy_kwh(df["p_load"], dt_h)
    if load <= 0:
        return 1.0
    return 1 - unmet_demand_kwh(df, dt_h) / load


def pv_self_consumption_frac(df: pd.DataFrame, dt_h: float) -> float:
    """Fraction of generated PV energy that was used on-site rather than exported."""
    pv = energy_kwh(df["p_pv"], dt_h)
    if pv <= 0:
        return 0.0
    return 1 - grid_export_kwh(df, dt_h) / pv


def household_cost(df: pd.DataFrame, dt_h: float,
                    import_tariff: float = CT_DOMESTIC_IMPORT_TARIFF_R_PER_KWH,
                    export_tariff: float = DEFAULT_EXPORT_TARIFF_R_PER_KWH) -> float:
    """Net Rand cost for one household over the simulated horizon."""
    imp = grid_import_kwh(df, dt_h)
    exp = grid_export_kwh(df, dt_h)
    return imp * import_tariff - exp * export_tariff


# NERSA-approved Cost of Unserved Energy - the regulator's own figure for
# valuing the marginal benefit of avoiding an outage, used here as Phase 5's
# Value of Lost Load. Chosen over Nova Economics' R9.53/kWh economy-wide
# average cost of load shedding (2020, commissioned by Eskom): that figure
# is a retrospective GDP-loss average dominated by industrial/manufacturing
# impact, which doesn't reflect what a household loses from a dark evening,
# whereas NERSA's CoUE is the regulator's number for exactly this kind of
# reliability-value trade-off. ~22x the retail import tariff, consistent
# with the general pattern in VoLL literature internationally (lost load is
# always priced well above the commodity itself).
DEFAULT_VOLL_R_PER_KWH = 91.72


def household_cost_with_voll(df: pd.DataFrame, dt_h: float,
                              import_tariff: float = CT_DOMESTIC_IMPORT_TARIFF_R_PER_KWH,
                              export_tariff: float = DEFAULT_EXPORT_TARIFF_R_PER_KWH,
                              voll: float = DEFAULT_VOLL_R_PER_KWH) -> float:
    """
    household_cost() plus a monetary penalty for unmet demand. Used by
    Phase 5's optimisation engine (simulation/optimization.py) so that
    "community cost" is something the allocation split can actually affect
    even during a grid outage, where household_cost() alone is blind to
    unmet demand (no import happened, so nothing was billed for it) despite
    that being the whole point of the load-shedding scenario. Not used by
    Phase 3/4's reported cost metrics - those stay as plain Rand billing,
    since VoLL is specifically a planning/optimisation construct, not a real
    bill a household receives.
    """
    return household_cost(df, dt_h, import_tariff, export_tariff) + unmet_demand_kwh(df, dt_h) * voll


def jains_fairness_index(values) -> float:
    """
    1.0 = perfectly equal; 1/n = maximally unequal (one household bears
    everything). Standard formula: (sum x)^2 / (n * sum x^2).
    """
    x = np.asarray(list(values), dtype=float)
    n = len(x)
    if n == 0:
        return 1.0
    sq_sum = np.sum(x ** 2)
    if sq_sum == 0:
        return 1.0
    return float((np.sum(x) ** 2) / (n * sq_sum))


def gini_coefficient(values) -> float:
    """
    0.0 = perfectly equal; approaches 1.0 (exactly (n-1)/n for finite n) as
    inequality increases. Expects non-negative values (household costs).
    """
    x = np.sort(np.asarray(list(values), dtype=float))
    n = len(x)
    if n == 0:
        return 0.0
    total = x.sum()
    if total == 0:
        return 0.0
    index = np.arange(1, n + 1)
    return float(np.sum((2 * index - n - 1) * x) / (n * total))


def community_metrics(result, dt_h: float,
                       import_tariff: float = CT_DOMESTIC_IMPORT_TARIFF_R_PER_KWH,
                       export_tariff: float = DEFAULT_EXPORT_TARIFF_R_PER_KWH) -> dict:
    """
    Standard evaluation-matrix row for one simulated community (any
    coordination mechanism - the function doesn't care how p_grid_import/
    p_grid_export/etc. were arrived at).

    Returns: grid_import_kwh, grid_export_kwh, pv_self_consumption_frac,
    community_cost_r, per_household_cost_r (dict), fairness_jain,
    fairness_gini (the latter two computed over per-household cost).
    """
    agg = result.aggregate
    per_household_cost = {
        name: household_cost(df, dt_h, import_tariff, export_tariff)
        for name, df in result.per_household.items()
    }
    costs = list(per_household_cost.values())

    per_household_unmet = {
        name: unmet_demand_kwh(df, dt_h) for name, df in result.per_household.items()
    }

    return {
        "grid_import_kwh": grid_import_kwh(agg, dt_h),
        "grid_export_kwh": grid_export_kwh(agg, dt_h),
        "pv_self_consumption_frac": pv_self_consumption_frac(agg, dt_h),
        "unmet_demand_kwh": unmet_demand_kwh(agg, dt_h),
        "curtailed_pv_kwh": curtailed_pv_kwh(agg, dt_h),
        "service_level_frac": service_level_frac(agg, dt_h),
        "community_cost_r": sum(costs),
        "per_household_cost_r": per_household_cost,
        "per_household_unmet_kwh": per_household_unmet,
        "fairness_jain": jains_fairness_index(costs),
        "fairness_gini": gini_coefficient(costs),
    }
