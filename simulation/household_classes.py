"""
Synthetic household classes (PROJECT_STRUCTURE.md section 4.2, data class C).

Each class is a preset of PV capacity, battery size, and load-shape parameters
representing a distinct consumption/generation pattern. These exist so the
community simulation engine (Phase 2) can be tested under heterogeneous
conditions without needing a real multi-household dataset for every household.
"""

from dataclasses import dataclass, asdict
import numpy as np

from simulation.households import BatteryParams

HOUSEHOLD_CLASS_PRESETS = {
    "daytime_worker": dict(
        pv_capacity_kw=2.5,
        battery_capacity_kwh=4.0,
        load=dict(base_kw=0.25, morning_peak_kw=1.0, evening_peak_kw=2.2, daytime_plateau_kw=0.0),
    ),
    "work_from_home": dict(
        pv_capacity_kw=3.0,
        battery_capacity_kwh=5.0,
        load=dict(base_kw=0.30, morning_peak_kw=0.6, evening_peak_kw=1.5, daytime_plateau_kw=0.8),
    ),
    "high_energy": dict(
        pv_capacity_kw=3.5,
        battery_capacity_kwh=5.0,
        load=dict(base_kw=0.60, morning_peak_kw=1.8, evening_peak_kw=3.2, daytime_plateau_kw=0.3),
    ),
    "pv_heavy": dict(
        pv_capacity_kw=6.0,
        battery_capacity_kwh=4.0,
        load=dict(base_kw=0.30, morning_peak_kw=1.0, evening_peak_kw=1.8, daytime_plateau_kw=0.0),
    ),
    "battery_heavy": dict(
        pv_capacity_kw=3.0,
        battery_capacity_kwh=13.5,
        load=dict(base_kw=0.30, morning_peak_kw=1.0, evening_peak_kw=2.0, daytime_plateau_kw=0.0),
    ),
}


@dataclass
class HouseholdConfig:
    name: str
    household_class: str
    pv_capacity_kw: float
    battery: BatteryParams
    load_params: dict
    load_array: np.ndarray = None  # if set, overrides load_params (real data - see real_load_data.py)


def make_household_config(name: str, household_class: str, jitter: float = 0.0,
                           rng: np.random.Generator = None) -> HouseholdConfig:
    """
    Build a HouseholdConfig from a class preset. `jitter` (e.g. 0.15) randomly
    perturbs every numeric parameter by +/-jitter fraction so households of
    the same class aren't identical clones - pass an rng for reproducibility.
    """
    if household_class not in HOUSEHOLD_CLASS_PRESETS:
        raise ValueError(f"Unknown household class '{household_class}'. "
                          f"Choices: {list(HOUSEHOLD_CLASS_PRESETS)}")
    preset = HOUSEHOLD_CLASS_PRESETS[household_class]
    rng = rng or np.random.default_rng()

    def perturb(value):
        if jitter <= 0:
            return value
        return value * (1 + rng.uniform(-jitter, jitter))

    pv_capacity_kw = perturb(preset["pv_capacity_kw"])
    battery_capacity_kwh = perturb(preset["battery_capacity_kwh"])
    load_params = {k: perturb(v) if v > 0 else v for k, v in preset["load"].items()}

    battery = BatteryParams(capacity_kwh=battery_capacity_kwh)

    return HouseholdConfig(
        name=name,
        household_class=household_class,
        pv_capacity_kw=pv_capacity_kw,
        battery=battery,
        load_params=load_params,
    )


def make_household_config_from_real_load(name: str, load_array: np.ndarray, pv_capacity_kw: float,
                                          battery_capacity_kwh: float = 5.0,
                                          household_class: str = "real_data") -> HouseholdConfig:
    """
    Build a HouseholdConfig around a real measured load array (see
    real_load_data.py) instead of a synthetic preset. PV is still supplied by
    the clear-sky/synthetic model, since load datasets like Low Carbon London
    don't come paired with solar generation for the same meter.
    """
    return HouseholdConfig(
        name=name,
        household_class=household_class,
        pv_capacity_kw=pv_capacity_kw,
        battery=BatteryParams(capacity_kwh=battery_capacity_kwh),
        load_params={},
        load_array=np.asarray(load_array),
    )


def build_community_configs(class_mix: dict, seed: int = 42, jitter: float = 0.15) -> list:
    """
    class_mix: e.g. {"daytime_worker": 3, "work_from_home": 2, "pv_heavy": 1}.
    Returns a list of HouseholdConfig, named H1, H2, ... in the order given.
    """
    rng = np.random.default_rng(seed)
    configs = []
    i = 1
    for household_class, count in class_mix.items():
        for _ in range(count):
            configs.append(make_household_config(f"H{i}", household_class, jitter=jitter, rng=rng))
            i += 1
    return configs
