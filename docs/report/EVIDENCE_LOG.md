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
| `evidence/alternatives_considered.md` | Consolidated design options evaluated and rejected — blockchain, mesh networking, LoRaWAN, framework and database choices, FreeRTOS vs. interrupt, session/JWT, RBAC ordering, gateway crypto independence, gateway hosting; **#28–32 (2026-09-19): bridge validation, `seq` persistence strategy, PlatformIO test reporting, harness commit-vs-delete, bench node identity** | Methodology, Discussion, Future work |
| `evidence/access_control_and_secured_telemetry.md` | F1 (auth), F2 (RBAC/scoping/audit), Stage 8b (gateway crypto mirror) — design decisions, defects found, mutation-testing tables, the gateway-hosting question | Methodology, Implementation, Discussion, a candidate Security chapter |
| `evidence/stage2_toolchain_bringup.log` | Raw serial output: chip identity, PSRAM detection failure and fix, heap baseline | Results |
| `evidence/stage3_spi_bringup.log` | Raw serial output: SX1278 register probe, failure case and success on two boards | Results |
| `evidence/stage5_lora_tx_airtime.log` | Raw serial output: first transmission, **290 ms measured airtime** with formula cross-check | Results |
| `evidence/stage6_two_node_link.log` | Raw serial output: **93 consecutive packets**, RSSI/SNR, heap stability | Results |
| `evidence/stage6b_2dbm_baseline_before_power_increase.log` | Raw serial output: 151 packets at 2 dBm (pre power increase), RSSI −56 to −74 dBm, SNR 9.5–14.2 dB, deliberate "before" half of a 2→10 dBm A/B comparison | Results |
| `evidence/stage8_crypto_verification.log` | FIPS-197 and RFC 4493 vector results, 76-check suite, sealed frame bytes | Results, Verification |
| `evidence/stage9_5_secured_link_bench.log` | **Raw serial + terminal output: the secured link working over real RF. TX boot proving NVS seq persistence, DIO0 interrupt defect and the polling diagnostic that isolated it, four decrypted over-the-air frames, 16 live frames accepted, the accept/replay-reject/tamper-reject/no-poisoning demonstration, and a prediction that missed with its resolution** | Results, Verification, Discussion |
| `evidence/build_failures_and_fixes.log` | Defects encountered during bring-up and how each was diagnosed | Discussion, Reflection |

---

## Headline measured results

Everything in this table is a real measurement with a traceable source.

| Result | Value | Source |
|---|---|---|
| LoRa time-on-air, 40-byte frame at SF9 | **290 ms measured** (287.7 ms calculated) | `stage5_lora_tx_airtime.log` |
| LoRa time-on-air, **44-byte** sealed v3 frame at SF9 | **290 ms measured** (287.7 ms calculated) — *identical*: both sizes quantise to 58 payload symbols, 44 bytes landing exactly on the boundary, so the v2→v3 growth costs zero airtime | `stage9_5_secured_link_bench.log` |
| Duty cycle at 60 s cadence | **0.48%** (within 1% allowance) — unchanged by the v3 frame growth, per the row above | derived from above |
| Secured link over real RF, live frames accepted | **16 consecutive**, zero rejections, RSSI −63 to −66 dBm, SNR 13.0–13.8 dB | `stage9_5_secured_link_bench.log` |
| Replay rejected on real captured frame | byte-identical frame accepted once, then refused | `stage9_5_secured_link_bench.log` §5 |
| Tamper rejected on real captured frame | one flipped ciphertext bit → MAC verification failure | `stage9_5_secured_link_bench.log` §5 |
| Forged frame cannot poison the replay window | forged `seq=289` refused, legitimate `seq=289` still accepted afterwards | `stage9_5_secured_link_bench.log` §5 |
| NVS `seq` persistence on real hardware | power-on boot resumed at `seq=100`, not 0 | `stage9_5_secured_link_bench.log` §1 |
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
| Total automated tests (as of 2026-09-11) | 129 simulation + 57 backend/gateway + 54 native codec + 76 native crypto | various |
| Total automated tests (as of 2026-09-19) | 129 simulation + **230** backend/gateway + 54 native codec + 76 native crypto + **1268 native seq_store checks** | F1, F2, 8b, 9.1, 9.2 |

Earlier counts are kept rather than overwritten: the growth is itself
evidence of where verification effort went and when. Note the two rows count
different things in one respect — the native suites report individual
`CHECK` assertions, the Python suites report test functions.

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

