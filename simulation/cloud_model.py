"""
Stochastic cloud model - synthetic clear-sky index time series.

Purpose. `pv_model.clearsky_pv_profile()` produces a clear-sky irradiance
profile: physically correct diurnal and seasonal shape, but a cloudless sky
every single day. That is the right default for comparing allocation
mechanisms (every mechanism sees the identical generation profile, so any
difference between them is the mechanism and not the weather), but it is the
wrong input for two other purposes:

  1. The PV emulator (PROJECT_STRUCTURE.md subsystem 4.11), whose entire
     reason for existing is to reproduce *changing* conditions - sunny, cloud,
     cloud passing, partial shading - repeatably in a lab.
  2. Any claim about how the sharing mechanisms behave under realistic
     generation variability rather than an idealised bell curve.

This module supplies the missing variability as a *clear-sky index*

    k(t) = GHI_actual(t) / GHI_clearsky(t),

a dimensionless multiplier applied to the clear-sky profile. Working in k
rather than in absolute irradiance is the standard approach in the synthetic
irradiance literature, and it separates cleanly: the deterministic astronomy
(sun position, air mass, season) stays in the clear-sky model, while this
module contributes only the stochastic atmospheric part.

IMPORTANT - this is opt-in. Nothing here changes the default behaviour of
`clearsky_pv_profile()`, and the Phase 3/4/5 sweep results were all produced
under clear sky. Introducing cloud into those comparisons would invalidate
them against their committed artifacts, so cloud is passed explicitly where
it is wanted and nowhere else.

Model structure. Two nested processes, because cloud variability is not a
single phenomenon:

  * A *regime* process (semi-Markov). The sky is in one of three broad states
    - clear, scattered cloud, or overcast - and persists in each for a
    randomly drawn dwell time before switching. This captures the fact that
    weather has structure at the scale of tens of minutes to hours: a cloudy
    morning tends to stay cloudy for a while rather than flickering.

  * A *within-regime* process (Ornstein-Uhlenbeck). Inside a regime, k
    fluctuates around that regime's characteristic mean, mean-reverting with
    a regime-specific time constant. This is what produces individual cloud
    passages, and the time constant is what sets how fast irradiance ramps.

The two-level structure matters. A single-level noise process either gives
unrealistically fast flicker (if tuned for cloud passages) or misses cloud
passages entirely (if tuned for daily weather). Regimes and passages are
different timescales and are modelled as such.

Cloud enhancement. The scattered regime permits k > 1. This is not an
artifact: irradiance measured at the ground genuinely exceeds the clear-sky
value at the edges of cumulus cloud, because direct beam plus light scattered
forward off the cloud flank arrive together. Peaks around 1.2-1.3 are
routinely measured. A model that only ever attenuates would understate both
peak currents and the ramp rates a real system must handle, so the ceiling in
the scattered regime is set above unity deliberately.

Limitations, stated plainly:
  * Parameters are physically motivated but not fitted to measured South
    African data. Fitting regime dwell times and k-distributions to SAURAN
    (the Southern African Universities Radiometric Network, 1-minute GHI from
    ground stations across the region) would make this defensible as a model
    *of Cape Town* rather than a model of plausible cloud in general. That is
    identified further work, and the module is structured so that only the
    REGIMES table and transition matrix would need to change.
  * A single k is applied to the whole array. Real partial shading has spatial
    structure across a panel and produces a distorted I-V curve with multiple
    local maxima, which a scalar multiplier cannot represent.
  * No diffuse/direct split: k scales plane-of-array irradiance as a whole.
    Adequate for energy accounting; not adequate for modelling the change in
    diffuse fraction under cloud.
"""

import numpy as np

# Regime parameters.
#
# k_mean / k_std   - the clear-sky index this regime fluctuates around, and
#                    its stationary spread.
# k_min / k_max    - hard bounds. Note k_max > 1 for scattered (cloud-edge
#                    enhancement); clear is capped just above 1 since a
#                    cloudless sky has nothing to reflect extra light off.
# tau_min          - mean-reversion time constant in MINUTES. This is what
#                    controls ramp speed: small tau gives the fast swings of
#                    broken cloud, large tau the slow drift of a settled sky.
# dwell_min        - mean time spent in this regime before switching, minutes.
REGIMES = {
    "clear": {
        "k_mean": 0.97, "k_std": 0.02, "k_min": 0.85, "k_max": 1.02,
        "tau_min": 30.0, "dwell_min": 120.0,
    },
    "scattered": {
        # The interesting one: wide spread, fast time constant, and a ceiling
        # above unity so cloud-edge enhancement can occur.
        "k_mean": 0.68, "k_std": 0.20, "k_min": 0.18, "k_max": 1.30,
        "tau_min": 8.0, "dwell_min": 45.0,
    },
    "overcast": {
        "k_mean": 0.28, "k_std": 0.07, "k_min": 0.08, "k_max": 0.55,
        "tau_min": 20.0, "dwell_min": 90.0,
    },
}

