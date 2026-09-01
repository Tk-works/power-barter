"""
Phase 2 — PV generation from solar irradiance (real environmental data, per
PROJECT_STRUCTURE.md section 4.2, data class A).

Primary path: clearsky_pv_profile() uses a clear-sky (Ineichen-Perez) irradiance
model via pvlib, tied to Cape Town's real latitude/longitude and the simulated
date. This is a standard, citable approach in PV literature - it produces
physically correct diurnal and *seasonal* irradiance shapes (winter vs. summer
peak irradiance genuinely differ) without needing a live weather-data feed, so
it runs identically offline, in a sandboxed environment, or on your machine.

Secondary path: fetch_nasa_power_ghi() pulls real *measured* historical
irradiance from NASA POWER for a given date range - closer to "real data" in
the strictest sense, but it requires reaching an external API. This was not
reachable during development (sandboxed network only allowlists a few domains
like PyPI, not arbitrary data APIs) - run it from your own machine/PyCharm,
where normal internet access should reach power.larc.nasa.gov fine, then cache
the result to data/ and load it with load_cached_ghi() instead of the
clear-sky model. Swapping one for the other is a one-line change in
community.py; nothing downstream needs to know which source was used.
"""

import os
import numpy as np
import pandas as pd

CAPE_TOWN_LAT = -33.9249
CAPE_TOWN_LON = 18.4241
CAPE_TOWN_TZ = "Africa/Johannesburg"


def clearsky_pv_profile(n_steps: int, dt_h: float, date: str, capacity_kw: float,
                         lat: float = CAPE_TOWN_LAT, lon: float = CAPE_TOWN_LON,
                         tz: str = CAPE_TOWN_TZ, tilt: float = None, azimuth: float = 0,
                         temp_air_c: tuple = (12, 24), noct_c: float = 45.0,
                         gamma_pdc: float = -0.003,
                         clearsky_index=None) -> np.ndarray:
    """
    PV DC power (kW) for a `capacity_kw` array over `n_steps` starting at
    midnight on `date`, using pvlib's clear-sky model + PVWatts DC model.

    tilt defaults to abs(latitude) (a common rule-of-thumb for a fixed array).
    azimuth=0 means north-facing, correct for a Southern Hemisphere site like
    Cape Town (the equator-facing direction). temp_air_c is a crude (min, max)
    diurnal ambient temperature range used only to estimate cell heating - a
    placeholder until real weather data is wired in; it does not affect the
    irradiance calculation itself.

    clearsky_index optionally applies cloud. It is a per-step multiplier
    k(t) = GHI_actual/GHI_clearsky, typically from
    cloud_model.synthesize_clearsky_index(); a scalar is also accepted. It is
    applied to plane-of-array irradiance *before* the temperature and PVWatts
    steps, so that reduced irradiance correctly reduces cell temperature too
    (which slightly raises efficiency) rather than just scaling output power.
    Values above 1.0 are permitted and physically meaningful - see
    cloud_model's note on cloud-edge enhancement.

    Default is None, meaning clear sky, so every existing caller and every
    committed Phase 3/4/5 sweep artifact reproduces unchanged. Cloud is opt-in
    precisely because introducing it silently would invalidate those results
    against their tagged snapshots.
    """
    import pvlib
    from pvlib.location import Location

    if tilt is None:
        tilt = abs(lat)

    loc = Location(lat, lon, tz=tz)
    times = pd.date_range(start=pd.Timestamp(date, tz=tz), periods=n_steps,
                           freq=pd.Timedelta(minutes=dt_h * 60))

    clearsky = loc.get_clearsky(times, model="ineichen")
    solpos = loc.get_solarposition(times)

    poa = pvlib.irradiance.get_total_irradiance(
        surface_tilt=tilt, surface_azimuth=azimuth,
        solar_zenith=solpos["apparent_zenith"], solar_azimuth=solpos["azimuth"],
        dni=clearsky["dni"], ghi=clearsky["ghi"], dhi=clearsky["dhi"],
    )
    poa_global = poa["poa_global"].clip(lower=0).to_numpy()

    if clearsky_index is not None:
        k = np.asarray(clearsky_index, dtype=float)
        if k.ndim == 0:
            k = np.full(n_steps, float(k))
        elif len(k) != n_steps:
            raise ValueError(
                f"clearsky_index has length {len(k)}, expected {n_steps}")
        if np.any(k < 0):
            raise ValueError("clearsky_index must be non-negative")
        poa_global = np.clip(poa_global * k, 0, None)

    hours = np.arange(n_steps) * dt_h
    hod = hours % 24
    t_min, t_max = temp_air_c
    temp_air = t_min + (t_max - t_min) * np.clip(np.sin(np.pi * (hod - 6) / 12), 0, 1)
    temp_cell = temp_air + (noct_c - 20) / 800 * poa_global

    pdc_w = pvlib.pvsystem.pvwatts_dc(poa_global, temp_cell, pdc0=capacity_kw * 1000,
                                       gamma_pdc=gamma_pdc)
    pdc_kw = np.asarray(pdc_w) / 1000
    return np.clip(pdc_kw, 0, None)


def fetch_nasa_power_ghi(start_date: str, end_date: str,
                          lat: float = CAPE_TOWN_LAT, lon: float = CAPE_TOWN_LON,
                          cache_path: str = None) -> pd.Series:
    """
    Fetch real measured hourly GHI (W/m^2) from NASA POWER for [start_date, end_date]
    (format 'YYYYMMDD'). Requires outbound internet access to power.larc.nasa.gov.

    If cache_path is given and already exists, loads from there instead of the
    network. If a fetch is performed and cache_path is given, the result is
    cached for next time.
    """
    if cache_path and os.path.exists(cache_path):
        df = pd.read_csv(cache_path, index_col=0, parse_dates=True)
        return df["ghi"]

    import requests

    url = (
        "https://power.larc.nasa.gov/api/temporal/hourly/point"
        f"?parameters=ALLSKY_SFC_SW_DWN&community=RE&longitude={lon}&latitude={lat}"
        f"&start={start_date}&end={end_date}&format=JSON"
    )
    try:
        resp = requests.get(url, timeout=20)
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:
        raise RuntimeError(
            "Could not reach NASA POWER (power.larc.nasa.gov). This is expected "
            "in network-restricted environments; run this from a machine with "
            "normal internet access, e.g. your PyCharm terminal. "
            f"Underlying error: {exc}"
        ) from exc

    raw = payload["properties"]["parameter"]["ALLSKY_SFC_SW_DWN"]
    idx = pd.to_datetime(list(raw.keys()), format="%Y%m%d%H")
    ghi = pd.Series(list(raw.values()), index=idx, name="ghi").sort_index()
    ghi = ghi.clip(lower=0)

    if cache_path:
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        ghi.to_frame().to_csv(cache_path)

    return ghi
