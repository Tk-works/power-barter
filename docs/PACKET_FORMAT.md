# Power Barter — LoRa telemetry packet format

Wire contract between the ESP32-S3 sensing node (`firmware/`, subsystem 4.6)
and the LoRa gateway (`gateway/`, subsystem 4.8). Version 2 (see 2.1 for what
changed from v1).

This document is the authority. `firmware/include/powerbarter_packet.h` and
`gateway/packet.py` are two implementations of what is written here, and
`gateway/tests/fixtures/packet_v2.bin` is a byte fixture that both are tested
against, so the two cannot silently drift apart.

## 1. Design constraints

Raw LoRa, not LoRaWAN (PROJECT_STRUCTURE.md section 4.7), so there is no
network server imposing a payload format — the format is ours to define, and
ours to get right.

Three things drive every decision below:

1. **Airtime is the scarce resource.** LoRa time-on-air grows with payload
   length and, far more steeply, with spreading factor. Airtime costs node
   battery directly and consumes ISM-band duty-cycle allowance. Every byte
   is therefore justified rather than convenient — this is why the packet is
   a packed binary struct and not JSON. The same data as JSON would run
   roughly 150–200 bytes against 36 here, a 4–5x airtime penalty for zero
   additional information.
2. **Packet loss is expected and is itself a measured result.** Section 4.7
   lists packet loss as a metric to log, which means the format must make
   loss both *detectable* and *non-destructive*. That is the reason for the
   sequence number and, more importantly, for cumulative energy counters
   (section 3.3).
3. **The node must map onto the simulation's model.** Real measurements are
   only worth taking if they can be compared against what the model predicts,
   quantity for quantity. Hence three sense channels matching `p_pv`,
   `p_batt_charge`/`p_batt_discharge` and `p_load` rather than a single net
   bus reading (section 3.2).

## 2. Frame layout

**Version 2** (current). 40 bytes, little-endian, no padding. Field offsets
are fixed; the struct is packed and a compile-time assertion pins `sizeof`
to 40 so a compiler that disagrees fails the build rather than transmitting
a subtly different frame.

| Off | Size | Field | Type | Unit / encoding |
|----:|-----:|-------|------|-----------------|
| 0  | 1 | `version`          | `uint8`  | Format version. `2` for this document. |
| 1  | 1 | `flags`            | `uint8`  | Bitfield, see section 4. |
| 2  | 2 | `node_id`          | `uint16` | Node address, `1`–`65534`. `0` and `65535` reserved. |
| 4  | 4 | `seq`              | `uint32` | Increments once per transmission. Widened from `uint16` in v2 — see 2.1. |
| 8  | 4 | `uptime_s`         | `uint32` | Seconds since node boot. |
| 12 | 2 | `v_bus_mv`         | `uint16` | DC bus voltage (battery/load side), millivolts. 0 – 65.535 V. |
| 14 | 2 | `v_pv_mv`          | `uint16` | PV voltage (panel side, pre-controller), millivolts. New in v2 — see 2.1. |
| 16 | 2 | `i_pv_ca`          | `int16`  | PV current, centiamps (10 mA). |
| 18 | 2 | `i_batt_ca`        | `int16`  | Battery current, centiamps. **+ = charging, − = discharging.** |
| 20 | 2 | `i_load_ca`        | `int16`  | Load current, centiamps. |
| 22 | 4 | `e_pv_mwh`         | `uint32` | Cumulative PV energy, milliwatt-hours. |
| 26 | 4 | `e_batt_chg_mwh`   | `uint32` | Cumulative energy *into* the battery, mWh. |
| 30 | 4 | `e_batt_dis_mwh`   | `uint32` | Cumulative energy *out of* the battery, mWh. |
| 34 | 4 | `e_load_mwh`       | `uint32` | Cumulative load energy, mWh. |
| 38 | 1 | `soc_pct2`         | `uint8`  | State of charge in 0.5 % steps (0–200). `255` = unknown. |
| 39 | 1 | `temp_c`           | `int8`   | Board temperature, °C. `-128` = unavailable. |

