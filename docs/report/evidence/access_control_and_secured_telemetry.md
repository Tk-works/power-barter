# Evidence: Access Control, Audit Logging and Secured Telemetry

**Period:** 2026-09-16 → 2026-09-19
**Sources:** `docs/FRONTEND_ROADMAP.md` (F1, F2 Result sections),
`docs/FIRMWARE_ROADMAP.md` (Stage 8b Result section), `docs/SECURITY.md`,
`docs/FRONTEND_ARCHITECTURE.md` §6, backend/gateway source and docstrings,
working sessions 2026-09-17 to 2026-09-19.
**Feeds report chapters:** Methodology (design justification), Implementation,
Discussion (limitations), a candidate System Security / Access Control
chapter or section — see `docs/report/stage8b_secured_telemetry.tex` for a
drafted section already written from this material.

This file picks up where `communications_and_backend.md` left off (that
file's period ends 2026-09-11, before authentication, RBAC or the gateway
crypto mirror existed). Its own §8 open-items table is corrected to point
here rather than duplicated.

---

## 1. F1 — Identity and authentication

**Result (2026-09-16):** test count 85 → 148 (63 added). Schema v2 → v3.

**The central decision:** server-side sessions in HttpOnly/Secure/SameSite
cookies with Argon2id password hashing, deliberately *not* the
JWT-in-`localStorage` pattern common FastAPI tutorials default to. Reasoning
recorded in `FRONTEND_ARCHITECTURE.md` §10.2: a JWT cannot be revoked before
its own expiry without a server-side blocklist (at which point the
statelessness JWT is chosen for is already given up), and `localStorage` is
readable by any script on the page, which is the wrong place to hold a
credential on a system that will eventually render user-supplied content. A
session row the server can delete is revocable immediately; that property
was later exercised directly by F2.3's WebSocket revalidation.

**Decided with tk before implementation:** many users per household (so two
people in one home have separate logins, and revoking one does not lock out
the other); Argon2id via `argon2-cffi`, with a tested PBKDF2 fallback so the
backend still runs and can upgrade old hashes if that dependency is absent;
provisioning by CLI script rather than self-registration, since community
admission is a manager decision (`FRONTEND_ARCHITECTURE.md` §4.2).

**Security decisions worth citing directly:**

- **Session tokens are stored as SHA-256 hashes, never raw.**
  `FRONTEND_ARCHITECTURE.md` §6.1 establishes that the manager can read the
  SQLite file directly, so a raw stored token would be a working session for
  every logged-in user, readable by the one party the system most needs to
  hold accountable rather than trust. A fast hash (not Argon2id) is correct
  here specifically because the token is 32 bytes of `secrets.token_urlsafe`
  entropy, not a human-chosen string — the two hashing choices in this
  project (slow for passwords, fast for tokens) look inconsistent unless the
  reason each is fast or slow is stated.
- **Username enumeration resistance.** Unknown user, wrong password and
  disabled account return byte-identical responses. The unknown-user path
  still runs a real Argon2id verification against a dummy hash, so response
  *timing* does not leak which case occurred either — the single most
  commonly missed defence in hand-rolled authentication code, and the reason
  it is called out specifically here rather than assumed.
- **Throttling is keyed on the submitted username whether or not it
  exists**, and failures are counted only since the last success — otherwise
  "this account got throttled" is itself an enumeration signal, and a
  recovered user would be left one typo from lockout.

**Two real defects found by the tests during implementation, not after:**

1. `household_nodes` originally had a foreign key to `nodes`. `nodes` is
   populated on first telemetry receipt — it means "heard on air" — while
   ownership is recorded at installation, normally before a node has ever
   transmitted. The constraint would have forced choosing between blocking
   provisioning on the radio working or fabricating a `first_seen_utc`
   nothing observed. Dropped, with the reasoning recorded in the schema
   itself so it cannot be silently re-added later.
2. A session-expiry test was itself wrong, not the code under test: it
   jumped to lifetime-minus-one-second with no intervening activity, so the
   session was already idle-expired hours earlier and the test proved
   nothing about the absolute bound it claimed to check. Rewritten to keep
   the session deliberately active up to the lifetime, which tests the
   property that actually matters — activity cannot extend a session past
   its absolute expiry.

