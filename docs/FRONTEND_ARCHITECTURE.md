# Power Barter — Frontend Architecture

**Purpose:** the design authority for the Power Barter web interface — roles,
features, information visibility, permissions, page structure, and the
technology decisions with their rejected alternatives. Written before any
frontend code exists, so the reasoning is recorded rather than reconstructed.

**Status:** design agreed with tk (2026-09-16). No implementation started.
Staged build plan lives in `docs/FRONTEND_ROADMAP.md`.

**Supersedes:** `PROJECT_STRUCTURE.md` section 5's frontend line ("Plotly Dash
... or React + TypeScript if a more polished app is wanted"). That framing
assumed a *research dashboard*. What is specified here is a **two-role
application** with authentication, per-user data scoping, governance views and
audit logging — a different artifact, and the reason the default is revised in
section 10.

---

## 1. Framing: what this interface is, and what it is not

Supervisor guidance sets the ceiling. Simon's scope anchor is *"metering and
IoT bartering"* (Meeting 3 `16:02`), and Chris's `15:09` question — the app
side or the energy distribution? — was answered as **information and
coordination**. So this is an interface for *seeing and coordinating* a shared
resource, not a control system and not a billing portal.

Three properties of the underlying system constrain every screen below, and
getting them wrong would make the frontend misrepresent the project:

**There is no market.** The implemented mechanism is a pooled, dynamic,
symmetric pro-rata allocation (`simulation/barter.py`, `rule_based_allocate()`),
which the module's own docstring grounds in Sousa et al. (2019) as the
*community-based/pooled* design, explicitly contrasted with bilateral P2P. The
same docstring places strategic bidding (Zhang et al. 2018, "Elecbay") out of
scope. **Confirmed with tk, 2026-09-16: Power Barter is not a market.** There
is therefore no order book, no price field, no bid/ask, and no matching engine
in this interface. The member's agency is *participation scope* and *declared
need*, not price.

**Points are a reciprocity record, not currency.** `points_ledger()` computes
`Points_i = k·(E_given − E_received)` at `k = 1 point/kWh`. Allocation does not
consult the balance — energy is allocated by *need* (pro-rata on deficit).
**Confirmed with tk: points stay a pure record.** The UI must therefore never
imply points purchase energy. Two further truths must survive into the
display: a balance can legitimately be negative (received more than given), and
the community total drifts slowly *positive* because transfer losses at
`η = 0.95` are credited to givers — the ledger is **not zero-sum**, and a
display asserting it should balance to zero would be wrong.

**Energy does not physically move between houses.** Cross-house transfer is
out of scope (Simon, `28:06`); the hardware validates measurement and
communication only. The interface must visibly separate **measured** node
telemetry from **modelled** allocation. Conflating them is the fastest way to
lose credibility in a demo.

---

## 2. Decisions locked in

| Decision | Chosen | Date | Rationale |
|---|---|---|---|
| Market mechanism | **No market** — declare need + participation | 2026-09-16 | Matches the implemented pooled mechanism and its literature grounding |
| Points semantics | **Pure reciprocity record** | 2026-09-16 | Points-weighted allocation would deprioritise households least able to give — an equity problem, and a change to `rule_based_allocate()` |
| Manager access to member data | **Routine access, audit-logged and visible to the member** | 2026-09-16 | See section 6 — a restricted-access UI would claim a boundary the deployment does not have |
| MVP data source | **Replay/simulated, provenance-tagged** | 2026-09-16 | Unblocks frontend work while hardware is unavailable; real data swaps in with no frontend change |

---

## 3. User roles

**Community Member (prosumer).** Owns one or more sensing nodes, generates,
consumes, stores, contributes surplus to and draws deficit from the community
pool. Autonomous over their own participation, their own data, and their
declared need.

**Community Manager.** Operates and administers the community: admits members,
sets mechanism parameters, finalises settlement, operates the device fleet,
responds to alerts. Explicitly **not** a utility — the manager coordinates a
shared resource on behalf of its members and is accountable to them.

A manager is also a member (they have a household). The roles are capabilities,
not mutually exclusive identities.

---

## 4. Feature inventory

Format: *what it does · who needs it · why · what it shows or controls.*

