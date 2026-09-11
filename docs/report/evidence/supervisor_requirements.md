# Evidence: Supervisor Requirements, Scope Decisions & Constraints

**Sources:** `docs/meeting3_analysis.md` (structured analysis of the 57-minute
Meeting 3 transcript), `docs/meeting4_summary.md`, `docs/supervisor_meeting_notes.md`,
`docs/sw5_prior_correspondence.md`.
**Feeds report chapters:** Introduction/Scope, Methodology, Discussion, Conclusion
(future work).

**Supervisors:** Simon (supervisor, takes precedence per the scope document),
Chris (co-supervisor).

> Timestamps in backticks are positions in the Meeting 3 recording and can be
> cited directly. Meeting 4 items are marked by evidence source, because only
> `00:00`–`12:19` of that transcript was captured — the rest was reported
> verbally and is flagged separately in `meeting4_summary.md`. That distinction
> should be preserved in the report rather than flattened.

---

## 1. The scope anchor

> **"It's kind of metering and IoT bartering type system"** — Simon, `16:02`

This is the single most important framing statement in the project. It
establishes that **the project is a metering + IoT bartering system, not a
power-transfer study.** Every subsequent scope decision follows from it.

Reinforced at Meeting 3 `15:09`, where Chris asked directly whether the focus is
*"the app side… or how you're going to distribute and barter this energy?"* —
answer: **information and coordination**, confirmed by the supervisor. This is
the justification for not gold-plating the frontend.

---

## 2. Requirements imposed — the ten that cannot be ignored

Quoted from `meeting3_analysis.md` §3:

1. The project is a **metering + IoT bartering system**, not a power-transfer
   study (Simon, `16:02`)
2. **Physical power transfer between houses is out of scope** (Simon, `28:06`) —
   thesis discussion only
3. **Assume the power-management hardware exists; simulate from that
   assumption** (Chris, `55:25`) — this is what keeps the built simulation work
   defensible
4. **Define current ranges before ordering sensors** (`17:39`)
5. **Sampling rate must be specified from the datasheet — "the main firmware
   problem"** (`19:05`)
6. **Three independent measurement points, no subtraction** (Simon, `21:17`)
7. **PV: record a real panel and replay it** — don't over-model; check the lab
   supplies before building a custom emulator (`06:13`, `08:28`)
8. **Grid/AC stays simulated** (`36:40`)
9. **Transmission interval of minutes is sufficient** — sample fast locally,
   transmit slowly (`46:27`)
10. **Write the scope boundary down and get Simon to sign it off** (`29:30`,
    `47:29`, `50:48`, `51:30`)

---

## 3. Explicit exclusions (what the examiners should not expect to see)

| Excluded | Source | Quote |
|---|---|---|
| Physical cross-house power transfer | Simon | *"A bit out of scope… over complicating things"* (`28:06`) |
| Supplementing power architecture (built) | Simon | *"Possibly beyond the scope of your project"* (`26:45`) |
| Grid / AC integration | Chris | *"Shoot complexity way over the top"* (`36:40`) |
| Detailed PV physics modelling | Chris | *"Going a little bit too far… too in depth"* (`05:51`) |
| Full efficiency-optimisation bartering | Chris | *"Completely out of scope"* |
| Physical community battery, battery swapping | Chris | Raised as future work only |

**Report framing:** these are *supervisor-directed* exclusions with citations,
not gaps. Stating them with their source converts what could look like missing
work into documented scope control.

---

## 4. Requirements that directly shaped the built system

### 4.1 Three measurement points, no subtraction (Simon, `21:17`)

> *"You want to be consistent on that"*

Directly determined the three-channel packet format (PV / battery / load as
independent measurements rather than inferring the third by difference). This
requirement pre-dates and validates the packet design — worth noting that the
format already matched, so this confirmed rather than changed the design.

### 4.2 Sensor current range must be verified before ordering (Chris, `17:39`)

> *"Can the INA226 handle the load?"*

Closed by the BOM work: at this bench scale all three measurement points draw
under 1 A, so a standard INA219 (0.1 Ω shunt, ±3.2 A) covers every channel with
margin. See the hardware evidence file.

### 4.3 Sampling rate — called out as the weakest part of the project (Chris, `19:05`)

> *"Your biggest thing is actually the firmware"*

Closed by `docs/INA219_sampling_strategy.md`, which specifies conversion time,
averaging and local sample rate from the datasheet, with a recommended
configuration register value and a verification snippet.

### 4.4 Transmission interval: minutes, not seconds (Chris, `46:27`)

> *"Once every two, three minutes, even 10"*

Re-confirmed at Meeting 4 (`07:48`–`08:01`): ~6–10 minutes, no bandwidth
concern. The packet format's original 60 s cadence therefore needs either
justification or relaxation — this directly eases LoRa duty-cycle compliance and
node power budget. **Still open** as of the firmware work.

### 4.5 Opt-in participation (Chris, `43:52`)

> *"You either only deal with yourself or you join"*

Escalated substantially at Meeting 4 — see §6.

### 4.6 Receivers must be able to accept power (Chris, `44:44`)

> *"You can't just push power to places"*

A receiver-side feasibility constraint on the allocation logic.

---

## 5. The unresolved scope disagreement (important, and honest to report)

**Chris (co-supervisor), `51:30`:** data collection + networking alone is
sufficient for Honours; power distribution/bartering is *"sort of phase two"* —
i.e. Masters work.

**This conflicts with Simon's own "metering and IoT bartering" framing** (`16:02`),
which places the bartering layer inside the project.

Recorded in `meeting3_analysis.md` as: *"**Do not act unilaterally.** Escalate to
Simon for a ruling"* — *"wrong call either way is expensive."*

