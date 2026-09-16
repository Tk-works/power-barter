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

## 2a. Scope confirmations — Meeting 3 (2026-09-07) / Meeting 4 (2026-09-08)

**Live status tracking has moved to `docs/MILESTONES.md`** — that's the up-to-date milestones/phases/tasks view; this section and section 10 below stay as historical record of what was decided at each meeting.

**Meeting 4 update:** LoRa hardware is now complete — final module + extra ESP32-S3s collected from Simon, closing the "1 pending" gap noted below. New blocker: lab programmable power supplies are analogue, not controllable from a laptop/ESP32, breaking the Route A PV-replay plan (section 4.11) — Simon is searching for a hackable old supply; building a controllable supply from a PC PSU is the fallback. See `docs/meeting4_summary.md` and `docs/MILESTONES.md` (milestone M6) for full detail. Also new: Simon wants **neighbour-level opt-in granularity**, not just whole-community join/leave — households should be able to share with specific neighbours.

Full analysis: `docs/meeting3_analysis.md`. **Where Simon and Chris differ, Simon's ruling governs — he is the primary supervisor**, not Chris (co-supervisor). Confirmed since the last update:

- **Bartering is confirmed in scope, and is now precisely defined:** households exchange non-monetary **credits**, not Rand — matches Simon's own framing (`16:02`): "not so much power management... it's kind of metering and IoT bartering type system." Already implemented as the points ledger (`points_ledger()` in `simulation/barter.py`). This resolves the Simon-vs-Chris scope conflict flagged in Meeting 3 (Chris's `51:30` suggestion that distribution/bartering is Masters-phase-two work is noted but does not govern, per the precedence rule above).
- **No physical DC bus / cross-house power transfer** — stays simulated only (Simon, `28:06`), consistent with the existing coordination-engine design.
- **Sensing node is the hardware priority**, not the DC bus: one ESP32-based node measuring PV, battery and load (three points, no subtraction — Simon, `21:17`) is the confirmed minimum deliverable. A second node is a budget-permitting stretch, not a requirement.
- **Node architecture:** one ESP32 per sensing node, plus a central ESP32 acting as LoRa gateway. The gateway forwards received packets to the existing FastAPI/SQLite backend (`backend/app/`), which retains all database, allocation and API logic — an ESP32 cannot run that backend itself. "Community manager" is therefore a system role split across two physical devices, not a claim that coordination logic runs on the ESP32.
- **Custom PV emulator circuit (Route B) dropped**, 2026-09-07 — `hardware/pv_emulator/HARDWARE_DESIGN.md` and `schematic.svg` deleted. Neither supervisor asked for a custom emulator circuit in Meeting 3; the recommended approach (Chris, `06:13`) is to measure a real small panel outdoors for a day and replay that profile on a programmable lab power supply (Route A) — see updated subsystem 4.11.
- **Rand-denominated metrics stay as the research yardstick only**, not tied to the credit ledger — needs stating explicitly in the report so it doesn't read as contradicting the "credits, not money" definition above.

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

**Design authority as of 2026-09-16: `docs/FRONTEND_ARCHITECTURE.md`** (roles, features, privacy model, RBAC matrix, page structure, technology decisions), with the staged build order in `docs/FRONTEND_ROADMAP.md`. Two corrections to the line above that emerged from that design work, recorded here so this section isn't read literally: there are **no "offers/requests"** — the implemented mechanism is pooled pro-rata allocation, not a market (confirmed with tk, 2026-09-16), so the barter view shows *allocation results and the reasoning behind them*; and **points do not purchase energy**, they record reciprocity.

**4.6 Sensing node** — XIAO ESP32-S3 + current/voltage sensing on the DC bus + LoRa transceiver. Pipeline: acquisition → filtering → `P = VI` → energy accumulation (`E = ∫P dt`) → packet formation → LoRa TX → sleep. Deliberately does not touch AC mains or attempt inverter integration — that survey work (section 2, item 1) tells you what's realistic to read non-invasively if you go there at all.

