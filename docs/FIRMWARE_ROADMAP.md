# Power Barter — Sensing Node Firmware Roadmap

**Purpose:** live tracking document for the incremental sensing-node firmware
build-out. Supersedes the stage list as it's existed only in chat up to now.
Each stage follows the same process: objective → engineering reasoning →
dependencies → files touched → implementation → build/flash/test
instructions → expected results → **wait for confirmation before the next
stage**. Nothing here is written until its stage is actually reached.

**Last updated:** 2026-09-19.

**Status key:** ✅ Done · 🟡 In progress · 🔴 Not started

---

## ▶ Hardware access resumed (2026-09-19)

Full component set collected (INA219s, LoRa modules, MPPT, battery, buck
regulators). Stage 8b was completed the evening before, hardware-free,
specifically to clear it off the critical path before bench time — see its
Result section below. Firmware work resumes at **Stage 9**, carrying
forward the unresolved items from the previous pause:

- `LORA_POWER_DBM` is at **2** after a raise to 10 dBm failed
  deterministically (TX timeout). Root-caused to laptop USB supply current
  limits, not a wiring defect — see
  `docs/report/evidence/build_failures_and_fixes.log` entry 6. **First
  thing to try now:** retry 10 dBm on a wall adapter/powered hub.
- `PIN_LORA_DIO0` moved 14 → 7 (deliberate, confirmed) — still needs its
  wiring rationale written up properly now that hardware is accessible
  again.
- Real per-node keys need generating and placing in
  `firmware/include/security_keys.h` (per node) and `gateway/keys.json`
  (gateway side, one file covering all nodes) before Stage 9's encrypted
  link can run — both gitignored, both have committed `.example` templates
  with the generation command in their own comments.

---

## Stage 0 — Repository inspection ✅

Existing firmware, packet format, gateway, and backend inspected. Identified
two hardware-mismatch conflicts inherited from earlier work (wrong radio
class, wrong sensor library/constants) and the neighbour-energy measurement
gap (resolved: neighbour import/export is a coordinator-level derived
quantity, not something the node measures directly — see chat history for
the full DC-bus current-balance argument).

## Stage 1 — Development environment decision ✅

PlatformIO + Arduino framework, chosen specifically for the `native` host
test environment — lets `measurement/` and `energy/` logic be unit-tested
without any hardware attached. Confirmed by tk.

## Stage 2 — Toolchain bring-up ✅

Minimal boot/heartbeat diagnostic (`src/main.cpp`), no radio, no sensors.
Along the way: corrected the board profile (physical hardware is a
YD-ESP32-S3 / ESP32-S3-WROOM-1-N16R8, not a genuine Seeed XIAO ESP32S3 —
16 MB flash, 8 MB Octal PSRAM, `board_build.arduino.memory_type = qio_opi`
+ `-DBOARD_HAS_PSRAM`), and dropped native-USB-CDC build flags so flashing
and Serial monitoring share one cable via the board's CH343P bridge chip
("COM" port). Committed as `553673b`.

## Stage 3 — SX1278 SPI bring-up 🟡 IN PROGRESS

Raw SPI register read (`RegVersion` @ 0x42, expect `0x12`) — proves the
electrical link before any radio library is trusted. Code written
(`include/config.h`, `include/comms/lora_link.h`, `src/comms/lora_link.cpp`,
`src/main.cpp`). **Waiting on tk:** physical wiring per the pin map (SCK=12,
MISO=13, MOSI=11, NSS=10, RESET=4, DIO0=14), decoupling caps in place, then
flash + confirm `RegVersion=0x12`.

---

## Stage 4 — Packet v2 ✅

**Objective:** two independent, already-justified format changes, bundled
into one wire-format break instead of two.

1. Add `v_pv_mv` (`uint16`) — the PV INA219 sits pre-controller (panel-side),
   giving a distinct voltage rail from the battery/load bus. The existing
   single `v_bus_mv` field would compute PV power at the wrong voltage
   (~35% error) without this.
2. Widen `seq` from `uint16` to `uint32`, **and persist it in NVS flash,
   incrementing before every TX.** This is a security prerequisite, not a
   nice-to-have: Stage 8's AES-CTR encryption derives its nonce from
   `node_id` + `seq`, and CTR-mode nonce reuse is a full confidentiality
   break. A `uint16` wrapping every ~45 days, reset to 0 on every reboot,
   would reuse nonces routinely. `uint32` at this cadence effectively never
   wraps, and NVS persistence means a reboot doesn't restart the counter.