Little-endian is chosen because both ends are already little-endian — Xtensa
on the ESP32-S3, x86-64 on the gateway — so neither side pays for byte
swapping. This is recorded explicitly because it is exactly the kind of
assumption that silently breaks if a big-endian gateway ever appears.

### 2.1 Version 2 changes (from v1, 36 bytes)

Two changes, bundled into one wire-format break rather than two separate ones:

**`v_pv_mv` added.** This project's PV INA219 sits between the panel and the
charge controller (pre-controller) — confirmed against the actual electrical
build, not assumed. That means PV voltage and bus voltage are two genuinely
different rails, and v1's caveat in section 3.1 (computing `i_pv * v_bus` as
an approximation of PV power) was not a minor rounding error — it was
computing power at the wrong voltage entirely. v2 measures both rails
directly, so `p_pv = i_pv * v_pv` is now correct rather than approximate.

**`seq` widened `uint16` → `uint32`.** Not primarily for range — this is a
prerequisite for the LoRa payload security work (AES-128-CTR + AES-CMAC,
locked in alongside this change). CTR-mode encryption derives its nonce from
`node_id` + `seq`; nonce reuse under CTR is a full confidentiality break. A
`uint16` wrapping every ~45 days, and reset to 0 on every reboot, would reuse
nonces routinely. Firmware persists `seq` in NVS flash and increments it
before every transmission specifically so a reboot doesn't reissue a used
value. This is documented here, ahead of the security work landing in code,
so the reasoning isn't separated from the field it justifies.

## 3. Why the fields are what they are

### 3.1 Currents are signed; voltage is not

Only the battery genuinely reverses direction, but all three currents are
`int16`. A negative PV or load reading is physically meaningless and that is
precisely the point: it is a *sensor fault signature*. Encoding them as
unsigned would silently wrap a miswired shunt into a huge positive reading,
where signed encoding surfaces it as an obviously-wrong negative number the
gateway can reject.

Centiamps (10 mA) rather than milliamps gives ±327.67 A of range instead of
±32.767 A. At 1 mA the resolution would be 0.024 W on a 24 V bus — far below
sensor accuracy, so it would be spending a bit of range on precision the
hardware cannot deliver. At 10 mA the quantisation is 0.24 W on a 24 V bus,
comfortably under INA226 accuracy, and the range now covers any plausible
household DC bus.

Two voltages are sent, not three or one. The battery and load channels
genuinely share a rail (a single DC bus), so `v_bus_mv` covers both — a
separate load voltage would be a second measurement of the same quantity for
no new information. PV is different: this project's PV INA219 sits between
the panel and the charge controller (pre-controller), so it sees a distinct
rail from the battery/load bus, and v1's approach of computing `i_pv * v_bus`
was measuring power at the wrong voltage rather than merely approximating it.
v2 adds `v_pv_mv` specifically to fix this — see 2.1. Panel-side conversion
efficiency (losses inside the controller itself) is still out of scope: both
voltages are measured on the DC side, so this format still says nothing about
what the panel loses to the controller's own conversion inefficiency.

### 3.2 Three channels, matching the simulation

`p_pv`, `p_batt_charge`, `p_batt_discharge`, `p_load` are all columns the
simulation already produces per household (`simulation/community.py`,
`AGGREGATE_COLUMNS`). Measuring the same three channels means a deployed node
produces rows directly comparable with simulated ones, which is what makes
hardware validation a real result rather than a separate unconnected artifact.

Battery charge and discharge are carried as two separate accumulators rather
than one signed net figure. A single net counter would make round-trip
efficiency unrecoverable — 1 kWh in and 1 kWh out is indistinguishable from
nothing happening. Two counters keep both halves, which is what any battery
efficiency analysis needs.

Grid import/export has no channel because there is no grid on the DC side in
this project's framing (section 4.6 is explicit that the node does not touch
AC mains). Grid exchange happens through the inverter/charger, on the far
side of the boundary this node measures.

### 3.3 Cumulative energy counters, not per-interval deltas

This is the most important decision in the format.

If the node sent "energy since last packet", every lost packet would
permanently destroy that interval's energy — the totals could never be
reconstructed, and since packet loss is a *thing we are deliberately
measuring*, the format would corrupt the very dataset it is meant to produce.