### 4.1 Authentication & account

| Feature | Detail |
|---|---|
| Login / session | Authenticates a person to a household identity · both · nothing else is safe to expose without it; the backend currently has **no auth at all** · credentials in, session cookie out |
| Role-scoped session | Binds the session to member/manager capabilities · both · RBAC is enforced server-side; the UI mirrors it so users aren't offered actions that will 403 · current role, permitted navigation |
| Household ↔ node binding | Maps a household to its physical node(s) · both · telemetry is keyed by `node_id` with no owner concept, so "my energy" is currently undefined · which nodes are mine, their status |
| Credential change, session revoke | Self-service credential hygiene · both · baseline for a system holding re-identifying consumption data · change form, active sessions, revoke |
| Consent & sharing preferences | Records what the household exposes, and to whom · member · privacy-by-design, and the substrate for neighbour-level opt-in · per-category, per-scope toggles |

### 4.2 Community & governance

| Feature | Detail |
|---|---|
| Participation state | Join/leave/suspend sharing · member requests, manager approves · Chris `43:52`: *"You either only deal with yourself or you join"* · state, effective-from |
| **Neighbour-level opt-in** | Selects *which* neighbours to share with · member · direct Meeting 4 requirement from Simon; open item in `MILESTONES.md` M2 · per-neighbour toggles |
| Membership approval | Manager admits/rejects · manager · the community is permissioned — this is the trust-domain boundary · pending queue, decision |
| Rules & parameters | `k`, `η`, γ, mechanism selection · manager · these are **governance** choices with distributional consequences, not hidden constants · values, change with effective date |
| Rule-change log | Publishes parameter changes to all members · both · a community whose rules change silently is not community-governed · who, what, when, previous value |

### 4.3 Energy monitoring (measured)

| Feature | Detail |
|---|---|
| Live own power | Real-time PV/battery/load · member · the irreducible physical deliverable (Simon `49:xx`); three independent channels, no subtraction (`21:17`) · `p_pv_w`, `p_batt_w`, `p_load_w`, both voltages |
| Battery state | SOC, charge/discharge direction · member · storage determines shareable capacity · `soc_percent`, signed battery current |
| Import/export indicator | Net drawing or supplying · member · the prosumer's core self-image · direction and magnitude |
| Historical profile | Time series, daily totals · member · behaviour change requires seeing your own pattern · charts over range, daily kWh |
| Counter-reset visibility | Surfaces reboots so history is not silently wrong · both · `FLAG_COUNTER_RESET` and `counter_reset` exist precisely for this · reset markers on the timeline |
| **Ghost-load / abnormal consumption** | Flags unexpected standing draw · member (own), manager (flag only) · explicit §4.5 requirement, from the supervisor's heater story · anomaly, time, magnitude |
| Provenance badge | Marks each reading real vs synthetic · both · without it the headline deliverable (*one real logged session*) is unprovable · `real` / `synthetic` per series |

### 4.4 Sharing, allocation & fairness

| Feature | Detail |
|---|---|
| Own surplus/deficit | Whether I am contributing or drawing this interval · member · the participation primitive in a pooled design · classification, kW |
| Allocation result | What I gave/received and why · member · pro-rata is only legitimate if legible; this is the transparency that replaces a price signal · `p2p_given_kw`, `p2p_received_kw`, my share, pool size |
| **Declare elevated need** | Sets a priority weight for a window · member · the one fairness lever built into `rule_based_allocate()` — substitutes for bidding without inventing a market · window, weight, explanation |
| Rationing explanation | States that weight applies only in shortfall · member · the code has two explicit regimes; hiding this produces a UI that appears to ignore the user during full coverage · which regime applied, and why |
| Fairness indicators | Jain's index / Gini on benefit · both (community level) · fairness is the project's central research variable and belongs in the product · value, trend, distribution |
| Mechanism comparison | No-sharing vs rule-based vs optimised(γ) · both · the project's actual contribution · sweep results |

### 4.5 Points & ledger

