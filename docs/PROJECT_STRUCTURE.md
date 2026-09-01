# Power Barter — Project Structure

**LoRa-Based Distributed PV Monitoring and "Power Barter" Management System for Community Microgrids**

This is the canonical reference for the build. It supersedes the earlier draft — it folds in the supervisor's meeting guidance and the scope trims from the review. Everything we build in this chat should trace back to a line item here.

## 1. One-line framing

A DC-side household energy model + community simulation engine that compares energy-sharing mechanisms (no sharing → rule-based barter → optimised, efficiency vs. fairness), backed by a small physical ESP32-S3 + LoRa sensing prototype that validates the measurement and communication layer only. Simulation carries the research contribution; hardware carries the "this is real and it works" proof.

## 2. Scope boundaries

**Core — must work:**
1. Product/protocol survey (ACDC Express–type commercial landscape, Cape Town scenario, existing UPS/inverter comms options) — short research task, done early, feeds the design-factors section of the lit review
2. Single-household energy model: PV, load, battery, grid, DC bus — energy conservation must hold
3. Community simulation engine: N households, real irradiance/load data + synthetic household classes
4. Coordination engine: no-sharing baseline, rule-based barter, one parametrised optimisation engine (γ = 0 → efficiency benchmark, γ > 0 → fairness-aware)
5. Points ledger / settlement layer
6. Dashboard: community / household / barter / alerts (including ghost-load / abnormal-consumption detection)
7. ESP32-S3 sensing node measuring the DC bus (battery/PV side), not AC mains — one node working end-to-end first, then expand toward two-three nodes (supervisor is sourcing two additional boards outside the project budget, per Meeting 2)
7a. Programmable/emulated PV source feeding the sensing node's PV channel in the lab, so PV profiles (sunny, cloud, cloud passing, partial shading) are repeatable rather than dependent on actual weather — see subsystem 4.11. Agreed with supervisor at Meeting 2; not in the original brief.
8. LoRa communication: node → gateway
9. Gateway/server/database
10. LoRa performance testing: range, RSSI, SNR, packet loss, latency
11. Sensor accuracy testing vs. a reference meter
12. Firmware power budget: sleep current, projected node battery life

**Research component — this is the actual contribution/argument of the report:**
13. Comparative study: no-sharing vs. rule-based vs. optimised-efficiency vs. optimised-fair
14. Scalability sweep in simulation (5 → 10 → 20 → 50 households)
15. Efficiency/fairness trade-off analysis (γ sweep)

**Optional / stretch — only after everything above is solid, in priority order:**
16. Scheduling engine (future energy requests, feasibility check against PV/battery/load forecast)
17. Simple forecasting (moving average or regression) feeding the dashboard and the scheduling check
18. Multi-context comparison (housing estate vs. campsite vs. small neighborhood — just different simulation parameter sets)
19. ML/pattern recognition beyond simple forecasting
20. **Two-node COTS physical barter demo** — a second complete rig (cheap off-the-shelf PV panel/power bank, an inverter/UPS chosen specifically for exposing monitoring data — current draw, charging state — over an interface an ESP32/Pi can read, plus DC wiring between the two) so the points ledger runs against real power moving between two emulated households, not just simulated numbers. Supervisor-funded if pursued (confirm current budget — see `docs/sw5_prior_correspondence.md`). Possible test venues floated: a weekend camping trip, or a longer rooftop deployment on Menzies with lab officer safety sign-off. This is the fuller version of item 7's single sensing node, not a replacement for it — only take this on once the core list and single-node validation are solid.

**Out of scope — explicitly, per supervisor:**
- Designing or building an inverter, UPS, or physical switch box from scratch (COTS units with a data interface are fine, and expected if the item 20 stretch goal is pursued — see `docs/sw5_prior_correspondence.md`)
- Connecting to or testing on a real housing estate
- Any physical AC-side control, including real grid synchronisation — a real inverter/converter connected to AC mains would need to lock onto grid phase, and connecting mismatched AC sources can cause serious electrical problems. Simulate this side rather than build it (confirmed explicitly at Meeting 2); not just a scope-trim convenience, a safety-driven boundary.

## 3. Architecture