*Added 2026-09-19:* the strongest instance of this is one level up — mutation
testing finding a hole in the **tests themselves**. Stage 9.2's first six
tests all passed against a deliberately broken `seq_store` whose ordering
violation would have caused AES-CTR keystream reuse after a single failed
flash write. They asserted that failures were *reported* and never that the
state a failure *left behind* was clean. A seventh test closed it. The same
lesson had already been learned once on the gateway side at 8b.4 and not
carried across — which is the more honest finding, and a better argument for
mutation testing than any of the cases where it merely confirmed what was
already believed. Two earlier instances point the same way: a test whose
values could not have discriminated the property it claimed to test (8b.3,
caught before the mutation was even run), and a fixture test proving what a
round-trip test structurally could not (8b.1).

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

## Status history

Entries accumulate, newest last. Earlier entries are **annotated in place**
when an item is resolved rather than rewritten or deleted — the point of
this section is the trail, not a snapshot. A claim that turned out to be
wrong stays visible with the correction next to it, because how a position
changed is itself report material.

---

### 2026-09-19 (morning) — hardware access resumed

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
  — *Still open as of the evening entry below. Must stay at 2 for all of
  Stage 9; retry it as a separate change afterwards, not concurrently.*
- **`PIN_LORA_DIO0` moved 14 → 7**, deliberate, confirmed with tk during the
  same troubleshooting session — exact wiring rationale still to be written
  up now that hardware is accessible again. — *Still open.*
- **ICASA e.r.p./duty-cycle numeric limit is still unconfirmed** from
  primary source (`PACKET_FORMAT.md` §5.1) — independent of the above, and
  not blocking indoor bench work. — *Still open.*
- **Real per-node keys need generating** before Stage 9 can run —
  `firmware/include/security_keys.h` (per node) and `gateway/keys.json`
  (gateway side), both gitignored with committed `.example` templates.
  — **RESOLVED 2026-09-19 evening** (Stage 9.3): generated for node 1,
  both files written and verified to agree byte for byte.
- **Two Stage 9 blockers found during design review, not yet fixed:**
  firmware's `seq` counter was never made NVS-persistent despite the v2
  wire-format design and the crypto test suite's own comments assuming it
  was — now a blocker for both availability (a reboot looks like sustained
  replay-rejection at the gateway) and confidentiality (counter-block reuse
  under an unrotated key); and the RX node's receive buffer is sized for a
  40-byte v2 frame, not the 44-byte v3 frame it will actually receive.
  — **First half RESOLVED 2026-09-19 evening** (Stage 9.2). *Second half
  (RX buffer) still open, now the blocker for Stage 9.4.*
- **Gateway hosting discussed, not yet built:** laptop-always-on identified
  as a real limitation (continuous draw plausibly 10–20% of a household's
  daily PV generation); relay-plus-WiFi-buffering and a Raspberry Pi host
  named as the path forward, ESP32-as-full-gateway and a Pi Pico both
  considered and rejected. Full reasoning in
  `evidence/access_control_and_secured_telemetry.md` §4 and
  `evidence/alternatives_considered.md` #26–27. — *Still open; future work
  after Stage 9.5, deliberately not before.*

---

### 2026-09-19 (evening) — Stages 9.1, 9.2, 9.3 complete

Three sub-stages of Stage 9 landed, all hardware-free or build-only. Full
per-stage detail in `FIRMWARE_ROADMAP.md`; the decisions are in
`evidence/alternatives_considered.md` #28–32.

- **9.1 — serial-to-HTTP bridge** (`gateway/bridge.py`). 16 tests, 0
  failures; full suite 230. Deliberately performs no validation: a 3-byte
  nonsense frame is forwarded rather than filtered, because duplicating the
  backend's checks here would create a second implementation free to drift.
  Two mutations caught, both guarding *design invariants* rather than
  correctness — adding a plausible 44-byte length check broke exactly the
  test asserting the bridge must not validate. Worth noting in the report: a
  test that fails when someone *improves* the code is protecting a decision.
- **9.2 — persisted `seq`** (`firmware/src/storage/seq_store.cpp`). 1268
  checks, 0 failures. Reserve-ahead batching, N=100, committing the
  high-water mark to flash *before* any value in that range is used.
  **Mutation testing found a real gap in my own first test suite**: the
  most security-critical mutation (advancing the reservation before
  confirming the flash write) survived all six original tests, because they
  asserted on the *return value* of a failed call and never on the state it
  left behind — the same failure shape tk had insisted on testing for in
  8b.4 ("rejected without state corruption"), not carried across to the
  firmware side. A seventh test was added and the mutation then died. Three
  mutations, 3 / 7 / 113 failures respectively.
- **9.3 — TX seals before transmit**. Both environments build. Keys
  generated with the .NET CSPRNG rather than the `Get-Random` in the
  template's own comment, which is a general-purpose PRNG — the template
  comment is now wrong and should be corrected. **Keyless-relay decision
  verified by inspecting the compiled artifact** rather than asserted:
  the key bytes appear in `node_tx/firmware.bin` and are absent from
  `node_rx/firmware.bin`.

**Measured/recorded this session:**