| Feature | Detail |
|---|---|
| Balance | Running `Σ k·(E_given − E_received)` · member · `final_points_balance()` calls this *"the number that would actually show on a household's dashboard"* · signed balance, trend |
| Ledger entries | Per-interval deltas and cause · member · reciprocity must be auditable by the person it is attributed to · timestamp, delta, energy in/out, running balance |
| Relative standing | Where I sit, unattributed · member · reciprocity is comparative; naming is not required for that · band/percentile, community mean |
| Non-zero-sum note | Explains the positive drift · both · `η = 0.95` means sharing has a real physical cost · cumulative transfer loss in points |
| Community ledger | All balances and flows · manager · operating settlement requires seeing it whole · balances, totals, conservation residual |

### 4.6 Settlement & records

| Feature | Detail |
|---|---|
| Exchange records | Settled allocations involving me · member · the "transaction" here is a *settled allocation*, ex-post and automatic — not a negotiated deal · interval, energy in/out, points effect |
| Settlement status | Provisional vs finalised · both · makes disputes tractable · state, finalisation time |
| Dispute / flag | Member raises, manager resolves · both · governance requires recourse, else the manager is unaccountable · reason, status, resolution |
| Conservation check | Energy in = out + losses · manager · `check_settled_conservation()` already exists and is the integrity proof · residual vs tolerance |

### 4.7 Notifications, devices, security

| Feature | Detail |
|---|---|
| Personal alerts | Battery low, node offline, abnormal load, shortfall · member · these are states a household can act on · type, time, severity |
| Community alerts | Shortage, surplus, mechanism change · both · shared-resource coordination needs shared awareness · scope, severity, guidance |
| My device status | Node online, last seen, link quality, loss · member · distinguishes "I'm not generating" from "my node is down" · `last_seen_utc`, RSSI/SNR, loss rate |
| Fleet status | All nodes · manager · operating the measurement layer is a manager function · per-node status, decoder stats |
| Communication quality | LoRa metrics over time · manager · §4.7 project-measured results, and genuine operational signals · RSSI, SNR, loss, latency |
| Audit log | Privileged actions, append-only · manager · least privilege is only credible if privileged access is recorded · actor, action, target, time |
| **Own-data access log** | Shows a member who accessed their data · member · operationalises the security principle; the strongest privacy feature in this design · who, when, what scope |

---

## 5. Member interface and the privacy model

The member view answers four questions in priority order: *is my system
working, what am I doing with my own energy, what am I contributing to and
receiving from the community, and is that fair to me?*

### 5.1 What a member must not see about other members

One principle, applied consistently: **a member needs the state of the *pool*,
never the state of a *person*.**

- **No other household's power, load or SOC series.** Half-hourly consumption
  is re-identifying — it reveals occupancy, sleep and work patterns, appliance
  ownership, and absence from home. A pooled pro-rata mechanism needs only
  *totals*; since the mechanism does not need per-person detail, exposing it
  cannot be justified.
- **No named counterparties on records.** In a pooled design a member does not
  trade *with* a person — they contribute to and draw from a pool. Naming a
  counterpart would invent a bilateral relationship the mechanism does not
  have, and would leak profiles by inference across repeated intervals.
- **No other household's points balance.** A negative balance means *received
  more than given* — i.e. needed help. Publishing it publishes relative
  hardship. A coarse band preserves the reciprocity signal without the stigma.
- **No other household's node identity or device status** — operational data
  that maps to a physical dwelling.
- **Narrow consented exception:** two households that have *mutually* opted in
  may see each other's sharing availability — a yes/no or coarse capacity, not
  a profile. Consent is the only thing that unlocks peer visibility, and it
  unlocks the minimum that makes the feature work.

### 5.2 Small-community aggregate suppression

Aggregates need a floor (k-anonymity style, k ≈ 3–5). With two households,
"community total minus mine" *is* the other household's data. At the current
1–2 node prototype scale this is immediate rather than theoretical, and it is
an honest limitations-section point.

---

## 6. Manager interface and access model

The manager is an **operator of a shared resource**, not a utility with a
customer database. Test applied to every field: *is this needed to operate the
community, or merely to satisfy curiosity?*

**Sees:** community totals (generation, consumption, storage, exchange,
import/export, self-sufficiency, fairness index), per-household surplus/deficit
contributions, pool state and allocation regime, settlement state and
conservation residual, all points balances, device fleet health, communication
quality, auth events, audit log, membership states and the sharing topology.

