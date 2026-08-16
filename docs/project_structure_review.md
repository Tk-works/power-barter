# Review of the Proposed Project Structure

## Verdict

Endorsed as the backbone. The core call — physical prototype validates sensing/LoRa, simulation carries the community-scale energy-sharing research — is exactly what your supervisor described, and the vertical build order (single household → community → baseline → barter → optimisation → fairness → scheduling → ML → hardware → validation) is the right way to avoid drowning in a system this size. The core/optional/research triage in section 13 is also good and matches the supervisor's "don't build the inverter" boundary.

That said, it's oversized for one person in a year, and it's missing a couple of things your supervisor explicitly asked for. Below is what to keep, what to add, what to cut or merge, and what to sharpen.

## Add — these came from the supervisor and are missing from the plan entirely

**1. Commercial product / protocol survey (do this early, it's cheap).**
Supervisor explicitly assigned getting familiar with what local contractors actually install (ACDC Express, Cape Town as your scenario) and looking into what comms/settings existing lower-cost UPS/inverter products already expose for a "piggyback" controller. This is a short literature/design-factors task, not a subsystem — but it directly determines whether your sensing node design is realistic (e.g. can you actually read a consumer UPS non-invasively, or are you always going to be an external clamp meter?). Add it as a Phase 0 research task before you lock in the sensing node design.

**2. Anomaly / "ghost load" detection as a named feature.**
Supervisor gave a concrete example (an old heater that silently kept drawing power, someone leaving an iron plugged in) and called it out as a feature the system should support. The proposed structure's "Alerts" list has "unusual consumption" buried as one line item — promote this to a first-class feature next to the barter/scheduling logic, since you already have the circuit-level current data needed for it and it's a strong, easy talking point in the report ("system also functions as a fault/waste detector").

## Sharpen — right idea, needs to be more specific

**3. Frame sensing and sharing around a DC bus, not a generic AC line.**
The supervisor's own framing was "let's stick with DC — how do you share a DC line between two houses?", consistent with your pre-meeting notes about 12V/24V distribution. The proposed sensing subsystem just says "current sensor, voltage sensing" without specifying which side of the system you're measuring. Pin this down explicitly: the node measures the DC side (battery/PV bus), not AC mains. That's a cleaner, safer, and more tractable measurement problem for an ESP32-S3 anyway, and it matches what was actually agreed.

**4. Physical switching/control (item 24, "optional/extension") — keep it optional, but be explicit it's simulated only.**
Supervisor was unambiguous: no inverter, no UPS, no switch box hardware. If you want to demonstrate "control," do it as a simulated relay/switch decision in the coordination engine, or at most a bench-level low-voltage relay toggled by a signal — never framed as a deliverable. The plan already lists this as optional, just tighten the wording so it can't slide into scope creep.

## Cut / merge — trim scope for a one-year undergrad project

**5. Merge "centralised optimisation" and "fairness-aware allocation" into one engine.**
As written these are two separate levels (2 and 3), each described as needing its own implementation. They don't need to be: fairness-aware allocation is the same optimisation with an added fairness term and a weighting parameter (γ). Build one optimisation engine with γ as a knob — γ=0 gives you the efficiency-only benchmark, γ>0 gives you fairness-aware. This halves the optimisation implementation work while keeping the exact same comparative results (no-sharing vs. rule-based vs. optimised‑efficiency vs. optimised‑fair). Also: pick a concrete fairness metric now rather than leaving Φ abstract — Jain's fairness index or a Gini coefficient on per-household net benefit are both standard, well-documented choices and will save you a rabbit hole later.

**6. Multi-context comparison (household estate vs. campsite vs. neighborhood) — keep it, but label it clearly as a stretch goal, not a phase.**
This was the supervisor's own "publishable" suggestion, and it's genuinely cheap once the simulation engine exists (it's just different parameter sets: household count, PV/battery sizing, load profile mix). It shouldn't get its own phase number in the plan — bolt it on at the end only if time allows, framed as "additional scenario results," not core methodology.

**7. Be ruthless with the ML/forecasting phase.**
The plan already sequences this correctly (after the deterministic system works, start with moving average before anything fancier). Just don't let it expand — a moving-average or simple regression forecast for PV/load is enough to support the scheduling feature; a random forest is a nice-to-have you should only reach for if the deterministic core, barter ledger, and at least the rule-based + one optimisation-based comparison are already done and reported.

## Add as an evaluation metric, not just a build task

**8. Firmware power budget / battery life.**
The brief's own deliverable list includes "firmware for low-power operation," and the plan's Phase 9 sequence mentions a sleep step but never turns it into something you measure. Add estimated/measured sleep current and projected node battery life as a report metric alongside sensor accuracy, LoRa range, RSSI/SNR and packet loss — it's a natural, low-effort addition given you already have the hardware in hand for the range tests.

## Net effect on scope

Trimmed core sequence:

1. Research: existing product/protocol landscape (short, early)
2. Single-household energy model (PV, load, battery, grid — conservation must hold)
3. Scale to a community of simulated households (real irradiance/load data + synthetic household classes)
4. Baseline (no sharing) vs. rule-based barter vs. one parametrised optimisation engine (γ = 0 → efficiency, γ > 0 → fairness)
5. Points ledger / settlement layer
6. Scheduling (future energy requests)
7. Simple forecasting (moving average / regression) feeding the dashboard and scheduling check
8. Dashboard (community / household / barter / schedule / alerts, including ghost-load detection)
9. Physical sensing node: ESP32‑S3 + DC-side current/voltage sensing + LoRa → gateway → server → database → dashboard
10. Validation: sensor accuracy vs. reference meter, LoRa range/RSSI/SNR/packet loss/latency, node power budget, algorithm comparison (metrics table from the original plan is good as-is)
11. Stretch only if time remains: multi-context comparison, ML beyond simple forecasting, expanded scalability testing (50–100+ households)

Tech stack recommendations in the original (ESP32-S3 + Arduino/ESP-IDF, raw LoRa, Python/FastAPI backend, SQLite, NumPy/Pandas/SciPy for simulation, SciPy or Pyomo for optimisation, React or Plotly Dash for frontend) are all reasonable and don't need changing.
