"""
Phase 2 — community simulation engine (PROJECT_STRUCTURE.md section 4.2).

Runs N independently-operating households (Phase 1's per-household control
policy, no coordination between them yet - that's Phase 3/4) through a shared
time index and aggregates the result to community level. This is deliberately
still a "no sharing" system: it's the scaffolding Phase 3's baseline and
Phase 4's barter engine will plug into, not the barter logic itself.
"""

from dataclasses import dataclass
import numpy as np
import pandas as pd

from simulation.households import Household
from simulation.synthetic_profiles import synthetic_pv_profile, synthetic_load_profile
from simulation.pv_model import clearsky_pv_profile
from simulation.household_classes import HouseholdConfig


AGGREGATE_COLUMNS = ["p_pv", "p_load", "p_batt_charge", "p_batt_discharge",
                     "p_grid_import", "p_grid_export", "p_pv_curtailed", "p_unmet",
                     "battery_shareable_kw"]


@dataclass
class CommunityResult:
    per_household: dict            # name -> DataFrame (see Household.simulate)
    aggregate: pd.DataFrame        # summed power columns + total stored energy


class Community:
    def __init__(self, configs: list[HouseholdConfig]):
        if not configs:
            raise ValueError("Community needs at least one household config")
        names = [c.name for c in configs]
        if len(names) != len(set(names)):
            raise ValueError("Household names must be unique")
        self.configs = configs

    def simulate(self, n_steps: int, dt_h: float, date: str = "2024-06-15",
                 pv_source: str = "clearsky", grid_schedule=None) -> CommunityResult:
        """
        pv_source: "clearsky" uses pv_model.clearsky_pv_profile (real Cape Town
        lat/lon + date, seasonally correct). "synthetic" uses the cheap sine-bump
        placeholder instead - useful for fast unit tests that don't need pvlib.

        grid_schedule: None (default - grid always available), a single
        boolean array applied to every household, or a {household_name:
        boolean array} dict for per-household/zone schedules (see
        loadshedding.py - e.g. loadshedding.zone_schedules() for staggered
        load-shedding blocks).
        """
        per_household = {}
        for cfg in self.configs:
            if pv_source == "clearsky":
                pv = clearsky_pv_profile(n_steps, dt_h, date, cfg.pv_capacity_kw)
            elif pv_source == "synthetic":
                pv = synthetic_pv_profile(n_steps, dt_h, peak_kw=cfg.pv_capacity_kw)
            else:
                raise ValueError("pv_source must be 'clearsky' or 'synthetic'")

            if cfg.load_array is not None:
                if len(cfg.load_array) != n_steps:
                    raise ValueError(
                        f"{cfg.name}: load_array has {len(cfg.load_array)} steps, "
                        f"expected {n_steps} - slice/resample it to match before building the config"
                    )
                load = cfg.load_array
            else:
                load = synthetic_load_profile(n_steps, dt_h, **cfg.load_params)

            if grid_schedule is None:
                ga = None
            elif isinstance(grid_schedule, dict):
                ga = grid_schedule.get(cfg.name)
            else:
                ga = grid_schedule

            hh = Household(name=cfg.name, battery=cfg.battery)
            per_household[cfg.name] = hh.simulate(pv, load, dt_h, grid_available=ga)

        aggregate = self._aggregate(per_household)
        return CommunityResult(per_household=per_household, aggregate=aggregate)

    @staticmethod
    def _aggregate(per_household: dict) -> pd.DataFrame:
        stacked = pd.concat(
            [df[AGGREGATE_COLUMNS] for df in per_household.values()],
            axis=0, keys=per_household.keys(),
        )
        agg = stacked.groupby(level=1).sum()
        agg["soc_kwh_total"] = sum(df["soc_kwh"] for df in per_household.values())
        agg.index.name = "step"
        return agg


def check_community_conservation(result: CommunityResult, atol: float = 1e-6) -> pd.Series:
    """Bus power balance at the community level: sum of all households' imbalance ~ 0."""
    agg = result.aggregate
    lhs = agg["p_pv"] + agg["p_grid_import"] + agg["p_batt_discharge"] + agg.get("p_unmet", 0)
    rhs = agg["p_load"] + agg["p_grid_export"] + agg["p_batt_charge"] + agg.get("p_pv_curtailed", 0)
    imbalance = lhs - rhs
    bad = imbalance.abs() > atol
    if bad.any():
        raise AssertionError(
            f"Community energy conservation violated at {bad.sum()} step(s), "
            f"max |imbalance| = {imbalance.abs().max():.3e} kW"
        )
    return imbalance
