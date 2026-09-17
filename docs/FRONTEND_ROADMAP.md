# Power Barter — Frontend Roadmap

**Purpose:** live tracking document for the incremental frontend build-out,
mirroring the per-stage pattern that has worked for `docs/FIRMWARE_ROADMAP.md`.
Each stage follows: objective → engineering reasoning → dependencies → files
touched → acceptance criteria → **confirm before the next stage**. Nothing is
written here until its stage is actually reached.

**Design authority:** `docs/FRONTEND_ARCHITECTURE.md`. This document is the
build order; that one is the *what* and *why*.

**Last updated:** 2026-09-16 (created; no stage started).

**Status key:** ✅ Done · 🟡 In progress · 🔴 Not started · ⏸ Blocked

---

## Sequencing principle

**Privacy and access control are built first, features second.** Retrofitting
row-level scoping onto a working dashboard is how these systems end up leaky —
the filtering gets added to the pages someone remembered, and the endpoint that
returns everything survives because nothing visibly breaks. Stages F1–F3 exist
to make the scoped path the *only* path before there is any UI worth leaking.

A second ordering rule applies inside every stage: **backend contract first**
(Pydantic models → OpenAPI) → **regenerate the typed client** → **build the UI
against it**. Frontend types are never hand-written, for the same reason
`packet_v2.bin` exists.

---

## Relationship to the hardware track

Frontend work is **not blocked by hardware** and does not compete with it for
equipment — but it does compete for time, and M4–M8 remain the critical path
(`docs/MILESTONES.md`). The MVP is deliberately built against provenance-tagged
replay data (decision, 2026-09-16), so real node data swaps in at Stage F4 with
no frontend change.

Recommended split while hardware is inaccessible: frontend stages F0–F5.
When hardware returns, firmware takes priority again and frontend continues in
whatever time remains.

---

## Stage F0 — Backend prerequisites ✅

**Objective:** make the backend capable of supporting an authenticated,
role-scoped, multi-user frontend. No UI in this stage.

**Reasoning:** the frontend cannot be built honestly against the backend as it
stands. `/telemetry/latest` returns every node, `/ws/live` broadcasts every
node's data to every client, there is no user or household concept, and no
authentication of any kind. Building UI first would mean building against an
API whose shape must then change.

This stage also closes three defects already identified in the 2026-09-11
architecture review (`docs/report/evidence/communications_and_backend.md` §6.5),
which are now blocking rather than merely outstanding:

| Defect | Why it blocks the frontend |
|---|---|
| Two locks guarding one SQLite connection | The frontend adds concurrent readers to exactly the race currently masked by single-user load |
| No synthetic/real provenance | The MVP data-source decision depends on distinguishing them |
| No migrations | Every stage below changes the schema |

**Sub-stages:**

1. **Migrations** — `PRAGMA user_version` + ordered steps (not Alembic; see
   `FRONTEND_ARCHITECTURE.md` §10.3). Every later schema change depends on this
   existing first.
2. **Shared lock** — `IngestService` takes `app.state.db_lock` instead of
   creating its own.
3. **Provenance** — `source` column on `telemetry_raw` (`real` / `synthetic`),
   set by call site: `'real'` at the HTTP endpoint, `'synthetic'` in the replay
   loop.
4. **Config** — Pydantic Settings replacing scattered `os.environ.get()`.

**Files:** `backend/app/models/db.py`, `backend/app/ingest/service.py`,
`backend/app/ingest/replay.py`, `backend/app/main.py`, `backend/app/api/telemetry.py`,
`backend/tests/`.

**Acceptance:** existing 57 tests still pass; a new test asserts replay rows
carry `source='synthetic'` and ingested rows `source='real'`; a migration test
proves an old database gains the new column rather than failing on insert.

**Phase:** MVP prerequisite.

### Result (2026-09-16) ✅

**Test count: 57 → 85** (28 added, 0 failures, 0 modifications to existing
tests — the four changes are additive at the API level, which is itself
evidence they did not alter existing behaviour).

| New test file | Tests | Proves |
|---|---:|---|
| `backend/tests/test_migrations.py` | 10 | Fresh/current/legacy databases all reach `SCHEMA_VERSION`; a packet-v1 database gains `v_pv_mv` and then accepts an insert; an unversioned-but-current database is stamped rather than failing on duplicate column; rows and indexes survive migration |
| `backend/tests/test_provenance.py` | 9 | Storage defaults to `synthetic`; `real` only when declared; invalid values rejected; provenance survives every read path; real and synthetic rows coexist and stay separable; the replay loop tags its own output |
| `backend/tests/test_config.py` | 6 | Defaults match the previous inline values; replay truthiness is frozen to the exact `!= "0"` comparison; invalid interval rejected at construction |
| `backend/tests/test_db_locking.py` | 4 (one skipped path) | `IngestService` uses the lock it is given; the real app wires **one** lock for reads and writes; the lock is held across the whole write |