```
                              POWER BARTER SYSTEM
                                      |
            +-------------------------+-------------------------+
            |                         |                         |
            v                         v                         v
    SENSING & COMMS            SIMULATION ENGINE           RESEARCH LAYER
   (physical validation)       (community-scale)         (product/protocol
            ^                         |                     survey, design
      PV Emulator               Households (N)               factors)
   (programmable/scripted    PV / Load / Battery / Grid
    sunny/cloud/shading       Real + synthetic data
    profiles - lab-only,            |
    Meeting 2)                      |
            |                       |
            v                       |
      ESP32-S3 node                 |
      DC current/voltage            |
      sensing                       |
      LoRa TX                       |
            |                       |
            v                       v
      LoRa Gateway  ------->  ENERGY DATA LAYER
            |                       |
            v                       v
         SERVER / API <-------------+
            |
      +-----+------------------+-------------------+
      |                        |                    |
      v                        v                    v
   Database          COORDINATION ENGINE      Forecasting (stretch)
                              |
      +-----------------------+-----------------------+
      |                       |                        |
      v                       v                        v
  No-Sharing            Rule-Based Barter      Optimisation Engine (γ)
  (baseline)                                    γ = 0 → efficiency
                                                 γ > 0 → fairness-aware
      +-----------------------+-----------------------+
                              |
                              v
                      POWER ALLOCATION
                              |
                              v
                    BARTER LEDGER / POINTS
                              |
                              v
                          DASHBOARD
        (community / household / barter / schedule / alerts,
                incl. ghost-load detection)
```

## 4. Subsystems

**4.1 Household energy model** — `P_PV(t)`, `P_load(t)`, `SOC(t)`, `P_grid(t)`, `P_share(t)`. DC bus framing throughout (12V/24V), not AC mains. This is the foundational unit everything else scales from.

**4.2 Community simulation engine** — instantiates N households with heterogeneous PV/battery/load. Data sources:
(a) real irradiance — clear-sky (Ineichen-Perez) model via pvlib, tied to Cape Town's real lat/lon (`simulation/pv_model.py`, implemented Phase 2); NASA POWER real-measured irradiance is wired up as an upgrade path but needs a machine with normal internet access to fetch;
(b) real household load shapes — Low Carbon London (5,567 real UK households, half-hourly, open CC-BY 4.0, implemented in `simulation/real_load_data.py`) is the ready-to-use source; UCT DataFirst's own Domestic Electrical Load Metering dataset (South African households, produced by UCT's Energy Research Centre — https://www.datafirst.uct.ac.za/dataportal/index.php/catalog/759) is the contextually ideal source but needs a free account + data use agreement and a parser once the column layout is confirmed — see `data/README.md` for both;
(c) synthetic household classes — daytime worker, work-from-home, high-energy, PV-heavy, battery-heavy (`simulation/household_classes.py`), used as the default and always available with no external dependency.

**4.3 Coordination engine** — three tiers, not four:
- No-sharing (reference case)
- Rule-based barter: `alpha_i(t) = D_i(t) / sum_j D_j(t)`, `E_i_share(t) = alpha_i(t) * E_surplus(t)`
- Optimisation engine with fairness knob: minimise `C_community + gamma * Phi(S_1...S_N)`, where Phi is Jain's fairness index or a Gini coefficient on per-household net benefit (pick one, define it now, don't leave it abstract). γ=0 reduces to the pure efficiency benchmark; sweeping γ produces the efficiency/fairness trade-off curve that is the project's central result.

These tiers are built as interchangeable mechanisms, not a linear replacement chain — see section 9 for the convention that keeps the rule-based barter engine (Phase 4) fully intact and swappable once the optimisation engine (Phase 5) exists alongside it.

**4.4 Points ledger** — `Points_i = k * (E_given_i - E_received_i)`, baseline. Kept as a separate settlement layer sitting on top of whatever the coordination engine allocates — don't let it become the point of the project; it's bookkeeping, not the contribution.

