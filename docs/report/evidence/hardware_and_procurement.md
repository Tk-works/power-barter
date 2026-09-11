# Evidence: Hardware Selection, Procurement & Sizing

**Period:** 2026-09-07 → 2026-09-11
**Sources:** `docs/BOM_2026-09-07.md`, `docs/INA219_sampling_strategy.md`,
purchase receipts reconciled in the BOM, working sessions.
**Feeds report chapters:** Methodology (hardware design), Implementation,
Results (component validation), Appendices (BOM).

**Budget constraint:** R2,000. **Actual order placed:** R1,857.16 (2026-09-07).

---

## 1. Design scale — and why small is correct, not a compromise

The build is a **two-node bench validation rig**, not a household-scale power
system. Justification is directly supervisor-sourced:

> *"Regardless of how the power management or the bartering goes, you still need
> to know how much power is the load pulling, how much is the solar panel
> generating, and how much power does the battery have"* — Chris, Meeting 3

The measurement/sensing pipeline is what the project is being assessed on. A
10 W panel and a 7 Ah battery prove that pipeline exactly as well as a 150 W rig
would. **Scaling down is the right engineering call given the stated scope, not
a budget concession** — and it should be argued that way in the report.

A consequence worth stating: at this scale every measurement point draws under
1 A, which is what makes a standard INA219 (±3.2 A) sufficient on all three
channels — simpler and cheaper than a high-current variant, and the part that
was actually available locally.

---

## 2. Actual order (reconciled against receipts)

| Item | Qty | Unit | Total | Supplier |
|---|---:|---:|---:|---|
| Battery, Vautex BATT 12V7 VTX (12 V, 7 Ah, F1 4.8 mm spade) | 2 | R215.00 | R430.00 | Communica |
| Solar charge controller, Victron BlueSolar PWM-Light 12/24-5 | 2 | R287.00 | R574.00 | Communica |
| PV panel, 10 W / 18 V monocrystalline | 1 | R297.00 | R297.00 | Takealot |
| INA219 current sensor breakout (26 V, 3.2 A, I²C) | 6 | R32.20 | R193.20 | Micro Robotics |
| Veroboard, 100 × 300 mm | 1 | R73.60 | R73.60 | Micro Robotics |
| Terminal, 4.8 mm female push-on (pack) | 1 | R64.00 | R64.00 | Takealot |
| LED lamp, BDD Star Power LED White 5 W 3.7 V | 3 | R23.00 | R69.00 | Communica |
| Buck converter, LM2596S | 3 | R52.12 | R156.36 | Mantech |
| **Total** | | | **R1,857.16** | |

Already on hand (not purchased): 3 × ESP32-S3 boards, 3 × SX1278 (Ra-01) LoRa
modules — the final module and extra boards supplied by Simon at Meeting 4.

**Single panel is deliberate**, confirmed 2026-09-11 — not an oversight. Only
one node needs a live PV source for the measurement demonstration.

---

## 3. Component decisions with alternatives

### 3.1 Current sensor: INA219, switched from INA226

**Original choice:** INA226. **Actual:** INA219.

**Reason for the change:** the INA226 proved hard to source locally in the
required timeframe. The INA219 is **the alternative Chris himself raised at
Meeting 3** as a cheaper/faster-to-source option, so the substitution is
supervisor-sanctioned rather than unilateral.

| | INA226 | INA219 (chosen) |
|---|---|---|
| Availability (local) | Poor | In stock |
| Price | R89 | R32.20–R40 |
| Range | Configurable shunt | 0.1 Ω onboard, ±3.2 A |
| I²C addressing | Strappable | Onboard selectable |

**Fit check:** every measurement point in this build carries under 1 A against a
±3.2 A capability — comfortable margin. Onboard selectable addressing solves the
three-sensors-one-bus problem without a multiplexer.

**Firmware consequence, flagged early:** the INA219 has a *different register
map* from the INA226 — the existing driver code needs adapting, not rewriting,
since the pattern (read raw registers → apply calibration → compute power)
carries over. Scheduled for firmware Stage 13.

### 3.2 Charge controller: Victron BlueSolar PWM-Light 12/24-5

Chosen over a generic controller for a specific reason: its fixed voltage
profile (absorption 14.2 V / float 13.8 V) is **factory-tuned for sealed/gel
batteries**, matching the SLA battery — no chemistry switch to configure and get
wrong. Max solar input 28 V comfortably covers the panel's 18 V Voc.

*Noted tension:* the battery's own datasheet specifies cycle/absorption
14.5–14.9 V, so the controller's 14.2 V runs slightly conservative — it will
under-charge marginally relative to ideal. Undercharging carries no safety risk,
unlike overcharging, so this is acceptable. Worth a line in the report as a
documented, deliberate acceptance rather than an unnoticed mismatch.

*Supervisor context:* Simon considered a Victron *"excessive for the current
needs"* at Meeting 3 — the chosen PWM-Light is the budget end of that range.

### 3.3 Battery: 12 V 7 Ah SLA (Vautex)

Lead-acid accepted without objection at Meeting 3. Max discharge 97.5 A (5 s) —
vastly more headroom than needed. Requires **F1 / 4.8 mm female spade crimp
connectors**, which is why the terminal pack appears in the order.

### 3.4 ESP32 power: buck converter (LM2596S, 3 ordered)