**Controls:** membership admission and suspension, mechanism and parameters,
settlement finalisation, dispute resolution, announcements, community settings.

**Cannot do, by design:** set another household's priority weight (allocation
influence stays with households — otherwise the manager picks winners);
impersonate a member; or alter/delete settled ledger entries (append-only;
corrections are compensating entries). These two exclusions are what make the
ledger trustworthy without a blockchain.

### 6.1 Why routine access, and why it is logged

The design brief asked for least privilege, and the first instinct was an
exception workflow — justified, time-boxed, logged detailed access. That was
reconsidered on deployment grounds.

`PROJECT_STRUCTURE.md` §2a places the backend on the **community manager's
laptop**. The manager therefore has physical possession of `power_barter.db`.
Anyone who can open a terminal on that machine can read every row with the
`sqlite3` CLI regardless of what the frontend permits. A restricted-access UI
would claim a boundary that **does not exist in this deployment**, and any
report claim that the manager is technically prevented from seeing household
data would be false.

**Decision:** routine manager access to member data, **with reads of another
household's detailed data written to the audit log and surfaced in that
member's own access log.** Unrestricted but fully accountable is a defensible
stance; a permissions table that the deployment contradicts is not.

### 6.2 Where privacy actually comes from here

Since UI permissions are not the control, the real controls must be named:

1. **Data minimisation at the edge, forced by LoRa.** The packet carries 40
   bytes of *cumulative interval counters*, not a high-rate load trace. Load
   disaggregation (NILM) — the reason consumption data is sensitive — generally
   needs sampling rates far above what is transmitted. At minute-to-multi-minute
   aggregated counters, appliance-level inference is substantially harder. The
   airtime constraint and the privacy requirement point the same way: **the
   transport's bandwidth limit is itself a privacy control.**
2. **Encryption on the air** (`SECURITY.md`) — a third party with an SDR cannot
   log the community's consumption. Independent of the manager question, and
   already implemented.
3. **Cadence.** The open 60 s vs 2–10 min item (`MILESTONES.md`, Chris `46:27`)
   gains a second justification beyond duty cycle and battery life: longer
   intervals produce coarser, less re-identifying data.

**Not protected:** the HTTP hop (gateway → backend, plaintext today) and the
database at rest. The report must be precise that the AES-CTR/CMAC work secures
the **LoRa hop only** — these are different legs, and "end-to-end encrypted"
would be an overclaim.

### 6.3 Ghost-load detection without general surveillance

Simon's Meeting 4 oversight example — spotting excessive draw at a house that
is away — is a real operational need *and* surveillance of an absent household.
Both are true. Implement it as: anomaly detection runs system-side on the
household's own data, notifies **the household first**, and surfaces to the
manager as a *flag* ("household 7 shows abnormal standing load") rather than as
the underlying trace. The need is met; the exposure is bounded.

### 6.4 Revising the deployment story

The laptop deployment is a development and demo expedient. The **intended**
deployment is a community-owned single-board computer (Raspberry Pi class)
running the existing FastAPI/SQLite stack unchanged, owned by the community
rather than the manager personally, with shell access disabled and full-disk
encryption. Physical possession still ultimately wins, so this raises the bar
rather than making it absolute — but "tamper with a sealed community appliance"
is a categorically different claim from "open the file on your own laptop."

Rejected alternatives: **off-site/VPS hosting** (strongest separation from the
manager, but trades one trust problem for a hosting provider, and reintroduces
the internet dependency LoRa was partly chosen to avoid); **encryption at rest
with an off-machine key** (the running process holds the key in RAM anyway;
brittle for a demo); **dual-control access** (appropriate for community
governance, clearly beyond FYP scope). **An ESP32 cannot host this backend** —
it can serve a page and even run a SQLite port, but not CPython, FastAPI,
pandas or SciPy, and a C++ reimplementation would create a *third* independent
implementation of the wire format, discarding the discipline `packet_v2.bin`
exists to enforce.

---

## 7. Role-based access matrix

Enforced **server-side**. The UI mirrors it and is never the enforcement point.

