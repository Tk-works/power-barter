# Evidence: Alternatives Considered and Rejected

**Purpose:** a consolidated record of design options that were genuinely
evaluated and not taken, with the reasoning. Scattered across commits, docs and
working sessions otherwise.

**Feeds report chapters:** Methodology (design justification), Discussion,
Conclusion (future work).

> A report that only describes what was built reads as though no alternatives
> existed. Each entry below is a decision that could have gone the other way, with
> the argument that settled it.

---

## 1. Blockchain / distributed ledger for the trading layer

**Status:** evaluated in detail, rejected. **This is the most important entry
here**, because the P2P energy-trading literature is saturated with blockchain
proposals, and an examiner will reasonably ask why this project does not use one.

### What it would have required

Four components that do not exist in the current design, all inside what is
presently just the ledger:

1. **A blockchain network.** For a handful of known neighbours, a public chain
   is inappropriate — it would be a private/permissioned network (a local
   Ethereum-style network via Hardhat/Ganache with Proof-of-Authority, or
   Hyperledger Fabric). Someone must run those nodes; in a lab project that is
   the simulation host, **so the decentralisation is largely notional.**
2. **A smart contract** replacing the ledger's write logic, with its own
   language (Solidity), its own test suite — contract bugs are effectively
   permanent once deployed, so they cannot be fixed and rerun like a script —
   and its own deployment step.
3. **Identity/wallet management per household** — a key pair per node, to be
   generated, stored, and kept consistent across simulation runs.
4. **A bridge layer** between the Python simulation and the chain (web3.py or
   the Fabric SDK).

### The argument that settled it

Smart contracts are too slow and expensive to run the allocation logic on-chain,
so the allocation engine must stay **off-chain exactly as it is now**, with only
the settled transaction written to the chain. Something still has to decide who
owes whom and submit that decision — **which means a trusted central component
is still making the real decision.**

> **Blockchain in this design only relocates where the *record* lives, not who
> *decides* — and deciding is where trust actually mattered.**

The guarantees usually claimed for it here — accuracy, auditability,
tamper-evidence — are already provided at this trust level by a centralised
append-only ledger. The literature review reached the same conclusion
independently (the DLT-applicability paper in the Tier 2 documents records
exactly this mismatch).

**Complexity estimate:** roughly **2–3× the engineering effort** of the SQLite
ledger milestone, for no capability gain at this trust level.

### Optional future work, if an empirical result is wanted

A narrow **blockchain ledger variant** as a stretch comparison: keep the
allocation engine identical, swap only the ledger read/write for a local Hardhat
network and one simple Solidity contract storing balances, then measure latency,
lines of code and failure modes against the SQLite version. That converts the
argument above into a measured result — *"we implemented both, here is what
changed"* — at far less cost than replacing the ledger wholesale.

---

## 2. Market structure: community-based hub vs. bilateral P2P

**Chosen:** community-based — a central hub clears allocations.
**Rejected:** bilateral peer-to-peer negotiation between households.

Follows the market-structure taxonomy in **Tushar et al.**, and is what the
non-monetary points ledger needs anyway: a credits system with no money changing
hands does not require bilateral price discovery, which is the main thing
bilateral P2P buys.

**Later refinement (Meeting 4):** Simon required this be softened toward a
**hybrid** — the community manager retains oversight, but households get
**neighbour-level** opt-in granularity rather than all-or-nothing community
membership. Not yet implemented.

---

## 3. Bartering denominated in credits, not currency

**Chosen:** non-monetary points, `k = 1` point per kWh.

Deliberately **not tied to Rand**, so it reads as a community-internal credit
rather than a shadow currency. This avoids the regulatory and market-design
questions that monetary trading raises, which were explicitly out of scope. Also
confirmed with Simon as the project's definition of "bartering".

---

## 4. Mesh networking (Meshtastic) for the radio layer

**Rejected** — Simon steered away from it explicitly at Meeting 4
(`07:32`–`09:23`): extra protocol overhead and cost not needed for a star
topology of a few nodes reporting to one gateway.

---

## 5. LoRaWAN vs. raw LoRa

**Chosen:** raw point-to-point LoRa. No network server imposes a payload format,
so the format is the project's own to define — which is what makes the packet
design a genuine contribution rather than configuration. The security layer is
then *LoRaWAN-inspired* (AES-128-CTR + AES-CMAC, separate keys) without claiming
LoRaWAN compliance.

---

## 6. Microcontroller: time-boxed alternatives check

