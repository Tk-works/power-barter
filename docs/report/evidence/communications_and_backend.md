# Evidence: Communications Protocol & Backend Architecture

**Period:** 2026-09-01 → 2026-09-11
**Sources:** `docs/PACKET_FORMAT.md`, `docs/SECURITY.md`, backend/gateway source
and docstrings, git commit bodies, architecture review session 2026-09-11.
**Feeds report chapters:** Methodology (system design), Implementation,
Discussion (limitations).

---

## 1. Raw LoRa, not LoRaWAN — and not Meshtastic

**Raw point-to-point LoRa** was chosen. Two separate decisions sit behind this:

- **Not LoRaWAN:** there is no network server imposing a payload format, so the
  format is the project's to define — and to get right. This is what makes the
  packet-format work a genuine design contribution rather than configuration.
- **Not Meshtastic:** Simon steered away from it explicitly at Meeting 4
  (`07:32`–`09:23`) — *extra protocol overhead and cost not needed here*. This is
  a citable supervisor decision, not an unexamined default.

---

## 2. Packet format — the three constraints that drove every field

From `PACKET_FORMAT.md` §1:

1. **Airtime is the scarce resource.** Time-on-air grows with payload length and,
   far more steeply, with spreading factor. Airtime costs node battery directly
   and consumes duty-cycle allowance. Hence a packed binary struct rather than
   JSON: *the same data as JSON would run roughly 150–200 bytes against 36, a
   4–5× airtime penalty for zero additional information.*
2. **Packet loss is expected and is itself a measured result.** The format must
   make loss both detectable and non-destructive.
3. **The node must map onto the simulation's model.** Three sense channels
   matching `p_pv`, `p_batt_charge`/`p_batt_discharge` and `p_load` — the same
   columns the simulation already produces per household — so a deployed node
   produces rows directly comparable with simulated ones. *This is what makes
   hardware validation a real result rather than a separate, unconnected artifact.*

### 2.1 Cumulative energy counters — the most important format decision

Energy is transmitted as **cumulative counters**, not per-interval deltas.

**Reasoning:** if the node sent "energy since last packet", every lost packet
would **permanently destroy that interval's energy** — and since packet loss is a
thing being deliberately measured, the format would be corrupting the very
dataset it exists to produce. Cumulative counters are loss-tolerant: the gateway
derives interval energy as `E(n) − E(n−1)`, and if packets are missed, the next
successful packet's delta simply spans the gap. **Total energy stays correct
through arbitrary loss.**

Precedent: the same reasoning behind cumulative counters in utility meters and
SNMP.

`uint32` in mWh gives 4.29 GWh before wrapping — about 980 years at a continuous
500 W — so wrap is only reachable via counter reset, which is what
`FLAG_COUNTER_RESET` signals. The gateway still handles wrap defensively rather
than trusting that arithmetic.

Because counters reset on reboot, `uptime_s` is included: it lets the gateway
distinguish *"node rebooted, counters restarted"* from *"counters genuinely went
backwards"*, which would otherwise look identical.

### 2.2 Battery charge and discharge as two counters, not one signed net

A single net counter would make **round-trip efficiency unrecoverable** — 1 kWh
in and 1 kWh out would be indistinguishable from nothing happening. Two counters
keep both halves, which is what any battery efficiency analysis needs.

### 2.3 Signed currents as a fault signature

All three currents are `int16` even though only the battery genuinely reverses.
A negative PV or load reading is physically meaningless **and that is the point**:
it is a *sensor fault signature*. Unsigned encoding would silently wrap a
miswired shunt into a large plausible positive reading; signed encoding surfaces
it as an obviously-wrong negative number the gateway can reject.

Centiamp (10 mA) units rather than milliamps: gives ±327.67 A range instead of
±32.767 A. At 1 mA the resolution would be 0.024 W on a 24 V bus — below sensor
accuracy, i.e. spending range on precision the hardware cannot deliver.

### 2.4 No application-level CRC

The LoRa PHY already appends a hardware CRC-16 and RadioLib rejects failed frames
before the application sees them. An application CRC would re-check a property
already guaranteed, at a cost of 2 bytes. The `version` byte covers the different
failure an app-CRC might otherwise catch — a well-formed frame from a node
running an older format — by making that mismatch explicit rather than a silent
misparse.

---

## 3. Format versions and why each changed

| Version | Size | Change | Driver |
|---|---:|---|---|
| v1 | 36 B | Original | — |
| v2 | 40 B | `+v_pv_mv`, `seq` widened `uint16`→`uint32` | Measurement correctness + security prerequisite |
| v3 | 44 B | `+4 B` MAC, payload encrypted | Security (designed; implemented firmware-side) |