| Function / data | Member | Manager | Reason |
|---|:--:|:--:|---|
| Own energy data (live + history) | ✓ | ✓ | Theirs; manager access is logged (§6.1) |
| Other members' detailed energy data | ✗ | ✓ logged | Mechanism does not need it; deployment cannot prevent it; accountability substitutes |
| Own node/device status | ✓ | ✓ | Fault attribution; fleet operation |
| Community aggregates | ✓ | ✓ | Shared-resource awareness; subject to small-N floor |
| Per-household surplus/deficit contribution | own only | ✓ | Minimum needed to operate and audit allocation |
| Declare elevated need | ✓ own | ✗ | Member autonomy; manager setting it would be choosing winners |
| Set participation state | ✓ request | ✓ approve/suspend | Join is consensual, admission is collective |
| Neighbour-level sharing scope | ✓ own | ✗ set / ✓ topology | Consent belongs to the household; manager needs the graph's shape, not edit rights |
| Allocation result affecting self | ✓ | ✓ | Legitimacy of pro-rata depends on legibility |
| Own points balance & ledger | ✓ | ✓ | Settlement integrity |
| Others' points balances | band only | ✓ | Negative balance implies need; manager requires it for settlement |
| Raise dispute | ✓ | ✗ | Recourse is a member right |
| Resolve dispute | ✗ | ✓ | Administrative, logged |
| Manage members | ✗ | ✓ | Community boundary administration |
| Modify rules (`k`, γ, mechanism, η) | ✗ | ✓ published | Governance power must be exercised visibly |
| View rule-change history | ✓ | ✓ | Transparency distinguishes this from a utility |
| Mechanism comparison / research views | ✓ | ✓ | No personal data |
| Own security/access events | ✓ | ✓ | Accountability runs both ways |
| All security events & audit log | ✗ | ✓ | Operational security function |
| Impersonate a member | ✗ | ✗ | No legitimate purpose; destroys attribution |
| Delete/alter settled ledger entries | ✗ | ✗ | Append-only; corrections are compensating entries |

---

## 8. Page structure

Changes from a conventional dashboard layout: **"Trade/Market" is replaced by
"Sharing"** (there is no market); **device status is promoted into the member
experience** rather than being manager-only; and **Governance is a first-class
page**, because it is what makes the system community-based.

### 8.1 Community Member

| Page | Purpose · shows · actions · backend · phase |
|---|---|
| **Dashboard** | Is my system healthy, what's happening now · live PV/load/battery, SOC, net direction, today's totals, node status, points balance, alerts, community pool state · navigate, acknowledge · `/telemetry/latest`, `/ws/live`, ledger + aggregates (missing) · **MVP** |
| **My Energy** | Own measured energy in depth · time series, daily totals, PV self-consumption, reset markers, provenance badges, anomalies · range select, export own data · `/telemetry/history`, `/telemetry/daily` · **MVP** |
| **Sharing** | My participation and influence over allocation · surplus/deficit, given/received, share of pool, regime, active declarations · set participation, neighbour scope, declare need · allocation state + declarations (missing) · **MVP read-only, Phase 2 writes** |
| **Power Barter** | Reciprocity standing · balance, entries, earned/spent, relative band, non-zero-sum note · filter, export · ledger (missing) · **MVP** |
| **Records** | Auditable settled exchanges · interval energy in/out, points effect, settlement state · flag for dispute · settlement records (missing) · **Phase 2** |
| **Community** | Situational awareness and governance visibility · aggregates, self-sufficiency, grid dependence, fairness index, participants, current rules + change history, announcements · read · aggregates + governance log (missing) · **MVP aggregates, Phase 2 governance** |
| **Insights** | The project's research contribution, in-product · mechanism comparison, γ trade-off, scenarios · select mechanism/γ · `/simulation/*` — **already exists** · **MVP** |
| **Notifications** | Actionable events · alerts list · acknowledge · notifications (missing) · **MVP basic** |
| **Account & Security** | Identity, consent, transparency · profile, node binding, consents, sessions, **own-data access log** · change credentials, revoke sessions, set consents · auth + consent + access log (missing) · **MVP auth, Phase 2 access log** |

Security note for member pages: every telemetry read must be filtered to owned
nodes **server-side**. Data export is an egress point — rate-limit and log it.
Need declarations are allocation-affecting writes — authenticate, rate-limit,
audit.

