"""
Phase 2b — real household load data (PROJECT_STRUCTURE.md section 4.2, data class B).

Two candidate sources were checked (see docs/PROJECT_STRUCTURE.md for links):

1. Low Carbon London (UK Power Networks / London Datastore) - 5,567 real London
   households, half-hourly kWh, Nov 2011-Feb 2014, Creative Commons Attribution
   4.0, no registration needed, ~4.5MB per partitioned file. This is the source
   implemented and tested below (load_low_carbon_london / real_load_profile).

2. UCT DataFirst - Domestic Electrical Load Metering, Hourly Data 1994-2014
   (https://www.datafirst.uct.ac.za/dataportal/index.php/catalog/759) - South
   African households, produced by UCT's own Energy Research Centre. This is
   the more contextually relevant source (your own university, your own
   country) and worth pursuing, but it's "licensed use, available with
   restrictions" - needs a free DataFirst account + accepting a data use
   agreement, and the values are Amps (not kWh) aggregated hourly, so getting
   to power needs an assumed voltage (P = VI, ~230V nominal single-phase in
   South Africa - fitting, since that's exactly the P=VI relationship the
   sensing node (Phase 7) will measure directly). No parser is written for it
   yet because the exact column layout of the licensed download couldn't be
   verified without an account - once you've registered and downloaded a
   sample, send the column headers and this gets a dedicated loader the same
   way Low Carbon London has one below.

Neither source can be fetched automatically from this sandboxed environment
(same restriction as pv_model.fetch_nasa_power_ghi) - download on your own
machine and point these functions at the local file.
"""

import numpy as np
import pandas as pd

# Known column names across the London Datastore CSV and its common mirrors
# (e.g. the Kaggle "refactored" version renames a couple of columns).
_LCL_ID_COLS = ["LCLid", "LCL_id", "household_id"]
_LCL_TIME_COLS = ["DateTime", "tstp", "timestamp"]
_LCL_VALUE_COLS = ["KWH/hh (per half hour) ", "KWH/hh (per half hour)", "energy(kWh/hh)", "kwh"]


def _first_matching_column(columns, candidates, what):
    for c in candidates:
        if c in columns:
            return c
    raise ValueError(
        f"Could not find a {what} column. Looked for {candidates}, "
        f"found columns: {list(columns)}"
    )


def load_low_carbon_london(path: str, household_ids: list = None) -> pd.DataFrame:
    """
    Load one (partitioned) Low Carbon London CSV into wide format: index is a
    half-hourly DatetimeIndex, columns are household IDs, values are average
    power in kW over that half hour (converted from the raw kWh-per-half-hour
    energy reading).

    `household_ids`: optional subset to keep (the raw files can contain many
    households; filtering early keeps memory sane).
    """
    df = pd.read_csv(path)
    id_col = _first_matching_column(df.columns, _LCL_ID_COLS, "household ID")
    time_col = _first_matching_column(df.columns, _LCL_TIME_COLS, "timestamp")
    value_col = _first_matching_column(df.columns, _LCL_VALUE_COLS, "energy value")

    df[time_col] = pd.to_datetime(df[time_col])
    df[value_col] = pd.to_numeric(df[value_col], errors="coerce")

    if household_ids:
        df = df[df[id_col].isin(household_ids)]
    if df.empty:
        raise ValueError("No rows left after filtering - check household_ids / file contents")

    wide_kwh = df.pivot_table(index=time_col, columns=id_col, values=value_col)
    wide_kwh = wide_kwh.sort_index()

    # kWh over a 30-minute interval -> average kW over that interval.
    wide_kw = wide_kwh / 0.5
    return wide_kw


def resample_to_dt_h(wide_kw: pd.DataFrame, dt_h: float) -> pd.DataFrame:
    """
    Resample a wide (time x household) power DataFrame to the simulation's
    timestep. Upsampling (finer dt_h than the source) forward-fills, which is
    the right assumption for step-wise metered averages; downsampling means-
    aggregates.
    """
    native_minutes = (wide_kw.index[1] - wide_kw.index[0]).total_seconds() / 60
    target_minutes = dt_h * 60
    rule = pd.Timedelta(minutes=target_minutes)

    if target_minutes <= native_minutes:
        return wide_kw.resample(rule).ffill().interpolate(limit_direction="both")
    return wide_kw.resample(rule).mean()


def real_load_profile(wide_kw: pd.DataFrame, household_id, n_steps: int, dt_h: float,
                       start: str = None, max_missing_frac: float = 0.05) -> np.ndarray:
    """
    Extract a single household's load as a plain kW array of length n_steps,
    at the requested dt_h, starting at `start` (or the earliest available
    timestamp for that household if not given). Small gaps are interpolated;
    raises if more than `max_missing_frac` of the requested window is missing
    (silently synthesising a big chunk of "real" data would defeat the point).
    """
    if household_id not in wide_kw.columns:
        raise KeyError(f"Household '{household_id}' not in this dataset "
                        f"(available: {list(wide_kw.columns)[:10]}...)")

    series = wide_kw[household_id].dropna(how="all")
    resampled = resample_to_dt_h(series.to_frame(household_id), dt_h)[household_id]

    if start is None:
        start = resampled.index[0]
    start = pd.Timestamp(start)
    idx = pd.date_range(start=start, periods=n_steps, freq=pd.Timedelta(minutes=dt_h * 60))

    window = resampled.reindex(idx)
    missing_frac = window.isna().mean()
    if missing_frac > max_missing_frac:
        raise ValueError(
            f"Household '{household_id}' is missing {missing_frac:.1%} of the "
            f"requested window starting {start} - pick a different start date "
            f"or household (max allowed: {max_missing_frac:.0%})"
        )

    window = window.interpolate(limit_direction="both")
    return window.to_numpy()