**Mutation testing — six defences reverted, six distinct failures observed:**
raw (unhashed) session token storage; a distinguishable unknown-user path;
CSRF check disabled; idle-timeout/disabled-account checks removed;
password-change not revoking existing sessions; upgrade-on-login disabled.
Each broke exactly the test named for it.

**Carried forward into F2, deliberately, not forgotten:** `/ingest/frame`
remained unauthenticated (its `source='real'` tag therefore only as
trustworthy as network access to the host — a limitation still open, see
§4 below); `require_role` was defined but unused by any route; and no
endpoint yet filtered its results by household. That gap is F2's entire
subject.

---

## 2. F2 — Roles and server-side scoping

**Result (2026-09-17):** test count 148 → 169 (21 added across four
sub-stages). Built in explicit sub-stages (F2.1–F2.4) at tk's request,
specifically so each carried its own design discussion and mutation-testing
pass rather than landing as one undifferentiated block — a deliberate
departure from how F0/F1 were built, for pedagogical reasons stated at the
time.

**The governing rule, stated once and enforced four separate ways:** the
server never sends data the user may not see. Filtering in the client is not
access control. Each sub-stage below is one place that rule had to be made
real.

### 2.1 Scoping helpers

`nodes_readable_by()` and `can_read_node_data()` — the two functions every
later sub-stage calls. Deny-by-default for an unrecognised role, rather than
allow-by-default, so a future role added without updating these functions
fails closed rather than open.

### 2.2 HTTP endpoint scoping

`/nodes`, `/telemetry/latest`, `/telemetry/history`, `/telemetry/daily` all
gained authentication and household filtering.

**The decision worth its own citation:** authorization runs *before* the
existence check, so a request for a `node_id` a member cannot read returns
403 even if that `node_id` does not exist, rather than 404-then-403. Running
existence-check first would let an authenticated member distinguish "exists,
not mine" (403) from "does not exist" (404) by probing `node_id` values,
leaking the shape of the community's node topology to a caller who has no
legitimate reason to know it. This is a deliberate departure from the more
common REST convention of checking existence first, made and defended
explicitly rather than adopted as a default.

**A real regression, and why it was not a bug:** four existing tests in
`test_api.py` (predating F1/F2) failed once these endpoints required
authentication, because they called the now-scoped endpoints without logging
in. Diagnosed as an expected contract change, not a defect — `test_api.py`
tests the ingest→API pipeline, not access control, and access control now
has its own dedicated suite — and fixed by authenticating that fixture's
test client as a manager (unrestricted reads) rather than re-scoping its
test data to a household, preserving the original test's intent.

### 2.3 WebSocket per-subscriber filtering

Before this sub-stage, `/ws/live` was the one channel F2.2's scoping did not
reach: a member blocked from `/telemetry/latest` could still open the socket
and watch every household's live data stream past. Two design decisions
here, both with real trade-offs stated rather than hidden.

**Inverted filtering.** The direct implementation asks, per subscriber,
"which nodes may this user read?" — one query per subscriber per broadcast
frame. Instead, each broadcast carries exactly one `node_id`, so the
implementation asks "which household owns *this* node?" once, then tests
each subscriber against that single answer with an in-memory comparison. One
query per frame regardless of subscriber count. A node→household cache was
considered and rejected: the two staleness directions are not symmetric — a
cache missing a newly-bound node costs a moment of unavailability, but a
cache still holding a *removed* node keeps leaking data to someone no longer
entitled to it, and node removal is exactly the highest-stakes moment for
that failure mode (a household leaving the community). The query is cheap;
the cache was judged not worth the asymmetric risk.

**Session revalidation interval — tk's call among three options.** A
long-lived socket authenticated only at handshake would silently exempt
itself from F1's immediate-revocation guarantee: a logged-out user's
dashboard would keep streaming. Three options were weighed: never
re-validate (documents but does not close the gap); re-validate on every
frame (closes it, but reintroduces the exact per-subscriber query the
inverted design had just removed); or re-validate on a timer. **tk chose the
timer**, 30 seconds — one query per connection per interval rather than per
frame, with the resulting guarantee stated precisely: a revoked session
stops receiving live data within 30 seconds, not immediately. Recorded
consequence: `resolve_session()` touches `last_seen_utc`, so an open socket
keeps its session non-idle for as long as it stays open — defensible, since
an actively streaming dashboard is itself a form of activity, and bounded by
the session's absolute lifetime regardless.

