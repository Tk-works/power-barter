# INA219 Sampling Strategy

**Closes:** Plan of Action Task 5 (`docs/PROJECT_STRUCTURE.md` section 10) — "Read the INA219 datasheet's conversion-time and averaging sections; specify a local sampling strategy and justify it against energy-integration accuracy." Originally scoped against the INA226; carried over after the sensor swap to INA219 (see `docs/BOM_2026-09-07.md`).

---

## 1. The question this answers

Does the INA219's conversion time distort measurements of transient loads (fan motor startup), and can local sampling still produce accurate energy integration (`E = ∫P dt`)? Answer: **yes, provided averaging is kept low** — the default power-on configuration already does this correctly.

---

## 2. Datasheet timing facts

The INA219 has a 16-bit Configuration register (address `0x00`). Two 4-bit fields — **BADC** (bus voltage ADC) and **SADC** (shunt voltage ADC) — jointly set resolution and averaging:

| Code | Resolution | Averaging | Conversion time |
|---|---|---|---|
| `0011` | 12-bit | 1 sample (none) | 532µs |
| `0101` | 12-bit | 2 samples | 1.06ms |
| `0110` | 12-bit | 4 samples | 2.13ms |
| `0111` | 12-bit | 8 samples | 4.26ms |
| `1100` | 12-bit | 16 samples | 8.51ms |
| `1101` | 12-bit | 32 samples | 17.02ms |
| `1110` | 12-bit | 64 samples | 34.05ms |
| `1111` | 12-bit | 128 samples | 68.10ms |

In continuous shunt+bus mode, a full voltage+current pair takes roughly double the single-channel time (~1ms at 12-bit/no-averaging).

---

## 3. Why low averaging is the right choice here

The only genuinely transient load in this system is the **DC fan's startup inrush current**, which decays over tens of milliseconds — not microseconds. The resistor/LED loads are effectively instantaneous (no transient behaviour).

| Averaging setting | Conversion time | Samples across a ~30ms fan transient |
|---|---|---|
| None (`0011`) | ~1ms combined | ~30 | 
| 8× (`0111`) | ~4.3ms combined | ~7 |
| 128× (`1111`) | ~68ms combined | <1 — transient fully smeared out |

No/low averaging resolves the transient cleanly. High averaging would low-pass filter it away, biasing the energy integral. **Genuinely microsecond-scale events (switching noise) are outside what any ADC-based digital current sensor can resolve at this price point** — including the INA226 originally planned — but nothing in this system's actual loads operates at that timescale, and a sub-millisecond spike contributes negligible total energy regardless (E = P × dt; dt is tiny).

---

## 4. Recommended configuration

**Config register value: `0x399F`**

Breakdown:
- `BRNG = 1` — 32V bus range (safe headroom over the ~18V panel Voc)
- `PGA = 11` (`/8`) — ±320mV shunt range → ±3.2A max, matches the INA219's full rated range
- `BADC = 0011` — 12-bit, no averaging (532µs)
- `SADC = 0011` — 12-bit, no averaging (532µs)
- `MODE = 111` — shunt and bus, continuous conversion

**This is the INA219's power-on-reset default**, and it's also what the common `Adafruit_INA219` Arduino/PlatformIO library writes via `setCalibration_32V_2A()`. In most cases, no extra firmware change is needed beyond **verifying** this rather than assuming it — some code paths or library versions may override it.

### Verification snippet (read back and confirm)

```cpp
#include <Wire.h>

#define INA219_ADDR        0x40   // adjust per board's A0/A1 address jumpers
#define INA219_REG_CONFIG  0x00

uint16_t ina219_read_config() {
  Wire.beginTransmission(INA219_ADDR);
  Wire.write(INA219_REG_CONFIG);
  Wire.endTransmission(false);
  Wire.requestFrom(INA219_ADDR, (uint8_t)2);
  uint16_t value = (Wire.read() << 8) | Wire.read();
  return value;
}

void setup() {
  Serial.begin(115200);
  Wire.begin();

  uint16_t cfg = ina219_read_config();
  uint8_t badc = (cfg >> 7) & 0x0F;
  uint8_t sadc = (cfg >> 3) & 0x0F;

  Serial.printf("INA219 config = 0x%04X, BADC=0x%X, SADC=0x%X\n", cfg, badc, sadc);
  if (badc != 0x3 || sadc != 0x3) {
    Serial.println("WARNING: averaging is enabled beyond default — check library init");
  }
}
```

### Explicit write, if the default isn't what's found

```cpp
void ina219_configure_no_averaging() {
  uint16_t config = 0x399F;
  Wire.beginTransmission(INA219_ADDR);
  Wire.write(INA219_REG_CONFIG);
  Wire.write((config >> 8) & 0xFF);
  Wire.write(config & 0xFF);
  Wire.endTransmission();
}
```

Run this once in `setup()`, after `Wire.begin()` and before any calibration register write, on each of the three INA219 boards (each with its own I²C address per its onboard address-select pads).

---

## 5. Optional refinement: tighten the PGA gain

The default config above covers the full ±3.2A range the INA219 supports, but this project's actual currents top out around 0.6–0.7A (panel Isc 0.61A, combined fan+LED load ~0.7A). Reducing the PGA gain from `/8` to `/2` (±80mV → ±800mA range) roughly **doubles effective resolution per bit**, since more of the ADC's dynamic range is used for the currents actually present.

**Config register value for this option: `0x299F`** (same as above but `PGA = 01`).

**Caveat:** changing PGA gain changes the current/power LSB scaling, so the **calibration register** (address `0x05`) must be recomputed to match — this isn't a drop-in change, it needs the calibration formula from the datasheet (`Cal = trunc(0.04096 / (Current_LSB × Rshunt))`) reworked for the new range. Worth doing once the default config is verified working, not before — get the simple case running first.

---

## 6. How this fits the sampling vs. transmission split

Per Meeting 3 (`docs/meeting3_analysis.md`, section 7): **local sampling** and **network transmission** are different rates, and conflating them was flagged as a risk.

- **Local sampling (this document):** ~1ms per V+I reading (no averaging), polled and integrated (`E += P × dt`) on the ESP32 every ~5–10ms — comfortably faster than the fan's ~30ms transient decay.
- **Network transmission (unchanged):** accumulated energy sent over LoRa every 60s (current design), which Chris confirmed is well within the acceptable 2–10 minute window.

The two stay decoupled: fast, high-resolution accumulation locally; slow, infrequent reporting over the radio link.

---

## 7. Status

- [x] Datasheet conversion-time and averaging behaviour reviewed
- [x] Sampling strategy specified and justified against the project's actual load transients
- [x] Default configuration identified and confirmed to already match the recommendation (pending on-hardware verification once boards arrive)
- [ ] On-hardware verification (read back config register from a real INA219) — blocked on hardware arrival, first item once the BOM order lands
- [ ] Optional PGA/calibration tightening — deferred until after basic sampling is confirmed working

**Next step once hardware arrives:** flash the verification snippet (section 4) to confirm actual config on all three boards before wiring them into the measurement points.
