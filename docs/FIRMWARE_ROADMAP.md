# Power Barter — Sensing Node Firmware Roadmap

**Purpose:** live tracking document for the incremental sensing-node firmware
build-out. Supersedes the stage list as it's existed only in chat up to now.
Each stage follows the same process: objective → engineering reasoning →
dependencies → files touched → implementation → build/flash/test
instructions → expected results → **wait for confirmation before the next
stage**. Nothing here is written until its stage is actually reached.

**Last updated:** 2026-09-20 (Stage 9 complete).

**Status key:** ✅ Done · 🟡 In progress · 🔴 Not started

---

## ▶ Current position (2026-09-20): Stage 9 complete, Stage 10 next

The secured LoRa link works end to end over real RF — see Stage 9.5 below
and `docs/report/evidence/stage9_5_secured_link_bench.log`. **Next stage is
10** (MeasurementProvider + MockProvider), which begins the path to real
INA219 sensing.

Two things to settle before or during Stage 10, both from the 9.5 bench
session:

- **DIO0 interrupt defect, unresolved.** The relay receives correctly on the
  `node_rx_poll` build; the interrupt-driven path does not work. Decide
  interrupt-versus-polling before spending more time on the wiring — see
  Stage 9.5. Note `PIN_LORA_DIO0` must be a legal GPIO: GPIO 3 was tried
  during debugging and is a boot-strapping pin, listed as unusable in
  `config.h`'s own header.
- **`node_id` collision between simulated and real data** — a Stage 10
  blocker, since that is where real measurements start mattering. See
  Stage 9.5.

### ▶ Hardware access resumed (2026-09-19) — superseded by the above, kept for the trail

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

## Stage 3 — SX1278 SPI bring-up ✅

Raw SPI register read (`RegVersion` @ 0x42, expect `0x12`) — proves the
electrical link before any radio library is trusted. Code written
(`include/config.h`, `include/comms/lora_link.h`, `src/comms/lora_link.cpp`,
`src/main.cpp`).

**Result:** passed on two boards — raw capture in
`docs/report/evidence/stage3_spi_bringup.log`, including the failure case
(`RegVersion` reading `0x00`) that isolated a wiring fault before any radio
library was involved. `comms/lora_link.cpp` is deliberately retained as a
standalone raw-SPI diagnostic (see `comms/radio.h`), and that decision paid
off again at Stage 9.5, where a second register-level diagnostic
(`node_rx_poll`) was what separated a DIO0 interrupt fault from an RF fault.

*Status marker corrected 2026-09-20: this had read "IN PROGRESS, waiting on
tk" long after Stages 5, 6, 8 and 9 — all of which structurally require SPI
to work — had completed. Recorded rather than silently flipped, because a
stale status marker on a finished stage is exactly the kind of drift this
document exists to prevent.*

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

Two real nodes exchanging authenticated, encrypted v3 (40-byte plaintext +
4-byte CMAC tag) packets over actual SPI/radio. Split into sub-stages to
isolate faults during bench work: 9.1 proves the serial-to-HTTP path, 9.2
persists seq so reboot doesn't reset it, 9.3 wires TX to encrypt before
transmit, 9.4 makes RX a pure relay (no local decode), 9.5 captures and
demonstrates both accepted and rejected frames.

### Stage 9.1 — Serial-to-HTTP bridge ✅

**Objective:** move sealed frames from the RX relay node's USB serial to the
backend /ingest/frame endpoint, with zero validation happening in the bridge.
The bridge is transport only; the backend decides what is acceptable.

**Design:** `gateway/bridge.py` carries LoRa bytes (sealed, opaque, 44 bytes)
from a relay node's serial port to the backend via HTTP POST. Format is
`PBF <hex> [<rssi> [<snr>]]` — printable on a bench monitor, easy to parse.
Transport functions are injected (not hardcoded), so tests run without
hardware or network. Parsing distinguishes "not a frame line" (the node's own
banner/logs, ignored silently) from "claimed to be a frame and is malformed"
(counted, logged). Deliberately does NOT validate frame length, version, MAC,
or sequence — reimplementing those checks here would create a second
implementation free to drift from the tested one, the same failure mode
`gateway/secure_frame.py`'s module docstring exists to prevent.

