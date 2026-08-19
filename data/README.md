# data/

Real household load data goes here (gitignored if large - see below). Nothing
in this folder is required for the tests or demos to run; they all work on
synthetic/clear-sky data out of the box.

## Option 1: Low Carbon London (ready to use, no registration)

5,567 real London households, half-hourly kWh, Creative Commons Attribution 4.0.

1. Download the "168 separate CSV files" zip from London Datastore:
   https://data.london.gov.uk/dataset/smartmeter-energy-use-data-in-london-households/
   (direct link to the partitioned version: look for "low-carbon-london-data-168-files").
2. Unzip just one of the 168 files (~4.5MB each, ~1M rows, many households) into this folder,
   e.g. `data/lcl_block_0.csv`.
3. Use it:

   ```python
   from simulation.real_load_data import load_low_carbon_london, real_load_profile
   from simulation.household_classes import make_household_config_from_real_load

   wide = load_low_carbon_london("data/lcl_block_0.csv")
   household_id = wide.columns[0]  # or pick a specific LCLid
   load = real_load_profile(wide, household_id, n_steps=288, dt_h=5/60, start="2013-01-15")
   cfg = make_household_config_from_real_load("R1", load, pv_capacity_kw=3.0)
   ```

## Option 2: UCT DataFirst - South African Domestic Electrical Load (ideal, needs registration)

Produced by UCT's own Energy Research Centre - the contextually correct dataset
for this project (South African households, not UK).
https://www.datafirst.uct.ac.za/dataportal/index.php/catalog/759

- Free DataFirst account required, plus accepting a data use agreement
  ("licensed use, available with restrictions" - not a fully open download).
- Values are **Amps**, hourly-aggregated, not kWh - convert to power with
  P (kW) = I (A) x 230V / 1000, assuming nominal SA single-phase voltage and
  unity power factor (note this assumption in the report).
- No parser exists yet for this one (couldn't verify the exact column layout
  without an account) - once downloaded, send the column headers and
  `simulation/real_load_data.py` gets a `load_datafirst_delmh()` function
  alongside `load_low_carbon_london()`.

## Don't commit large raw files

Add any large downloaded CSVs to `.gitignore` (e.g. `data/*.csv`) rather than
committing them - keep the repo to code + small fixtures. A line for this is
already there if you uncomment it; ask before committing anything over a few MB.
