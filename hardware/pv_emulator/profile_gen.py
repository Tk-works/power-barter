"""
PV emulator - convert an irradiance profile into source setpoints.
PROJECT_STRUCTURE.md subsystem 4.11.

WHY THIS IS A CURRENT PROFILE, NOT A VOLTAGE PROFILE
----------------------------------------------------
The emulator is often described informally as replaying a "solar voltage
profile". That framing is misleading and would produce hardware that does not
behave like a panel, so it is worth being precise about the physics before any
circuit is built.

For a photovoltaic panel:

  * Short-circuit current scales very nearly *linearly* with irradiance.
    Halve the sunlight, halve the available current.
  * Open-circuit voltage depends on irradiance only *logarithmically*, and is
    affected far more strongly by cell temperature. Going from full sun to
    heavy cloud moves Voc by a few percent; going from a cold morning to a hot
    afternoon moves it by considerably more.

So when a cloud passes over a real array, what collapses is the current. The
voltage barely moves. A source replaying a voltage profile would therefore
misrepresent the single most important thing the emulator exists to
reproduce, and a battery or MPPT downstream would respond to it quite
differently than it would to a real panel.

The quantity driven by the irradiance profile is consequently the source's
*current limit*, with voltage left to settle wherever the connected load puts
it.

WHAT A CV/CC SOURCE CAN AND CANNOT REPRODUCE
--------------------------------------------
A bench supply in constant-voltage/constant-current mode produces a
rectangular I-V characteristic: it holds V until the load demands more than
the current limit, then holds I and lets V collapse. A real panel's
characteristic has a *knee* - current is roughly flat, then rolls over
smoothly through the maximum power point before voltage falls away.

The rectangular approximation captures the dominant effect (current limiting
that tracks irradiance) and is entirely adequate for exercising the sensing
node, the energy accounting and the LoRa pipeline. It is *not* adequate if the
claim being made is that the emulator reproduces panel behaviour under a
varying load, because a downstream MPPT would find no distinct maximum power
point to track - every operating point on the flat top looks equally good
until the corner.

`iv_curve()` below implements the single-diode model so that this gap can be
quantified rather than assumed, and so that the DAC/MOSFET route (Route B in
PROJECT_STRUCTURE.md 4.11) has a target characteristic to shape towards if the
knee turns out to matter.

Run directly to generate a profile:
    python -m hardware.pv_emulator.profile_gen
"""

import os
from dataclasses import dataclass, asdict

import numpy as np

# Reference conditions for panel ratings (Standard Test Conditions).
G_STC = 1000.0      # W/m^2
T_STC = 25.0        # degrees C
BOLTZMANN_Q = 8.617333e-5   # k/q, volts per kelvin


@dataclass
class PanelSpec:
    """
    Datasheet parameters for the panel being emulated.

    Defaults describe a small 100 W, 12 V-class module - a realistic choice
    for a bench demonstration, and low enough voltage and current to be safe
    to work with in a lab.
    """
    name: str = "generic-100W-12V"
    p_mpp_w: float = 100.0
    v_oc_v: float = 21.6
    i_sc_a: float = 6.20
    v_mpp_v: float = 17.5
    i_mpp_a: float = 5.71
    cells_series: int = 36
    # Temperature coefficients, fraction per degree C. Current rises slightly
    # with temperature; voltage falls considerably. The asymmetry is why
    # panels lose power when hot.
    alpha_isc: float = +0.0005
    beta_voc: float = -0.0030
    ideality: float = 1.2
    noct_c: float = 45.0


def cell_temperature(irradiance, t_ambient_c, noct_c=45.0):
    """
    Estimate cell temperature from irradiance and ambient, via the NOCT model.

    Included because Voc is more sensitive to temperature than to irradiance,
    so a setpoint table that ignored temperature would get the voltage wrong
    by more than the cloud effect it is trying to represent.
    """
    return np.asarray(t_ambient_c) + (noct_c - 20.0) / 800.0 * np.asarray(irradiance)