**Verification method — mutation testing.** Passing tests prove nothing on
their own: a test that passes against both the broken and the fixed code has
no diagnostic value. So each fix was reverted in a throwaway copy of the repo
and the suite re-run, to confirm the tests actually fail on the original
defect:

| Mutation applied | Tests that failed | Interpretation |
|---|---:|---|
| `init_db()` reverted to `executescript(SCHEMA)` (pre-F0) | **7 of 10** migration tests | Legacy databases silently keep their old shape; the insert then dies with `sqlite3.OperationalError: no such column` |
| `IngestService` ignores the passed lock, creates its own | **3 of 4** locking tests | Reproduces the original dual-lock defect exactly |
| Provenance default flipped to `real` | 1 (the default-value guard) | Correct scope — the other 8 pass an explicit source, so they *should* be unaffected |
| Replay truthiness "improved" to accept `false`/`off` | 1 (the frozen-semantics guard) | Catches the silent behaviour change that would turn replay on for anyone using `POWERBARTER_REPLAY=false` |

The three tests that did **not** fail under the migration mutation are the
fresh-database cases, which is correct: a fresh database was never the broken
path.

**Design decisions taken during implementation, with alternatives:**

- **`PRAGMA user_version` over a migrations table** — a single integer in the
  database header, no table of its own, cannot drift out of sync with the
  schema it describes. Alembic rejected earlier as requiring SQLAlchemy.
- **Idempotent column guards inside each migration** — necessary because
  migrations are *retrofitted*: a database created just before F0 already has
  `v_pv_mv` but still reports `user_version = 0`, so a naive runner would fail
  on "duplicate column name". This case has its own test.
- **`source` declared last in `TABLES`** — matches where `ALTER TABLE ... ADD
  COLUMN` places it on a migrated database, so fresh and migrated databases
  produce identical `SELECT *` ordering and nothing downstream can depend on
  which path built the file.
- **Provenance validated in Python, not a SQL `CHECK`** — SQLite cannot add a
  CHECK via ALTER TABLE, so a migrated database could never carry a constraint
  a fresh one had. Validating in the single function all writes pass through
  keeps both paths identical.
- **`synthetic` as the default everywhere** — the two failure directions are
  not symmetric. Real data mislabelled as synthetic understates a result and is
  recoverable; synthetic data mislabelled as real would corrupt the project's
  central claim. The conservative default means a forgotten argument can only
  under-claim.
- **Plain `pydantic.BaseModel` + `from_env()` over `pydantic-settings`** — no
  new dependency for four values, and explicit env binding is greppable where a
  prefix convention is not. Revisit if the settings surface grows.
- **Replay truthiness frozen byte-for-byte** (`!= "0"`) — every existing test
  fixture and documented run command depends on it. The test records the trap
  (`POWERBARTER_REPLAY=false` does *not* disable replay) rather than hiding it.
- **Lock parameter kept optional** — standalone single-threaded instances
  (every unit test) have nothing to race against; application wiring passes the
  shared lock explicitly, and a test asserts it.

**Also added:** `/health` now reports `schema_version`, so "did the migration
run" is answerable without shell access to the database file; `TelemetryPoint`
carries `source`, making provenance part of the JSON contract the dashboard is
written against; startup logs `Settings.describe()` so a replay-on run is
visible *before* a logging session rather than discovered afterwards in the
data.

**Known limitation recorded, not fixed here:** `/ingest/frame` tags incoming
frames `real`, but the endpoint is still unauthenticated — so that claim is
only as trustworthy as network access to the host. Authenticating the gateway
is F1/F2 work, and a comment at the call site says so.

---

## Stage F1 — Identity and authentication ✅

**Objective:** users, households, sessions, password hashing, login/logout.

**Reasoning:** nothing else can be scoped correctly until a request carries an
identity. Chosen approach is server-side sessions in HttpOnly/Secure/SameSite
cookies with Argon2id hashing — explicitly *not* the JWT-in-`localStorage`
pattern the common FastAPI tutorials use, for revocability and XSS reasons
recorded in `FRONTEND_ARCHITECTURE.md` §10.2.

**Depends on:** F0 (migrations).

**Includes:** user and household tables; `household ↔ node` binding (the thing
that makes "my energy" expressible at all); login rate limiting with backoff;
session revocation; CSRF tokens on mutations.