Chris asked for *"30 minutes to an hour"* of due diligence on better-integrated
MCUs, then to stick with the ESP32 (Meeting 3 `~33:00`). The ESP32-S3 + INA2xx +
LoRa + central server combination was assessed by him as *"a pretty solid, solid
way to go"*.

---

## 7. Backend framework (full comparison in `communications_and_backend.md` §6.3)

FastAPI chosen over Flask, Django/DRF, PHP/CGI and Node/Express. The decisive
factor is that the backend **imports** the gateway's Python packet decoder rather
than reimplementing it — any language change would create a second implementation
of the wire format to keep in sync, which is exactly the drift the committed byte
fixture exists to prevent.

Honest counterpoint recorded: Django would have provided schema migrations for
free, and their absence is a real defect in the current backend.

---

## 8. Database: SQLite vs. Postgres vs. time-series databases

SQLite chosen. Postgres rejected as needing a server process for no benefit at
~2,880 rows/day. **InfluxDB/TimescaleDB is acknowledged as the genuine industry
answer for telemetry** and rejected as an extra service to run and learn at this
data volume — with the honest cost noted that daily aggregation is currently done
by string-slicing timestamps rather than native time bucketing.

---

## 9. Live-update transport: WebSocket vs. SSE vs. MQTT

WebSocket implemented. **Server-Sent Events would arguably have been the better
fit** — the data flow is strictly one-directional and the code itself notes the
dashboard never sends anything. MQTT is named as the standard IoT answer,
rejected because one dashboard client on the same laptop does not justify running
a broker.

---

## 10. Cryptography: portable AES vs. mbedtls (hardware-accelerated)

**Chosen:** portable software AES, identical on host and device.
**Rejected:** mbedtls with ESP32-S3 hardware acceleration.

mbedtls is unavailable in the `native` host test environment, so using it would
mean the code verified by the host tests is a *different implementation* from the
one that ships. The performance argument does not apply at ~5 AES block
operations per packet per minute. Full reasoning in `SECURITY.md` §8a.

**Also rejected:** a combined AEAD mode (AES-GCM/CCM) in favour of the
LoRaWAN-style CTR + CMAC pair, because mirroring the actual standardised LoRa
protocol's approach is the stronger and more citable position for a LoRa-based
system.

---

## 11. Radio concurrency: FreeRTOS task vs. interrupt flag

**Chosen:** DIO0 interrupt setting a flag, checked in the main loop.
**Rejected:** a dedicated FreeRTOS task for asynchronous receive.

A task would only earn its complexity if something else in the loop blocked long
enough to risk missing a packet. The other work this node performs (I²C sensor
reads, low single-digit milliseconds) is nowhere near LoRa's own airtime
(hundreds of milliseconds). The simpler pattern has no cross-task thread-safety
surface to get wrong.

*Note:* this reverses a preliminary assumption made at Stage 0, when a hybrid
FSM-plus-task design had been sketched. The decision was deliberately deferred
until receive was actually being built and the real timing was known.

---

## 12. Development environment: PlatformIO vs. Arduino IDE vs. ESP-IDF

**Chosen:** PlatformIO with the Arduino framework.

The decisive factor was the **`native` host test environment** — it allows the
packet codec, energy logic and cryptography to be unit-tested on a laptop with no
board attached. This is what allowed the wire format to be designed, tested and
frozen before any hardware existed, and later allowed the entire crypto layer to
be verified against standard vectors without a radio.

ESP-IDF remains available as an escape hatch (PlatformIO supports
`framework = espidf`), and the framework-free modules (`crypto/`, and the planned
`measurement/` and `energy/`) would port unchanged.

---

## 13. PV modelling depth

**Rejected by supervisor direction** (Chris, Meeting 3 `05:51`): full
irradiance/temperature/IV modelling was judged *"too in depth"*. The existing
clear-sky plus stochastic cloud model was reframed as **a synthetic profile
source, not a modelling contribution**, and further extension stopped.

The preferred approach — record a real panel for a day and replay it on a
programmable supply (`06:13`) — is **currently blocked**: the lab's programmable
supplies turned out to be analogue and not controllable. Two fallback options
remain open (hack an older supply; build an ATX-PSU-based controllable supply).

---

## 14. Test load: LED + resistor vs. DC fan

Both priced. **LED + power resistor chosen** — cheaper, and uses LEDs already
purchased. Trade-off recorded: the fan's decaying inrush transient (~30 ms) had
been the test case justifying the INA219 sampling strategy; switching an LED
gives a sharp step-change transient instead — a different but equally valid test
of sampling responsiveness.