### v2 — two changes deliberately bundled into one break

**`v_pv_mv` added.** The PV INA219 sits **between the panel and the charge
controller** (pre-controller), confirmed against the actual electrical build.
PV voltage and bus voltage are therefore two genuinely different rails. Under v1
the only option was computing PV power as `i_pv × v_bus` — **not a rounding
error but power computed at the wrong voltage entirely.** This also produced a
real code fix, not just a new column: `gateway/packet.py`'s `p_pv` property was
changed from `v_bus × i_pv` to `v_pv × i_pv`.

*Verification note:* this fix broke an existing test that asserted the old
(incorrect) calculation — which is the evidence the change altered behaviour
rather than being cosmetic.

**`seq` widened to `uint32`.** Not for range — a security prerequisite. The
AES-CTR nonce derives from `node_id + seq`; nonce reuse under CTR is a complete
loss of confidentiality. A `uint16` wrapping every ~45 days **and resetting to 0
on every reboot** would reuse nonces routinely. Firmware must persist `seq` in
NVS and increment before every transmission.

**Why bundled:** both changes were known to be needed. Doing them in one version
bump breaks the wire format once instead of twice — the same reasoning applied
later to reserving a downlink direction bit in the nonce construction.

---

## 4. Cross-language contract verification

`firmware/include/powerbarter_packet.h` (C++) and `gateway/packet.py` (Python)
are two independent implementations of the same specification. They are kept
honest by a **committed byte fixture** produced by the C++ encoder and decoded by
the Python side:

- `gateway/tests/fixtures/packet_v2.bin` — plaintext codec
- `gateway/tests/fixtures/secured_frame_v3.bin` — sealed frame (target for the
  pending Python crypto mirror)

From commit `d0a8ef2`: *"this is the only thing that actually proves both
implementations agree on wire format."* Without it, each side could be perfectly
self-consistent and still incompatible.

**Report relevance:** this is above-typical practice for a project at this level
and is worth calling out explicitly in the verification section.

---

## 5. Serialisation robustness

Serialisation is **explicit field-by-field**, not a `memcpy` of a packed struct.
This costs a few lines and buys two things: the wire layout stops depending on
compiler packing behaviour (which `__attribute__((packed))` makes *likely* but
not *guaranteed* to match across toolchains), and it stays correct on a
big-endian host, since the shifts define byte order rather than inheriting it.

Little-endian was chosen because both ends already are (Xtensa on the ESP32-S3,
x86-64 on the gateway), so neither side pays for byte swapping — *recorded
explicitly because it is exactly the kind of assumption that silently breaks if a
big-endian gateway ever appears.*

---

## 6. Backend architecture

### 6.1 Hosting

The backend runs on the **community manager's laptop**. Confirmed both in
`PROJECT_STRUCTURE.md` §4.8 and by Simon at Meeting 4 (`07:32`–`09:23`): laptop
as central node running its own LoRa receiver, ESP32 channelling data to it.

**Important framing:** *"Community manager" is a system role split across two
physical devices*, not a claim that coordination logic runs on the ESP32 — an
ESP32 cannot run FastAPI and SQLite. The project's own documentation states this
carefully and the report should preserve that phrasing.

**Revisited 2026-09-19, not yet acted on.** The always-on-laptop assumption
behind this section was examined for the first time when tk asked whether the
laptop must run continuously and whether the ESP32 could be the gateway
instead. Continuous draw (20–40 W) is plausibly 10–20% of a single household's
daily PV generation — worth stating as a self-identified limitation in a
project premised on supply scarcity. ESP32-as-full-gateway was rejected (it
cannot run this stack, and it would concentrate every node's keys on the most
physically exposed device); a WiFi-connected relay with in-flash buffering of
*sealed* frames, and a Raspberry Pi as the eventual always-on host, were
identified as the path forward instead, not yet built. Full reasoning:
`evidence/access_control_and_secured_telemetry.md` §4,
`evidence/alternatives_considered.md` #26–27.

### 6.2 Data path

```
sensing node → LoRa → gateway ESP32 → POST /ingest/frame (raw bytes)
                                          ↓
                                 IngestService.ingest_frame()
                                          ↓
                       gateway/packet.py PacketDecoder (one per node)
                                          ↓
                     SQLite (nodes, telemetry_raw) → WebSocket broadcast
                                          ↓
                    REST: /telemetry/latest, /history, /daily, /health
```

**The key architectural decision:** replay and real hardware enter through the
**same function**. `IngestService.ingest_frame()` is called both by the synthetic
replay generator and by the HTTP endpoint. Swapping synthetic data for a real
gateway is a wiring change in `main.py`'s `lifespan`, not a code change anywhere
else. This is why the entire backend was buildable and testable before any radio
existed.