**Frame size:** 36 → 40 bytes (v1 + 2 for `v_pv_mv` + 2 for wider `seq`),
before Stage 8 adds the MAC tag.

**Files:** `powerbarter_packet.h`, `gateway/packet.py`, `PACKET_FORMAT.md`,
the shared byte fixture, `telemetry_raw` schema, ingest service.

## Stage 5 — LoRa TX ✅

Reuse the existing packet codec, send v2 packets over the now-proven SPI
link. Plaintext still — encryption is Stage 8, deliberately kept separate
so a TX failure here is unambiguously a radio/protocol issue, not a crypto
bug.

**Result (2026-09-09):** 4/4 transmissions OK, heap flat, no brownout even
without the decoupling caps (mitigated by a deliberately conservative
2 dBm output power - kept at 2 dBm going into Stage 6 rather than raised,
since the caps still aren't installed). Measured airtime 290 ms for the
40-byte v2 frame at SF9/125kHz/CR4-5, matching a from-scratch formula
recomputation (~287.7 ms) - fed back into `PACKET_FORMAT.md` section 5,
resolving the recompute/re-measure flag left there at Stage 4.

## Stage 6 — LoRa RX + two-node link ✅

Two nodes exchanging plaintext v2 packets. This is also where the
FSM-vs-FreeRTOS architecture question (deferred since Stage 0) gets settled
properly, based on what RX actually demands (async DIO0 IRQ handling).

**Architecture decided:** interrupt-driven flag on DIO0 checked in the main
loop, not a dedicated FreeRTOS task - see the reasoning captured directly in
`main.cpp`. No task earns its complexity here since nothing else on this
node blocks anywhere near LoRa's own airtime.

**Result (2026-09-09):** real two-node link over the air, not loopback -
RX decoded every field byte-accurate against what TX sent (`v_bus`, `v_pv`,
all three currents), across 100 consecutive packets (seq 0-99) with zero
malformed/failed decodes from RF causes. RSSI -53 to -64 dBm, SNR 10-14 dB
(healthy, expected drift from normal movement/multipath during a multi-
minute test at close range). Heap settled at a flat -636 bytes from packet
8 onward and held there for 92 straight packets - confirmed one-time
RadioLib buffer allocation, not a leak. One anomalous zero-length decode
failure at the very end traced to the module being physically bumped/
dropped during testing (rssi=0/snr=0 confirmed it wasn't a real RF event) -
mechanical, not a firmware or protocol issue; the decode-and-log path
handled it exactly as designed rather than crashing or misinterpreting it.

**Everything through here must work in plaintext before Stage 7 starts** —
debugging crypto and radio bring-up simultaneously would make both harder
to isolate.

---

## Stage 7 — Security design (documentation, no code) ✅

**Full design now in `docs/SECURITY.md`** — the summary below is kept as a
quick reference; that document is the authority (exact byte-level nonce
construction, MAC scope, key provisioning, and citation-precise LoRaWAN
references for the report).

Locked in with tk (2026-09-09): **AES-128-CTR encryption + AES-128-CMAC
authentication**, explicitly LoRaWAN-*inspired* (report language: cite the
LoRaWAN payload-encryption construction specifically, not "standard
AES-CTR," and be precise that Power Barter does not implement LoRaWAN
itself).

- **Separate keys for separate purposes:** `K_enc` (AES-CTR) and `K_mac`
  (AES-CMAC) are independent, never reused across purposes — mirrors
  LoRaWAN's own `AppSKey`/`NwkSKey` separation.
- **Associated data:** the plaintext header (`version`, `flags`, `node_id`,
  `seq`) is authenticated but not encrypted — the receiver needs it to
  locate the right key and reconstruct the nonce before decryption can even
  start.
- **Nonce:** built from `node_id` + the persistent `uint32 seq` (Stage 4).
  Never transmitted separately — the receiver already has both fields.
- **Replay protection:** gateway tracks last-seen `seq` per `node_id`,
  rejects anything not strictly increasing.
- **MAC tag:** 4 bytes, truncated AES-CMAC — matches LoRaWAN's own 4-byte
  MIC length.
- **Key provisioning (explicit limitation, stated plainly in the report):**
  one pre-shared key pair per node, compile-time constant. No rotation, no
  secure provisioning at manufacture. A real deployment would use per-device
  provisioning, optionally backed by a secure element (e.g. ATECC608A) —
  named as future work, not implemented here.

**Frame size:** 40 → 44 bytes (Stage 4's v2 size + 4-byte MAC; CTR mode
doesn't grow the ciphertext itself). At SF9/60s cadence this is still
comfortably inside the 1% duty-cycle budget per `PACKET_FORMAT.md` §5 — no
scale-down expected, but re-check against the section 5 table once real
airtime is measured on hardware.

**Output of this stage:** a short design note (extends `PACKET_FORMAT.md`
or a new `SECURITY.md`) covering the above, reviewed before any code is
written.

## Stage 8 — AES-128-CTR + AES-CMAC implementation, host-tested ✅ (firmware side)

**Result (2026-09-09):** 76 host checks passing, zero failures. Implemented
as three framework-free modules under `firmware/src/crypto/` (`aes128`,
`cmac`, `secure_frame`), compiled into the `native` env via
`build_src_filter = -<*> +<crypto/>` so the tested code is byte-for-byte
the code that ships — no mbedtls, for the reasons in `SECURITY.md` 8a.

Verified against published standard vectors, not just self-consistency:
FIPS-197 for AES-128, all four RFC 4493 vectors for CMAC (including the
empty-message case, which is the only one exercising the padding branch).
Protocol-level tests cover round-trip through the real packet codec,
payload actually being encrypted (a `seal()` that forgot to encrypt would
otherwise round-trip perfectly), **all 44 single-byte tamper positions
rejected**, wrong-key rejection, malformed-length rejection, bare-v2
downgrade rejection, and two nonce-reuse properties (differing `seq` and
differing `node_id` must both change the ciphertext; the two payload blocks
must not share keystream).

Cross-implementation fixture emitted at
`gateway/tests/fixtures/secured_frame_v3.bin` — the same discipline the
plaintext codec uses, giving the Python side a known-answer target.

**Still outstanding for this stage:** the gateway-side Python mirror
(decrypt + verify + the replay-window check), tested against that fixture.
Firmware can reach Stage 9 without it, but end-to-end to the backend needs
it. Tracked as Stage 8b below.

## Stage 8b — Gateway-side Python crypto mirror ✅

**Result (2026-09-19):** four sub-stages, 25 new tests (`gateway/tests/
test_secure_frame.py`: 18; `backend/tests/test_ingest_secure.py`: 7), full
suite (`backend/tests` + `gateway/tests`) at **214 passed**. Done entirely
hardware-free, the evening before hardware access resumed, specifically so
Stage 9 starts at the bench rather than in an editor.

**8b.1 — `gateway/secure_frame.py`: `seal()`/`open_frame()`.** Deliberately
NOT a Python port of `firmware/src/crypto/aes128.cpp`/`cmac.cpp` — a
translation would inherit any bug already in the C++, and the fixture check
would then pass with both sides confidently wrong together. Uses
pyca/cryptography (AES-ECB as the raw block-cipher primitive for CTR
keystream generation, `cmac.CMAC` for RFC 4493) as a genuinely independent
implementation. Verified against the committed `secured_frame_v3.bin` —
decrypts a frame the *firmware itself* produced and checks every field.
Mutation tested: corrupting the counter-block index byte (`block[15] = 0`
instead of `index`) broke exactly the fixture test and nothing else — the
roundtrip test stayed green because `seal()`/`open_frame()` share the same
counter-block logic and were broken together, in agreement. That is the
concrete demonstration of why the fixture test — not the roundtrip test —
is the one that matters.

**8b.2 — rejection sweep**, mirroring `test_crypto.cpp` lines 133–246
exactly so both implementations reject identically: all 44 single-byte
tamper positions, wrong key, malformed length, bare-v2 downgrade. Mutation
tested: truncating the MAC comparison to 3 of 4 tag bytes broke exactly one
tamper position (43, the untested byte) out of 44 — proof the full sweep is
required, not a spot-check.

**8b.3 — `ReplayWindow`.** One atomic `accept(node_id, seq)` method,
deliberately not split into `check()`/`update()` — `seq` is attacker-
controlled before MAC verification, so a caller that could check and update
in separate calls could be tricked into updating on an unverified frame.
Mutation tested: making `accept()` update state even on rejection broke
`test_rejected_frame_does_not_corrupt_the_window` — but only after that
test itself was corrected first. Its original form (100 → 50 rejected → 101
accepted) couldn't have caught this bug regardless of which way `accept()`
behaved, since 101 exceeds both the real and the corrupted baseline —
caught before the mutation was even run, by checking whether the test's own
values could discriminate the property it claimed to test.

**8b.4 — wired into `IngestService.ingest_frame()`**, not the HTTP endpoint,
so `/ingest/frame` needs zero crypto awareness — a rejected frame is just
another `PacketError`, same as it always handled. Per-node keys load from
`gateway/keys.json` (gitignored; `gateway/keys.example.json` committed,
mirroring `security_keys.h.example`'s placeholder-detection and key-
separation checks). **Design call, reviewed and confirmed with tk:**
missing/invalid keys fail at request time, not startup — the whole backend
must not go down over crypto keys not being configured yet, but a missing
KeyStore must never become a permissive fallback for secured traffic.
Dispatch to the v3 path is on the frame's own version byte
(`raw[0] == SECURED_VERSION`), not on length — tk's correction to the
original design, which had checked `len(raw) == 44`. Length and version
happen to coincide today (v2 fixed at 40 bytes, v3 fixed at 44), but
version is what the protocol actually uses to mean "this is a secured
frame"; dispatching on length would have been relying on a coincidence
rather than reading the field designed for the purpose.

The property this whole stage was built toward: MAC verification must
complete *before* the replay window is ever touched, so a forged frame with
an arbitrary `seq` that fails authentication cannot poison a node's window
and lock out every legitimate frame afterwards — a denial-of-service
needing no key at all. Proved end-to-end, not by mocking `ReplayWindow` in
isolation, by `test_invalid_mac_cannot_poison_replay_window`: a
corrupted-tag frame carrying `seq=0xFFFFFFFF` is rejected, then a
legitimate frame at `seq=101` for the same node must still succeed.
Mutation tested by swapping the order (read `seq` and check replay from the
*unverified* sealed header, before `open_frame()`): broke exactly that one
test, and the traceback showed the precise mechanism — the legitimate
follow-up frame rejected as `"replayed or out-of-order seq"`, poisoned by
the forged frame despite its MAC never verifying.

## Stage 9 — Hardware-in-the-loop encrypted LoRa link

Two real nodes exchanging authenticated, encrypted v2+MAC packets over
actual SPI/radio. This is also the strongest demo artifact for the report:
capture a legitimate exchange, then show a replayed packet and a
bit-flipped packet both get rejected at the gateway.

---

## Stage 10 — MeasurementProvider interface + MockProvider

`measurement/measurement_provider.h` (pure virtual interface) +
`mock_provider.{h,cpp}` — lets everything downstream be built and tested
without physical INA219s.

## Stage 11 — Energy accumulator

`energy/accumulator.{h,cpp}` — `E += P·dt`, charge/discharge split,
host-tested in `native` with known numeric cases.

## Stage 12 — State machine

Formalise BOOT→INITIALISE→SELF_TEST→MEASURE→PROCESS→COMMUNICATE→
POWER_MANAGEMENT, refined against whatever Stage 6 concluded about
FSM vs. FreeRTOS.

## Stage 13 — INA219 driver

On sensor arrival. Fixes the shunt-constant conflict inherited from the
original (INA226-targeted) code — 0.1 Ω onboard shunt, not 0.002 Ω.

## Stage 14 — Real measurement integration

Wire `INA219MeasurementProvider` in behind the same interface `MockProvider`
already proved out at Stage 10.

## Stage 15 — Power management

Deliberately last among the firmware-logic stages — sleep policy needs the
full measure/communicate/energy picture in place first to make an informed
power-vs-resolution trade-off, per the original spec's explicit warning
against implementing deep sleep just because it's low-power.

## Stage 16 — Fault handling, validation, system tests

Full system-test matrix from the original spec (PV/battery/load
combinations, comm failure, sensor failure, wake/sleep cycle), plus the
Stage 9 security fault cases folded in as part of the same comprehensive
pass rather than a one-off demo.

---

## Parallel track — backend/gateway hardening (not firmware-blocked)

Decoupled from the stage sequence above; can happen anytime, independent of
firmware progress:

- HTTPS (self-signed cert acceptable for a lab demo)
- Bearer token / API key on gateway → backend requests
- Narrow CORS from the current `allow_origins=["*"]` (`backend/app/main.py`)
  to the actual known origin(s)