### 8.2 Community Manager

| Page | Purpose · phase |
|---|---|
| **Community Dashboard** | Aggregate state, alerts, participants, system health · **MVP** |
| **Energy Management** | Generation vs demand, storage, shortage/surplus, grid interaction, trends · **MVP** |
| **Allocation & Settlement** | Pool state, regime, active declarations, finalisation, conservation residual, disputes · **Phase 2** |
| **Members** | Approve/suspend, roles, sharing topology, participation states · **Phase 2** |
| **Community Ledger** | All balances, flows, integrity checks, compensating entries · **Phase 2** |
| **Governance** | Mechanism, γ, `k`, η, effective dates, published change log · **Phase 2** |
| **Devices & Communications** | Fleet health, RSSI/SNR/loss, decoder stats · **MVP** (largely `/health` + `/nodes`) |
| **Analytics** | Mechanism comparison, fairness trends, scalability sweeps · **MVP** (`/simulation/*`) |
| **Security & Audit** | Auth events, rejected frames, privileged-access log · **Phase 2** |

---

## 9. Hybrid architecture: what is decentralised, what is coordinated

The system is **decentralised in its physical and informational topology, and
coordinated at the community layer**. The interface should communicate exactly
that, and not pretend to a decentralisation the architecture lacks.

**Household-autonomous:** energy production and consumption (each household
covers its own load from its own PV and battery first — untouched by sharing);
measurement (each node measures and accumulates independently); participation
consent, including which neighbours; need declaration; and data ownership.

**Community-coordinated:** allocation clearing (a pooled mechanism needs one
place to compute the split — note that even a blockchain design would still
require a trusted actor to compute and submit it); settlement finalisation;
rule and parameter governance; membership admission; device fleet operation.

**Shared between peers:** aggregate pool state, the rule set and its change
history, and — under mutual opt-in only — coarse neighbour availability.

**Private:** all per-household traces, SOC, points balances beyond banding,
node identity, credentials, access logs.

### 9.1 Ledger: append-only table, not a blockchain

Keep the ledger in the normal backend database as an **append-only table with
compensating entries instead of updates**, optionally with a per-entry hash
chain for cheap tamper-evidence. `docs/report/evidence/alternatives_considered.md`
§1 already concluded that blockchain here *"only relocates where the record
lives, not who decides"*, and since the allocation engine must stay off-chain,
a chain adds a second system without moving the trust boundary.

What the **frontend** must do instead is make integrity *visible*: entries are
append-only, the conservation check passes, rule changes are logged with an
author, and members can see who accessed their data. Perceived trustworthiness
here comes from transparency and auditability — both of which can be delivered
honestly — not from consensus machinery the system does not need.

What keeps this from looking like a utility portal is not styling. It is that
the member sees **the pool, the rule, their contribution, and the reasoning**,
and can see when the rules change and who changed them. A utility portal shows
you a bill; this shows you a mechanism.

---

## 10. Technology decisions

### 10.1 Framework — React + TypeScript

| Option | Assessment |
|---|---|
| **React + TypeScript** ✅ | Routing, role-scoped navigation, native WebSocket, mature ecosystem, and typed client generation from FastAPI's OpenAPI schema |
| Plotly Dash | Fastest for charts, same language as backend. **Rejected:** multi-user auth and per-user scoping are its genuine weak point — open-source Dash relies on bolted-on `flask-login`, callbacks are stateless so filtering is hand-rolled, no route-level role gating. RBAC is exactly where Dash stops being the fast path |
| Streamlit | **Rejected:** re-runs the script per interaction, no real routing, effectively no multi-user model |
| Vue 3 | Genuinely comparable, gentler curve. Rejected on ecosystem depth for OpenAPI codegen and components — a thinner choice, not a wrong one |
| Svelte/SvelteKit | Least boilerplate, smallest bundles. Rejected on ecosystem maturity and fewer resources for a solo developer under time pressure |
| Jinja + htmx | **Seriously considered.** No build step, no second codebase, trivial session auth, and RBAC enforced *structurally* — the server decides what HTML exists, so data the user shouldn't see is never serialised. Strongest security story of any option. Rejected as primary because charts and live series still need JS, and two role-specific navigations get awkward. **Retained as the fallback if schedule pressure bites** |