**A genuine methodology incident, worth reporting rather than hiding.** The
first attempt at a mutation test here (removing the audit call from
`get_history()`) was applied as a hand-edited comment block that
accidentally also commented out the line fetching the actual data, producing
six failures instead of the four predicted — a `NameError`, not the intended
scoping failures. Diagnosed immediately because the *kind* of failure did
not match what the intended mutation should produce, corrected, and
re-run to get a clean signal. Recorded here because it demonstrates the
verification process catching its own error, not just the code's.

### 2.4 Audit logging for manager cross-household reads

The accountability half of the access model `FRONTEND_ARCHITECTURE.md` §6.1
commits to: the manager retains routine access to all data because
restricting it at the UI level is unenforceable on hardware they physically
own (they can read the SQLite file directly), so the actual control is
making that access *visible* rather than pretending to prevent it. Schema
migration v3 → v4 adds `manager_reads`.

**Scope decision — tk's call, chosen over the alternative of also logging
community-wide reads.** Only reads that single out one household
(`/telemetry/history`, `/telemetry/daily` with a `node_id`) are logged.
`/telemetry/latest` and `/ws/live` are inherently community-wide for a
manager — that is the entire point of an operations view — so logging those
was rejected: a per-request entry would say nothing beyond "manager viewed
everyone, again," and for the WebSocket specifically would mean thousands of
rows per hour for the duration of a connection. **The resulting limitation
is stated, not hidden:** the log proves no *targeted historical query* went
unlogged; it does not prove no observation occurred at all — a manager can
watch the live feed indefinitely and leave no targeted-query trail. Same
shape of caveat as `/ingest/frame`'s `source='real'` tag being only as
trustworthy as network access to the host.

**Scope decision, second: completed reads only, not denied attempts.** A
member's blocked 403 is not logged here — that is an intrusion-detection
question, and F1's `login_attempts` table already exists for that shape of
concern. Kept as two tables answering two different questions rather than
one table answering both badly.

**Where the write does *not* live, and why.** The audit call was
deliberately kept out of `can_read_node_data()` despite that being the
single choke-point every read passes through. A function named
`can_read_*` is a predicate; a predicate with a database write as a side
effect is both surprising to a caller and untestable in isolation — F2.1's
unit tests call that function against a bare in-memory database with no
interest in audit rows, and making it write would drag audit concerns into
every one of them. The call sites invoke `audit.record_read()` explicitly
instead.

**Fail-closed, and proved as a real code path.** No `try/except` around the
audit write — if it fails, the request fails rather than serving data that
was never logged. Verified with a monkeypatched `record_read()` that raises,
confirming the exception genuinely propagates out of the endpoint rather
than being silently swallowed somewhere in the call stack.

**A knock-on fix, the exact failure mode schema versioning exists to catch
in advance.** `verify_f1_manual.py`'s Phase A hardcoded
`schema_version == 3`; bumping to v4 broke it. Fixed to compare against
`db.SCHEMA_VERSION` rather than a literal, so the next migration cannot
repeat the same failure.

---

## 3. Stage 8b — Gateway-side secured telemetry

**Result (2026-09-19):** four sub-stages, 25 new tests, full project suite
(`backend/tests` + `gateway/tests`) at 214 passing. Completed entirely
hardware-free, the evening before hardware access resumed, specifically so
Stage 9 (hardware-in-the-loop) starts at the bench rather than in an editor.
Full technical treatment already drafted as a report section:
`docs/report/stage8b_secured_telemetry.tex`.

**The single most defensible decision in this stage:** the Python gateway
does not port the firmware's hand-rolled AES/CMAC (`aes128.cpp`, `cmac.cpp`).
A translation would inherit any bug already present in the C++, and a
committed cross-check fixture would then pass with both implementations
confidently wrong together — testing an implementation against a translation
of itself proves the translation was accurate, not that either side is
correct. The gateway instead uses an established, audited library
(pyca/cryptography), so agreement between the two sides is evidence of
correctness rather than evidence of common ancestry.

**Three mutations run and reverted, each demonstrating a distinct property
of the verification approach itself, not merely the code:**

1. Breaking counter-block index separation (forcing both payload blocks to
   share one counter) broke *only* the firmware-fixture cross-check test —
   the round-trip test stayed green, because `seal()` and `open_frame()`
   shared the same defect and cancelled it out, agreeing with each other
   while disagreeing with the firmware. Concrete demonstration of why the
   fixture test, not the round-trip test, is the one that matters.
