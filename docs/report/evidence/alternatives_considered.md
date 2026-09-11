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