**Critical and easy to miss:** the ESP32 board is rated for USB 5 V or a single
LiPo cell — **not 12 V on any pin.** Wiring the battery directly to it risks
destroying the board. A buck converter between battery and ESP32 is mandatory,
not optional.

*Planned vs actual:* the BOM specified an XL4015 (5 A); the LM2596S was actually
purchased. Functionally equivalent for this duty (the ESP32 draws ~500 mA, so
both are heavily oversized, which is fine).

**Procedure requirement:** these adjustable modules ship at an arbitrary output
voltage. **Trim to 5.0 V and verify with a multimeter *before* connecting the
ESP32.** Tracked as an M4 task.

---

## 4. Sampling strategy — closing a supervisor requirement

**Requirement:** *"Your biggest thing is actually the firmware"* — sampling rate
never considered (Chris, Meeting 3 `19:05`). Called out as the weakest part of
the project.

**Closed by:** `docs/INA219_sampling_strategy.md`.

- Recommended configuration register value **`0x399F`** — 12-bit resolution, no
  averaging, continuous shunt + bus conversion
- Notable property: this is **both the power-on-reset default and what
  Adafruit's `setCalibration_32V_2A()` sets**, so it is the value in force unless
  deliberately changed — the document includes a verification snippet to *read
  back* the register and confirm, rather than assuming
- Gives approximately 1 ms per sample, which comfortably resolves this project's
  actual transients
- Optional refinement documented: tightening the PGA gain to `0x299F` for a
  ±800 mA range improves resolution, **with the caveat that the calibration
  register must be recomputed if used**

**Design principle inherited from the supervisors:** *sample fast locally,
transmit slowly* (`46:27`). Local sampling at ~1 ms versus a transmission
interval of minutes.

---

## 5. Test load — sizing calculation

The load is an LED, needing a series resistor to run from the 12 V bus.

**LED:** BDD Star Power LED White, 5 W, 3.7 V → implied full rated current
`5 W / 3.7 V ≈ 1.35 A`.

**Design decision: do not run at the rated current.** These are bare star LEDs
with no heatsink in the order; running one at 1.35 A unheatsinked risks thermal
damage. Since this is a measurement testbed and not a lighting fixture, a
reduced, clearly-measurable current is the correct choice. **Target ≈ 300 mA.**

**Sizing for the worst case** (highest bus voltage → highest current through a
fixed resistor), using the charge controller's 14.2 V absorption setpoint:

```
R = (V_bus − V_f) / I = (14.2 − 3.7) / 0.3 ≈ 35 Ω  →  use standard value 33 Ω
```

**Resulting current across the real operating range:**

| Bus voltage | Condition | Current |
|---|---|---:|
| 12.0 V | battery resting | 251 mA |
| 13.6 V | float | 300 mA |
| 14.2 V | absorption (worst case) | 318 mA |

**Power dissipation — the part that changes what must be bought:**

```
P = I²R = 0.318² × 33 ≈ 3.34 W  (continuous, in the resistor)
```

**Consequence:** a generic assorted resistor pack (typically ¼ W or ½ W parts)
is **entirely inadequate** and would overheat or fail. The correct component is
a single **33 Ω power resistor rated ≥ 10 W** (ceramic/wirewound). Standard
practice derates to ~50% of rating for continuous duty, so 10 W gives real
margin over the 3.34 W actually dissipated.

LED dissipation at this current is `3.7 × 0.318 ≈ 1.18 W`, well under its 5 W
rating — no heatsink required at the reduced current.

*Note for the report:* the high resistor dissipation is inherent to linear
resistive current limiting (most of the bus voltage is dropped across the
resistor, not the LED). It is not a design fault, but it is why the component
rating matters.

---

## 6. Outstanding procurement

| Item | Status | Consequence if not obtained |
|---|---|---|
| 100 µF + 100 nF decoupling capacitors (×2 sets) | **Not purchased** | LoRa output power held at 2 dBm as mitigation; required before any range testing at higher power |
| 33 Ω ≥10 W power resistor | Not purchased | Test load cannot be safely connected |
| Ra-01-compatible breakout/adapter (×2) | Not purchased | Currently working with direct connections |
| Jumper wires, DC panel connector, thin-gauge wire, heatshrink | Not purchased | General assembly |

**Already resolved:** 433 MHz antennas (on hand, soldered); multimeter (on hand);
spade crimp connectors (covered by the 4.8 mm terminal pack already purchased).

**Sourcing caution recorded in the BOM:** Ra-01 modules use castellated SMD edge
pads. An **RFM9x-series breakout is NOT pin-compatible** with the Ra-01/AI-Thinker
footprint despite both using SX127x silicon — verify the footprint against the
module before buying.

---

## 7. Safety notes recorded during the build

1. **Never transmit without an antenna connected.** Reflected RF energy can
   destroy the power amplifier. This is a permanent, non-recoverable failure —
   distinct from a brownout, which is a protective reset and harmless.
2. **Decoupling capacitors are a transmit-power concern, not an idle concern.**
   Stage 3 (SPI register reads, a few mA) was safe without them; transmit
   current rises substantially with output power, which is why 2 dBm was chosen
   for Stages 5–6 while the capacitors remain outstanding.
3. **Trim the buck converter before connecting the ESP32** (§3.4).
4. **GPIO33–37 are unusable** on this board — reserved by the N16R8 module's
   in-package Octal PSRAM. Excluded from every pin assignment.