**4.5 Dashboard** — community view (aggregate power/PV/load/battery/grid/surplus), household view (own power/PV/SOC/consumption/points), barter view (offers, requests, transaction history), alerts (grid unstable, battery low, energy shortage, surplus available, **and ghost-load / abnormal consumption** — the "device left drawing power" case from the supervisor's heater story).

**4.6 Sensing node** — XIAO ESP32-S3 + current/voltage sensing on the DC bus + LoRa transceiver. Pipeline: acquisition → filtering → `P = VI` → energy accumulation (`E = ∫P dt`) → packet formation → LoRa TX → sleep. Deliberately does not touch AC mains or attempt inverter integration — that survey work (section 2, item 1) tells you what's realistic to read non-invasively if you go there at all.

**4.7 LoRa link** — raw LoRa (not LoRaWAN, unless a reason emerges to need it). Parameters to sweep: spreading factor, bandwidth, coding rate, TX power, packet size. Metrics to log: RSSI, SNR, packet loss, range, latency, node energy consumption per transmission. Duty-cycle constraint from the packet format: at the default 36-byte/60s cadence, SF11/SF12 exceed a 1% ISM duty-cycle allowance (see `docs/PACKET_FORMAT.md` section 5) — the sweep must lengthen the interval at those spreading factors, not hold 60s throughout. RTL-SDR inspection of the raw PHY waveform was floated by the supervisor at Meeting 2 as an option — explicitly low-priority/optional, don't let it distract from getting the link itself working.

**4.8 Gateway / server / database** — gateway receives LoRa packets, forwards to a FastAPI server, which writes to SQLite (Postgres only if SQLite genuinely becomes a bottleneck, which is unlikely at this scale) and exposes the same API the simulation and dashboard consume.

**4.9 Forecasting (stretch)** — moving average or simple regression on PV/load, feeding the scheduling feasibility check. No ML beyond this unless the deterministic core, ledger, and at least the rule-based + one optimisation comparison are already done and written up.

**4.10 Scheduling (stretch)** — household submits `energy request + date/time + amount + priority`; system checks against PV/battery/load forecast + existing commitments to estimate feasibility.

**4.11 PV emulator** — added at Meeting 2, not in the original brief. A controllable DC source feeding the sensing node's PV channel with scripted or programmed voltage/power profiles (sunny, cloud, cloud passing, partial shading), so the physical demo is repeatable in a lab rather than dependent on actual weather. Numbered out of signal-flow order deliberately (see section 3's diagram for where it actually sits — upstream of 4.6) so adding it doesn't renumber any existing cross-referenced subsystem.

Two implementation routes, not mutually exclusive — start with whichever is available:
- **Route A — bench/programmable power supply.** If one is accessible, this is close to zero build effort: script the profiles as a sequence of voltage/current setpoints. Preferred starting point if the lab has one.
- **Route B — low-cost custom circuit.** ESP32 → DAC → transistor/MOSFET stage → controlled DC output, as a small dedicated PCB. More build effort, but the piece the supervisor called "potentially publishable" — a controlled, repeatable lab representation of PV behaviour instead of hoping for suitable weather. Possible collaboration with a PhD student already doing related emulated-PV work (unconfirmed, follow up by email).

**Design caveat worth deciding early, before committing to a circuit**: a real PV panel's I-V curve has a knee — current stays roughly constant as voltage varies, until it collapses sharply near the max-power point. A plain DAC-into-a-transistor stage naturally behaves as a voltage source, not that curve shape. A scripted step profile (sunny → cloud → recovers) is achievable either way and is probably sufficient for validating the sensing/comms pipeline. Reproducing the I-V knee itself — so the emulator also behaves correctly *under a varying load*, not just at open circuit — is a materially harder circuit problem and is what would make Route B closer to the "publishable" framing. Decide which one is actually being promised before scoping the build.

Feeds subsystem 4.6 (sensing node) directly; does not appear in the coordination engine or simulation — it exists purely to make the physical demo's PV input controllable.

## 5. Tech stack

- **Firmware:** ESP32-S3, C/C++, Arduino framework (or ESP-IDF if finer power control is needed later)
- **LoRa:** raw LoRa radio library
- **Backend:** Python, FastAPI
- **Database:** SQLite
- **Simulation:** Python, NumPy, Pandas, SciPy, Matplotlib
- **Optimisation:** SciPy optimisation or Pyomo; CVXPY only if the formulation outgrows them
- **Frontend:** Plotly Dash (fastest path to a working research dashboard) or React + TypeScript if a more polished app is wanted and time allows

## 6. Repository layout