---

## 15. Session authentication vs. JWT

**Chosen:** server-side sessions in HttpOnly/Secure/SameSite cookies.
**Rejected:** the JWT-in-`localStorage` pattern common FastAPI tutorials default
to.

A JWT cannot be revoked before its own expiry without a server-side blocklist —
at which point the statelessness JWT is chosen for has already been given up.
`localStorage` is also readable by any script running on the page, the wrong
place to hold a credential on a system that will eventually render
user-supplied content. A session row the server can delete is revocable
immediately; F2.3's WebSocket revalidation later depends on exactly that
property. Full reasoning: `FRONTEND_ARCHITECTURE.md` §10.2.

---

## 16. Password hashing: Argon2id vs. bcrypt/PBKDF2

**Chosen:** Argon2id via `argon2-cffi`, with PBKDF2-HMAC-SHA256 (stdlib) as a
genuinely tested fallback rather than a documented-but-unused option.

Argon2id is memory-hard, so GPU/ASIC attacks gain comparatively little —
OWASP's first recommendation. The fallback means the backend still runs and
can upgrade old hashes on login even without the optional dependency present,
which is what gives the upgrade-on-login path something real to upgrade from.
Session tokens deliberately use a *fast* hash (SHA-256) instead, for the
opposite reason: a token is 32 bytes of generated entropy, not a human-chosen
secret, so slow hashing buys nothing and the two choices only look
inconsistent if the reasoning for each is not stated together.

---

## 17. CSRF defence: double-submit cookie vs. synchronizer token

**Chosen:** double-submit cookie.

Matches the project's session-cookie model without needing server-side storage
of a second per-form token. Verified by mutation test (disabling the check
broke both CSRF tests) rather than merely asserted to work.

---

## 18. Authorization-before-existence ordering (403 before 404)

**Chosen:** authorization check runs before the resource-existence check on
every scoped telemetry endpoint (F2.2).
**Rejected:** the more common REST convention of checking existence first.

Checking existence first would let an authenticated member distinguish
"`node_id` exists but isn't mine" (403) from "`node_id` does not exist" (404)
by probing values — leaking the shape of the community's node topology to a
caller with no legitimate reason to know it. Chosen and defended explicitly
as a departure from convention, not adopted as an unexamined default.

---

## 19. WebSocket authorization: inverted per-broadcast lookup vs. per-subscriber lookup