# The OU process is integrated at this resolution (minutes) regardless of the
# timestep the caller asks for, then block-averaged down. Two reasons:
#
#   * Correctness. An OU process decorrelates over tau. Sampling it at a
#     timestep coarser than tau yields uncorrelated values - white noise -
#     which is physically wrong, since real irradiance is strongly correlated
#     minute to minute. Integrating finely and averaging reproduces what a
#     real instrument reports, because a 5-minute irradiance figure IS a
#     5-minute average, not an instantaneous sample.
#   * Consistency across resolutions. The simulation runs at 5 minutes and the
#     emulator profile at 10 seconds; both should be views of the same
#     underlying weather, differing only in how much detail survives
#     averaging. Averaging correctly reduces variance at coarse resolution,
#     which is exactly what measured data does.
#
# Set to a fraction of the shortest regime time constant so the fastest
# dynamics are always resolved before averaging.
INTERNAL_DT_MIN = 0.5

REGIME_NAMES = ("clear", "scattered", "overcast")

# Transition probabilities on leaving a regime (rows sum to 1, diagonal 0 -
# persistence is handled by the dwell time, not by self-transition).
# Clear and overcast both tend to pass through scattered rather than switching
# to each other directly, which is how skies actually behave.
TRANSITIONS = {
    "clear":     {"clear": 0.00, "scattered": 0.85, "overcast": 0.15},
    "scattered": {"clear": 0.45, "scattered": 0.00, "overcast": 0.55},
    "overcast":  {"clear": 0.15, "scattered": 0.85, "overcast": 0.00},
}

# Long-run share of each regime, used to pick the starting state so a short
# simulation isn't biased by always beginning in the same sky.
STATIONARY = {"clear": 0.45, "scattered": 0.35, "overcast": 0.20}

# Named presets for the emulator. A demo wants a specific kind of day, not a
# random one, so these pin the regime sequence instead of sampling it.
SCENARIOS = {
    "clear_day":      ["clear"],
    "overcast_day":   ["overcast"],
    "partly_cloudy":  ["clear", "scattered", "clear", "scattered", "clear"],
    "clearing":       ["overcast", "scattered", "clear"],
    "deteriorating":  ["clear", "scattered", "overcast"],
    "broken_cloud":   ["scattered"],
}


def _sample_regime_sequence(rng, total_min, scenario=None):
    """
    Build a list of (regime_name, duration_minutes) covering total_min.

    With `scenario`, the regime order is fixed and only the durations vary,
    which is what makes a demo reproducible in kind ("this is a partly cloudy
    day") while still not being identical every run. Without it, regimes are
    sampled from TRANSITIONS as a semi-Markov chain.
    """
    segments = []
    elapsed = 0.0

    if scenario is not None:
        names = SCENARIOS[scenario]
        # Split the day evenly between the named regimes, then jitter each
        # boundary so the transitions don't land at suspiciously round times.
        base = total_min / len(names)
        for name in names:
            dur = max(1.0, base * rng.uniform(0.7, 1.3))
            segments.append((name, dur))
            elapsed += dur
        # Rescale to land exactly on total_min.
        scale = total_min / elapsed
        return [(n, d * scale) for n, d in segments]

    current = rng.choice(REGIME_NAMES, p=[STATIONARY[n] for n in REGIME_NAMES])
    while elapsed < total_min:
        # Exponential dwell: memoryless, so the regime has no built-in notion
        # of "due to change", which is the appropriate default absent data.
        dur = rng.exponential(REGIMES[current]["dwell_min"])
        dur = max(dur, 2.0)
        segments.append((current, dur))
        elapsed += dur
        probs = [TRANSITIONS[current][n] for n in REGIME_NAMES]
        current = rng.choice(REGIME_NAMES, p=probs)
    return segments


def _regime_parameter_tracks(segments, n_steps, dt_min):
    """
    Expand the regime segment list into per-step parameter arrays.

    Returned as arrays rather than looked up per step so the OU integration
    below stays vectorisable and readable.
    """
    mu = np.empty(n_steps)
    sigma = np.empty(n_steps)
    tau = np.empty(n_steps)
    lo = np.empty(n_steps)
    hi = np.empty(n_steps)

    step = 0
    for name, dur_min in segments:
        n = int(round(dur_min / dt_min))
        if n <= 0:
            continue
        end = min(step + n, n_steps)
        p = REGIMES[name]
        mu[step:end] = p["k_mean"]
        sigma[step:end] = p["k_std"]
        tau[step:end] = p["tau_min"]
        lo[step:end] = p["k_min"]
        hi[step:end] = p["k_max"]
        step = end
        if step >= n_steps:
            break

    # A short simulation can finish mid-segment; pad with the last regime.
    if step < n_steps:
        p = REGIMES[segments[-1][0]] if segments else REGIMES["clear"]
        mu[step:] = p["k_mean"]
        sigma[step:] = p["k_std"]
        tau[step:] = p["tau_min"]
        lo[step:] = p["k_min"]
        hi[step:] = p["k_max"]

    return mu, sigma, tau, lo, hi


