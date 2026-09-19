# Power Barter — Report Evidence Log

**Created:** 2026-09-11 · **Covers:** 2026-08-17 → 2026-09-11

---

## What this is, and how to use it

This is **raw material for writing the report** — not report prose. It collects
the decisions, rejected alternatives, measured results and defects found across
the project, each traceable to a commit hash, a document, a meeting timestamp, or
a captured log.

It exists because the expensive part of writing a results or methodology chapter
is rarely the writing. It is reconstructing *why* a choice was made four weeks
ago, or finding the run where a number came from. Those are recorded here while
still fresh.

**Deliberately not done yet:** polished chapter prose. The results chapters
depend on measurements that do not exist yet (real INA219 sensing, firmware
Stages 10+), and prose written now would be rewritten once those land. Chapters 2
and 3 are already written and are not duplicated here.

### Conventions

- Commit hashes are quoted so any claim can be traced: `git show <hash>`
- Meeting timestamps in backticks (e.g. `21:17`) index the meeting recordings
- **Meeting 4 evidence is split** between transcript-sourced (`00:00`–`12:19`)
  and verbally-reported items. That distinction is preserved throughout and
  should survive into the report
- Test counts are the full-suite figure at that commit, which is why they grow

---

## Index

| File | Contents | Feeds |
|---|---|---|
| `evidence/simulation_phases_1_to_5.md` | Phases 1–5: household model, community engine, load shedding, rule-based allocation, settlement, points ledger, optimisation, γ trade-off. Results, literature, bugs found | Methodology, Results, Discussion |
| `evidence/supervisor_requirements.md` | Supervisor-imposed requirements and exclusions with timestamps; the Honours/Masters scope disagreement; demonstration acceptance criteria | Introduction/Scope, Methodology, Conclusion |
| `evidence/hardware_and_procurement.md` | BOM against R2,000 budget, component choices with alternatives, sensor sizing, sampling strategy, load resistor calculation, safety notes | Methodology, Implementation, Appendices |
| `evidence/communications_and_backend.md` | Packet format rationale, version history, cross-language verification, backend architecture with rejected alternatives, three defects found in review | Methodology, Implementation, Discussion |
| `evidence/alternatives_considered.md` | Consolidated design options evaluated and rejected — blockchain, mesh networking, LoRaWAN, framework and database choices, FreeRTOS vs. interrupt, session/JWT, RBAC ordering, gateway crypto independence, gateway hosting | Methodology, Discussion, Future work |
| `evidence/access_control_and_secured_telemetry.md` | F1 (auth), F2 (RBAC/scoping/audit), Stage 8b (gateway crypto mirror) — design decisions, defects found, mutation-testing tables, the gateway-hosting question | Methodology, Implementation, Discussion, a candidate Security chapter |
| `evidence/stage2_toolchain_bringup.log` | Raw serial output: chip identity, PSRAM detection failure and fix, heap baseline | Results |
| `evidence/stage3_spi_bringup.log` | Raw serial output: SX1278 register probe, failure case and success on two boards | Results |
| `evidence/stage5_lora_tx_airtime.log` | Raw serial output: first transmission, **290 ms measured airtime** with formula cross-check | Results |
| `evidence/stage6_two_node_link.log` | Raw serial output: **93 consecutive packets**, RSSI/SNR, heap stability | Results |
| `evidence/stage6b_2dbm_baseline_before_power_increase.log` | Raw serial output: 151 packets at 2 dBm (pre power increase), RSSI −56 to −74 dBm, SNR 9.5–14.2 dB, deliberate "before" half of a 2→10 dBm A/B comparison | Results |
| `evidence/stage8_crypto_verification.log` | FIPS-197 and RFC 4493 vector results, 76-check suite, sealed frame bytes | Results, Verification |
| `evidence/build_failures_and_fixes.log` | Defects encountered during bring-up and how each was diagnosed | Discussion, Reflection |

---

## Headline measured results

Everything in this table is a real measurement with a traceable source.