**Acceptance:** login/logout work; passwords are Argon2id; a revoked session is
rejected immediately; unauthenticated requests to protected endpoints return
401; tests cover each.

**Phase:** MVP.

### Result (2026-09-16) ✅

**Test count: 85 → 148** (63 added, 0 failures, no existing test modified).
Schema version 2 → 3.

**Decisions taken with tk before implementation:** many users per household
(so two people in one home get separate logins and revoking one does not lock
out the other); Argon2id via `argon2-cffi`; provisioning by CLI script plus a
`--demo` seeding command.

| New file | Purpose |
|---|---|
| `backend/app/auth/password.py` | Argon2id + PBKDF2 with self-describing PHC hash strings, prefix dispatch, `needs_rehash`, constant-work dummy verification |
| `backend/app/auth/service.py` | Login sequence, CSRF double-submit, cookie policy |
| `backend/app/auth/deps.py` | `current_user`, `require_csrf`, `require_role` (the last unused until F2) |
| `backend/app/models/accounts.py` | Households, users, node binding, sessions, login-attempt history |
| `backend/app/api/auth.py` | `/auth/login`, `/logout`, `/me`, `/sessions`, `/sessions/{id}`, `/password` |
| `backend/scripts/create_user.py` | Provisioning CLI + `--demo` seeding |

| New test file | Tests | Covers |
|---|---:|---|
| `test_password.py` | 20 | Both algorithms parametrised; salting; plaintext never in hash; prefix dispatch; rehash detection; Argon2 cost parameters pinned |
| `test_accounts.py` | 25 | Case-insensitive usernames; one node ↔ one household; session resolve/revoke/expire/idle; disabled accounts; lockout window |
| `test_auth_api.py` | 18 | Cookie flags; enumeration resistance; CSRF; session ownership; password-change revocation; upgrade-on-login end to end |

**Two defects found by the tests during implementation, both real:**

1. **`household_nodes` had a foreign key to `nodes`.** Three tests failed with
   `IntegrityError`. The `nodes` table is populated on first telemetry
   receipt, i.e. it means *"heard on air"*; ownership is an administrative
   fact recorded when a node is **installed**, normally before it has ever
   transmitted. The foreign key would have forced either blocking provisioning
   on the radio working, or fabricating a `first_seen_utc` nothing observed.
   Constraint dropped, reasoning recorded in the schema.
2. **A session-expiry test was wrong, not the code.** It jumped to
   lifetime-minus-one-second with no intervening activity, so the session was
   already idle-expired hours earlier and the test proved nothing about the
   absolute bound. Rewritten to keep the session deliberately *active* to the
   lifetime — which now tests the property that actually matters: activity
   cannot extend a session past its absolute expiry.

**Verification — mutation testing.** Six defences reverted in a throwaway copy:

| Mutation | Tests that failed |
|---|---|
| Session tokens stored raw instead of hashed | `test_raw_session_token_is_never_stored_anywhere_in_the_database` |
| Unknown-user path made distinguishable (distinct message, no dummy hash) | `test_unknown_user_and_wrong_password_are_indistinguishable` |
| CSRF check disabled | both CSRF tests |
| Idle timeout and disabled-account checks removed | the idle-expiry and disabled-account session tests |
| Password change leaves sessions alive; no ownership check on revoke | the session-ownership and password-change-revocation tests |
| Upgrade-on-login disabled | `test_needs_rehash_flags_the_weaker_algorithm`, `test_login_upgrades_a_legacy_password_hash` |

**Security decisions worth citing in the report:**

- **Session tokens are stored as SHA-256 hashes, never raw.** Per
  `FRONTEND_ARCHITECTURE.md` §6.1 the manager can read the database file
  directly, so a stored raw token would be a working session for every
  logged-in user. A fast hash is correct here (unlike for passwords) because
  the token is 32 bytes of `secrets.token_urlsafe` entropy, not a
  human-chosen string. The test scans **every text column in every table**,
  so it still holds if a future change starts logging tokens elsewhere.
- **Username enumeration resistance.** Unknown user, wrong password and
  disabled account return byte-identical responses, and the unknown-user path
  runs a real Argon2id verification against a dummy hash so response *timing*
  does not leak either. This is the most commonly missed defence in
  hand-rolled login code.
- **Throttling is keyed on the submitted username whether or not it exists** —
  otherwise "this one got throttled" is itself an enumeration signal. Failures
  are counted only since the last success, so a recovered user is not left one
  typo from lockout.