**Deciding argument:** FastAPI already generates an OpenAPI schema from the
Pydantic models. With TypeScript, the API client is *generated from that
schema*, so frontend types derive from the backend contract rather than being
maintained alongside it. This is the same discipline as `packet_v2.bin` — a
single source of truth making silent drift between two implementations
impossible. The principle was argued once for the C++/Python codec boundary;
applying it again at the Python/TypeScript boundary is methodologically
consistent.

**Risk, stated plainly:** React costs more time than htmx, and the critical
path is M4–M8 hardware work.

### 10.2 Remaining choices

| Concern | Chosen | Rejected, with reason |
|---|---|---|
| Build tool | **Vite** | CRA (unmaintained); Next.js (SSR not needed, adds a Node server, complicates single-process deployment) |
| Styling / components | **Tailwind + shadcn/ui** | MUI (heavy, opinionated, looks like every corporate dashboard — cuts against the non-utility-portal requirement); Ant Design (large, visually dominant); hand-rolled CSS (time cost, worse accessibility) |
| Charts | **Recharts** | Plotly.js (~3 MB bundle; report-consistency benefit doesn't justify it for simple charts); Chart.js (perf advantage irrelevant at ~500 points); uPlot (**held in reserve** for live series); D3 (time cost) |
| Auth | **Server-side sessions, HttpOnly + Secure + SameSite=Strict cookies, CSRF on mutations, Argon2id** | **JWT in `localStorage` — the common FastAPI tutorial pattern — rejected:** trivially stolen by XSS and not revocable without a blocklist that defeats the stateless rationale. JWT in cookie (still awkward to revoke, still needs CSRF). External IdP (internet dependency contradicts offline demo; adds a third party to a trust model just bounded) |
| Real-time | **Keep WebSocket, add per-subscriber filtering** | SSE — *arguably the better fit*, and `alternatives_considered.md` §9 says so. Kept WS because the change needed is **filtering, not transport**, and rewriting working tested code is the wrong use of remaining time. Revisit if the filtering rework proves substantial. Polling (wasteful); MQTT (broker unjustified) |
| Server state | **TanStack Query** | Hand-rolled `useEffect` (reinvents caching badly); Redux (boilerplate disproportionate) |
| Routing | **React Router** | TanStack Router (better types, less mature) |
| API client | **Generated from OpenAPI** (`openapi-typescript`) | Hand-written client — reintroduces the drift the generation prevents |
| Testing | **Vitest + React Testing Library; Playwright for E2E** | Jest (slower with Vite); Cypress (heavier) |
| Deployment | **Same-origin: Vite builds static assets, FastAPI serves via `StaticFiles`** | Separate frontend server — adds a process and **reintroduces CORS**. Same-origin *eliminates* the `allow_origins=["*"]` defect by architecture rather than configuration |

**Security tests, not just UI tests:** Playwright should assert that a member
session cannot reach manager routes or another household's data. A handful of
these is evidence RBAC is *enforced*, not merely designed — and fits the
existing 129/57/54/76-test culture.

### 10.3 Backend tooling this depends on

| Concern | Chosen | Rejected |
|---|---|---|
| Auth | **Plain FastAPI + `passlib[argon2]` + signed session cookies** | `fastapi-users` — opinionated schema; you would learn its model rather than the mechanism the report must explain |
| Migrations | **`PRAGMA user_version` + ordered steps** | Alembic — requires adopting SQLAlchemy, contradicting the documented raw-`sqlite3` decision. Fixes backend defect #3 |
| Provenance | **`source` column on `telemetry_raw`** (`real`/`synthetic`) | Separate tables — complicates every query for no gain. Fixes backend defect #2 |
| Config | **Pydantic Settings** | Scattered `os.environ.get()` — the current state, and the direct cause of the "forgot to disable replay" failure mode |

---

## 11. Backend gap analysis

### 11.1 Exists and usable

| Need | Endpoint | Caveat |
|---|---|---|
| Node list / last seen | `GET /nodes` | Needs household ownership |
| Live own telemetry | `GET /telemetry/latest` | **Returns all nodes — must be scoped** |
| Historical profile | `GET /telemetry/history` | Needs auth scoping |
| Daily totals | `GET /telemetry/daily` | Usable |
| Real-time push | `WS /ws/live` | **Broadcasts every node to every client — privacy defect once real users exist** |
| Device health, packet loss | `GET /health` | Usable (manager) |
| Mechanism comparison, γ curve | `GET /simulation/phases`, `/simulation/{phase}` | **Fully usable now** — the cheapest real feature available |
| Node ingest | `POST /ingest/frame` | Not frontend-facing; **currently unauthenticated** |

### 11.2 Missing entirely

Every community, sharing, ledger and identity concept has **no backend at
all**. The allocation, settlement, points and fairness logic exists only in
`simulation/` as offline functions over pandas frames; none of it is exposed
through the API, and none of it runs against live node data.

In dependency order: authentication and sessions; user/household model and
household↔node binding; role and permission model; community model (membership,
states, neighbour opt-in graph); allocation service running the mechanism
against live/replayed telemetry; priority-weight declarations; settlement
records; **points ledger persistence** (currently computed in memory, never
stored); fairness metrics endpoint; community aggregates with small-N
suppression; governance/parameter store with change log; notifications; audit
and access logs; provenance flag; ghost-load detection.

### 11.3 Security prerequisites before exposure

TLS on the HTTP hop; authentication on `/ingest/frame` so telemetry cannot be
forged by anything on the network; CORS eliminated via same-origin deployment;
**server-side row-level filtering on every telemetry read** (client-side
filtering by `node_id` is not access control); and the shared-lock fix from
backend defect #1, since the frontend adds concurrent readers to exactly the
race currently masked by single-user load.

### 11.4 Real-time requirements

Own live telemetry (WebSocket, **filtered per subscriber**); community
aggregates (WebSocket or slow poll — aggregates change slowly); alerts (push);
allocation and settlement **not** real-time — interval-based, and presenting
them as live would misrepresent an ex-post mechanism.

---

## 12. MVP / Phase 2 / Future

**MVP — demonstrates the concept end-to-end.** Login with two roles;
household↔node binding; member dashboard with live own telemetry; My Energy
with provenance badges; community aggregates; points balance and ledger;
Insights on the existing `/simulation/*` endpoints; manager dashboard, device
health and analytics; server-side RBAC and scoping. This covers every "must
demonstrate" item from Meeting 3 except the blocked PV replay.

**Phase 2 — makes it a community system rather than a monitoring system.**
Membership approval and participation states; **neighbour-level opt-in**
(closes the open M2 requirement); elevated-need declarations; allocation
explanation; settlement records and finalisation; disputes; governance page
with rule-change log; notifications; audit log and own-data access log;
ghost-load detection.

**Future.** Bilateral price-based trading with matching (requires replacing the
pooled mechanism — a mechanism change, not a UI change); points-weighted
allocation priority (a governance change with real fairness consequences);
forecasting and scheduling (§4.9/4.10, already stretch — see the ML assessment
parked 2026-09-16); blockchain ledger variant as a *measured* comparison (the
M3b idea in `alternatives_considered.md`); mobile app; multi-community
federation; network-constraint modelling.

---

## 13. Open items

| Item | Status |
|---|---|
| Neighbour-level opt-in design (data model + UI) | Required by Simon at Meeting 4; `MILESTONES.md` M2 open; designed here, not implemented |
| 60 s cadence vs 2–10 min guidance | Unresolved; now has a **privacy** justification as well as duty cycle and battery |
| `SECURITY.md` §2 threat-model scope | Says the asset is not *"a single wattage reading"* — correct for one reading, incomplete for the **accumulated profile**. Priority ordering stands; the scope statement should be widened |
| Deployment target | Laptop is a demo expedient; community appliance is the intended deployment (§6.4). Not procured |
| ML load forecasting | Assessed 2026-09-16, **parked**. Cleanest entry point is ghost-load detection (already a required feature); use aggregate forecasting for allocation, per-household only for anomalies |
| Frontend framework risk | React chosen; htmx + Jinja retained as the fallback if M4–M8 slips |