| Result | Value | Source |
|---|---|---|
| LoRa time-on-air, 40-byte frame at SF9 | **290 ms measured** (287.7 ms calculated) | `stage5_lora_tx_airtime.log` |
| Duty cycle at 60 s cadence | **0.48%** (within 1% allowance) | derived from above |
| Two-node link, consecutive packets decoded | **93** (seq 7–99), zero loss, all fields byte-accurate | `stage6_two_node_link.log` |
| Link quality at bench range, 2 dBm | RSSI −53 to −64 dBm; SNR +10.0 to +14.2 dB | `stage6_two_node_link.log` |
| Firmware heap stability | flat across 92 consecutive packets | `stage6_two_node_link.log` |
| Cryptographic verification | **76 checks, 0 failures**; FIPS-197 + all 4 RFC 4493 vectors | `stage8_crypto_verification.log` |
| Tamper rejection | **all 44 single-byte positions** rejected | `stage8_crypto_verification.log` |
| Simulation, 50 households, Stage 4 outage | unmet 152.66 → 142.22 kWh; service 85.1% → 86.1%; cost R2053 → R1884; Jain 0.752 → 0.774 | commit `474bac2` |
| Battery-aware sharing, same scenario | unmet 142.22 → 135.02 kWh; service → 86.8% | commit `3f67a5f` |
| Efficiency/fairness trade-off, Stage 4 | **+4.76% cost for −37.9% benefit inequality** | commit `9358f95` |
| Efficiency/fairness, normal grid | cost invariant to 8 s.f.; Jain 0.465 → 0.622 | commit `9358f95` |
| Energy conservation check | exact to 1e-16 (1e-9 with battery lending) | commits `1f06d0c`, `3f67a5f` |
| Cross-language packet agreement | byte fixture decoded identically by C++ and Python | commit `d0a8ef2` |
| Total automated tests | 129 simulation + 57 backend/gateway + 54 native codec + 76 native crypto | various |

---

## Narrative threads worth building the report around

These are the through-lines that connect otherwise separate pieces of work.

**1. Verification found real bugs — repeatedly, and by design.**
The outage-blind surplus classifier (`04bb1b8`), the zero-trade market
composition problem (`7347d66`), the SLSQP optimiser silently converging to a
worse answer (`25657d7`), the missing `soc_percent` on read (`ae0c602`), the
board misidentification caught by a boot diagnostic (`553673b`), and three
backend defects found by code review. None were found by luck; each was surfaced
by a test, a cross-check, or a diagnostic written for the purpose.

**2. Negative results are recorded rather than quietly dropped.**
Timing diversity did *not* fix the zero-trade problem. SLSQP was unsafe *even
with* an exact gradient. Community cost is *invariant* to the allocation split
under a normal grid. Each is a finding.

**3. Simplifications are declared, not hidden.**
Ex-post settlement (with Virtual Net Billing precedent), non-propagating battery
lending, the local DC interconnect assumption, and compile-time pre-shared keys
are all documented in-code and flagged as belonging in an assumptions or
limitations section.

**4. Two independent implementations are held to one specification.**
The C++ firmware codec and the Python gateway decoder are verified against a
committed byte fixture — *"the only thing that actually proves both
implementations agree."* Extended to the security layer at Stage 8.

**5. Scope was actively controlled, with supervisor citations.**
Exclusions (physical power transfer, AC/grid, deep PV modelling) are
supervisor-directed with timestamps, not gaps. The unresolved Honours/Masters
disagreement between supervisors is documented and was resolved by an explicit
precedence decision.

**6. Incremental hardware bring-up isolated faults cleanly.**
Each firmware stage proved exactly one thing and established a baseline for the
next: toolchain → raw SPI → packet format → transmit → link → security. When
`RegVersion` read `0x00`, the fault was unambiguously electrical because
everything above it had already been proven separately.

---

## Current status (hardware access resumed, 2026-09-19)

Full component set collected (INA219s, LoRa modules, MPPT, battery, buck
regulators). Between the pause and now, F1 (identity/auth), F2
(roles/scoping/audit, four sub-stages) and Stage 8b (gateway-side secured
telemetry, hardware-free by design) were all completed — see
`evidence/access_control_and_secured_telemetry.md` for the full record; that
file supersedes this section's earlier note that Stage 8b "has not been
started." Firmware work resumes at **Stage 9** (hardware-in-the-loop
encrypted link), carrying forward:

