# Meeting 4 — Quick Summary

**Date:** 2026-09-08 · **Source:** `Meeting4Transcript.docx` (partial — covers 00:00–12:19 only, transcript cuts off mid-sentence) plus your own verbal summary of the rest of the meeting.

> Note on evidence: items under "From the transcript" are directly sourced and timestamped. Items under "From your summary" were reported by you in chat, not captured in the uploaded transcript segment — flagged separately so the distinction stays clear, same convention as the Meeting 3 analysis.

---

## From the transcript (00:00–12:19)

**1. Architecture: Simon pushed toward a hybrid, not pure community-wide sharing.**
You'd been treating the system as community-managed (join the community, accept its rules). Simon's pushback: a household might not want to share with the *whole* neighbourhood, just their closest neighbour(s). His suggestion — a **"neighbour agreement"** concept, opt-in at a finer grain than whole-community membership, with the community manager still sitting on top for oversight (e.g. spotting excessive draw at a house that's away). You both landed on **community manager + distributed/neighbour-level granularity as a hybrid**, not an either/or. (`00:00`–`04:02`)

**2. Gateway architecture confirmed as planned.** Laptop = central node/community manager, running its own LoRa receiver; ESP32 channels data to it. Simon explicitly steered away from Meshtastic — extra protocol overhead and cost you don't need. (`07:32`–`09:23`)

**3. Web interface over native app — fine.** You'd already chosen a browser-based interface over a dedicated Android app; Simon agreed, floated PHP/CGI as backend options (your FastAPI backend already covers the same "accessible from any browser/device" requirement). (`05:27`–`06:16`)

**4. Reporting interval reconfirmed fine.** ~6–10 minutes, no bandwidth concern. Consistent with Meeting 3's guidance. (`07:48`–`08:01`)

**5. Deliverable committed: scope + methodology document, due to Simon by end of this week.** You told him you want the scope settled before writing methodology in full. (`09:29`–`10:04`) — **already built** in this session (`docs/report/Power_Barter_Scope.pdf`, `docs/report/Power_Barter_Methodology.pdf`) — just needs sending.

---

## From your summary (not in this transcript segment)

**6. Hardware acquired.** Picked up the final LoRa module and extra ESP32-S3 boards from Simon at this meeting — this closes the "1 module pending from Simon" gap flagged in the Meeting 3 analysis. Hardware inventory is now complete for the 2-node build.

**7. New blocker: lab programmable power supplies are analogue, not laptop/ESP32-controllable.** This breaks the Route A plan from Meeting 3 (measure a real panel, replay the profile on a programmable bench supply) — the supplies actually in the lab can't be driven programmatically the way that plan assumed.

**8. Simon's two proposed fixes (both currently open, neither resolved):**
   - He'll look for **old supplies you could hack** to add programmable control — pending on his side.
   - Alternative: **build your own controllable supply from a PC power supply (ATX-style)** — a new build task, not previously in scope.

---

## What changes going forward

- **Hardware inventory: complete.** No longer blocked on Simon's module — update `docs/PROJECT_STRUCTURE.md` section 2a accordingly.
- **PV replay approach (Route A) needs a fallback.** The "check lab supply capability" task from the Meeting 3 Plan of Action (Task 6) has effectively returned a negative result — the supplies aren't usable as planned. Two live options now: wait on Simon's hackable-supply search, or build a PC-PSU-based controllable supply yourselves. Worth tracking as its own decision point rather than folding it back into Task 6.
- **Consent/sharing granularity got more specific.** The existing "opt-in participation flag" (per-household join/leave, from Meeting 3) needs to become **neighbour-level, not just community-level** — a household should be able to share with specific neighbours rather than only an all-or-nothing community join. This is a real design addition, not just a restatement.
- **Scope/methodology deliverable: ready to send**, not yet sent.