**4.7 LoRa link** — raw LoRa (not LoRaWAN, unless a reason emerges to need it). Parameters to sweep: spreading factor, bandwidth, coding rate, TX power, packet size. Metrics to log: RSSI, SNR, packet loss, range, latency, node energy consumption per transmission. Duty-cycle constraint from the packet format: at the default 36-byte/60s cadence, SF11/SF12 exceed a 1% ISM duty-cycle allowance (see `docs/PACKET_FORMAT.md` section 5) — the sweep must lengthen the interval at those spreading factors, not hold 60s throughout. RTL-SDR inspection of the raw PHY waveform was floated by the supervisor at Meeting 2 as an option — explicitly low-priority/optional, don't let it distract from getting the link itself working.

**4.8 Gateway / server / database** — gateway receives LoRa packets, forwards to a FastAPI server, which writes to SQLite (Postgres only if SQLite genuinely becomes a bottleneck, which is unlikely at this scale) and exposes the same API the simulation and dashboard consume.

**4.9 Forecasting (stretch)** — moving average or simple regression on PV/load, feeding the scheduling feasibility check. No ML beyond this unless the deterministic core, ledger, and at least the rule-based + one optimisation comparison are already done and written up.

**4.10 Scheduling (stretch)** — household submits `energy request + date/time + amount + priority`; system checks against PV/battery/load forecast + existing commitments to estimate feasibility.

**4.11 PV emulator** — added at Meeting 2, not in the original brief. A controllable DC source feeding the sensing node's PV channel with scripted or programmed voltage/power profiles (sunny, cloud, cloud passing, partial shading), so the physical demo is repeatable in a lab rather than dependent on actual weather. Numbered out of signal-flow order deliberately (see section 3's diagram for where it actually sits — upstream of 4.6) so adding it doesn't renumber any existing cross-referenced subsystem.

**Updated at Meeting 3 (2026-09-07): Route B dropped, Route A adopted.** Neither supervisor asked for a custom emulator circuit; Chris's explicit recommendation was measure-and-replay. `hardware/pv_emulator/HARDWARE_DESIGN.md` and `schematic.svg` (the Route B circuit design) have been deleted. `simulation/pv_model.py`/`cloud_model.py` stay as-is (Chris: full physics-based modelling is "too in depth" for this project) and now serve as a fallback/comparison profile source, not the primary one.

- **Route A — measure a real panel, replay on a programmable power supply (adopted).** Buy/borrow a small panel, instrument it with the same INA sensor being bought for the node anyway, leave it in the sun for a day, log the voltage/power profile, then replay that recorded day on a lab bench supply with added controlled noise for variability (Chris, `06:13`–`09:08`). A small panel profiled and scaled by area is acceptable (`14:01`). **Still to investigate:** whether the white-lab or Sasol-lab power supplies actually support programmed V/I sequences over time (`08:28`) — this is now a top-priority open item (see the Plan of Action, section 10 below).
- **Route B — custom circuit (dropped, 2026-09-07).** Was: ESP32 → DAC → transistor/MOSFET stage → controlled DC output. Never discussed or requested in Meeting 3; superseded by Route A.

Feeds subsystem 4.6 (sensing node) directly; does not appear in the coordination engine or simulation — it exists purely to make the physical demo's PV input controllable.

## 5. Tech stack

- **Firmware:** ESP32-S3, C/C++, Arduino framework (or ESP-IDF if finer power control is needed later)
- **LoRa:** raw LoRa radio library
- **Backend:** Python, FastAPI
- **Database:** SQLite
- **Simulation:** Python, NumPy, Pandas, SciPy, Matplotlib
- **Optimisation:** SciPy optimisation or Pyomo; CVXPY only if the formulation outgrows them
- **Frontend:** ~~Plotly Dash (fastest path to a working research dashboard) or React + TypeScript if a more polished app is wanted and time allows~~ — **superseded 2026-09-16: React + TypeScript (Vite, Tailwind + shadcn/ui, Recharts, session-cookie auth), see `docs/FRONTEND_ARCHITECTURE.md` section 10.** The Dash option assumed a single-user *research dashboard*; the agreed design is a two-role application with authentication and per-user data scoping, which is precisely where Dash's multi-user/RBAC story is weakest. Full comparison of rejected alternatives in that document