- **Upgrade-on-login implemented, not just described.** PBKDF2 is a genuinely
  tested fallback, which is what gives the upgrade path something real to
  upgrade from.
- **`cookies_secure` defaults to off**, because the demo runs on plain HTTP
  and a Secure cookie would silently never be sent. The startup banner states
  which way it is set so this cannot be forgotten in a networked deployment.
- **No self-registration endpoint.** The community is permissioned
  (`FRONTEND_ARCHITECTURE.md` §4.2) — admission is a community decision, so
  accounts are provisioned by someone with shell access until manager-approved
  join requests arrive in F10/F11. Passwords are never accepted as CLI
  arguments (shell history, process table); the script prompts or generates.
- **CORS left wide open deliberately**, with the reasoning recorded in
  `main.py`: a wildcard origin *cannot* be combined with credentialed
  requests, so it cannot leak an authenticated response — and F3's same-origin
  deployment removes the middleware entirely rather than configuring it.

**Known gaps carried into F2, commented at the call sites:** `/ingest/frame`
is still unauthenticated, so its `source='real'` tag is only as trustworthy as
network access to the host; `require_role` exists but no route uses it; and
**nothing is scoped yet** — `/telemetry/latest` still returns every node to
any caller. That is F2's entire job.

---

## Stage F2 — Roles and server-side scoping ✅

**Objective:** role model, permission checks, and row-level filtering on every
telemetry read.

**Reasoning:** this is the stage that makes the privacy design real rather than
documented. The rule is that **the server never sends data the user may not
see** — filtering in the client is not access control. `/telemetry/latest`
stops returning all nodes; `/ws/live` stops broadcasting to everyone and
becomes per-subscriber filtered.

**Depends on:** F1.

**Acceptance — written as security tests, not UI tests:** a member session
requesting another household's `node_id` receives 403 or an empty result, never
data; a member cannot reach manager-only endpoints; a WebSocket subscriber
receives only its own nodes' frames; manager reads of another household's
detailed data write an audit-log entry. These assertions are the evidence that
RBAC is enforced, and belong in the report.

**Phase:** MVP.

**Sub-stages:** F2.1 scoping helpers · F2.2 HTTP endpoint scoping · F2.3
WebSocket per-subscriber filtering · F2.4 audit logging for manager
cross-household reads. Broken down at this granularity (rather than built and
committed as one block, as F0/F1 were) at tk's request, to see the full
development process — each sub-stage gets its own design discussion, code,
test explanation, and mutation-testing pass before the next starts.

### Result (2026-09-17) ✅

**Test count: 148 → 169** (41 added across the sub-stages: 6 in F2.1, 15 in
F2.2, 9 in F2.3, 11 in F2.4. 0 existing tests broken by the new scoping code
itself — the 4 `test_api.py` failures hit along the way were pre-existing
tests whose assumptions changed, not a defect in the new code; see below.)
Schema version 3 → 4.

**F2.1 — Scoping helpers (`backend/app/auth/scoping.py`).**

| Function | Purpose |
|---|---|
| `nodes_readable_by(user, conn)` | All node_ids a user may read — member: own household only; manager: all |
| `can_read_node_data(user, node_id, conn)` | Gate function; the boolean an endpoint uses to decide 403 vs 200 |

6 tests in `test_scoping.py`, testing the functions in isolation (no HTTP
layer). Mutation tested: removing the household filter from the member
branch of `nodes_readable_by()` broke exactly
`test_member_sees_only_their_nodes`; removing the manager's unconditional
`True` from `can_read_node_data()` broke exactly
`test_manager_can_read_any_node`. Both mutations caught by the test named for
that property, nothing else affected.

**F2.2 — HTTP endpoint scoping (`backend/app/api/telemetry.py`).**

`/nodes`, `/telemetry/latest`, `/telemetry/history`, `/telemetry/daily` all
gained `Depends(current_user)` and now call the F2.1 helpers. `/nodes` was
added to this subtask beyond the original breakdown —
`FRONTEND_ARCHITECTURE.md` §11's gap table already listed it as needing
household scoping, and it was missed when F2 was first broken into
subtasks; caught before implementation, not after.

**Design decision: authorization runs before the existence check, not
after.** `/telemetry/history` already distinguished "no such node" (404)
from "node exists, no data in this range" (empty 200) before F2. Adding
authorization on top, the order matters: checking existence first would let
an authenticated member distinguish "this node exists" (404) from "this
node exists and isn't mine" (403) by probing `node_id` values — leaking
which nodes exist in the community to an unrelated member, an enumeration
side-channel in the same family as F1's username-enumeration defence.
`can_read_node_data()` already returns `False` for a member's own
non-existent node_id, so authorization-first composes correctly with the
existing 404 logic rather than needing a special case — proved by
`test_history_own_node_never_transmitted_returns_404_not_403`, which checks
a node genuinely bound to the caller's own household that has never
transmitted: authorization passes, and the existing 404 logic still fires
correctly underneath it.

