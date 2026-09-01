# Supervisor Meeting Notes — Power Barter Project

**Project:** LoRa-Based Distributed PV Monitoring and "Power Barter" Management System for Community Microgrids

## Scope decision (the headline outcome)

- The project is **simulation-first**. Supervisor: *"You don't really need the physical [component]... some power projects can be largely calculations and simulation based."*
- A physical prototype is a bonus, not a requirement. It makes the work "more publishable" and lets you show off "more sophisticated" UCT work, but connecting to a real housing estate's solar setup is explicitly **beyond BSE4022 scope**.
- **Do not design or build the power electronics** — no inverter, no UPS, no switch box. Supervisor was direct: *"That would be going very much off topic."*
- If a physical prototype is attempted, it stays in the lab (measurement + LoRa comms only), not in a live installation.

## What the project actually is

- Primarily a **software system**: a UI residents interact with, showing alerts, status messages (e.g. "grid unstable"), and barter/scheduling activity between neighbors.
- Core monitoring functions: current power consumption, battery levels.
- Added features supervisor specifically wants:
  - **Scheduling**: a neighbor can flag in advance that they'll need power (e.g. "I need power for an event next week") and the system evaluates whether that can be met.
  - **Pattern matching / ML** on consumption trends over time — fully doable with simulation (build a mock community, give households different consumption timing, let the system learn the pattern from the simulated data).
  - **Anomaly / "ghost load" detection**: supervisor's example — an old heater that was nominally "off" but kept silently drawing power for days, or someone forgetting to unplug an iron. A circuit that keeps drawing when nobody's home should trigger an alert. This came up as a natural extension of having circuit-level current data, not just a monitoring nicety.

## Sensing basis

- Core input is a **current/power reading per line/circuit** — a clamp-style current meter.
- You can design your own clamp meter (not hard) or use cheap off-the-shelf ones, especially for low-power 220V lines.
- Open question raised but not resolved: whether to attempt reading data directly off a UPS, and if so, what to read.
- Supervisor's framing for the architecture question: *"How can you share a DC line between two houses?"* — the design lens is DC-side sharing (12V/24V, per your own pre-meeting notes) between households, not general AC grid switching. More houses sharing the line is the ideal, and simulation makes that easy regardless of physical constraints.

## Literature / market research task (explicitly assigned, not optional)

- Get familiar with **commercial products** local contractors actually use for this kind of setup — supervisor named **ACDC Express** (a Cape Town chain with PV cells, inverters, etc.) as the reference point. Use Cape Town as your scenario.
- This isn't about buying the hardware — it's about knowing the product landscape well enough to write a short, credible "design factors" section in your lit review and to reason sensibly about interfacing with existing UPS/inverter systems.

## Microgrid literature — how deep to go

- You need working familiarity with microgrid concepts but **don't need to go deep**.
- Better use of time: focus on one household — how you'd sense different circuits, how you'd connect to/read the PV side, what data is obtainable, and how sharing/control could work conceptually.

## Deliverables sanity check (from your question to supervisor)

- No, you do not need to buy modules to physically extract UPS data as a hard requirement — simulation-based results are adequate and expandable/future-extendable.
- Thoroughness of simulation (e.g. comparing a small neighborhood vs. a camping complex vs. a larger housing estate context) is what pushes the work toward "research level" / publishable — optional, not core.

## Next steps mentioned

- Supervisor hoped to schedule a group meeting with all BSE4022 students they supervise (timing was still uncertain — "so tricky finding time").

## Meeting 2 — date not recorded

Notes below are from a ChatGPT summary of the transcript (paraphrased, not verbatim quotes — treat wording as approximate; only decisions and concrete numbers are carried into PROJECT_STRUCTURE.md).

### Scope decision (confirms, doesn't change, Meeting 1's split)

- Physical build stays bounded to sensing + comms: ESP32-S3, current/voltage sensing, LoRa. The DC bus/grid/AC-DC interface side stays simulated — supervisor explicitly agreed simulating it is acceptable and said real grid feedback/export can be left as future work if it's too much.
- **New safety reasoning for why grid-side stays simulated**: a real inverter/converter connected to AC would need to lock onto grid phase; connecting mismatched AC sources can cause serious electrical problems. This is a concrete reason, not just a scope-trim convenience — recorded in PROJECT_STRUCTURE.md's out-of-scope list.

### New: programmable/emulated PV source

- Biggest new idea from this meeting. Instead of a real panel + real weather, build or buy a controllable source that plays back voltage/power profiles (sunny / cloud / cloud passes / partial shading) into the sensing node.
- Two implementation routes discussed:
  - **A — bench/programmable power supply**, if one is available to use as-is.
  - **B — low-cost custom circuit**: ESP32 → DAC → transistor/MOSFET stage → controlled DC output. Supervisor floated a small dedicated PCB for this, or reusing a cheap PC power supply rather than buying specialist equipment.
- Supervisor called this "potentially publishable" — a controlled, repeatable lab representation of PV behaviour instead of depending on actual weather.
- Possible collaboration: a PhD student is already working on a programmable/emulated PV feed; connecting could be mutually useful. Not confirmed, worth a follow-up email.

### Node count

- Discussed needing **up to three ESP32-S3 nodes** for the physical-layer demo (start with one working end-to-end, then expand). Supervisor agreed and offered to source **two additional boards outside the project budget**.

### Explicitly deprioritised

- **RTL-SDR** to inspect the LoRa PHY/RF waveform directly — supervisor called this extraneous/optional. Don't let it distract from getting the LoRa link itself working.

### Logistics

- Possible move to a different lab, subject to lab manager approval — supervisor to email about access.
- Meeting availability: Tuesdays, roughly 11:00–13:30, arrange by email.

## Pre-recording notes (your own, from before the recording started)

- Possibly attach to / read from a UPS — open question is *what* to read from it.
- PV stats.
- UI for alerts/messages, e.g. "grid unstable."
- Neighbors using the power barter approach.
- How to control a switch box (e.g. for efficiency) to share/distribute 12V or 24V.
- Schedule approach: a neighbor flags they might need power for an event next week.
- Conscious power use (maintenance-style messages/nudges).
- Largely simulation and calculation based.
- State the main factors of the design.