```
power-barter/
  firmware/            ESP32-S3 sensing node (PlatformIO or Arduino sketch)
  hardware/
    pv_emulator/        PV emulator design notes, DAC/MOSFET circuit if Route B is built
  gateway/              LoRa gateway service
  backend/
    app/
      models/           household/energy data models
      coordination/      no-sharing, rule-based, optimisation engine
      ledger/           points/settlement logic
      forecasting/       stretch: moving average / regression
    tests/
  simulation/
    households.py       household + community classes
    engine.py           simulation runner
    scenarios/          parameter sets (household counts, context comparisons)
  dashboard/            Dash or React app
  data/                 irradiance, load profiles, synthetic generators
  docs/                 report drafts, design notes, this file
```

## 7. Build order (this is the roadmap for this chat)

1. Single-household energy model — PV/load/battery/grid, verify energy conservation
2. Scale to a community — 1 → 5 → 20+ simulated households, real + synthetic data feeding in
3. Baseline: no-sharing outcomes (grid imports/exports, PV self-consumption)
4. Rule-based barter: surplus/deficit detection → allocation → exchange → points → ledger
5. Optimisation engine with γ knob (efficiency ↔ fairness), reproduces baseline + rule-based as reference points
6. Dashboard wired to simulation output (community/household/barter/alerts, incl. ghost-load)
7. Physical sensing node: ESP32-S3 DC-side sensing → LoRa TX, fed by a programmable/emulated PV source in the lab (subsystem 4.11), not a real panel — one node working end-to-end first, then expand toward two-three nodes
8. Gateway/server/database receiving real node data, feeding the same dashboard
9. Validation: sensor accuracy vs. reference meter, LoRa range/RSSI/SNR/packet loss/latency, node power budget
10. Comparative results write-up: no-sharing vs. rule-based vs. optimised-efficiency vs. optimised-fair, plus scalability sweep
11. Stretch, only if time remains: scheduling, forecasting, multi-context comparison

## 8. Evaluation matrix

| Metric | No Sharing | Rule-Based | Optimised (γ=0) | Optimised (γ>0, fair) |
|---|---|---|---|---|
| Grid imports | ✓ | ✓ | ✓ | ✓ |
| PV self-consumption | ✓ | ✓ | ✓ | ✓ |
| Community cost | ✓ | ✓ | ✓ | ✓ |
| Individual benefit | ✓ | ✓ | ✓ | ✓ |
| Fairness (Jain's / Gini) | ✓ | ✓ | ✓ | ✓ |
| Computation time | ✓ | ✓ | ✓ | ✓ |
| Scalability (5→50 households) | ✓ | ✓ | ✓ | ✓ |

Plus, separately, the hardware/comms validation set: sensor accuracy, LoRa range, RSSI, SNR, packet loss, latency, node battery life.

## 9. Mechanism interchangeability & workflow conventions

Phase 4 (rule-based barter) and Phase 5 (optimisation engine) are not a linear replacement — both need to stay runnable side by side so results can be compared and so testing/dashboard work can switch between them freely. Convention, fixed now before Phase 5 starts:

- **Common interface.** Every allocation mechanism consumes the same inputs (`step_totals`, `classified` from `simulation/barter.py`'s classification step) and returns the same shaped output (per-household energy received/given per timestep). `metrics.py`, the settlement layer, and eventually the dashboard are written against that shape, not against a specific mechanism.
- **One file per mechanism, never overwritten.** Rule-based barter lives permanently in `simulation/barter.py` as `rule_based_allocate()`. The optimisation engine gets its own file, `simulation/optimization.py`, with `optimized_allocate()`. Phase 5 does not edit or replace Phase 4's algorithm.
- **A small registry for one-line switching.** `MECHANISMS = {"rule_based": rule_based_allocate, "optimized": optimized_allocate}` — comparison sweeps, tests, and the dashboard select by name.
- **Separate output artifacts.** `phase4_barter_sweep.csv`/`.png` and `phase5_optimization_sweep.csv`/`.png` never overwrite each other, so the Phase 10 write-up can compare them side by side.
- **Git tag at the end of each phase.** Once a phase's sub-components are complete and tested, tag the commit (e.g. `git tag phase4-complete`) before starting the next phase's code. This gives a permanent, named snapshot to check out or diff against, independent of what happens afterward.

## 10. Report thesis

"I developed a distributed LoRa-based DC-side monitoring prototype, validated its sensing and communication performance experimentally, and built a simulation framework to compare energy-sharing mechanisms — quantifying the efficiency/fairness trade-off across no-sharing, rule-based, and optimised allocation in a community with heterogeneous PV generation, demand, and storage."
