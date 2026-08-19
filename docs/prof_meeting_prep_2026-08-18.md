# Meeting prep — scope check-in, 18 Aug 2026

## What to say first: the pitch

"I've built a DC-side household energy model and a community simulation engine that compares energy-sharing mechanisms — no sharing, rule-based barter, and an optimisation engine that trades off community efficiency against fairness between households. That's backed by a small physical ESP32-S3 + LoRa sensing prototype that validates measurement and communication, not the coordination logic itself. Simulation carries the research contribution; hardware proves the sensing/comms layer is real."

## What's built so far

- Single-household energy model: PV, load, battery, grid on a DC bus, with an energy-conservation check that passes to floating-point precision.
- Community simulation engine: runs a mix of household classes (daytime worker, work-from-home, high-energy, PV-heavy, battery-heavy) through a shared time index, aggregates to community level.
- Real Cape Town PV generation via a clear-sky (Ineichen-Perez) irradiance model tied to actual lat/lon — correctly shows winter vs. summer differences, not an arbitrary curve.
- Started wiring in real household load data (Low Carbon London, open UK dataset) as a swap-in for the synthetic load profiles, household by household.
- 27 automated tests passing; GitHub repo with a phase-by-phase roadmap.

## Where I'm envisioning this ends up

A community simulation that runs four allocation mechanisms — no-sharing baseline, rule-based barter, and an optimisation engine with a fairness knob (γ=0 efficiency-only, γ>0 fairness-aware) — over a scalability sweep (5 to 50 households), reporting grid import/export, PV self-consumption, community cost, individual benefit, and a fairness index (Jain's or Gini) for each. Alongside that, a physical ESP32-S3 node measuring DC-side current/voltage, transmitting over LoRa to a gateway/server, validated against a reference meter and characterised for range/RSSI/SNR/packet loss/latency and battery life. A dashboard ties it together: community/household/barter views plus alerts, including a "ghost load" / abnormal-consumption detector.

## Questions to ask

**Scope & direction**
- Does this match what you had in mind for SW-5, or am I off track anywhere?
- Is the four-way comparison (no-sharing / rule-based / optimised-efficiency / optimised-fair) the right research framing, or did you have a different angle in mind for the "efficiency vs. fairness" argument?
- Is 5-50 households a credible range for the scalability results, or should I be aiming bigger/smaller?

**Hardware & funding**
- I saw in an earlier email thread for this project slot that there might be funding available for a two-rig physical demo — PV panel, an inverter/UPS with a readable data interface, ESP32, DC-linked between two emulated households so the points ledger runs against real power flow. Does that apply to my project too, and is there a budget figure to work with?
- Do you have specific COTS inverter/UPS products in mind that expose usable monitoring data (Modbus, serial, an API), or is that purely mine to research?
- Is the camping-trip / Menzies-rooftop test idea still something you'd want me to pursue, or was that specific to a different student's plan?

**Data**
- Is it acceptable to pair real UK household load data (Low Carbon London) with modelled Cape Town PV, or do you want me to push harder on getting the UCT DataFirst South African load dataset (registration + data use agreement required) — and could you help expedite that access given it's UCT's own data?

**Logistics**
- Did the group meeting for all your BSE4022 students happen, or is that still to come?
- What's the next checkpoint/deliverable and when is it due — proposal document, literature review draft, progress report?
- Any required report structure or template I should be writing to from the start rather than retrofitting later?