**Tests:** `gateway/tests/test_bridge.py`, 16 checks. Three parse-time tests
(frame line format, no-payload error, bad-hex error), five bridge-behaviour
tests (forwards unvalidated, handles malformed lines and network failures
without stopping), three end-to-end tests using the real `IngestService` +
`KeyStore` + the committed `secured_frame_v3.bin` fixture wrapped in the PBF
line format — proof that the whole host-side chain works before the radio is
involved. Mutation tested: adding a plausible 44-byte length check broke
exactly the "bridge must not validate locally" test; changing malformed-hex
to silently return None broke exactly the three tests that depend on the
noise-vs-corruption distinction, while correctly leaving the empty-payload
check unaffected.

**Result (2026-09-19):** 16 passed, 0 failures. Mutations caught. Full suite
at 230 passed (214 backend + gateway, + 16 bridge).

### Stage 9.2 — Persisted sequence counter (NVS) ✅

**Objective:** TX node persists seq to ESP32 NVS using reserve-ahead batching,
so a reboot doesn't reset it. This closes two failure modes:

1. *Availability:* reboot resetting seq to 0 would look identical to a replay
   attack (strictly-increasing seq demand) at the gateway and permanently lock
   the node out.

2. *Confidentiality:* `build_counter_block()` in `crypto/secure_frame.cpp`
   copies `(node_id || seq)` straight into the AES-CTR nonce. Under an
   unrotated key, a seq that resets to 0 on reboot reuses the exact keystream
   it used before — textbook two-time-pad break, full plaintext leakage.

**Design:** Reserve-ahead batching, not write-every-frame. On init (and
whenever in-RAM counter reaches the current reservation limit), a new mark
`SEQ_RESERVE_BATCH` (100) ahead is committed to flash *before* any value in
that new range is handed out. Reboot always resumes from the persisted mark
(never the last actually-used value), so even a crash the instant after a
commit cannot cause reuse — the mark was already persisted.

Cost: up to 99 seq values burned per reboot; against a 32-bit seq space,
irrelevant even under pathological reboot-per-frame faults.