def operating_point(irradiance, t_cell_c, spec: PanelSpec = None):
    """
    Panel operating parameters at a given irradiance and cell temperature.

    Returns a dict of arrays: i_sc, v_oc, i_mpp, v_mpp, p_mpp.

    Current terms scale linearly with irradiance; the voltage term carries the
    logarithmic irradiance dependence plus the (dominant) linear temperature
    dependence. These are the standard first-order engineering approximations,
    accurate enough to set a source's limits and to size hardware, though not
    a substitute for a full single-diode fit.
    """
    spec = spec or PanelSpec()
    g = np.asarray(irradiance, dtype=float)
    t = np.asarray(t_cell_c, dtype=float)
    g_ratio = np.clip(g / G_STC, 0.0, None)
    dt = t - T_STC

    # Linear in irradiance, mild positive temperature coefficient.
    i_sc = spec.i_sc_a * g_ratio * (1.0 + spec.alpha_isc * dt)
    i_mpp = spec.i_mpp_a * g_ratio * (1.0 + spec.alpha_isc * dt)

    # Thermal voltage of the series string, used for the log irradiance term.
    v_thermal = spec.cells_series * spec.ideality * BOLTZMANN_Q * (t + 273.15)

    # log(0) guard: below this irradiance the panel produces nothing useful
    # and the logarithm would diverge.
    with np.errstate(divide="ignore", invalid="ignore"):
        log_term = np.where(g_ratio > 1e-6, np.log(np.maximum(g_ratio, 1e-6)), 0.0)

    v_oc = spec.v_oc_v * (1.0 + spec.beta_voc * dt) + v_thermal * log_term
    v_mpp = spec.v_mpp_v * (1.0 + spec.beta_voc * dt) + v_thermal * log_term

    # In darkness the panel is simply off; clamp rather than reporting the
    # negative voltages the log term would otherwise produce.
    dark = g_ratio <= 1e-6
    v_oc = np.where(dark, 0.0, np.clip(v_oc, 0.0, None))
    v_mpp = np.where(dark, 0.0, np.clip(v_mpp, 0.0, None))
    i_sc = np.where(dark, 0.0, i_sc)
    i_mpp = np.where(dark, 0.0, i_mpp)

    return {
        "i_sc_a": i_sc, "v_oc_v": v_oc,
        "i_mpp_a": i_mpp, "v_mpp_v": v_mpp,
        "p_mpp_w": i_mpp * v_mpp,
    }


def iv_curve(irradiance, t_cell_c, spec: PanelSpec = None, n_points=200):
    """
    Single-diode I-V characteristic at one operating condition.

    Exists so the rectangular CV/CC approximation can be compared against the
    real curve shape rather than assumed adequate - and so that, if the knee
    does matter, Route B's control loop has a target to shape towards.

    Uses the simplified single-diode model (series and shunt resistance
    neglected), which reproduces the characteristic knee while remaining
    explicit rather than requiring a numerical fit.
    """
    spec = spec or PanelSpec()
    g_ratio = float(np.clip(irradiance / G_STC, 0.0, None))
    if g_ratio <= 1e-6:
        v = np.linspace(0.0, 0.0, n_points)
        return v, np.zeros(n_points)

    t = float(t_cell_c)
    v_thermal = spec.cells_series * spec.ideality * BOLTZMANN_Q * (t + 273.15)
    i_ph = spec.i_sc_a * g_ratio * (1.0 + spec.alpha_isc * (t - T_STC))
    v_oc = spec.v_oc_v * (1.0 + spec.beta_voc * (t - T_STC)) + v_thermal * np.log(g_ratio)
    v_oc = max(v_oc, 1e-3)

    # I = Iph - I0*(exp(V/Vt) - 1), with I0 fixed by I(Voc) = 0.
    i_0 = i_ph / (np.exp(v_oc / v_thermal) - 1.0)
    v = np.linspace(0.0, v_oc, n_points)
    i = i_ph - i_0 * (np.exp(v / v_thermal) - 1.0)
    return v, np.clip(i, 0.0, None)


def build_setpoint_table(irradiance, dt_h, t_ambient_c=25.0, spec: PanelSpec = None):
    """
    Turn an irradiance series into a table of source setpoints.

    Returns a dict of arrays including time, irradiance, cell temperature and
    the current/voltage limits the source should hold at each instant.

    `i_limit_a` is the setpoint that carries the cloud information and is the
    one the source must slew; `v_limit_v` moves slowly and is included so the
    source's voltage does not sit unrealistically high during cloud.
    """
    spec = spec or PanelSpec()
    g = np.asarray(irradiance, dtype=float)
    n = len(g)
    t_cell = cell_temperature(g, t_ambient_c, spec.noct_c)
    op = operating_point(g, t_cell, spec)

    return {
        "t_h": np.arange(n) * dt_h,
        "irradiance_w_m2": g,
        "t_cell_c": t_cell,
        # Current limit tracks Isc: the source should be able to deliver what
        # the panel could, with the load deciding where on the curve it sits.
        "i_limit_a": op["i_sc_a"],
        "v_limit_v": op["v_oc_v"],
        "i_mpp_a": op["i_mpp_a"],
        "v_mpp_v": op["v_mpp_v"],
        "p_mpp_w": op["p_mpp_w"],
    }