2. Truncating the authentication tag comparison to 3 of 4 bytes broke
   exactly one of the 44 tamper-position tests — position 43, the untested
   byte. Proof the full sweep is required and a spot-check would have missed
   this class of bug entirely.
3. Making the replay window update its state even on a rejected frame
   surfaced a defect in the *test* built to catch it, before the mutation
   even needed running. The test's original values (100 → rejected 50 →
   accepted 101) could not have distinguished correct from incorrect
   behaviour regardless of which way the code behaved, since 101 exceeds
   both the true and the corrupted stored value. Caught by checking whether
   the test's own chosen values could discriminate the property claimed,
   corrected to interpose a value that does discriminate, then re-run.

**A fourth mutation, run at the ingestion-integration level rather than in
isolation, proving the property the whole stage was built toward:** swapping
the order so a frame's sequence number is read and replay-checked from the
*unverified* header, before its authentication tag is checked. Broke exactly
one test — the one proving a forged frame with an invalid tag cannot poison
a node's replay window — and the failure traceback showed the precise
mechanism: a legitimate follow-up frame at an ordinary sequence number was
rejected as "replayed," because the forged frame (despite never verifying)
had already advanced the stored value. This is the test that could not be
constructed by testing `ReplayWindow` in isolation; it required the real
ingestion path.

**Design decisions confirmed or corrected through review with tk, not
decided unilaterally:**

- **Request-time key failure, not startup failure — tk's call, confirmed
  over the alternative.** A missing or invalid `gateway/keys.json` must not
  take the whole backend down; replay traffic, the frontend, and everything
  F1/F2 built are unaffected by whether real crypto keys happen to be
  configured yet. The backend starts, logs the failure, and leaves the key
  store empty. What must never happen, and does not: a missing key store
  becoming a permissive fallback for secured traffic. A real v3 frame
  arriving with no keys configured is rejected (422), not accepted.
- **Version-byte dispatch, not length — tk's correction to the original
  design.** The initial implementation dispatched to the secured-frame path
  on `len(raw) == 44`. That check happens to be correct today, since v2 is
  fixed at 40 bytes and v3 at 44, but it is an incidental property of the
  current wire format rather than what the protocol itself uses to mean
  "this is a secured frame." tk's review identified this and it was
  corrected to dispatch on the frame's own version byte, with length then
  validated as a property of a frame already identified as v3 rather than
  used to identify it in the first place.
- **`ReplayWindow.accept()` is one atomic method**, deliberately not split
  into separate check/update calls — a caller able to check and update
  separately could be sequenced into updating state on an unverified frame,
  which is exactly the denial-of-service the ordering above prevents.
- **Per-node keys via a JSON keystore**, not one gateway-wide key — the
  gateway, unlike a single node's firmware, talks to every node in the
  community and needs a lookup, not a constant. Mirrors
  `security_keys.h.example`'s placeholder-detection and key-separation
  checks exactly, adapted for multiple nodes: a committed
  `gateway/keys.example.json` documents the layout with obvious placeholder
  values, and loading fails loudly on a missing file, a wrong-length key, an
  unreplaced placeholder, or `k_enc == k_mac`.

---

## 4. Gateway hosting and architecture — decided 2026-09-19, not yet built

Discussed and settled before Stage 9 implementation began, in response to
tk's own question: does the manager's laptop have to run continuously, and
could the ESP32 be the gateway itself?

**Rejected: ESP32 as the full security/application gateway.** Would require
every node's keys to live on one physically exposed device — the box most
likely to sit somewhere central and unattended — turning its compromise into
a community-wide key breach, the opposite of the per-node key separation
already built. Also cannot run the actual backend (FastAPI, SQLite,
Argon2id, the cryptography library) at all; this is not a performance
question, the platform does not support the stack.

**Confirmed: the RX node stays a relay that never holds keys.** It receives
LoRa frames and forwards the raw sealed bytes; verification, decryption and
replay checking all remain at the backend, exactly as already built.
Authentication therefore runs end-to-end from sensing node to backend, so a
compromised relay yields opaque ciphertext and no ability to forge
telemetry, decrypt data, or impersonate a node.