Layering: `seq_store.cpp` is dependency-free (stdint only), built and tested
on the host via `pio test -e native` — the reservation arithmetic (where a bug
would silently reopen nonce reuse) is the verified code. `seq_store_nvs.cpp`
wraps Preferences.h and is hardware-only (ESP32 NVS doesn't exist on the host).
The adapter is thin and mechanical; its correctness is proved on real hardware
at Stage 9.5 via power-cycle test.

**Tests:** seven host tests, 1268 checks.

**The seventh test exists because mutation testing found a real hole in the
first six** — worth recording in full, because it is the clearest example in
this project of mutation testing earning its keep rather than confirming
what was already believed. The original suite had six tests, all passing.
Mutation A (advance `reserved_up_to` *before* confirming the flash write
succeeded) is the single most security-critical mutation available against
this module — it directly breaks the commit-before-use ordering the whole
design rests on. **All six tests passed it. 1154 checks, 0 failures, exit
code 0.**

The reason is instructive: both fail-closed tests asserted on the *return
value* of the failing call, and the mutant still returns `false` there. What
it corrupts is the state left behind — `reserved_up_to` advanced to 200
while flash still held 100 — and nothing looked at that. Concretely: the
call *after* the failed one then sees `next_value` (100) below the bogus
`reserved_up_to` (200) and hands out 100 with no commit at all; after a
reboot flash still says 100, so the node emits 100 a second time. Same seq,
same key, same counter block — the exact keystream reuse the module was
written to prevent, reachable through one failed flash write.

This is the same failure shape tk had specifically required testing for in
8b.4 on the gateway side ("unknown node rejected *without state
corruption*"): rejection correct, residue wrong. The lesson had been learned
once and not carried across to the firmware side. Tests that check failures
are *reported* are not the same as tests that check what a failure *leaves
behind*.

`test_a_failed_commit_leaves_the_reservation_untouched` closes it: after a
failed commit, with the store still failing, a second `next()` must *also*
fail — the correct code re-attempts the commit, the mutant hands out 100.
It then lets the store recover, reboots, and asserts every value across both
sessions is distinct, tying the mechanical assertion to the security
property rather than stopping at "returned false".

Three mutations, run against the completed seven-test suite:
- **Mutation A** (advance `reserved_up_to` before checking store()): 3 failures
  — test caught state corruption leading to value reuse.
- **Mutation B** (>= to > in rollover trigger): 7 failures — off-by-one breaks
  boundary condition.
- **Mutation C** (resume from persisted+1): 113 failures — cascades through
  entire invariant (super-tight coupling).

TX role wired: `seq_store_init()` in setup(), `seq_store_next()` checked before
every transmission. NVS failure → skip transmission, not fallback to in-RAM.

**Result (2026-09-19):** 1268 checks, 0 failures against correct code. All three
mutations caught. Committed.

### Stage 9.3 — TX seals frames before transmit ✅

**Result (2026-09-19):** both roles build; TX transmits v3 sealed frames.
Not bench-verifiable on its own — see the note at the end.

**What changed.** TX role encodes plaintext as before, then calls
`crypto::seal()` and transmits the 44-byte sealed frame instead of the
40-byte plaintext. Three guards added around it:

- `crypto/secure_frame.h` and `security_keys.h` are included **inside** the
  `NODE_ROLE_TX` block, not at file scope, so the RX relay build has no way
  to reach a key even accidentally — enforcing the keyless-relay decision
  (`alternatives_considered.md` #26) at compile time rather than by
  convention.
- `#if !POWERBARTER_KEYS_CONFIGURED` → `#error`, so an unedited template is
  a build failure rather than a node transmitting under an all-zero key.
- `static_assert(PACKET_SIZE == SECURED_PLAIN_SIZE)`. The two happen to
  agree today (both 40), but nothing in either header enforces it, and
  `seal()` reads exactly `SECURED_PLAIN_SIZE` bytes from whatever it is
  given — a field added to the packet later would otherwise turn a silent
  over-read into a transmitted frame containing adjacent memory.

The TX banner now also reports what is actually on the wire (v3, 44 bytes,
AES-128-CTR + CMAC-32) and the node id, since the serial log is the
evidence artifact and the shared banner still describes the plaintext codec.

**Keys.** Generated 2026-09-19 with the .NET CSPRNG
(`System.Security.Cryptography.RandomNumberGenerator`) rather than the
`Get-Random` command in the template's own comment — `Get-Random` is a
general-purpose PRNG, not a cryptographic one, and the report has to state
how keys were generated. Node id **1** (kept, rather than moving to the
fixture's 4242, so Stage 6's two-node link logs and Stage 9's logs refer to
the same node). Firmware header and `gateway/keys.json` verified to agree
byte for byte; both files confirmed gitignored.

**Verification without hardware.** The encode→seal sequence is
framework-free, so the exact call `main.cpp` now makes was replicated in a
throwaway host harness and pushed through the real `IngestService` with the
real `keys.json`:

```
--- legitimate frame ---  OK 44 bytes accepted  rssi=-61.5dBm snr=9.8dB
--- same frame again ---  REJECT [422] replayed or out-of-order seq from node_id 1
--- one flipped bit  ---  REJECT [422] secured frame from node_id 1 failed verification
```

That is the Stage 9.5 demonstration in full, with everything real except the
radio. The harness was **deliberately not committed**: it replicates
`main.cpp`'s logic rather than calling it, so keeping it would create a
second copy free to drift — the same failure mode rejected for the bridge
(9.1) and the crypto port (8b.1). Its coverage is already held by the
committed `secured_frame_v3.bin` fixture.

**Keyless relay verified by inspection, not assertion.** Searching the
compiled images for the key bytes:

| Image | Size | `k_enc` present | `k_mac` present |
|---|---|---|---|
| `node_tx/firmware.bin` | 326,368 B | **yes** | **yes** |
| `node_rx/firmware.bin` | 316,688 B | **no** | **no** |

Build footprint: TX RAM 6.2% (20,292 B), flash 9.8% (326,001 B); RX RAM
6.2% (20,204 B), flash 9.5% (316,321 B).

**Cannot be bench-verified alone.** The RX node's receive buffer is still
sized for a 40-byte v2 frame and will truncate every 44-byte frame. 9.3 and
9.4 have to be flashed and tested together; flashing TX by itself proves
nothing. Also note the previously measured **290 ms airtime was for a
40-byte frame** — 44 bytes will be longer, so that headline figure needs
re-measuring at 9.5 rather than being carried forward.

### Stage 9.4 — RX node becomes a pure relay ✅

**Result (2026-09-19):** both environments build. Not yet radio-verified —
that is 9.5.

**Found while designing it, not by testing:** `radio::receive()` truncates
**silently**. A packet longer than the caller's buffer is clamped to
`max_len` and still reported as success, with `out_len == max_len` —
indistinguishable from a genuine packet of exactly that length. The
original plan for this stage was simply "resize the buffer 40 → 44", which
would have worked while hiding this. A 44-byte frame arriving in the old
40-byte buffer would not have errored; it would have handed up 40 plausible
bytes that fail their MAC at the gateway with nothing to indicate why. The
behaviour is now documented in `radio.h` rather than left to be
rediscovered.

**Buffer sized by the radio, not the protocol** (tk's call, option B of
two). `radio::MAX_PACKET_SIZE = 255` added to `comms/radio.h` and pinned to
RadioLib's own `RADIOLIB_SX127X_MAX_PACKET_LENGTH` by a `static_assert` in
`radio.cpp` — the one file where both values are visible, so the only place
the claim can be checked, and callers still need no RadioLib headers.

Rejected: sizing the buffer at `crypto::SECURED_SIZE` (44). A relay that
knows the protocol's frame size is not protocol-agnostic — a future v4
frame of any other size would need the relay reflashed, which cuts against
the reason it holds no keys and performs no validation (#26, #28). Sizing
by what the radio can physically deliver also makes truncation unreachable,
since no LoRa packet can exceed 255. Cost: 211 bytes of RAM on a node using
6.2% of 320 KB, and the relay forwards oversized junk to the gateway rather
than dropping it — consistent with the bridge's existing
forward-and-let-the-backend-decide contract.

**What the role no longer does.** `powerbarter::decode()` is gone. It had
been dead since 9.3 — the relay holds no keys, so a v3 frame is
undecodable, and that path could only ever print "decode FAILED". The
diagnostic line now reports strictly what a keyless relay can know: byte
count, RSSI/SNR, heap. No node id, no `seq` — those live inside a frame it
cannot read. `crypto/`, `security_keys.h` and `storage/` includes are all
scoped into the TX block, so the relay is defined by what it cannot reach
as much as by what it does.

**Format contract verified without hardware.** The relay's exact formatting
code was compiled standalone and its output fed to `bridge.py`'s
`parse_line`:

| Case | Result |
|---|---|
| Real 44-byte sealed frame | 44 bytes, rssi −61.5, snr 9.8 |
| 1-byte runt | 1 byte, parsed |
| 255-byte maximum frame | 255 bytes, parsed |
| Zero-valued metrics | 44 bytes, rssi 0.0, snr 0.0 |

The sealed frame survives format→parse byte-identical and still verifies
under the real keys afterwards. The 255-byte case only parses because of
the buffer decision above.

**Stale test data found and fixed — and it mattered.**
`test_bridge.py`'s "lines the bridge must ignore" list contained
`"RX  40 bytes, decode FAILED (expected 40)"`, sampled from firmware that
no longer exists. Replaced with lines the new relay actually prints,
including the banner line `"Emitting   : PBF <hex> <rssi> <snr>  (see
gateway/bridge.py)"` — which *mentions* `PBF` without beginning with it.

That addition was mutation-tested rather than assumed useful. Changing
`parse_line`'s prefix check from `parts[0] != FRAME_PREFIX` to a substring
test (`FRAME_PREFIX not in line`) is a plausible refactor. Against the
**old** ignore list it survived: 16 passed, broken code, no signal. Against
the new list it dies on exactly that banner line, which gets treated as a
frame whose `parts[1]` is `":"`. Updating test data to match reality is
usually filed as housekeeping; here it converted a surviving mutation into
a killed one.

### Stage 9.5 — Bench bring-up and demo artifact ✅

**Result (2026-09-19/20):** the secured link works end to end over real RF.
Full verbatim capture in `docs/report/evidence/stage9_5_secured_link_bench.log`.

**The chain, working:** sensing node → `seal()` → LoRa → keyless relay →
serial → bridge → HTTP → verify → decrypt → replay check → store. Sixteen
consecutive live frames accepted, zero rejections, RSSI −63 to −66 dBm, SNR
13.0–13.8 dB.

**The security demonstration**, on frames captured off the air:

| Step | Result |
|---|---|
| Legitimate frame, seq 287 | **accepted** |
| Byte-identical frame replayed | **rejected** — replayed or out-of-order seq |
| seq 289 with one bit flipped in the ciphertext | **rejected** — failed verification |
| Clean seq 289, *after* the forgery | **accepted** |

The last two rows are the substantive result and the order matters. A forged
frame claiming `seq=289` is rejected on its MAC, and the legitimate `seq=289`
is *still accepted afterwards*. Had verification run after the replay check,
the forgery would have advanced the window and the genuine frame would have
come back "replayed" — a denial of service needing no key at all. This is
`test_invalid_mac_cannot_poison_replay_window`'s property, demonstrated on
frames that actually came off the air rather than in a unit test.

**NVS persistence is hardware-verified, incidentally rather than by a
dedicated test.** The TX boot log shows `Reset: power-on` alongside
`[seq= 100]` as its first frame. A node with empty NVS starts at 0; this one
resumed from a high-water mark committed to flash by an earlier boot. That is
`storage/seq_store_nvs.cpp` — the one component `pio test -e native`
structurally cannot reach, since ESP-IDF's NVS does not exist on the host —
working on real hardware.

**The v2→v3 frame growth costs zero airtime.** Measured 290 ms for 44 bytes,
identical to the Stage 5 figure for 40 bytes, and not a coincidence of
measurement precision: at SF9/BW125/CR4/5 both sizes quantise to **58 payload
symbols**, 44 bytes landing exactly on the boundary (calculated 287.7 ms for
both). The 0.48% duty cycle at 60 s cadence carries over unchanged. This
retracts the caveat added at 9.3 that the 290 ms headline figure would need
re-measuring — it was worth raising and turned out not to matter, which is a
better outcome than not having checked.

#### Defect found: DIO0 interrupt never fires (UNRESOLVED)

The relay initialised cleanly and then received nothing, indefinitely.
`init()` only exercises SPI, so "Radio init OK" proves the bus and not the
interrupt — and since every signal in the normal build is routed through the
DIO0 interrupt, the interrupt could not be ruled in or out from outside.
Moving the wire between GPIO 7 and GPIO 14 with matching config changes did
not help in either position.

Resolved the ambiguity with a new `node_rx_poll` environment that polls
`RegIrqFlags` for RxDone and prints `RegModemStat` once a second, ignoring
DIO0 entirely. Result: **packets were arriving the whole time**, at RSSI −60
dBm and SNR 13–14 dB. Radio, antennas, frequency, sync word and modem
configuration are all correct; DIO0 is the sole fault and everything above
the radio is innocent. The diagnostic env is kept in-tree rather than being a
temporary edit, the way `comms/lora_link.cpp` was kept after Stage 3.

**Open question before debugging it further: is the interrupt worth keeping?**
`loop()` polls every 10 ms, airtime is 290 ms, packets arrive every 10 s, and
RxDone stays latched in the register until read — so polling structurally
cannot miss a packet in this application. Stage 6's design note in `main.cpp`
justifies the interrupt against a *FreeRTOS task*, but never against
*polling*, which turns out to be the alternative that matters. The interrupt
may be buying nothing measurable here. To be decided before spending more
bench time on the wiring.

#### Incidental finding: simulated and real data share `node_id` space

`main.py` starts a `ReplaySource` feeding synthetic telemetry for nodes 1–3
into the *same* `IngestService`, every 5 s, **enabled by default**. Those
frames are v2 and skip `_unseal()`, so they never touch the `ReplayWindow` —
but the real hardware node and a simulated node are both `node_id 1`,
distinguished only by the `source` column. Any per-node query that does not
filter on source silently blends simulation with real telemetry. Flagged as a
**Stage 10 blocker**, where real measurements start being the point.

#### A prediction that missed, and why it is recorded

The security demonstration was run twice. The first attempt had step 1
rejected where "accepted" was predicted. Rather than re-running until it
looked right, the code was checked first: `ReplayWindow()` is constructed
empty with no database seeding, so a genuinely fresh process *should* accept
seq 287. Re-running against a backend that had definitely just been restarted
produced the predicted result exactly.

No defect — the first attempt ran against a backend whose window was still
populated from the live capture. The prediction was right about the mechanism
and wrong about the state the system was in. Kept in the log because "we saw
an unexplained rejection and chased it until we could account for it" is
worth more than a clean transcript that hides the detour.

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