## 6. Repository layout

```
power-barter/
  firmware/            ESP32-S3 sensing node (PlatformIO or Arduino sketch)
  hardware/
    pv_emulator/        Route A (measure-and-replay) notes and recorded panel profiles;
                        Route B custom circuit dropped 2026-09-07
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

## 10. Plan of Action (Meeting 3, 2026-09-07)

Full detail and reasoning: `docs/meeting3_analysis.md`, section 21. Status snapshot from the same analysis (section 22): software (backend, energy models, coordination engine) is complete and tested; the physical measurement layer — the part both supervisors flagged as the real difficulty — has not been started. Nothing has been flashed to real hardware yet.

**🔴 IMMEDIATE — before the next supervisor meeting**

| # | Task | Dependency |
|---|---|---|
| 1 | ~~Write the one-page scope boundary~~ — done, see `docs/report/Power_Barter_Scope.pdf` and section 2a above | — |
| 2 | ~~One-sentence bartering definition~~ — done: non-monetary credits, see section 2a | Task 1 |
| 3 | Specify the physical test load and expected current range at PV, battery, load measurement points | None |
| 4 | Compare INA226 (1A/10A variants) vs INA219 against those ranges; select sensor + shunt | Task 3 |
| 5 | ~~Read the INA219 datasheet (conversion time, averaging); document a local sampling strategy~~ — done, see `docs/INA219_sampling_strategy.md` (on-hardware verification still pending once boards arrive) | Task 4 |
| 6 | Check white-lab / Sasol-lab power supplies: model, programmability, V/I limits, resolution | None |
| 7 | ~~Decide the fate of the custom PV emulator circuit~~ — done: dropped, see section 2a / 4.11 | Task 6 |
| 8 | Time-boxed (≤1h) check for an MCU with integrated coulomb counting | None |

**🟠 SHORT TERM**

| # | Task | Dependency |
|---|---|---|
| 9 | Find a real high-power power-path/supplementing device (start at TI BQ25xxx) | Task 2 |
| 10 | Select and price full BOM: panel, MPPT/charger, battery, sensors, load | Tasks 3, 4 |
| 11 | Decide OR-ing vs supplementing vs assume-and-simulate, incl. wasted-PV consequence of OR-ing | Tasks 1, 9 |
| 12 | Flash existing firmware to a real ESP32-S3 with a real sensor; log something | Tasks 4, 10 |
| 13 | Profile a real panel outdoors for one day; store the profile | Tasks 6, 10, 12 |
| 14 | Justify or relax the 60s transmission interval against the 2–10 min guidance | Task 5 |

**🟡 LATER**

| # | Task | Dependency |
|---|---|---|
| 15 | Add opt-in participation flag to the community model | Task 2 |
| 16 | Confirm/document the receiver-side feasibility constraint in the allocation logic | Task 2 |
| 17 | Replay the recorded PV profile through the programmable supply into the node | Tasks 12, 13 |
| 18 | Confirm node count (1 minimum, 2 stretch — see section 2a) and build accordingly | Tasks 1, 12 |
| 19 | Present the Phase 5 fairness/optimisation work to Simon; confirm it belongs in scope | Task 1 |

**If only five things get done before Meeting 4:** current-range analysis + sensor selection (task 3–4), sampling strategy (task 5), lab supply check (task 6), and one real hardware measurement (task 12) — the scope and bartering-definition items are already closed out.

## 11. Report thesis

"I developed a distributed LoRa-based DC-side monitoring prototype, validated its sensing and communication performance experimentally, and built a simulation framework to compare energy-sharing mechanisms — quantifying the efficiency/fairness trade-off across no-sharing, rule-based, and optimised allocation in a community with heterogeneous PV generation, demand, and storage."