def hardware_requirements(table, dt_h):
    """
    Derive what the emulator hardware must actually be capable of.

    This is the output that decides whether a given bench supply or MOSFET
    stage is adequate: a source that cannot slew its current limit as fast as
    the profile demands will silently low-pass filter the cloud transients,
    turning the interesting part of the experiment into a smooth curve.
    """
    i = table["i_limit_a"]
    v = table["v_limit_v"]
    dt_s = dt_h * 3600.0

    di = np.abs(np.diff(i)) / dt_s if len(i) > 1 else np.zeros(1)

    return {
        "i_max_a": float(np.max(i)),
        "v_max_v": float(np.max(v)),
        "p_max_w": float(np.max(table["p_mpp_w"])),
        "max_current_slew_a_per_s": float(np.max(di)),
        "p95_current_slew_a_per_s": float(np.percentile(di, 95)),
        # A source whose step response settles slower than this will visibly
        # round off the profile's own steps. One tenth of the step interval is
        # the usual rule of thumb for the settling being negligible.
        "max_settling_time_ms": float(1000.0 * dt_s * 0.1),
        "profile_step_s": float(dt_s),
    }


def write_csv(table, path):
    """
    Write the setpoint table as CSV.

    Deliberately plain: a bench supply's own sequencing software, a Python
    driver over SCPI/USB, or the ESP32 in Route B can all read this. Keeping
    the emulator's input a simple file is what allows the profile source to
    change - stochastic model now, SAURAN measurements later - without the
    hardware side knowing or caring.
    """
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    keys = list(table)
    rows = zip(*[np.asarray(table[k]) for k in keys])
    with open(path, "w", encoding="utf-8") as f:
        f.write(",".join(keys) + "\n")
        for row in rows:
            f.write(",".join(f"{v:.6g}" for v in row) + "\n")
    return path


def main():
    import sys
    sys.path.insert(0, os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..")))
    from simulation.cloud_model import synthesize_clearsky_index, ramp_statistics
    from simulation.pv_model import clearsky_pv_profile

    # One day at 10 s resolution. Fine enough to resolve genuine cloud ramps,
    # which a 5-minute simulation timestep would average away entirely.
    dt_h = 10.0 / 3600.0
    n_steps = int(24 / dt_h)
    spec = PanelSpec()

    print(f"Panel: {spec.name}  {spec.p_mpp_w:.0f} W  "
          f"Voc {spec.v_oc_v} V  Isc {spec.i_sc_a} A")
    print(f"Profile: {n_steps} steps at {dt_h*3600:.0f} s\n")

    for scenario in ("clear_day", "partly_cloudy", "broken_cloud", "overcast_day"):
        k = synthesize_clearsky_index(n_steps, dt_h, seed=42, scenario=scenario)

        # Clear-sky POA irradiance, recovered from a 1 kW array's output at
        # unit efficiency, then modulated by the cloud index.
        clear_kw = clearsky_pv_profile(n_steps, dt_h, "2024-01-15", 1.0)
        irradiance = clear_kw * G_STC  # 1 kW array ~ 1 kW at 1000 W/m^2
        irradiance = irradiance * k

        table = build_setpoint_table(irradiance, dt_h, t_ambient_c=25.0, spec=spec)
        req = hardware_requirements(table, dt_h)
        stats = ramp_statistics(k, dt_h)

        out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "profiles", f"{scenario}.csv")
        write_csv(table, out)

        print(f"--- {scenario} ---")
        print(f"  k: mean {stats['mean_k']:.2f}  range "
              f"{stats['min_k']:.2f}-{stats['max_k']:.2f}  "
              f"above clear-sky {100*stats['enhancement_fraction']:.1f}% of the time")
        print(f"  peak: {req['i_max_a']:.2f} A, {req['v_max_v']:.1f} V, "
              f"{req['p_max_w']:.0f} W")
        print(f"  current slew: max {req['max_current_slew_a_per_s']:.3f} A/s, "
              f"p95 {req['p95_current_slew_a_per_s']:.3f} A/s")
        print(f"  -> {out}\n")


if __name__ == "__main__":
    main()