Cumulative counters are loss-tolerant instead: the gateway derives interval
energy as `E(n) − E(n−1)`, and if packets are missed, the next successful
packet's delta simply spans the gap. Total energy stays correct through
arbitrary loss. This is the same reasoning behind cumulative counters in
utility meters and SNMP.

`uint32` in mWh gives 4.29 GWh before wrapping — about 980 years at a
continuous 500 W. Wrap is therefore only reachable via counter reset, which
is what `FLAG_COUNTER_RESET` exists to signal (section 4). The gateway must
still handle wrap defensively rather than trusting this arithmetic.

Because counters are cumulative and reset on reboot, `uptime_s` is included:
it lets the gateway distinguish "node rebooted, counters restarted from zero"
from "counters genuinely went backwards", which would otherwise look
identical.

### 3.4 Sequence number

Without it, packet loss is unmeasurable — you cannot count what never
arrived. As of v2, `seq` is `uint32` and firmware persists it in NVS flash
across reboots (2.1) specifically so it doesn't wrap at any realistic node
lifetime — v1's `uint16` wrapped every 65,536 transmissions (~45 days at the
60 s cadence). The gateway still treats sequence comparison as modular
rather than absolute regardless, rather than trusting that it never wraps.

`seq` counts *transmissions*, not successful receptions, so gateway-side loss
rate is `1 − received / expected` over a sequence window.

### 3.5 No application-level CRC

The LoRa PHY already appends a hardware CRC-16 and RadioLib rejects failed
frames before the application sees them, so an application CRC would re-check
a property already guaranteed and cost 2 bytes to do it. The `version` byte
covers the different failure this would otherwise catch — a well-formed frame
from a node running an older format — by making that mismatch explicit rather
than a silent misparse.

## 4. Flags

| Bit | Name | Meaning |
|----:|------|---------|
| 0 | `FLAG_COUNTER_RESET`   | Energy counters restarted this boot; deltas across this packet are invalid. |
| 1 | `FLAG_PV_FAULT`        | PV channel read failed or returned implausible values. |
| 2 | `FLAG_BATT_FAULT`      | Battery channel read failed. |
| 3 | `FLAG_LOAD_FAULT`      | Load channel read failed. |
| 4 | `FLAG_LOW_BATTERY`     | Node's own supply is low. |
| 5 | `FLAG_TIME_UNSYNCED`   | Node has no wall-clock reference; `uptime_s` is all it has. |
| 6–7 | reserved             | Must be 0. |

Per-channel fault flags exist so a partial sensor failure degrades one
channel instead of invalidating the whole packet — the other two channels
remain trustworthy and should still be recorded.

## 5. Airtime and duty cycle

**Measured on real hardware at Stage 5** (2026-09-09): a 40-byte v2 frame at
SF9, 125 kHz, CR 4/5, transmitted via RadioLib on the actual SX1278/Ra-01
hardware, measured **290 ms** airtime (wall-clock around the blocking
`transmit()` call). That is close to a from-scratch Semtech-formula
recomputation for these parameters (~287.7 ms), which is the cross-check
that actually matters here: it confirms the formula and this measurement
agree, independent of whatever produced the v1-era table below. Duty cycle
at the 60 s cadence used for this test: 290 ms / 60 s ≈ **0.48%**,
comfortably under the 1% ISM limit.

The table below is v1-era (36-byte frame) and was left as originally
computed rather than silently replaced, since an independent recomputation
during the v2 change suggested a different formula/rounding may have
produced it (v1 SF9 recomputed came out closer to ~270 ms than the ~236 ms
below). It still needs a proper recompute/re-measure pass across all SFs for
the current 40-byte size (and again once Stage 7's security MAC brings it to
44 bytes) — the one real number above is a first data point, not a full
replacement of the table.

Time-on-air for a 36-byte payload (v1 size) at 125 kHz bandwidth, coding rate
4/5, 8-symbol preamble, explicit header (approximate):