**Departure from an existing convention, recorded rather than silently
resolved:** `api/auth.py`'s session-revoke endpoint deliberately returns 404
instead of 403 for an ownership mismatch ("confirming that an id exists but
belongs to someone else is itself information"). F2.2 uses 403 here — the
opposite choice. Justified by what is actually secret in each case: a
session_id is a high-entropy opaque token where existence itself is
sensitive; a `node_id` is a small sequential integer already treated as
non-secret elsewhere in the design (this document's own F2 acceptance
criteria, above, name "403 or an empty result" as the expected response).
Recorded as a considered inconsistency between two similar-looking
endpoints, not an oversight.

**Regression found and fixed: `backend/tests/test_api.py` predates F1/F2.**
Four of its tests called `/nodes` and `/telemetry/history` without
authenticating, which was a valid contract before F2.2 and is not
afterward. Not a defect in the new code — the old tests were testing a
contract that no longer exists, the same category of situation as F1's
session-expiry test being wrong rather than the code it tested. Fixed by
authenticating that file's fixture as a manager (unrestricted reads), since
that file tests the ingest → API data pipeline, not household scoping,
which now has its own dedicated `backend/tests/test_telemetry_scoping.py`.

**Verification — mutation testing.** Removing the `can_read_node_data()`
check from `/telemetry/history` (leaving `scoping.py` itself untouched)
broke exactly `test_history_member_cannot_read_other_household_node` — 1 of
15 tests in the file, the other 14 unaffected. This is a different failure
mode than F2.1's mutation testing: F2.1 proved the helper's own logic is
correct; this proves the endpoint actually calls the helper rather than
merely being able to.

**F2.3 — WebSocket per-subscriber filtering (`backend/app/api/ws.py`).**

`/ws/live` was the last wide-open read path: after F2.2 a member could no
longer fetch another household's data from `/telemetry/latest`, but could
still open the socket and watch it stream past. It is now authenticated at
the handshake (an ordinary HTTP GET upgrade, so the session cookie arrives
like any other request — no separate WebSocket credential needed) and
filtered per subscriber. 9 tests in `test_ws_scoping.py`.

**Design decision: the ownership lookup is inverted.** The obvious
implementation asks, per subscriber, "which nodes may this user read?" —
one database query per subscriber per frame. Each broadcast carries exactly
one `node_id`, so this instead asks "which household owns *this* node?"
once, then tests each subscriber with a pure in-memory comparison against
data already in their session. One query per frame regardless of how many
clients are connected. Caching the node→household map was considered and
rejected on the same asymmetry argument as F0's synthetic-by-default
provenance rule: a cache missing a newly-bound node is an annoyance, but a
cache still holding a *removed* node keeps streaming data to someone no
longer entitled to it — and unbinding a node is exactly what happens when a
household leaves the community, the highest-stakes moment for that decision.

**Design decision (tk's call): sessions are re-checked on a timer, not once
at connect.** F1 made revocation immediate and server-side; a socket
authenticated only at handshake would have quietly exempted itself, so a
logged-out user's dashboard would keep streaming. Three options were
weighed — accept and document the gap, re-check every frame (which
reintroduces exactly the per-subscriber query the inverted lookup removes),
or re-check on a bounded timer. The third was chosen: `SESSION_RECHECK_
SECONDS = 30`, costing one query per connection per 30s rather than per
frame. The report claim is therefore precise rather than absolute: *a
revoked session stops receiving live data within 30 seconds.*

**Consequence recorded rather than discovered later:** `resolve_session()`
touches `last_seen_utc`, so an open socket keeps its session non-idle for as
long as it stays open. Defensible — an actively streaming dashboard is a
form of activity — and bounded by the absolute session lifetime, which F1
separately enforces and `test_accounts.py` proves activity cannot extend.

**Unsafe states made unrepresentable:** `ConnectionManager`'s two
collaborators are required constructor arguments with no defaults. A manager
that cannot look up node ownership has no safe default — filtering nothing
broadcasts every household's data to everyone, filtering everything silently
breaks every dashboard — so a wiring mistake is now a `TypeError` at startup
instead of a privacy leak at runtime.

**Deadlock hazard checked, not assumed:** the ownership and session
resolvers both acquire `db_lock`, and both are reached from
`IngestService`'s `on_reading` hook. That is safe only because
`ingest_frame()` releases its lock *before* calling `on_reading` —
`threading.Lock` is not reentrant, so moving the broadcast inside that block
would deadlock on the first frame. Commented at both call sites.

**Verification — mutation testing, with the blast radius predicted in
advance.** Two mutations, each prediction stated before running and both
confirmed exactly:

| Mutation | Predicted failures | Observed |
|---|---|---|
| `_may_read()` returns `True` unconditionally | 3: other-household filtering, two-simultaneous-subscribers, unowned-node | 3, exactly those |
| Periodic re-validation block removed | 2: revalidated-after-interval, revoked-session-dropped — and *not* the before-interval test, which a never-revalidating mutation satisfies trivially | 2, exactly those |

The second row is the informative one: `test_session_is_not_revalidated_
before_the_interval` exists to catch an implementation that re-checks on
every frame (silently reintroducing the per-subscriber query cost), so it
*should* survive a mutation that never re-checks at all. That is correct
scope, not a gap.

**F2.4 — Audit logging (`backend/app/models/audit.py`, `backend/app/api/audit.py`).**

The accountability half of the access model `FRONTEND_ARCHITECTURE.md` §6.1
committed to: the manager gets routine access because restricting it at the
UI level is unenforceable on hardware they own, so the honest control is
making that access visible rather than pretending to gate it. Migration 4
adds `manager_reads` (schema v3 → v4). New endpoint `GET /audit/reads`,
manager-only — the first route in the project to use `require_role`, which
F1 defined and left unused specifically for this moment, and the first test
able to exercise F2's own acceptance criterion *"a member cannot reach
manager-only endpoints"*, unsatisfiable before this endpoint existed.

**Scope decision: only reads that single out one household are logged.**
`/telemetry/history` and `/telemetry/daily` with a `node_id` are the
surveillance-shaped action — a manager deliberately asking "show me *their*
data." `/telemetry/latest` and `/ws/live` are inherently community-wide for
a manager (that is the entire point of an operations view), so logging
those was rejected: per-request entries would say nothing beyond "manager
viewed everyone, again," and the WebSocket would mean thousands of rows an
hour for the length of a connection.

**The honest limitation this creates, stated rather than hidden:** the log
proves no *targeted historical query* went unlogged. It does not prove no
observation occurred — a manager can watch the live feed indefinitely and
leave no targeted-query trail. Same shape of caveat as `/ingest/frame`'s
`source='real'` tag being only as trustworthy as network access to the
host: a bounded, precisely-stated claim rather than an overclaimed one.

**Scope decision: completed reads, not denied attempts.** A member's
blocked 403 is not logged here — that is an intrusion-detection question,
and F1's `login_attempts` already exists for that shape of concern. Kept as
two tables answering two different questions rather than one table
answering both badly.

**Fail-closed, and proved as a real code path, not just a described
intention.** No `try/except` around the `record_read()` call — if the
audit write fails, the request fails rather than serving data that was
never logged. Verified with `monkeypatch`: `record_read` replaced with a
function that raises, and the exception is shown to propagate all the way
out of `get_history()` uncaught (`pytest.raises`, not a status-code
assertion — `TestClient` re-raises unhandled exceptions rather than
converting them to 500, since that conversion is an ASGI server's job).

**Mutation testing, with a real instruction-precision lesson worth
recording.** The first attempt at "remove the audit call and see what
breaks" over-commented a hand-edited block and accidentally deleted the
data-fetch line alongside it (`rows = db.history(...)`), producing
`NameError` on six tests instead of the intended four scoping failures. Not
a code defect - a mutation-instruction ambiguity, caught immediately
because the failure mode (`NameError`, not an assertion) didn't match what
a missing-audit-call mutation should produce. Re-run with the mutation
applied precisely:

| Mutation | Predicted | Observed |
|---|---|---|
| Manager's own household no longer excluded from logging | 1: `test_manager_reading_their_own_household_is_not_logged` | 1, exactly that |
| Audit call removed from `get_history()` entirely | 4: the cross-household read, the unbound-node read, the audit-log-content test (which generates its row via this same endpoint), and — as a side effect — the fail-closed test (`DID NOT RAISE`, since the patched function is never called) | 4, exactly those |

Both predictions held once the mutation matched what was actually intended.
The corrected run is the one worth citing; the miscount is worth keeping in
the report as an example of verifying the verification itself, in the same
spirit as `verify_f1_manual.py` catching bugs in its own accounting during
F1.

**Knock-on fix:** `backend/scripts/verify_f1_manual.py`'s Phase A asserted
`schema_version == 3`, hardcoded. Bumping to v4 broke it the same way a
hardcoded assumption always eventually breaks; fixed to compare against
`db.SCHEMA_VERSION` instead of a literal, so the next migration cannot
repeat this specific failure.

**F2 acceptance criteria, all now satisfied:** a member reading another
household's `node_id` gets 403, never data (F2.2); a member cannot reach
manager-only endpoints (F2.4, first testable once `/audit/reads` existed); a
WebSocket subscriber receives only its own nodes' frames (F2.3); manager
reads of another household's detailed data write an audit-log entry (F2.4).

---

## Stage F3 — Frontend skeleton 🔴

**Objective:** React + TypeScript app on Vite, routing, auth flow, typed API
client generated from OpenAPI, same-origin serving through FastAPI.

**Reasoning:** establishing the generated-client pipeline before any feature UI
means no hand-written types ever enter the codebase. Same-origin serving
(FastAPI `StaticFiles`) eliminates the `allow_origins=["*"]` defect by
architecture rather than configuration, and makes session cookies work
naturally.

**Depends on:** F1, F2.

**Includes:** Vite + TS + Tailwind + shadcn/ui; React Router with role-aware
route guards; TanStack Query; `openapi-typescript` generation wired into the
build; login page; role-scoped navigation shells for both roles.

**Acceptance:** `npm run build` output is served by FastAPI at a single origin;
login works end-to-end against F1; a member and a manager see different
navigation; regenerating the client after a backend schema change produces a
type error at a deliberately-broken call site (proving the contract binding
works).

**Phase:** MVP.

---

## Stage F4 — Member energy views 🔴

**Objective:** Dashboard and My Energy — the first genuinely useful screens.

**Reasoning:** these validate the whole auth → scoping → client chain against
real data shapes, and they are the screens that matter most to the physical
deliverable. Built against provenance-tagged replay data; **real node data
swaps in with no frontend change**, which is the payoff of the F0 provenance
work.

**Depends on:** F3.

**Includes:** live PV/battery/load, SOC, net import/export, today's totals,
node status, alerts placeholder, historical series, daily totals, PV
self-consumption, counter-reset markers, and **provenance badges on every
series**.

**Backend:** `/telemetry/latest`, `/telemetry/history`, `/telemetry/daily`,
`/ws/live` — all existing, all now scoped.

**Acceptance:** a logged-in member sees only their own node's data; charts
update live over WebSocket; synthetic and real rows are visually
distinguishable; node-offline is distinguishable from zero-generation.

**Phase:** MVP.

---

## Stage F5 — Insights (research views) 🔴

**Objective:** mechanism comparison and the γ efficiency/fairness trade-off
curve, in-product.

**Reasoning:** **cheapest real feature available** — `/simulation/phases` and
`/simulation/{phase}` already exist and serve the Phase 3/4/5 sweep results as
JSON. It puts the project's actual research contribution on screen early, and
it carries no personal data, so it needs no privacy work.

**Depends on:** F3.

**Acceptance:** no-sharing vs rule-based vs optimised comparison renders; the γ
curve renders; the page degrades gracefully when a sweep CSV has not been
generated (the endpoint already returns 404 for that case).

**Phase:** MVP.

---

## Stage F6 — Manager operational views 🔴

**Objective:** Community Dashboard, Devices & Communications, Analytics.

**Reasoning:** mostly existing endpoints (`/nodes`, `/health`, `/simulation/*`),
and it proves RBAC in the second direction — that a manager sees more, through
the permitted path, with detailed member reads logged.

**Depends on:** F2, F3, F5.

**Acceptance:** fleet health and decoder statistics render; a manager viewing
an individual household's detail produces an audit-log entry; a member cannot
reach any of these routes.

**Phase:** MVP.

---

## Stage F7 — Community aggregates 🔴

**Objective:** community-level generation, consumption, exchange,
self-sufficiency, grid dependence, fairness index — visible to members.

**Reasoning:** first genuine privacy-engineering work: aggregates must be
suppressed below a small-N floor (k ≈ 3–5), because with two households
"community total minus mine" *is* the other household's data. At the current
1–2 node prototype scale this is immediate, not theoretical.

**Depends on:** F2, F4.

**Acceptance:** aggregates render for members; below the participant floor the
UI shows a suppression notice rather than a derivable total; a test asserts the
suppression triggers.

**Phase:** MVP.

---

## Stage F8 — Points ledger 🔴

**Objective:** persist the points ledger and expose the member Power Barter
page.

**Reasoning:** moves settlement from offline pandas into the live system.
`points_ledger()` currently computes in memory and stores nothing. The UI must
present three things correctly that a naive implementation gets wrong: balances
can legitimately be **negative**; the community total drifts **positive** with
transfer losses (not zero-sum); and points **do not purchase energy** —
allocation is need-based.

**Depends on:** F0 (migrations), F2.

**Acceptance:** balance and entries render; the non-zero-sum explanation is
present; relative standing shows as a band, never a named leaderboard; a test
asserts no endpoint exposes another household's raw balance to a member.

**Phase:** MVP.

---

## Stage F9 — Allocation service and Sharing page 🔴

**Objective:** run an allocation mechanism against live/replayed telemetry and
show members what they gave, received, and why.

**Reasoning:** the conceptual heart, deliberately sequenced after the ledger so
results have somewhere to land. The explanation matters as much as the number:
pro-rata allocation is only legitimate if it is legible, and this transparency
is what replaces a price signal in a non-market design. The UI must state which
regime applied — in **full coverage** a priority weight correctly has no
effect, and hiding that produces an interface that appears to ignore the user.

**Depends on:** F8.

**Note:** mechanism selection goes through the existing registry convention
(`PROJECT_STRUCTURE.md` §9) so rule-based and optimised remain swappable.

**Acceptance:** surplus/deficit, given/received, pool share and regime render
for the logged-in member; figures reconcile against `check_settled_conservation()`.

**Phase:** Phase 2.

---

## Stage F10 — Participation, neighbour opt-in, need declarations 🔴

**Objective:** member agency — participation state, **neighbour-level sharing
scope**, and elevated-need declarations.

**Reasoning:** closes Simon's outstanding Meeting 4 requirement (`MILESTONES.md`
M2, still open) and completes the member's influence over the mechanism. Need
declarations map to `rule_based_allocate()`'s `priority_weights` hook — the one
fairness lever already built into the allocation function, and the designed
substitute for bidding in a non-market system.

**Depends on:** F9.

**Security:** declarations are allocation-affecting writes — authenticated,
rate-limited, audit-logged. Neighbour scope is consent data and belongs to the
household; the manager can see the sharing topology's shape but cannot edit it.

**Acceptance:** a declaration changes allocation in a shortfall scenario and
provably does not in a full-coverage one; neighbour opt-in is mutual before any
peer visibility unlocks.

**Phase:** Phase 2.

---

## Stage F11 — Governance, audit and transparency 🔴

**Objective:** the features that make "community-governed" and
"security-by-design" demonstrable rather than asserted.

**Includes:** rule/parameter store with published change log; manager
Governance page; audit log view; **member-facing own-data access log**;
settlement records and disputes; notifications.

**Reasoning:** the own-data access log is the strongest privacy feature in the
design — it converts the manager's routine access from an invisible privilege
into an accountable one, which is the honest compensation for a deployment that
cannot technically restrict that access (`FRONTEND_ARCHITECTURE.md` §6.1).

**Depends on:** F10.

**Phase:** Phase 2.

---

## Stage F12 — Ghost-load / abnormal consumption detection 🔴

**Objective:** detect and surface unexpected standing load.

**Reasoning:** an explicit `PROJECT_STRUCTURE.md` §4.5 requirement originating
from the supervisor's heater story, and the natural home for any predictive
modelling in this project (see the ML assessment parked 2026-09-16). Surface to
the **household first**; the manager receives a flag, not the underlying trace.

**Depends on:** F4, F11.

**Phase:** Phase 2.

---

## Deferred to Future (not scheduled)

Bilateral price-based trading with matching (a mechanism change, not a UI
change); points-weighted allocation priority (a governance change with real
fairness consequences); forecasting and scheduling (§4.9/4.10); blockchain
ledger variant as a measured comparison; mobile app; multi-community
federation; network-constraint modelling.

---

## Risk register

| Risk | Mitigation |
|---|---|
| Frontend competes with M4–M8 hardware critical path | Stages are independently shippable; MVP stops at F8. htmx + Jinja retained as a lower-cost fallback framework (`FRONTEND_ARCHITECTURE.md` §10.1) |
| Backend prerequisite work (F0–F2) is larger than it looks | It is also **independently valuable** — it closes three known defects and is needed whether or not the frontend ships |
| Scope creep toward a full trading platform | The no-market decision is recorded and dated; any market feature is explicitly Future and requires changing `simulation/barter.py` |
| Privacy work deferred "until later" | Sequenced first by design (F2 before any feature UI), with acceptance criteria written as security tests |
| Demo has too few nodes for meaningful aggregates | Small-N suppression is a designed feature, not a bug — and is an honest limitations point |