| Item | Value |
|---|---|
| Firmware image, node_tx | 326,368 B (RAM 6.2%, flash 9.8%) |
| Firmware image, node_rx | 316,688 B (RAM 6.2%, flash 9.5%) |
| Host test suite, `seq_store` | 1268 checks, 0 failures |
| Host test suite, `crypto` / `packet` | 76 / 54 checks, 0 failures |
| Python suite, backend + gateway | 230 passed |

**Corrections to earlier claims in this log:**

- The headline **"290 ms measured airtime"** describes a **40-byte** frame.
  From 9.3 onward the node transmits 44 bytes, so that figure no longer
  describes what is on the air and must be re-measured at 9.5. It is left
  in the results table above with this caveat rather than deleted, since it
  is still the correct measurement for the frame size it was taken at.
- `pio test -e native` had **never actually been run successfully** before
  this session. The crypto suite's "76 checks" came from the manual `g++`
  command in the test file's own header. The PlatformIO path was broken
  (`test_build_src` defaults to `no`, so `src/` was never linked into test
  binaries) and is now fixed. This does not invalidate the 76-check result
  — same code, same tests, different runner — but the log previously
  implied a verification route that did not work.

**Open items carried into Stage 9.4:**

- **RX receive buffer is still 40 bytes** and will truncate every 44-byte
  frame. 9.3 is therefore *not bench-verifiable on its own*; 9.3 and 9.4
  must be flashed and tested together. — **RESOLVED** in the 9.4 entry
  below, though the underlying truncation behaviour turned out to be worse
  than "the buffer is too small" — see there.
- `security_keys.h.example`'s key-generation comment still recommends
  `Get-Random`. Not used for the real keys, but it should not stay there.
  — *Still open.*
- Everything marked *still open* in the morning entry above.

---

### 2026-09-19 (late) — Stage 9.4 complete, relay is keyless and protocol-blind

Both firmware environments build. Nothing radio-verified yet; that is 9.5.

**A latent defect found by reading, not by testing.** `radio::receive()`
truncates **silently** — a packet longer than the caller's buffer is
clamped and still reported as success, with `out_len == max_len`,
indistinguishable from a genuine packet of that length. The planned work
for this stage was "resize the buffer 40 → 44", which would have worked
while leaving this in place. The failure it was about to cause: a 44-byte
frame into the old 40-byte buffer produces no error at all, just 40
plausible bytes that fail their MAC at the gateway with nothing anywhere
indicating truncation. Now documented in `comms/radio.h`. Worth the report:
the bug was not in code anyone wrote this week, and no test would have
caught it, because the function does exactly what it says — it was the
*silence* that was wrong.