**Resolution:** the scope document (`bc3ed2e`, 2026-09-07) locks in
credits-based bartering as in-scope, with **Simon as precedence supervisor**.

*Report relevance:* this is a legitimate and interesting thing to discuss — a
documented disagreement between supervisors on where the Honours/Masters boundary
sits, resolved by an explicit precedence decision. It also explains why
substantial Phase 4/5 allocation and optimisation work exists in a project whose
co-supervisor considered that layer optional.

---

## 6. Meeting 4 — architecture confirmations and new requirements

**Date:** 2026-09-08. Transcript covers `00:00`–`12:19` only; remaining items
were reported verbally and are flagged as such.

### From the transcript (directly sourced)

**Hybrid architecture — a genuine design change (`00:00`–`04:02`).**
Simon pushed back on treating the system as purely community-managed. A
household might not want to share with the whole neighbourhood, only its closest
neighbour(s). He proposed a **"neighbour agreement"** concept: opt-in at a finer
grain than whole-community membership, with the community manager still above it
for oversight (e.g. spotting excessive draw at a house that is away).

**Outcome:** community manager + neighbour-level granularity as a **hybrid**, not
an either/or. This makes the Meeting 3 opt-in flag (`43:52`) insufficient — it
must become neighbour-level, not just community-level. **This is a real design
addition and is not yet implemented** (tracked as an open item in
`MILESTONES.md` M2).

**Gateway architecture confirmed (`07:32`–`09:23`).** Laptop = central node /
community manager, running its own LoRa receiver; ESP32 channels data to it.
Simon explicitly steered **away from Meshtastic** — extra protocol overhead and
cost not needed here. This is the citation justifying raw LoRa over a mesh
protocol stack.

**Web interface over native app — approved (`05:27`–`06:16`).** The
browser-based interface was already chosen over a dedicated Android app; Simon
agreed. He floated PHP/CGI as backend options. The existing FastAPI backend
satisfies the same underlying requirement (accessible from any browser/device,
no install). *Treated as a suggestion of alternatives, not a directive.*

**Reporting interval reconfirmed (`07:48`–`08:01`).** ~6–10 minutes, no
bandwidth concern; consistent with Meeting 3.

**Deliverable committed (`09:29`–`10:04`).** Scope + methodology document due to
Simon by end of that week. Both documents exist
(`docs/report/Power_Barter_Scope.pdf`, `Power_Barter_Methodology.pdf`) —
**written but, as of 2026-09-11, not yet sent.**

### From the verbal summary (not transcript-sourced)

- **Hardware inventory completed** — final LoRa module and extra ESP32-S3 boards
  collected from Simon, closing the "1 module pending" gap from Meeting 3
- **New blocker:** the lab's programmable power supplies are **analogue**, not
  laptop/ESP32-controllable — this breaks the Meeting 3 Route A plan (record a
  real panel, replay on a programmable supply)
- **Two proposed fixes, both still open:** Simon to search for old supplies that
  could be hacked for programmable control; or build a controllable supply from
  an ATX PC power supply (a new, unscoped build task)

---

## 7. What the final demonstration must show

From `meeting3_analysis.md` §23, derived strictly from Meeting 3:

**Must demonstrate physically:**
- A working sensing node measuring PV, battery and load power and voltage
  (`49:xx` — described as *the irreducible requirement*)
- Data transmitted over LoRa to a community manager (`32:38`)
- Data collected, stored and viewable centrally (`15:09`, `45:02`)
- A PV profile recorded from a real panel and replayed in the lab (`06:13`)
  — **currently blocked**, see §6

**Can be demonstrated through simulation:** the multi-household community (only
one physical node was assumed, `16:12`); power-management/supplementing behaviour
assuming the hardware (`55:25`); grid availability and import (`32:00`);
allocation/bartering decisions and consequences (`40:56`, `55:25`).

**Can be demonstrated through software:** the community manager interface and
stored energy information; load modelling (already built, `50:25`); opt-in
participation (`43:52`).

**Explicitly NOT necessary:** physical inter-house power transfer (`28:06`,
`44:44`); AC/grid connection (`36:40`); physical community battery (`36:40`);
battery swapping (`48:xx`); a built supplementing stage (`26:45`); multiple
fully-instrumented physical households.

*This section is effectively the project's acceptance criteria and should be
reproduced in the report, since it defines what "done" means in the supervisors'
own terms.*

---

## 8. Status of supervisor-raised items

| Requirement | Source | Status as of 2026-09-11 |
|---|---|---|
| Three measurement points, no subtraction | Simon `21:17` | ✅ Packet format carries three independent channels |
| Verify sensor current range | Chris `17:39` | ✅ Closed by BOM — INA219 ±3.2 A vs <1 A actual |
| Specify sampling rate from datasheet | Chris `19:05` | ✅ `docs/INA219_sampling_strategy.md` |
| Scope boundary written and signed off | Chris `50:48` | 🟡 Written; **not yet sent to Simon** |
| Transmission interval justified or relaxed | Chris `46:27` | 🔴 Still at 60 s; not yet reconciled with the 2–10 min guidance |
| Neighbour-level opt-in granularity | Simon, M4 `00:00`–`04:02` | 🔴 Not designed or implemented |
| PV profile recorded and replayed | Chris `06:13` | 🚧 Blocked — lab supplies are analogue |
| Node → LoRa → central server working | Chris `32:38` | ✅ Demonstrated at Stage 6 (two-node link, 93 packets) |
| Sensing node measuring PV/battery/load | Simon `49:xx` | 🔴 Awaiting INA219 integration (firmware Stage 10+) |