### 6.3 Technology choices and rejected alternatives

**FastAPI** — chosen for: async-native (needed for WebSocket fan-out concurrent
with ingest), Pydantic integration giving both request/response validation and
auto-generated OpenAPI docs, and **same language as the simulation**, so
`gateway/packet.py`'s decoder is *imported* by the backend rather than
reimplemented.

| Rejected | Reason |
|---|---|
| Flask | Synchronous by default; WebSocket needs an extension; no built-in validation/schema generation |
| Django/DRF | Heavyweight for ~7 endpoints. *Honest counterpoint:* it would have provided migrations and an admin interface for free |
| PHP/CGI (floated by Simon, M4 `05:27`) | Would require reimplementing packet decoding in PHP — a second implementation to keep in sync, exactly the drift the byte fixture exists to prevent. Also loses the test suite |
| Node/Express | Good WebSocket story, but splits the codebase across two languages |

**SQLite** — zero configuration, single file, no server process, trivially backed
up, and `:memory:` gives each test an isolated database (the test suite uses
this). At 2 nodes × 1 packet/minute ≈ 2,880 rows/day; SQLite handles millions.

| Rejected | Reason |
|---|---|
| PostgreSQL | Needs a running server; buys nothing at this write rate |
| InfluxDB / TimescaleDB | **The genuine industry answer for telemetry** — native time-bucketing, retention, downsampling. Rejected as an extra service to run and learn for a dataset of thousands of rows. *Honest cost of that rejection:* `daily_energy_totals()` groups days by string-slicing the timestamp (`substr(received_at_utc,1,10)`), which a time-series database would do properly |

**Raw `sqlite3` rather than an ORM** — two tables, parameterised SQL functions,
testable without FastAPI installed, portable SQL. *Cost:* SQLAlchemy + Alembic
would have provided migrations, whose absence is a real defect (§6.5).

**WebSocket for live push** — avoids polling.

| Alternative | Assessment |
|---|---|
| Polling | Simpler and stateless, but wasteful and laggy |
| Server-Sent Events | **Arguably a better fit.** The flow is strictly one-directional, and the code says so — `ws.py` notes the dashboard never sends anything and `receive_text()` exists only to detect disconnect. SSE is simpler, auto-reconnects, works over plain HTTP |
| MQTT | The standard IoT answer (broker, topics, QoS). Rejected because one dashboard client on the same laptop does not justify running a broker — worth naming as what would be used at scale |

### 6.4 Existing strengths

Clean layering (`api/` `ingest/` `models/`); 57 passing tests across gateway and
backend; Pydantic schemas fixing the JSON contract separately from `db.py`'s
plain dicts (so the storage layer stays testable without FastAPI); documented
technology rationale; loss-tolerant counter design; per-node `PacketDecoder`
because delta/loss logic is inherently per-node state; `ingest_frame()` never
silently drops a malformed frame — it raises, and the endpoint maps that to HTTP
422.

A prior real bug is also recorded in the history (`ae0c602`): `soc_percent` and
`flag_names` were computed on insert but missing on read, found via live
smoke-testing and pinned with a regression test.

### 6.5 Defects identified in review (2026-09-11)

Found by reading the code during an architecture walkthrough. All three are
genuine and none had yet caused a visible failure.

**1. Two separate locks guard one database connection.**
`main.py` creates `app.state.db_lock`, used by the REST routes.
`IngestService` creates its own `self._lock`, used by writes. **They do not
exclude each other**, so a REST read can run concurrently with an ingest write on
a connection opened `check_same_thread=False` — which the code's own comment
states is *"only safe under external serialisation."* This is reachable, not
theoretical: the REST routes are `def`, not `async def`, so FastAPI runs them in
a threadpool. At current load (one user, a few requests per minute) SQLite's own
file locking will likely mask it, but the stated intent is not implemented.

**2. Nothing distinguishes synthetic replay data from real measured data.**
Replay is **on by default** (`POWERBARTER_REPLAY` defaults to `"1"`) and writes
synthetic nodes 1/2/3 into the same `telemetry_raw` table, with no
`is_synthetic` column or equivalent. For a project whose headline deliverable is
*"one real logged measurement session"*, replayed and measured rows being
indistinguishable is a data-integrity risk — and an obvious examiner question
("how do you know this row is real?").

**3. No schema migrations.** Schema management is `CREATE TABLE IF NOT EXISTS`
with no versioning. **Concrete latent bug:** the `v_pv_mv` column was added to
the schema string at packet v2. On a database created *before* that change,
`CREATE TABLE IF NOT EXISTS` silently does nothing, the column is never added,
and the first insert fails with *"table telemetry_raw has no column named
v_pv_mv"*. Verified that no `.db` file currently exists, so it has not yet bitten
— but it will the moment the backend is run, a database created, and the schema
changed again.

