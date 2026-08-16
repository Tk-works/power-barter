"""
Phase 1 — single-household energy model.

DC-bus framing: every power quantity here (PV, load, battery, grid) is a
power at the household's DC bus. AC/inverter conversion, real UPS behaviour,
etc. are explicitly out of scope (see PROJECT_STRUCTURE.md, section 2).

Sign convention (all powers in kW, all energies in kWh):
    p_pv              >= 0   generation
    p_load             >= 0   demand
    p_batt_charge      >= 0   power flowing INTO the battery
    p_batt_discharge   >= 0   power flowing OUT of the battery
    p_grid_import      >= 0   power drawn from the grid
    p_grid_export      >= 0   power pushed to the grid

Bus power balance (must hold at every timestep, independent of battery
round-trip efficiency, which only affects the *stored* energy accounting):

    p_pv + p_grid_import + p_batt_discharge
        == p_load + p_grid_export + p_batt_charge
"""

from dataclasses import dataclass, field
import numpy as np
import pandas as pd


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

    def step(self, p_pv: float, p_load: float, dt_h: float) -> dict:
        """
        Advance the household by one timestep.

        Control policy (Phase 1 baseline, no coordination with neighbours):
        use the battery to self-buffer surplus/deficit first, fall back to
        the grid for whatever the battery can't absorb or supply.
        """
        b = self.battery
        net = p_pv - p_load  # >0 surplus, <0 deficit

        p_batt_charge = 0.0
        p_batt_discharge = 0.0
        p_grid_import = 0.0
        p_grid_export = 0.0

        if net >= 0:
            # Surplus: try to charge the battery first.
            headroom_kwh = max(0.0, b.soc_max_kwh - self.soc_kwh)
            max_charge_by_soc = headroom_kwh / (b.eta_charge * dt_h) if dt_h > 0 else 0.0
            p_batt_charge = min(net, b.max_charge_kw, max_charge_by_soc)
            p_batt_charge = max(0.0, p_batt_charge)
            self.soc_kwh += p_batt_charge * b.eta_charge * dt_h
            p_grid_export = net - p_batt_charge
        else:
            # Deficit: try to discharge the battery first.
            deficit = -net
            available_kwh = max(0.0, self.soc_kwh - b.soc_min_kwh)
            max_discharge_by_soc = (available_kwh * b.eta_discharge) / dt_h if dt_h > 0 else 0.0
            p_batt_discharge = min(deficit, b.max_discharge_kw, max_discharge_by_soc)
            p_batt_discharge = max(0.0, p_batt_discharge)
            self.soc_kwh -= (p_batt_discharge / b.eta_discharge) * dt_h
            p_grid_import = deficit - p_batt_discharge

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
            "soc_kwh": self.soc_kwh,
            "soc_frac": self.soc_kwh / b.capacity_kwh,
        }

    def simulate(self, pv_series: np.ndarray, load_series: np.ndarray, dt_h: float) -> pd.DataFrame:
        """Run the household through a full PV/load time series."""
        assert len(pv_series) == len(load_series), "PV and load series must be the same length"
        rows = [self.step(pv, load, dt_h) for pv, load in zip(pv_series, load_series)]
        df = pd.DataFrame(rows)
        df.index.name = "step"
        return df


def check_energy_conservation(df: pd.DataFrame, atol: float = 1e-6) -> pd.Series:
    """
    Returns the per-timestep bus power imbalance:
        (in) p_pv + p_grid_import + p_batt_discharge
        - (out) p_load + p_grid_export + p_batt_charge
    Should be ~0 at every step. Raises if any step exceeds atol.
    """
    lhs = df["p_pv"] + df["p_grid_import"] + df["p_batt_discharge"]
    rhs = df["p_load"] + df["p_grid_export"] + df["p_batt_charge"]
    imbalance = lhs - rhs
    bad = imbalance.abs() > atol
    if bad.any():
        raise AssertionError(
            f"Energy conservation violated at {bad.sum()} step(s), "
            f"max |imbalance| = {imbalance.abs().max():.3e} kW"
        )
    return imbalance
