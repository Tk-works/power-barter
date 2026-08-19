# SW-5 prior correspondence (Richard Setwaba <-> Simon Winberg, 13 July 2026)

Context: email thread between a different student (Richard Setwaba) and the
supervisor about the same project slot (SW-5 - LoRa-based PV monitoring /
Power Barter), from before tk took on the project. Shared by tk for reference.
Not addressed to tk directly - treat specifics (funding amount, current
appetite for the two-rig build) as worth confirming directly rather than
assumed to carry over automatically.

## Richard's question

Whether solar PV hardware (panel, battery, inverter/UPS) would be provided by
the department, or whether students source/build it themselves.

## Winberg's reply - key points

- **Funding exists** for hardware purchases, described as "fairly limited."
- Reiterates the brief: not tested in a real installation, lab + simulation
  only.
- His fuller preference, if pursued: a real (but not installed-in-a-home)
  setup, low-cost/easy-to-get parts - e.g. a cheap folding PV panel / power
  bank from a shop like Makro (linked a ~R500-range foldable panel + 20000mAh
  power bank as an example of the price/complexity level he has in mind).
- Floated a fun test venue: a weekend camping trip with friends (funding could
  help), or a longer-term rooftop deployment on the Menzies building (~a
  month), which would need lab officer approval for safety/security given
  current campus rules. Doesn't have to be on campus at all.
- **Inverter/UPS**: off-the-shelf, but specifically ones you can pull data
  from - current draw, charging state, etc. - hooked to a microcontroller
  (ESP32 or Raspberry Pi).
- **The concrete "wow" idea**: a *second* inverter/UPS + ESP32 + circuitry to
  emulate a neighbouring household, so the barter/credits logic runs against
  real DC power moving between two emulated homes, not just simulated numbers
  - one side earning credits for delivering power, the other spending credits
    for drawing it.
- Identifying suitable COTS (commercial off-the-shelf) parts for this is
  explicitly expected as part of the lit review / early project work.

## How this relates to tk's own scope (see docs/supervisor_meeting_notes.md)

Consistent with, and sharpens, what tk was told directly: no custom power
electronics design (no building an inverter/UPS/switch box from scratch), but
sourcing and integrating COTS units that already do the conversion, read out
over a microcontroller. This email adds the parts this project's own meeting
didn't cover: funding is available, and the fuller physical-prototype vision
is specifically a *two-node* DC-linked demo mirroring the ledger against real
power flow - see PROJECT_STRUCTURE.md's optional/stretch section, item 20.

Worth confirming directly with the supervisor: whether the funding offer and
two-rig vision apply to this specific project too, and what budget is
realistic.