**Also outstanding:** no authentication of any kind (`allow_origins=["*"]`, no
tokens, plain HTTP); no structured logging (rejected frames increment a counter
and vanish — a *research* gap, since packet loss is a measured result); no
configuration management; `dashboard/` is empty.

*Report framing:* these are strong material **because they were found and
documented**. An honest limitations section that identifies specific defects with
their mechanism reads considerably better than one that claims everything works.

---

## 7. Security design (see also `docs/SECURITY.md`)

**Construction:** AES-128-CTR for confidentiality + AES-CMAC (truncated to 4
bytes) for authenticity, with **separate keys** `K_enc` and `K_mac`.

**Framing — to be precise in the report:** this is **LoRaWAN-inspired, not a
LoRaWAN implementation.** Cite the LoRaWAN Specification's encryption scheme and
RFC 4493 (AES-CMAC) specifically, rather than describing it loosely as "standard
AES-CTR", and never claim LoRaWAN compliance.

**Threat model justification:** the asset at risk is not primarily the
confidentiality of a wattage reading — it is the **integrity of the energy
accounting a bartering system's trust rests on.** A spoofed or replayed "I
exported energy" packet is a direct route to unearned credit. Authenticity and
anti-replay therefore rank above confidentiality, though the design provides
both.

**Declared limitation:** compile-time pre-shared keys, no rotation, no secure
provisioning. A real deployment would provision per-device keys at manufacture,
optionally via a secure element (ATECC608A). Stated as future work rather than
implied away.

**Airtime finding:** a 44-byte v3 frame at SF9 computes to the *same symbol
count* as v2's 40 bytes — LoRa's payload-to-symbol formula includes a ceiling
function, and both sizes round to the same value. The MAC therefore costs
approximately **zero additional airtime at SF9**, against an intuition of ~10%
from byte count alone.

---

## 8. Open items in this area

| Item | Status |
|---|---|
| Gateway-side Python crypto mirror + replay-window check (Stage 8b) | **Done, 2026-09-19** — see `evidence/access_control_and_secured_telemetry.md` §3 |
| Backend authentication / RBAC scoping (F1, F2) | **Done, 2026-09-16/17** — see `evidence/access_control_and_secured_telemetry.md` §1–2. TLS/CORS-for-production still open |
| The three defects in §6.5 | Defect 1 (dual locks) fixed — `IngestService` now takes the shared `app.state.db_lock` explicitly rather than creating its own. Defect 3 (no migrations) fixed — `PRAGMA user_version` migrations, now at schema v4. Defect 2 (synthetic/real provenance) predates this period — the `source` column (`SOURCE_REAL`/`SOURCE_SYNTHETIC`) was already in place by migration 2 |
| `/ingest/frame` unauthenticated at the HTTP layer | Still open — see `access_control_and_secured_telemetry.md` §5 |
| Gateway hosting: laptop always-on | Identified as a limitation 2026-09-19, not yet built — see §6.1 above |
| 60 s TX cadence vs supervisors' 2–10 min guidance | Not reconciled |
| 433 MHz ICASA duty-cycle limit | **Unverified** — `PACKET_FORMAT.md` §5's original table assumed 868 MHz ISM rules |
| Airtime table recompute across all spreading factors | Only SF9 measured (290 ms). **Extended 2026-09-20:** the v2→v3 growth from 40 to 44 bytes costs *zero* additional airtime — both quantise to 58 payload symbols at SF9/CR4/5, 44 bytes landing exactly on the boundary (287.7 ms calculated, 290 ms measured for both). Duty cycle stays 0.48%. Other spreading factors still unmeasured |
| Simulated and real telemetry share `node_id` space | **NEW, found 2026-09-20 at Stage 9.5.** `main.py` starts a `ReplaySource` feeding synthetic telemetry for nodes 1–3 into the same `IngestService`, every 5 s, enabled by default (`POWERBARTER_REPLAY` defaults on). The physical Stage 9 node and a simulated node are both `node_id 1`, distinguished only by the `source` column — so any per-node query that does not filter on source silently blends simulation with real hardware data. Those frames are v2 and skip `_unseal()`, so they never touch the `ReplayWindow` and are not a security issue; this is a data-integrity one. **Stage 10 blocker** |
| Backend startup logging invisible under uvicorn | **NEW, 2026-09-20.** Neither the keys-loaded line nor the replay-mode line appeared, so the running configuration could not be confirmed from the backend's own output during bench work. Not investigated. Minor, but a service that will not state its mode is a poor thing to debug against |