def synthesize_clearsky_index(n_steps: int, dt_h: float, seed: int = None,
                               scenario: str = None) -> np.ndarray:
    """
    Generate a clear-sky index series k(t), one value per simulation step.

    Returns an array of length n_steps with values in roughly [0.08, 1.30].
    Multiply a clear-sky irradiance profile by this to obtain a cloudy one.

    `seed` makes the result reproducible, which matters for two reasons: an
    experiment must be repeatable, and the PV emulator has to replay the exact
    same day on demand to compare hardware measurements against the simulated
    expectation.

    `scenario` selects a named preset from SCENARIOS (e.g. "partly_cloudy")
    instead of sampling the weather randomly. Use it for demonstrations, where
    the point is to show a specific effect rather than to sample a
    distribution.
    """
    if n_steps <= 0:
        return np.zeros(0)
    if scenario is not None and scenario not in SCENARIOS:
        raise ValueError(
            f"unknown scenario {scenario!r}; available: {sorted(SCENARIOS)}")

    rng = np.random.default_rng(seed)
    dt_min = dt_h * 60.0
    total_min = n_steps * dt_min

    # Integrate finely, then average down to the requested resolution - see
    # INTERNAL_DT_MIN for why this is not merely a refinement.
    oversample = max(1, int(np.ceil(dt_min / INTERNAL_DT_MIN)))
    dt_fine = dt_min / oversample
    n_fine = n_steps * oversample

    segments = _sample_regime_sequence(rng, total_min, scenario)
    mu, sigma, tau, lo, hi = _regime_parameter_tracks(segments, n_fine, dt_fine)

    k = np.empty(n_fine)
    k[0] = np.clip(mu[0], lo[0], hi[0])

    # Ornstein-Uhlenbeck, Euler-Maruyama. The noise term is scaled by
    # sqrt(2*dt/tau) so that sigma is the *stationary* standard deviation of
    # the underlying continuous process, independent of the integration step.
    noise = rng.standard_normal(n_fine)
    for i in range(1, n_fine):
        dt_over_tau = min(dt_fine / tau[i], 1.0)
        drift = dt_over_tau * (mu[i] - k[i - 1])
        diffusion = sigma[i] * np.sqrt(2.0 * dt_over_tau) * noise[i]
        k[i] = np.clip(k[i - 1] + drift + diffusion, lo[i], hi[i])

    if oversample == 1:
        return k
    return k.reshape(n_steps, oversample).mean(axis=1)


def cloudy_pv_profile(n_steps: int, dt_h: float, date: str, capacity_kw: float,
                       seed: int = None, scenario: str = None, **kwargs) -> np.ndarray:
    """
    Convenience wrapper: a cloudy PV power profile in kW.

    Equivalent to calling pv_model.clearsky_pv_profile() with a synthesised
    clear-sky index. Keyword arguments are forwarded to that function (tilt,
    azimuth, temperature range, and so on).

    Note that the cloud multiplier is applied to plane-of-array *irradiance*,
    not to output power, so reduced irradiance also reduces cell temperature
    and therefore slightly improves panel efficiency - a real second-order
    effect that scaling power directly would miss.
    """
    from simulation.pv_model import clearsky_pv_profile

    k = synthesize_clearsky_index(n_steps, dt_h, seed=seed, scenario=scenario)
    return clearsky_pv_profile(n_steps, dt_h, date, capacity_kw,
                                clearsky_index=k, **kwargs)


def ramp_statistics(k: np.ndarray, dt_h: float) -> dict:
    """
    Summarise how aggressively a generated profile ramps.

    Ramp rate is the quantity that actually sizes the PV emulator's hardware:
    the source has to be able to slew its current limit at least as fast as
    the profile demands, and the sensing node has to sample fast enough to see
    it. Reported per minute so the numbers are comparable across timesteps.
    """
    if len(k) < 2:
        return {"max_ramp_per_min": 0.0, "p95_ramp_per_min": 0.0,
                "mean_k": float(k.mean()) if len(k) else 0.0,
                "min_k": float(k.min()) if len(k) else 0.0,
                "max_k": float(k.max()) if len(k) else 0.0,
                "enhancement_fraction": 0.0}

    dt_min = dt_h * 60.0
    ramps = np.abs(np.diff(k)) / dt_min
    return {
        "max_ramp_per_min": float(ramps.max()),
        "p95_ramp_per_min": float(np.percentile(ramps, 95)),
        "mean_k": float(k.mean()),
        "min_k": float(k.min()),
        "max_k": float(k.max()),
        # Share of the day spent meaningfully above clear-sky - the
        # cloud-enhancement periods, which are brief but set the peak current
        # the emulator and the sensing front-end must tolerate. The threshold
        # is 1.05 rather than 1.0 so that ordinary scatter around a clear
        # sky's k ~ 0.97 is not counted as an enhancement event.
        "enhancement_fraction": float(np.mean(k > 1.05)),
    }
