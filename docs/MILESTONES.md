# Power Barter — Milestones & Phases

**Purpose:** single tracking document for project direction — supersedes the Meeting-3-specific Plan of Action table in `docs/PROJECT_STRUCTURE.md` section 10, folding in everything confirmed since (BOM ordered, sensor swap, sampling strategy, Meeting 4). That section stays as historical record; this is the live one.

**Status key:** ✅ Done · 🟡 In progress · 🔴 Not started · 🚧 Blocked · ⏳ Waiting on external input

**Last updated:** 2026-09-08, after Meeting 4

---

## M1 — Scope & Definition ✅ COMPLETE

- [x] Bartering defined as non-monetary credits (Simon, confirmed — `docs/meeting3_analysis.md`)
- [x] Physical build boundary set: no DC bus, sensing node is priority, 1 node minimum / 2 stretch
- [x] One-page scope document written and ready (`docs/report/Power_Barter_Scope.pdf`)
- [x] Methodology overview written (`docs/report/Power_Barter_Methodology.pdf`)
- [ ] **Send scope + methodology to Simon** — committed to this at Meeting 4, due end of this week, not yet sent 🟡

---

## M2 — Software / Simulation Core ✅ COMPLETE

- [x] Household energy model (PV/load/battery/grid, DC bus)
- [x] Community simulation engine (N households, real + synthetic data)
- [x] No-sharing baseline
- [x] Rule-based barter mechanism (classify → allocate → settle → ledger)
- [x] Optimisation engine with γ fairness knob, reproduces baseline + rule-based as reference points
- [x] Battery-aware sharing (reserve floor, shareable capacity, discharge accounting)
- [x] Evaluation metrics (Jain's, Gini, cost, unmet demand, service level, etc.)
- [x] Backend: FastAPI + SQLite, REST + WebSocket, tested
- [x] Gateway packet format designed, cross-language verified (C++ firmware ↔ Python decoder)
- [ ] **Neighbour-level opt-in granularity** — new requirement from Meeting 4 (Simon: households should be able to share with specific neighbours, not just all-or-nothing community join). **Now designed** (`docs/FRONTEND_ARCHITECTURE.md` §4.2, §7; build stage F10 in `docs/FRONTEND_ROADMAP.md`); backend data model and implementation still outstanding. 🟡

---

## M3 — Hardware Procurement ✅ COMPLETE

- [x] BOM built and priced within R2,000 budget (`docs/BOM_2026-09-07.md`) — actual order R1,857.16 for 2 nodes
- [x] Sensor selection: INA219 (swapped from INA226 — sourcing), sampling strategy documented (`docs/INA219_sampling_strategy.md`)
- [x] Battery, panel, charge controller, buck converters ordered and verified compatible
- [x] LoRa modules — **now complete**, final module + extra ESP32-S3s collected from Simon at Meeting 4 (closes the "1 pending" gap from Meeting 3)
- [ ] Test load finalised — resistor (Path A) vs. DC fan (Path B) decision still open, resistor value pending LED current rating 🟡
- [ ] RA-01 LoRa adapter/breakout boards — footprint needs verification before ordering 🟡
- [x] Only 1 solar panel for 2 nodes — confirmed deliberate, not an oversight; no second panel being ordered

---

## M4 — Firmware & Sensing Validation 🟡 NEXT UP

The critical path once hardware arrives. Nothing here is blocked — this is where effort should concentrate next.

**Detailed stage-by-stage plan now tracked separately in `docs/FIRMWARE_ROADMAP.md`** (Stage 0–16, incremental build with per-stage build/flash/test/confirm — includes the LoRa packet security work, Stages 7–9). The checklist below stays as the milestone-level summary; the roadmap doc is the live, granular one.

- [ ] Flash existing LoRa TX firmware to a real ESP32-S3 (written, unit-tested, never run on hardware)
- [ ] Adapt INA219 driver code from the INA226 register map (different registers — not a rewrite, same pattern)
- [ ] Verify INA219 config register on real hardware (`0x399F` expected — see `docs/INA219_sampling_strategy.md` section 4 verification snippet)
- [ ] Confirm I²C addressing across 3 INA219 boards per node (onboard selectable address — set before wiring)
- [ ] Trim buck converter output to 5.0V before connecting ESP32 (verify with multimeter — adjustable modules ship at arbitrary voltage)
- [ ] Wire the three measurement points (PV, battery, load) with correct polarity
- [ ] Log one real measurement session, however small — the single most concrete "must demonstrate physically" item from Meeting 3
- [ ] Resolve and wire the test load (resistor+LED or fan, per M3)
- [ ] Test transient response: LED on/off step or fan inrush, verify INA219 catches it within 1–2 readings

---

## M5 — Communication Validation 🔴 NOT STARTED

- [ ] Node → gateway LoRa link test (range, RSSI, SNR, packet loss, latency) — none of this measured yet, only simulated/designed
- [ ] Gateway (ESP32) → laptop backend forwarding, confirmed working end-to-end
- [ ] Justify or relax the 60s TX interval against Meeting 3's 2–10 min guidance and the duty-cycle table
- [ ] Firmware power budget: sleep current, projected node battery life (not yet measured)

---

## M6 — PV Emulation / Replay 🚧 BLOCKED

**New blocker from Meeting 4:** lab programmable power supplies are analogue, not laptop/ESP32-controllable — breaks the Route A plan from Meeting 3.

- [ ] ⏳ **Waiting on Simon** — he's searching for an old supply you could hack for programmable control
- [ ] 🔴 **Alternative path — build a controllable supply from a PC PSU (ATX-style)**, per Simon's suggestion. Not started, not scoped yet (parts, control interface, firmware needed).
- [ ] Decide between the two paths once Simon reports back — don't start the PC-PSU build speculatively if a hacked lab supply might land first
- [ ] Once resolved: profile a real panel outdoors for one day, replay via whichever supply is chosen, add controlled noise

This is now a genuine schedule risk — flag it to Simon if it's not resolved soon, since M4/M5 don't depend on it but the PV-side validation does.

---

## M7 — Integration 🔴 NOT STARTED

Depends on M4 + M5 both being solid.

- [ ] Full pipeline: sensing node → LoRa → gateway → backend → dashboard, with real (not replayed/synthetic) data
- [ ] Second node brought online (stretch, budget-permitting — hardware now in hand for it)
- [ ] Neighbour-level opt-in flag (M2 item) wired into the live system, not just the simulation

---

## M8 — Validation & Testing 🔴 NOT STARTED

- [ ] Sensor accuracy vs. a reference meter
- [ ] LoRa range/RSSI/SNR/packet loss/latency (overlaps M5)
- [ ] Node power budget validation
- [ ] Comparative results write-up: no-sharing vs. rule-based vs. optimised-efficiency vs. optimised-fair, plus scalability sweep (simulation side already produces this — needs packaging into the report)

---

## M9 — Report & Demo 🟡 ONGOING

- [ ] Chapter 3 (mechanisms & metrics) — done, compiled (`docs/report/chapter3_mechanisms_and_metrics.pdf`)
- [ ] Chapter 2 (literature review) — done, compiled
- [ ] Remaining chapters (methodology write-up proper, hardware/results chapters) — not started, blocked on M4–M8 producing real results
- [ ] Final demo shape — undefined pending M4–M7 completion; per Meeting 3 section 23, must show: real sensing node measuring PV/battery/load, data over LoRa to gateway, data collected/stored/viewable centrally, a PV profile recorded and replayed (blocked by M6)

---

## Critical path right now

1. **M4 (firmware/sensing)** — nothing blocking this, hardware is ordered/arriving, this is where time should go first
2. **M6 (PV emulation)** — blocked on Simon, but doesn't block M4/M5/M7's core sensing+comms validation — don't let it stall everything else
3. **M1's last item** — send the scope/methodology docs to Simon, it's already written, just needs sending

**What "done" looks like for the next milestone (M4):** one real ESP32-S3, three real INA219 readings (PV/battery/load), one logged session, verified against the sampling strategy doc. That single result unblocks M5, M7, and gives you your first real (not simulated) figure for the report.
