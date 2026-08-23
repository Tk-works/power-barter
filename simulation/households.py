"""
Phase 1 — single-household energy model.

DC-bus framing: every power quantity here (PV, load, battery, grid) is a
power at the household's DC bus. AC/inverter conversion, real UPS behaviour,
etc. are explicitly out of scope (see PROJECT_STRUCTURE.md, section 2).

Sign convention (all powers in kW, all energies in kWh):
    p_pv              >= 0   generation available (before any curtailment)
    p_load             >= 0   demand wanted (before any unmet shortfall)
    p_batt_charge      >= 0   power flowing INTO the battery
    p_batt_discharge   >= 0   power flowing OUT of the battery
    p_grid_import      >= 0   power drawn from the grid (0 if grid unavailable)
    p_grid_export      >= 0   power pushed to the grid (0 if grid unavailable)
    p_pv_curtailed     >= 0   available PV that couldn't be used (grid down,
                              battery full - see grid-availability, below)
    p_unmet            >= 0   demand that couldn't be covered (grid down,
                              battery empty - a household experiencing an
                              outage/blackout despite wanting p_load)

Grid availability: step()/simulate() take an optional grid_available flag
(default True, i.e. unchanged Phase 1-3 behaviour). This exists specifically
to model load shedding - see simulation/loadshedding.py. When the grid is
unavailable, the battery still operates exactly as before, but whatever the
battery alone can't absorb or supply no longer falls back to the grid: excess
PV is curtailed instead of exported, and unmet load is a real shortfall
instead of a grid import. That's the whole point - a household's outcome
during an outage should look different from a normal day, and before this
existed in the model it didn't.

Battery-aware sharing (added alongside Phase 4/5's barter engine, found while
building it): a household's own self-service behaviour above is completely
unchanged by any of this - it always fully uses its own battery for its own
load first, exactly as before. What's new is battery_shareable_kw, a column
simulate() adds on top, recording how much of the *already-simulated* SOC
trajectory could additionally be lent to a neighbour that step without
compromising the household's own known future need. Two limits apply:

  1. Reserve floor: a single target for the whole simulated horizon (assumes
     <=24h; see EVENING_PEAK_HOURS), sized to the day's own expected need -
     energy expected to be needed during any announced grid-down window,
     plus energy expected to be needed during the evening peak - capped at
     battery capacity. Nothing below this floor is ever offered.
  2. Even above the floor, capped at a third of *current* SOC - a
     household never offers more than that in one step, regardless of how
     much slack it has above its reserve.

Simplification, stated plainly (this was a deliberate scope decision, not an
oversight): battery_shareable_kw is computed from the household's own
independent trajectory and, like curtailed PV, doesn't feed back into that
trajectory - if a neighbour actually draws on it, the SOC column itself is
not retroactively reduced, so it isn't available at *this* household's own
later steps in the record. barter.py's settle() does correctly increase
p_batt_discharge for the *step in which sharing happens* (so the energy
balance at that instant is exact), but the multi-step consequence (this
charge genuinely isn't there anymore for the rest of the day) is not
propagated. Doing that properly means clearing the barter pool inside the
simulation loop instead of after it - a bigger restructuring left for a
future iteration if the approximation's error turns out to matter in
practice (shareable amounts are capped modestly relative to capacity, so it
should be small).

Bus power balance (must hold at every timestep, independent of battery
round-trip efficiency, which only affects the *stored* energy accounting).
Treat p_unmet as "missing supply" and p_pv_curtailed as "unused generation"
and the balance still closes exactly:

    p_pv + p_grid_import + p_batt_discharge + p_unmet
        == p_load + p_grid_export + p_batt_charge + p_pv_curtailed
"""

from dataclasses import dataclass, field
import numpy as np
import pandas as pd

# Evening peak window (hour-of-day) a household reserves battery charge for,
# alongside any announced grid-down window. Matches synthetic_load_profile's
# own evening peak centering (19:00, ~1.5h std) - a band wide enough to
# capture the bulk of that bump. Used regardless of which profile generator
# actually produced the load series (real data included), since it's just a
# clock-time window, not a property of the synthetic model.
EVENING_PEAK_HOURS = (18.0, 21.0)


@dataclass
class BatteryParams:
    capacity_kwh: float = 5.0
    max_charge_kw: float = 3.0
    max_discharge_kw: float = 3.0
    round_trip_efficiency: float = 0.95   # applied symmetrically as sqrt() each way
    soc_min_frac: float = 0.10
    soc_max_frac: float = 1.00
    soc_init_frac: float = 0.50

    def __post_init__(self):
        eta = np.sqrt(self.round_trip_efficiency)
        self.eta_charge = eta
        self.eta_discharge = eta
        self.soc_min_kwh = self.soc_min_frac * self.capacity_kwh
        self.soc_max_kwh = self.soc_max_frac * self.capacity_kwh