**Design decision (tk's call):** the relay's receive buffer is sized by
what the radio can deliver (`radio::MAX_PACKET_SIZE = 255`, pinned to
RadioLib's constant by `static_assert`) rather than by the current frame
size. A relay that knows the protocol's frame size is not protocol-blind,
and would need reflashing for any future format change. Full reasoning and
the rejected alternative in `alternatives_considered.md` #33.

**Stale test data was hiding a live mutation.** `test_bridge.py` listed
`"RX  40 bytes, decode FAILED (expected 40)"` among lines the bridge must
ignore — sampled from firmware that 9.3 had already made obsolete.
Replacing it with lines the new relay actually prints included the banner
line that *mentions* `PBF` without starting with it. Mutating
`parse_line`'s prefix check into a substring test then behaved as follows:

| Test data | Result against the mutation |
|---|---|
| Pre-9.4 ignore list | **16 passed** — mutation survives, no signal |
| Post-9.4 ignore list | **1 failed** — dies on the banner line |

Recorded because the usual framing of this work is housekeeping. It was
not: the test data *was* the coverage, and refreshing it against reality
turned a surviving mutation into a killed one. This is the third instance
in this project of a test that looked fine being unable to discriminate the
property it claimed to test (after 8b.3's replay-window values and 9.2's
six-test suite), which is now enough of a pattern to say something in the
report about test data drifting away from the system it samples.

**Open items carried into Stage 9.5 (the first step needing the radio):**

- Flash both nodes and confirm a real over-the-air exchange. Everything up
  to this point is verified only in software. — **RESOLVED**, see below.
- **`LORA_POWER_DBM` must stay at 2** for all of 9.5 — it is the known-good
  baseline. Retry 10 dBm on a wall adapter as a *separate* change
  afterwards, never concurrently with bench bring-up. — *Held at 2
  throughout. Retry still open.*
- **Re-measure airtime at 44 bytes.** The 290 ms figure is for 40 bytes and
  no longer describes what is transmitted. — **RETRACTED.** It does still
  describe it, exactly. Both 40 and 44 bytes quantise to 58 payload symbols
  at SF9/CR4/5, so the figure is unchanged and so is the 0.48% duty cycle.
  The caveat was worth raising and turned out not to apply; left here with
  its correction rather than deleted, since "checked whether the frame
  growth mattered and it provably did not" is a stronger claim than never
  having asked.
- Confirm NVS `seq` persistence on real hardware by power-cycling the TX
  node — the one part of Stage 9.2 that host tests structurally could not
  reach (`storage/seq_store_nvs.cpp`). — **RESOLVED**, and without needing
  a dedicated test: the TX boot log shows `Reset: power-on` with
  `[seq= 100]` as its first frame, where an empty NVS would give 0.
- `security_keys.h.example`'s `Get-Random` comment, still open from above.
  — *Still open.*

---

### 2026-09-20 (00:30) — Stage 9.5 complete: secured link working over real RF

**Stage 9 is done.** Two ESP32-S3 nodes exchanging AES-128-CTR encrypted,
CMAC-authenticated, replay-protected telemetry over a real 433 MHz link,
end to end into the backend. Verbatim capture in
`evidence/stage9_5_secured_link_bench.log`; interpretation in
`FIRMWARE_ROADMAP.md` Stage 9.5. Headline numbers are in the results table
above.

The substantive security result is not the replay or tamper rejection on
its own — it is that a forged frame claiming `seq=289` was refused on its
MAC and the *legitimate* `seq=289` was then still accepted. Verification
demonstrably precedes the replay check, so an attacker with no key cannot
lock a node out by poisoning its window. That property was unit-tested at
8b.4; it is now demonstrated on frames that came off the air.

**Defect found, unresolved: the DIO0 interrupt never fires.** The relay
initialised cleanly and heard nothing. Because every signal in the normal
build routes through that interrupt, it could not be ruled in or out from
outside — so a `node_rx_poll` diagnostic env was added that polls the
modem's own registers and ignores DIO0. Packets had been arriving the whole
time at RSSI −60 dBm, SNR 13–14 dB. Radio, antennas, frequency, sync word
and modem config are all correct. Everything in this entry was captured on
the polling build.

Before debugging the wiring further there is a design question worth
settling: `loop()` polls every 10 ms, airtime is 290 ms, packets arrive
every 10 s, and RxDone latches until read — so polling structurally cannot
miss a packet here. Stage 6 justified the interrupt against a FreeRTOS
task, never against polling. The interrupt may be buying nothing this
application can measure.

**Incidental finding, flagged as a Stage 10 blocker:** `main.py` runs a
`ReplaySource` feeding synthetic telemetry for nodes 1–3 through the *same*
`IngestService`, every 5 s, **on by default**. The real hardware node and a
simulated node are both `node_id 1`, separated only by the `source` column,
so any per-node query that does not filter on source blends simulation with
real data. Harmless while telemetry is placeholder constants; not harmless
once the INA219s are producing real measurements.

**A prediction that missed.** The security demonstration was run twice; the
first attempt rejected a frame that was predicted to be accepted. The code
was checked before re-running rather than after — `ReplayWindow()` is
constructed empty with no DB seeding — and a genuinely fresh backend then
behaved exactly as predicted. No defect: the prediction was right about the
mechanism and wrong about the state the system was in. Recorded in the log
with its resolution rather than tidied away.

**Open items carried forward:**

- **DIO0 interrupt defect**, above — decide interrupt-vs-polling first.
- **`node_id` collision between simulated and real data** — Stage 10 blocker.
- **Backend startup logging does not appear under uvicorn**, so the running
  configuration (keys loaded, replay on/off) cannot be confirmed from its
  output. Minor, but a backend that will not say what mode it is in is a
  poor thing to debug against.
- `LORA_POWER_DBM` 10 dBm retry on a wall adapter; `PIN_LORA_DIO0` wiring
  write-up (now entangled with the defect above); ICASA e.r.p. figure;
  `Get-Random` in the key template — all still open from earlier entries.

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

**Append, do not overwrite.** This is a running log, and the evolution of a
position is evidence in its own right — a claim that changed, a figure that
was superseded, a blocker that got resolved, an approach that was tried and
abandoned. When something is no longer current, annotate it in place
(*RESOLVED*, *superseded*, *still open*, *corrected*) rather than editing it
away. A rewritten log reads tidier and is worth less: it cannot show an
examiner how a decision was actually reached, only where it landed.

This rule was added on 2026-09-19 after the opposite was done — the
"hardware access resumed" status section was replaced wholesale with a
compressed summary, losing the LoRa power-supply diagnosis detail, the DIO0
rewiring note and the blocker explanations. They were restored from the
prior version and the section restructured to accumulate. Two figures that
are now stale are deliberately kept visible with their caveats rather than
corrected in place: the 290 ms airtime measurement (correct for the 40-byte
frame it was taken on, superseded by 44-byte frames from Stage 9.3) and the
2026-09-11 test counts.