- **`LORA_POWER_DBM` is at 2**, proven reliable. A raise to 10 dBm failed
  deterministically (TX timeout, RadioLib error -5) on laptop USB power;
  reverting to 2 dBm on identical wiring immediately fixed it, isolating the
  cause to current draw rather than a wiring fault. Full diagnosis:
  `evidence/build_failures_and_fixes.log` entry 6. **Next action:** retry
  10 dBm on a wall adapter or powered USB hub, not a laptop port.
- **`PIN_LORA_DIO0` moved 14 → 7**, deliberate, confirmed with tk during the
  same troubleshooting session — exact wiring rationale still to be written
  up now that hardware is accessible again.
- **ICASA e.r.p./duty-cycle numeric limit is still unconfirmed** from
  primary source (`PACKET_FORMAT.md` §5.1) — independent of the above, and
  not blocking indoor bench work.
- **Real per-node keys need generating** before Stage 9 can run —
  `firmware/include/security_keys.h` (per node) and `gateway/keys.json`
  (gateway side), both gitignored with committed `.example` templates.
- **Two Stage 9 blockers found during design review, not yet fixed:**
  firmware's `seq` counter was never made NVS-persistent despite the v2
  wire-format design and the crypto test suite's own comments assuming it
  was — now a blocker for both availability (a reboot looks like sustained
  replay-rejection at the gateway) and confidentiality (counter-block reuse
  under an unrotated key); and the RX node's receive buffer is sized for a
  40-byte v2 frame, not the 44-byte v3 frame it will actually receive.
- **Gateway hosting discussed, not yet built:** laptop-always-on identified
  as a real limitation (continuous draw plausibly 10–20% of a household's
  daily PV generation); relay-plus-WiFi-buffering and a Raspberry Pi host
  named as the path forward, ESP32-as-full-gateway and a Pi Pico both
  considered and rejected. Full reasoning in
  `evidence/access_control_and_secured_telemetry.md` §4 and
  `evidence/alternatives_considered.md` #26–27.

## Known gaps in this evidence log

Stated plainly so they are not mistaken for completeness:

- **No real sensor measurements yet.** The headline deliverable — *"one real
  logged measurement session"* (Meeting 3 `49:xx`) — is still pending firmware
  Stages 10+ and INA219 integration
- **PV profile recording/replay is blocked** — lab supplies are analogue
- **Meeting 1 and 2 material is thin** here; `docs/supervisor_meeting_notes.md`
  and `docs/sw5_prior_correspondence.md` were not mined in depth
- **Meeting 4 is only partially transcript-backed** (`00:00`–`12:19`)
- The **60 s transmission cadence** has not been reconciled with the supervisors'
  2–10 minute guidance
- **ICASA 433 MHz check (2026-09-12), partially resolved.** Confirmed from the
  primary source (NRFP 2021, NF8) that unlicensed non-specific SRD use of
  433.05–434.79 MHz is permitted, and that this band gets **no mutual
  interference protection** against the co-primary amateur radio allocation —
  a citable limitation for link reliability. **Not resolved**: the exact
  numeric e.r.p./duty-cycle limit, which the NRFP defers to the Spectrum
  Regulations 2015's prescribed schedule — that document's fetched text has
  no matching "433" entry. Working assumption (10 mW e.r.p., <10% duty cycle)
  is unconfirmed. See `PACKET_FORMAT.md` §5.1. Duty cycle itself is not the
  binding constraint under either the old 1% or this 10% figure (0.48%
  measured); conducted power margin against the e.r.p. figure is thinner,
  since e.r.p. includes antenna gain and conducted dBm does not — this is why
  `LORA_POWER_DBM` was raised only 2→10 dBm and not further, pending the
  actual annexure figure
- Airtime is measured **only at SF9**

---

## Maintenance

Add to this as stages complete, rather than reconstructing later. The per-stage
pattern that has worked: objective → reasoning → alternatives rejected →
measured result → what it proves. Raw serial output and test runs go in
`evidence/` verbatim; interpretation goes in the themed files.