| SF | Airtime | Duty cycle @ 60 s | Within 1 % ISM limit? |
|---:|--------:|------------------:|-----------------------|
| 7  | ~72 ms  | 0.12 % | yes |
| 8  | ~133 ms | 0.22 % | yes |
| 9  | ~236 ms | 0.39 % | yes |
| 10 | ~452 ms | 0.75 % | yes, with little margin |
| 11 | ~985 ms | 1.64 % | **no** |
| 12 | ~1.81 s | 3.02 % | **no** |

At the chosen 60 s cadence, SF7–SF10 are usable and SF11/SF12 exceed a 1 %
duty-cycle allowance. Since the range sweep in section 4.7 explicitly wants
to test spreading factor as a variable, **the sweep must lengthen the
interval at SF11/SF12 rather than hold 60 s throughout** — otherwise the
long-range configurations are non-compliant, and the range result obtained
from them is not one that could be deployed.

These figures are computed from the standard LoRa airtime formula and should
be confirmed against measurement once hardware is in hand; they are a design
guide, not measured values.

### 5.1 South African regulatory context (ICASA)

Checked 2026-09-12 against ICASA's own **National Radio Frequency Plan**
(NRFP 2021, footnote **NF8, 430–440 MHz**) directly, rather than relying on
generic web summaries, because this project's 433.05–434.79 MHz band is
primarily allocated to the **amateur radio service** in South Africa, with the
ISM/SRD use only a secondary designation:

> "This frequency band is allocated to the amateur service in South Africa in
> line with ITU Region 1. The sub-band 433.05 – 434.79 MHz, however, is also
> designated as an ISM band in Region 1... Furthermore, the sub-band
> 433.05 – 434.79 MHz can be used for non-specific short range devices on an
> unlicensed basis in accordance with the prescribed Regulations. The
> consequence of this is that the amateur service may not claim protection
> from (in-band) emissions from ISM equipment operating in the band, nor can
> ISM equipment and low power devices claim protection from amateur users
> operating in the band." — NRFP 2021, NF8

**Confirmed:** unlicensed non-specific SRD use of this sub-band is permitted.
**Confirmed, and worth citing in Discussion/Limitations:** there is **no
mutual interference protection** between this project's link and licensed
amateur users of the same band — a real, citable constraint on link
reliability for a LoRa-based design, independent of anything this project
controls.

**Not resolved from primary source:** the NRFP explicitly defers the numeric
power/e.r.p. and duty-cycle limits to "the prescribed Regulations" (the
Radio Frequency Spectrum Regulations, 2015). That document's own text, as
fetched and searched here, does not contain a matching "433" entry — the
limit likely sits in an annexure/schedule not captured in the fetched
text. Working assumption, pending confirmation (e.g. from UCT EE department
or a further ICASA schedule lookup): **10 mW e.r.p., <10% duty cycle**,
consistent with the general ETSI-harmonised SRD figure South Africa's SRD
rules typically track, and *not* the ~236 ms/0.39%-of-1% framing the v1-era
table above assumed (that table cites a 1% duty-cycle limit, which appears to
be the generic ITU/European framing rather than a confirmed South African
figure).

Two practical consequences already acted on:

1. **Duty cycle is not the binding constraint either way.** At 290 ms
   airtime / 60 s cadence (0.48%), the design sits under both the 1% figure
   this document previously assumed *and* a stricter 10% SRD limit, with
   comfortable margin.
2. **Power margin is thinner than conducted dBm alone suggests**, because
   the assumed limit is expressed in e.r.p. (radiated, including antenna
   gain), not conducted output at the module. `LORA_POWER_DBM = 10` (raised
   from 2 dBm in `config.h`, 2026-09-12) is conducted power; with a small
   433 MHz whip/helical antenna (~0–2 dBi), radiated power lands close to
   the assumed 10 mW e.r.p. ceiling, leaving little headroom. Documented in
   `config.h` as the reason the setting has **not** been raised further.

This is an explicitly declared open item, not a silent assumption — see
`docs/report/EVIDENCE_LOG.md`.

## 6. Versioning

`version` is byte 0 so that it can be read before anything else is trusted. A
gateway receiving an unknown version must discard the frame and count it,
never attempt a partial parse — field offsets are not guaranteed stable
across versions.

Changing any field's size, order, unit, or meaning requires incrementing
`version`. Adding a flag bit does not.