**Chosen:** one household-ownership lookup per broadcast frame, tested
in-memory against every subscriber.
**Rejected:** the more obvious per-subscriber lookup ("which nodes may this
user read?"), which costs one database query per subscriber per frame.

**Also rejected:** caching the node→household mapping to avoid even the
per-frame lookup. The two staleness directions are asymmetric — a cache
missing a newly-bound node costs a moment of unavailability, but a cache
still holding a *removed* node keeps leaking data to someone no longer
entitled to it, and node removal (a household leaving the community) is
exactly the highest-stakes moment for that failure mode. The query is cheap
enough that the cache was judged not worth the asymmetric risk.

---

## 20. WebSocket session revalidation: never vs. per-frame vs. timer

**Chosen (tk's call among three explicitly weighed options):** re-validate
each subscriber's session on a 30-second timer.

A socket authenticated only at handshake would silently exempt itself from
F1's immediate-revocation guarantee — a logged-out user's dashboard would
keep streaming indefinitely. Re-validating on every frame closes that gap but
reintroduces the exact per-subscriber query the inverted design (#19) had just
removed. The timer is the middle option: one query per connection per interval
rather than per frame, with the resulting guarantee stated precisely — a
revoked session stops receiving live data within 30 seconds, not immediately.

---

## 21. Audit logging scope: targeted reads only vs. also logging community-wide reads

**Chosen (tk's call):** log only manager reads that single out one household
(`/telemetry/history`, `/telemetry/daily` with a `node_id`).
**Rejected:** also logging `/telemetry/latest` and `/ws/live`, which are
inherently community-wide for a manager.

A community-wide read is the entire point of an operations view; logging it
would produce entries saying nothing beyond "manager viewed everyone, again,"
and for the WebSocket specifically would mean thousands of rows per hour for
the duration of one connection. **Stated limitation, not hidden:** the log
proves no *targeted historical query* went unlogged; it does not prove no
observation occurred at all — a manager can watch the live feed indefinitely
and leave no targeted-query trail.

---

## 22. Gateway-side cryptography: independent Python implementation vs. porting the firmware's C++

**Chosen:** an independent implementation using pyca/cryptography.
**Rejected:** translating `firmware/src/crypto/aes128.cpp`/`cmac.cpp` into
Python. **This entry deserves the same weight as #1 (blockchain)** — it is
the single most defensible decision in the secured-telemetry stage, and the
one most likely to be probed in a viva.

A line-by-line translation would inherit any defect already present in the
C++ (a transposed substitution-box entry, an off-by-one in the key schedule),
and the committed cross-check fixture would then pass with both
implementations confidently wrong together. Testing an implementation against
a translation of itself proves the translation was accurate, not that either
side is cryptographically correct. Using an established, audited library
means agreement between the two sides is evidence of correctness rather than
evidence of common ancestry. Demonstrated concretely by mutation testing: a
defect in the counter-block construction was invisible to the round-trip
test (which only checks the Python side against itself) and caught only by
the firmware-fixture cross-check.

---

## 23. Secured-frame dispatch: version byte vs. frame length

**Chosen (tk's correction to an earlier draft):** dispatch to the v3
unsealing path on the frame's own version byte.
**Rejected:** dispatching on `len(raw) == 44`, the original implementation.

Length-based dispatch happens to be correct today — v2 is fixed at 40 bytes,
v3 at 44 — but that is an incidental property of the current wire format, not
what the protocol itself uses to mean "this is a secured frame." Dispatching
on the version field stays correct independently of what future frame shapes
might exist; dispatching on length would have relied on a coincidence no
specification guarantees. Length is still checked, but as a validation of a
frame already identified as v3, not as the means of identifying it.

---

## 24. Secured-frame key failure: request-time vs. startup-time rejection

**Chosen (tk's call, reviewed and confirmed):** a missing or invalid
`gateway/keys.json` is rejected at request time — a v3 frame arriving with no
keys configured returns a clear error, while the backend itself starts
normally.
**Rejected:** refusing to start the backend at all without valid keys.

Coupling the availability of the entire backend — dashboard, synthetic
replay, F1/F2's authentication and scoping layers — to whether production
key material happens to be configured would break unrelated functionality
during ordinary development, when real keys frequently are not yet present.
**The invariant that must hold regardless:** missing key configuration may
prevent secured traffic from being processed, but must never cause it to fall
back to being processed as though trusted. No default key, no permissive
fallback — verified by test, not just stated.

---

## 25. Replay window interface: atomic accept() vs. separate check()/update()

**Chosen:** one method, `accept(node_id, seq)`, that checks and updates in a
single call.
**Rejected:** separate `check()` and `update()` methods.

A sequence number is attacker-controlled until the frame's authentication tag
has verified it. Two separate methods would let a caller check a frame
correctly and then omit the update, or update from a frame never actually
checked — the second of which is precisely the denial-of-service the
verify-before-replay-check ordering (#24's companion property) exists to
prevent. Making the two operations inseparable removes the chance to
sequence them wrongly.

---

## 26. Gateway architecture: dumb relay vs. ESP32 as full security gateway

**Chosen:** the LoRa receiver node remains a relay holding no cryptographic
keys; verification, decryption and replay checking stay at the Python
backend.
**Rejected:** giving the receiving ESP32 every node's keys and having it
verify/decrypt before forwarding.

An ESP32 holding every node's keys turns the single most physically exposed
device in the system — likely mounted somewhere central and unattended — into
a community-wide key breach if compromised, the opposite of the per-node key
separation already built (#25's companion, and `SECURITY.md` §3's key
separation). It would also duplicate the replay-window and verification logic
in a second implementation that could drift from the tested Python one — the
same class of risk #22 was built to eliminate. A relay that forwards opaque
sealed bytes it cannot read keeps authentication end-to-end from sensing node
to backend regardless of what happens to the relay itself.

---

## 27. Gateway hosting: laptop vs. Raspberry Pi vs. ESP32

**Chosen for the prototype:** the manager's laptop, as already documented in
`communications_and_backend.md` §6.1 and confirmed by Simon at Meeting 4.
**Identified as a limitation, not yet acted on:** continuous laptop operation
at 20–40 W is 500 Wh–1 kWh/day, plausibly 10–20% of a single household's
daily PV generation — an awkward number in a project premised on supply
scarcity, and one an examiner could reasonably raise unprompted.
**A Raspberry Pi** (Zero 2 W or similar, ~3–5 W, running the existing Python
backend unchanged) is named as the deployment answer rather than built now.
**A Pi Pico was also considered and ruled out for either role:** it cannot
run the backend (RP2040 microcontroller, no Linux, no CPython), and adopting
it as the relay would mean re-doing Stages 2/3/5/6 (toolchain, SPI, TX, link)
on a less capable part than the ESP32-S3 already proven, for no offsetting
benefit.

The always-on requirement and the key-separation decision (#26) are
independent: WiFi transport alone does not remove the requirement (a frame
POSTed while the backend is offline is simply lost), but WiFi combined with
in-flash buffering of *sealed* frames — still holding no keys — would make an
always-on laptop genuinely optional. Recommended as the step after Stage 9,
not before it: Stage 9's goal is proving the secured link works over a real
radio, and adding WiFi at the same time would introduce a variable without
making that demonstration more convincing.

---

## 28. Serial-to-HTTP bridge: validate frames locally vs. forward blindly

**Chosen:** the bridge (`gateway/bridge.py`) parses a hex line and forwards
the bytes. It checks nothing about the frame — not length, not version, not
MAC, not sequence number.
**Rejected:** having the bridge reject obviously-bad frames before spending a
network round trip on them.

The rejected option is superficially attractive — why POST a 3-byte nonsense
frame the backend will certainly refuse? — and that is exactly why it is
worth recording. Every check added here is a second copy of a rule that
already exists and is tested in `backend/app/ingest/service.py`, free to
drift from it the moment either side changes. This is the same failure mode
#22 (independent crypto implementation) and `secure_frame.py`'s own module
docstring exist to prevent. The bridge is transport; the backend decides.

Pinned by test (`test_bridge_does_not_validate_frames_locally`): a 3-byte
frame must be *forwarded*, not filtered. Mutation-tested by adding the
plausible 44-byte length check a future contributor would think helpful — it
broke exactly that test and nothing else. A test that fails when someone
improves the code is protecting a decision rather than a behaviour, and that
distinction is worth making explicitly in the report.

---

## 29. Persisting `seq`: write-every-frame vs. reserve-ahead vs. time-gated

**Chosen:** reserve-ahead batching with N=100 — commit a high-water mark N
values ahead of the in-RAM counter, and never hand out a value the flash does
not already cover. **tk's call**, after the three options were put with
costs.
**Rejected (A):** one NVS write per frame.
**Rejected (C):** time-gated writes — persist at most every X seconds.

The decision only matters because `seq` is not merely a counter: it is copied
straight into the AES-CTR nonce (`crypto/secure_frame.cpp`
`build_counter_block()`). A repeated `seq` under an unrotated key repeats the
keystream, which is a full confidentiality break (NIST SP 800-38A), not a
tidiness problem. That reframes the whole question — this is a security
requirement wearing the costume of a flash-wear optimisation, and it was
originally scoped in the roadmap at Stage 4 as exactly that, then never
implemented.

**A** is the simplest and is also completely safe: the persisted value is
always exactly the last used one. Its cost is write frequency against a flash
endurance budget that could not be quantified honestly without knowing the
NVS partition size and the eventual transmission cadence — and the cadence is
itself still unsettled (60 s in the design vs. the supervisors' 2–10 min
guidance, unreconciled). Rejected for that unquantified exposure rather than
for any demonstrated problem.

**C** was rejected outright and is the more interesting rejection: it costs
the same complexity as reserve-ahead while only *reducing the probability* of
nonce reuse near a reboot rather than eliminating it. It is strictly dominated
— worse safety for equal effort. Recording it matters because it is the
option that sounds like a reasonable compromise and is not one.

**Cost of the chosen option:** up to N−1 `seq` values burned per reboot.
Against a 32-bit space this is irrelevant even under a pathological
reboot-every-frame fault, which is the only reason N can be chosen for
write-frequency convenience rather than by careful budget.

---

## 30. PlatformIO test reporting: custom runner vs. accept misleading labels

**Chosen:** leave `pio test -e native` reporting every suite as `SKIPPED`
with a "0 succeeded" summary, and read the printed `N checks, M failures`
line instead.
**Rejected:** `test_framework = custom` plus a `test/test_custom_runner.py`.

These tests are hand-rolled (own `main()`, own `CHECK` macro) rather than
Unity-based, for reasons predating this decision — they double as a fixture
emitter and run standalone under plain `g++`. PlatformIO classifies results
by parsing Unity-format output, finds none, and abstains.

The rejected fix was first attempted on a **wrong premise**: `test_framework
= custom` was believed to mean "judge by exit code". It does not — it means
"I supply my own runner", and PlatformIO then demands a Python
`CustomTestRunner` class. Recorded here because the error is instructive: a
configuration claim about third-party tooling was asserted without checking
the documentation, one message after a different claim about the same file
*had* been checked. The cost was a wasted build cycle.

Accepting the misleading label is a real cost, honestly: the summary table
says "0 succeeded" when everything passes, so a genuine future failure looks
the same as today's success at a glance. It is accepted because the fix is a
new, untested Python file in the test infrastructure bought for a cosmetic
reporting gain. Revisit if these tests ever move to Unity.

---

## 31. Verifying the TX seal path: commit the host harness vs. run once and delete

**Chosen:** build a throwaway host harness replicating `main.cpp`'s
encode→seal call sequence, run it through the real `IngestService` with the
real keys, confirm accept / replay-reject / tamper-reject, then **delete it**.
**Rejected:** committing it as a regression test.

`main.cpp` cannot be built on the host (it needs Arduino), so a committed
harness would necessarily *replicate* the TX call sequence rather than
*invoke* it — a second copy of the thing under test, free to drift from the
real path the moment `main.cpp` changes, while continuing to report green.
That is precisely the failure mode rejected in #22 and #28. Its coverage is
already held by the committed `secured_frame_v3.bin` fixture, which was
emitted by the firmware's own crypto and is checked by the Python side.

Worth distinguishing two things that look similar: running something once to
check your own work before handing it over is cheap and was clearly correct
here — it caught nothing, but it would have caught a wrong argument order or
buffer size before a flash cycle was spent. Keeping that same thing as a
permanent test is a different decision with different economics.

---

## 32. Bench node identity: keep `node_id = 1` vs. adopt the fixture's 4242

**Chosen:** `TEST_NODE_ID` stays 1; `gateway/keys.json` carries the real keys
under `"1"`.
**Rejected:** moving the firmware to 4242 to match `keys.example.json` and
the committed crypto fixture.

4242 is a test sentinel that exists only inside the fixture and the test
suites. Real nodes are numbered from 1, and the Stage 6 two-node link logs
(93 consecutive packets) already record node 1 — adopting 4242 would mean the
Stage 6 and Stage 9 serial logs in the report refer to the same physical node
by two different identifiers, for no benefit beyond matching a template's
placeholder. The template keeps 4242 precisely because it is obviously not a
real deployment id.

---

## 33. Relay receive buffer: sized by the protocol vs. sized by the radio

**Chosen:** `radio::MAX_PACKET_SIZE` (255 bytes, the SX1278's LoRa maximum),
pinned to RadioLib's own constant by a `static_assert` in `radio.cpp`.
**tk's call**, after both options were put with costs.
**Rejected:** `crypto::SECURED_SIZE` (44) — exactly the current frame.

The rejected option is the obvious one, and was in fact how this stage was
originally scoped in the roadmap ("resize the buffer to 44"). Two arguments
against it.

First, it contradicts the architecture already committed to. The relay holds
no keys (#26) and performs no validation (#28) precisely so that it need not
understand the protocol — but a buffer sized to the protocol's current frame
*is* protocol knowledge, and a v4 frame of any other size would require
reflashing every relay in the field. Sizing by what the radio can physically
deliver puts the seam in before it is needed.

Second, and only discovered while designing this stage: `radio::receive()`
truncates **silently**. A packet exceeding the caller's buffer is clamped to
`max_len` and still returns success, with `out_len == max_len` —
indistinguishable from a genuine packet of that length. At 44 bytes the
buffer would be exactly right today and would become silently wrong on any
future format growth, producing frames that arrive looking valid and fail
authentication at the gateway with nothing to indicate why. A 255-byte buffer
makes truncation unreachable, since no LoRa packet can exceed it, so
`out_len` is always the true length.

**Cost of the chosen option, stated plainly:** 211 bytes of RAM on a node
using 6.2% of 320 KB, and the relay forwards oversized junk frames to the
gateway rather than dropping them locally. The second is not really a cost —
it is the same forward-and-let-the-backend-decide contract #28 already
established, and LoRa's CRC filters most noise before it reaches this point.

The truncation behaviour itself is now documented in `comms/radio.h` rather
than left for the next person to rediscover. Note that no test would have
caught it: the function does exactly what its code says. It was the silence
that was wrong, and only reading it with a specific question in mind
surfaced that.