@dataclass
class Household:
    name: str
    battery: BatteryParams = field(default_factory=BatteryParams)
    soc_kwh: float = None  # set from battery.soc_init_frac if None

    def __post_init__(self):
        if self.soc_kwh is None:
            self.soc_kwh = self.battery.soc_init_frac * self.battery.capacity_kwh

    def step(self, p_pv: float, p_load: float, dt_h: float, grid_available: bool = True) -> dict:
        """
        Advance the household by one timestep.

        Control policy (Phase 1 baseline, no coordination with neighbours):
        use the battery to self-buffer surplus/deficit first. Whatever's left
        falls back to the grid - unless grid_available is False (load
        shedding), in which case leftover surplus is curtailed and leftover
        deficit goes unmet instead.
        """
        b = self.battery
        net = p_pv - p_load  # >0 surplus, <0 deficit

        p_batt_charge = 0.0
        p_batt_discharge = 0.0
        p_grid_import = 0.0
        p_grid_export = 0.0
        p_pv_curtailed = 0.0
        p_unmet = 0.0

        if net >= 0:
            # Surplus: try to charge the battery first.
            headroom_kwh = max(0.0, b.soc_max_kwh - self.soc_kwh)
            max_charge_by_soc = headroom_kwh / (b.eta_charge * dt_h) if dt_h > 0 else 0.0
            p_batt_charge = min(net, b.max_charge_kw, max_charge_by_soc)
            p_batt_charge = max(0.0, p_batt_charge)
            self.soc_kwh += p_batt_charge * b.eta_charge * dt_h

            remaining_surplus = net - p_batt_charge
            if grid_available:
                p_grid_export = remaining_surplus
            else:
                p_pv_curtailed = remaining_surplus  # nowhere for it to go - wasted
        else:
            # Deficit: try to discharge the battery first.
            deficit = -net
            available_kwh = max(0.0, self.soc_kwh - b.soc_min_kwh)
            max_discharge_by_soc = (available_kwh * b.eta_discharge) / dt_h if dt_h > 0 else 0.0
            p_batt_discharge = min(deficit, b.max_discharge_kw, max_discharge_by_soc)
            p_batt_discharge = max(0.0, p_batt_discharge)
            self.soc_kwh -= (p_batt_discharge / b.eta_discharge) * dt_h

            remaining_deficit = deficit - p_batt_discharge
            if grid_available:
                p_grid_import = remaining_deficit
            else:
                p_unmet = remaining_deficit  # blackout - battery and grid both can't cover it

        # Clamp tiny floating point drift.
        self.soc_kwh = min(max(self.soc_kwh, b.soc_min_kwh - 1e-9), b.soc_max_kwh + 1e-9)

        return {
            "household": self.name,
            "p_pv": p_pv,
            "p_load": p_load,
            "p_batt_charge": p_batt_charge,
            "p_batt_discharge": p_batt_discharge,
            "p_grid_import": p_grid_import,
            "p_grid_export": p_grid_export,
            "p_pv_curtailed": p_pv_curtailed,
            "p_unmet": p_unmet,
            "grid_available": grid_available,
            "soc_kwh": self.soc_kwh,
            "soc_frac": self.soc_kwh / b.capacity_kwh,
        }

    def simulate(self, pv_series: np.ndarray, load_series: np.ndarray, dt_h: float,
                 grid_available=None) -> pd.DataFrame:
        """
        Run the household through a full PV/load time series.

        grid_available: None (default - grid always available, unchanged
        Phase 1-3 behaviour) or a boolean array the same length as
        pv_series/load_series (see loadshedding.loadshedding_schedule).
        """
        assert len(pv_series) == len(load_series), "PV and load series must be the same length"
        if grid_available is None:
            grid_available = np.ones(len(pv_series), dtype=bool)
        assert len(grid_available) == len(pv_series), "grid_available must match the series length"

        rows = [self.step(pv, load, dt_h, ga)
                for pv, load, ga in zip(pv_series, load_series, grid_available)]
        df = pd.DataFrame(rows)
        df.index.name = "step"

        df["battery_shareable_kw"] = self._battery_shareable_kw(
            df, np.asarray(pv_series), np.asarray(load_series), dt_h, grid_available
        )
        return df

    def _battery_shareable_kw(self, df: pd.DataFrame, pv: np.ndarray, load: np.ndarray,
                               dt_h: float, grid_available: np.ndarray) -> np.ndarray:
        """See the battery-aware sharing note in this module's docstring.
        Pure post-hoc annotation - reads df, never mutates it or self.soc_kwh."""
        b = self.battery
        deficit = np.maximum(0.0, load - pv)

        outage_kwh = float(np.sum(deficit[~grid_available]) * dt_h)

        hours = (np.arange(len(pv)) * dt_h) % 24
        evening = (hours >= EVENING_PEAK_HOURS[0]) & (hours < EVENING_PEAK_HOURS[1])
        evening_kwh = float(np.sum(deficit[evening]) * dt_h)

        reserve_floor_kwh = min(b.capacity_kwh, outage_kwh + evening_kwh)

        soc = df["soc_kwh"].to_numpy()
        own_discharge = df["p_batt_discharge"].to_numpy()
        headroom_kw = np.maximum(0.0, b.max_discharge_kw - own_discharge)

        shareable_kwh = np.clip(np.minimum(soc - reserve_floor_kwh, soc / 3.0), 0.0, None)
        shareable_kw = shareable_kwh / dt_h if dt_h > 0 else np.zeros_like(shareable_kwh)
        return np.minimum(shareable_kw, headroom_kw)


def check_energy_conservation(df: pd.DataFrame, atol: float = 1e-6) -> pd.Series:
    """
    Returns the per-timestep bus power imbalance:
        (in) p_pv + p_grid_import + p_batt_discharge + p_unmet
        - (out) p_load + p_grid_export + p_batt_charge + p_pv_curtailed
    Should be ~0 at every step. Raises if any step exceeds atol. Uses .get()
    with a 0 default for p_pv_curtailed/p_unmet so this also works on older
    DataFrames that predate load-shedding support.
    """
    lhs = df["p_pv"] + df["p_grid_import"] + df["p_batt_discharge"] + df.get("p_unmet", 0)
    rhs = df["p_load"] + df["p_grid_export"] + df["p_batt_charge"] + df.get("p_pv_curtailed", 0)
    imbalance = lhs - rhs
    bad = imbalance.abs() > atol
    if bad.any():
        raise AssertionError(
            f"Energy conservation violated at {bad.sum()} step(s), "
            f"max |imbalance| = {imbalance.abs().max():.3e} kW"
        )
    return imbalance