**Identified, not yet acted on: the always-on-laptop assumption is a real
limitation, and interacts with an existing report claim.**
`communications_and_backend.md` §6.1 states the backend runs on "the
community manager's laptop," confirmed by Simon at Meeting 4, without at the
time examining the always-on question. A laptop drawing 20–40 W continuously
is 500 Wh–1 kWh/day, plausibly 10–20% of what a single household's PV system
might generate daily — an awkward number in a project whose premise is
supply scarcity, worth raising as a self-identified limitation rather than
leaving for an examiner to notice. `FRONTEND_ARCHITECTURE.md` §6.1's
justification for the manager's routine data access — "it's their hardware,
they could read the database file anyway" — also implicitly assumes the
laptop-as-host model; moving the host to a dedicated low-power device (a
Raspberry Pi at 3–5 W, running the existing backend unchanged, was the
option discussed) does not change the audit-logging design but does mean
that justification should not be stated as though the laptop model is fixed
going forward.

**Recommended sequencing, not yet implemented:** keep USB serial for Stage
9's hardware-in-the-loop demonstration — the goal there is proving the
secured link works over a real radio, and WiFi would add a variable without
making that demonstration more convincing. WiFi with in-flash buffering
(sealed frames only, still no keys on the relay) is the natural next step
after Stage 9, and is what would make an always-on laptop genuinely
optional; a Raspberry Pi host is named as deployment future work rather than
built now.

---

## 5. Open items

| Item | Status |
|---|---|
| `/ingest/frame` unauthenticated at the HTTP layer | Open since F1; `source='real'` trustworthy only as far as network access to the host |
| Replay window is in-memory, not persisted | Open — a gateway restart clears every node's stored `seq`, after which a previously captured frame would be accepted as that node's apparent first transmission |
| Firmware `seq` NVS persistence | ~~Not implemented despite being assumed by the v2 wire-format design and by `test_crypto.cpp`'s own comments — now a Stage 9 blocker, both for availability (reboot looks like sustained replay-rejection) and for confidentiality (counter-block reuse under the same key)~~ **DONE 2026-09-19 (Stage 9.2):** reserve-ahead batching, N=100, committing the high-water mark before any value in it is used. 1268 host checks; hardware-verified at 9.5 by a power-on boot resuming at `seq=100` rather than 0 |
| Firmware RX buffer sized for v2 (40 B), not v3 (44 B) | ~~Stage 9 blocker, straightforward fix~~ **DONE 2026-09-19 (Stage 9.4)** — and not as straightforward as assumed: `radio::receive()` truncates *silently*, so the 40-byte buffer would have produced frames that looked valid and failed their MAC with nothing indicating why. Buffer is now sized by the radio's maximum (255 B), not the protocol's frame size, making truncation unreachable |
| No frame currently carries bytes from the RX node to the backend | ~~Stage 9's actual subject — nothing exists yet between "RX node decodes to serial" and `/ingest/frame`~~ **DONE 2026-09-19 (Stage 9.1):** `gateway/bridge.py`, deliberately validating nothing |
| Simulated and real telemetry share `node_id` space | **NEW, found 2026-09-20 at Stage 9.5.** `main.py` runs a `ReplaySource` feeding synthetic telemetry for nodes 1–3 through the *same* `IngestService`, every 5 s, on by default. The physical node and a simulated node are both `node_id 1`, separated only by the `source` column. Any per-node query not filtering on source blends the two. Harmless while telemetry is placeholder constants; a **Stage 10 blocker** once the INA219s produce real measurements |
| DIO0 interrupt never fires | **NEW, found 2026-09-20 at Stage 9.5, unresolved.** Reception works on the `node_rx_poll` diagnostic build, which ignores DIO0; the interrupt-driven path does not. Radio, antennas, frequency, sync word and modem config all confirmed correct. Open design question first: whether the interrupt is worth keeping at all, given polling structurally cannot miss a packet at this cadence |
| Gateway hosting: laptop always-on | Identified 2026-09-19, discussed above, not yet built (WiFi relay + buffering, Pi as deployment future work) |
| Authentication tag truncated to 4 bytes | Explicit airtime trade-off; bounds forgery probability at ≈2⁻³² rather than 2⁻¹²⁸, stated rather than presented as a full CMAC tag |
| No out-of-order tolerance in replay protection | Strictly-greater-than only, no window — acceptable at the current single-hop scale, would need revisiting for a different topology |
| Key provisioning is compile-time, pre-shared, no rotation | Named as future work in both `SECURITY.md` and the drafted report section, not implied to be production-grade |
