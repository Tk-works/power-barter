# Meeting 3 — Structured Analysis

> Source: `Meeting3.pdf` transcript (57 minutes, timestamped).
> Analysis prepared 7 September 2026.
>
> **Critical reading note:** the supervisor (Simon) left at **29:12**. Everything after
> that timestamp is the **co-supervisor (Chris) alone** — his personal recommendations,
> not jointly agreed scope decisions. This distinction is maintained throughout and it
> matters a great deal, because Chris's single strongest scope statement ("focus on data
> collection and networking; power distribution is Masters phase two") came at **51:30**,
> twenty-two minutes after Simon had disconnected. Simon has never heard it.

---

## 1. Meeting Overview

### Meeting

- **Meeting number:** 3 (per file name; not stated in transcript)
- **Date:** not stated in transcript
- **Duration:** ~57 minutes
- **Participants:**
  - **Supervisor** — referred to as "Simon" (`29:05`, `51:30`). Present 00:00–29:12.
  - **Co-supervisor** — referred to as "Chris" (`00:26`, `28:22`). Present for the whole meeting. Works on low-power embedded systems, solar-powered embedded devices, and computer vision. Currently **based in the UK**, remote, returning to SA "in a couple of months" (`53:27`).
  - **Me** (Tokelo).
- **Main purpose:** introduce the co-supervisor to the project, and work through how to represent PV without buying expensive hardware. It broadened into a wide-ranging scope conversation.

### Main topics discussed

1. How to emulate/represent PV output without buying a full PV array (`00:01`–`16:46`)
2. Whether the project is a power-management study or an IoT/metering study (`15:09`–`16:46`, and again `29:19`–`32:38`, `45:01`–`53:03`)
3. Current/voltage sensor selection — INA226 vs INA219, current range (`17:06`–`20:12`)
4. What gets measured and where — PV, battery, load (`20:12`–`21:30`)
5. MPPT, DC-DC charger, battery chemistry (`21:30`–`23:00`)
6. Power-management architecture: OR-ing vs supplementing (`23:00`–`28:21`)
7. ESP32-S3 and whether alternative MCUs are worth checking (`32:38`–`36:40`)
8. What "bartering" could actually mean — four different interpretations (`36:40`–`50:48`)
9. Fairness, consent and the social dimension of sharing stored energy (`42:23`–`44:42`)
10. Sampling rate vs network transmission rate (`18:45`, `46:20`–`46:53`)
11. Powering the ESP32 from the battery, SoC floor (`46:29`–`47:29`)
12. Scope, scope, and scope (recurring; hardest at `29:30`, `47:29`, `51:30`)

### Major outcomes

1. **Scope was explicitly confirmed by the supervisor as a metering/IoT bartering system, not a power-transfer study** (`15:38`–`16:02`). This is the single most important line in the meeting.
2. **A concrete, low-cost PV representation method was recommended:** measure a real (small) panel outdoors for a day, record the profile, replay it on a programmable power supply in the lab, add controlled noise. Full multi-dimensional PV modelling was explicitly called excessive.
3. **Supplementing power architecture (PV and battery both feeding the load) was flagged as likely out of scope** by the supervisor (`26:45`), with the co-supervisor agreeing. OR-ing was the simpler fallback discussed.
4. **The student now has enough clarity to order hardware** (`16:46`) — this was a stated purpose of the meeting and it was achieved.
5. **A firmware knowledge gap was exposed:** sampling rates had not been considered at all (`19:05`).
6. **No decision was reached on the bartering mechanism.** Four different interpretations were discussed and none was chosen.

### Overall supervisor direction

> After this meeting, what do my supervisors actually want me to do with Power Barter?

Simon wants an **IoT metering and bartering system** — instrument a small physical setup (PV → MPPT/charger → battery → load), measure power at three points, get that data over LoRa to a community manager, and build the bartering/coordination logic on top of that information. He explicitly does *not* want the project to become a power-electronics or power-transfer study, and he twice flagged that going further into physical power management ("supplementing", cross-house power routing) is over-complicating things and likely out of scope. Chris agrees with the metering-first framing but pushes it further than Simon did: in his view the data-collection and networking layer alone is a sufficient Honours project, and the actual power distribution is Masters-level phase-two work. Both agree the immediate priority is that you must be able to accurately measure, at any instant, **how much the PV generates, how much the battery holds, and how much the load draws** (`49:xx`) — everything else is built on that. Neither supervisor told you to stop simulating; Chris explicitly endorsed *simulating* the power side while assuming hardware exists (`55:25`). The unresolved question they have handed you is exactly where to draw the line, and Chris told you to settle it yourself and then run it past Simon (`51:30`).

---

## 2. Supervisor Feedback

### 🟢 Scope is a metering / IoT bartering system, not a power-transfer study

**What the supervisor said:** Chris asked directly whether the focus is "more of the app side of things where you're storing the information or is it actually how you're going to distribute and barter this energy". I answered that it's "not necessarily on the physical layer on how you distribute the power physically. It's more of the storage and the coordination of information." Simon: *"Yes, exactly. You got it right. According to what I was thinking… it's not so much power management type of study. Well, it is power management in a way, but it's not kind of focused on the power transfer aspects. It's kind of metering and IoT bartering type system."*

**What this means:** This is the clearest scope statement in the entire meeting, from the primary supervisor, confirming a boundary rather than proposing one. Metering + IoT + bartering logic is in. Physical power transfer engineering is out.

**What I need to change/do:** Nothing to change — this confirms the direction. Use this sentence verbatim as the scope anchor in the report and in the next meeting.

**Status:** Explicit decision (supervisor-confirmed)

**Transcript location:** `15:09`–`16:02`

---

### 🔴 Full multi-dimensional PV modelling is excessive for this project

**What the supervisor said:** Chris explained the IV curve, irradiance and temperature dependency, and then: *"if you wanted to have a highly realistic solar panel, then obviously you would want to try to model… a multi-dimensional sort of setup where you would have your irradiance, your temperature, your voltage. So your IV curve would then consistently be changing based on your irradiance and your temperature. But I feel like that's going a little bit too far because that's kind of too in depth for what you would kind of need."*

**What this means:** The physics-based PV modelling depth is not what earns marks here, and it costs time. This is a direct comment on complexity, and it lands squarely on the `pv_model.py` / `cloud_model.py` work already built (clear-sky irradiance model, PVWatts conversion, stochastic cloud regimes with OU processes). That work is more elaborate than what either supervisor thinks this project needs.

**What I need to change/do:** Do not extend the PV physics modelling any further. Keep what exists — it works and is tested — but stop investing in it, and be ready to justify it in one sentence as "a repeatable synthetic profile source" rather than defending it as a modelling contribution. Redirect that effort to measurement/firmware.

**Status:** Explicit recommendation (co-supervisor), unchallenged by supervisor

**Transcript location:** `03:15`–`06:02`

---

### 🔴 Recommended PV approach: record a real panel for a day, replay it on a programmable supply

**What the supervisor said:** Chris: *"you could probably take your solar panel, put it in the sun, leave it out for a day or a couple of days. And then you measure the voltage and the constant amounts of power that you produce from that. And then you could try to emulate that with power supply. So you kind of pretend like that day happens again on repeat."* And on keeping it cheap: *"if you want to keep it simple, you're short on time, you can probably just do it for one day and just say okay, we're going to use this as the sort of one day example… And then you just add some variability to it, some noise or whatever, controlled noise."* Simon added that lab power supplies (white lab) may be programmable, and that cheap programmable supplies exist online.

**What this means:** This is a materially different approach from a custom analogue PV emulator circuit. It is: buy/borrow one small panel → instrument it with the same INA sensor you're already buying → log a real day → replay it via a programmable bench supply. Much less build effort, and the resulting profile is real rather than modelled.

**What I need to change/do:**
1. Check what the lab power supplies actually are (white lab has new ones, Sasol lab has old ones — `08:28`) and whether they support programmed voltage/current sequences over time.
2. Price a small/foldable panel (Simon mentioned one at Makro, "not particularly pricey" — `13:27`).
3. **Re-evaluate the custom 6V MOSFET PV emulator circuit** (`hardware/pv_emulator/`) against this recommendation. Neither supervisor recommended building a custom emulator circuit in this meeting. If a lab supply can be programmed, the custom circuit is redundant effort.

**Status:** Explicit recommendation (co-supervisor), supported by supervisor

**Transcript location:** `06:13`–`10:06`, `08:28`, `13:27`

---

### 🟡 A smaller panel can be profiled and scaled up by area

**What the supervisor said:** Chris: *"you could maybe get a smaller solar panel and then try to scale it up so you can profile it based on the smaller… panel. And then you just scale up based on the area and you can get a rough estimate."* Simon: *"Yeah, that's fine."*

**What this means:** You don't need a household-scale array to produce a household-scale profile. Buy small, scale mathematically.

**What I need to change/do:** Factor this into the panel purchase — buy the cheapest panel that gives a clean measurable signal, not the largest you can afford.

**Status:** Suggestion (co-supervisor), acknowledged by supervisor

**Transcript location:** `14:01`–`14:23`

---

### 🔴 Verify the INA226 can handle your actual current range

**What the supervisor said:** Chris: *"Can the INA226 handle the load? Just kind of looking at…"* — he flagged that he works at sub-1A levels while I am "obviously doing… the higher side of things because you actually want to provide power to the houses." Discussion followed about the 1 A vs 10 A breakout variants (R150 for the 1 A version).

**What this means:** Sensor selection is not settled and cannot be settled by price alone. The shunt rating on the breakout board determines your measurable current range, and getting this wrong means either saturating the sensor or losing resolution.

**What I need to change/do:** Define the actual expected current range at each of the three measurement points (PV, battery, load) *first*, then select the sensor/shunt to match, with a documented safety margin. Do not order until this is written down.

**Status:** Explicit requirement (co-supervisor question revealing missing work)

**Transcript location:** `17:12`–`18:45`

---

### 🔴 Sampling rate has not been considered at all — and it is the main firmware problem

**What the supervisor said:** Chris: *"Your biggest thing is actually the firmware and setting those up. Have you looked into, like, the different sampling rates and what's actually going on there from the firmware side?"* My answer: *"No, not the sampling. Hadn't actually went into the sampling… I've been quite focused on the networking and accessing information with LoRa and building an information pipeline to the community manager."* He returned to it later: *"You're gonna have to just keep track of your sampling rate because that's gonna be the other thing."*

**What this means:** A named gap in my own work, admitted in the meeting. The co-supervisor considers the firmware/sampling side the hardest part, and it is the part I have done least on. The INA226 has configurable conversion time and averaging; those settings determine whether the energy accumulation is accurate or garbage.

**What I need to change/do:** Read the INA226 datasheet properly — conversion time, averaging modes, achievable sample rate — and decide and document a local sampling strategy. This is now a top-priority task.

**Status:** Explicit requirement / identified gap

**Transcript location:** `18:45`–`19:42`, `19:47`–`20:12`

---

### 🟠 Measure all three points; don't infer the third by subtraction

**What the supervisor said:** I raised the idea of measuring only PV and battery and subtracting to get load. Simon: *"you want to be consistent on that because when the battery is like, fully charged, then there's probably not much power being drawn."*

**What this means:** Simon is warning that inference-by-subtraction breaks down in exactly the operating conditions you care about, and that consistency of measurement matters more than the cost saved on one sensor.

**What I need to change/do:** Keep three independent measurement points (PV, battery, load). This also happens to match the three-channel packet format already built.

**Status:** Recommendation (supervisor), effectively a correction of my cost-saving idea

**Transcript location:** `20:40`–`21:30`

---

### 🟠 You need a DC-DC charger between MPPT and battery

**What the supervisor said:** Chris: *"your output from your MPPT isn't going to go straight into your battery necessarily… you normally have a DC to DC sort of charger there to actually get the voltage to the right voltage for your battery charge. So technically, that's the whole issue with what you've got going on."*

**What this means:** There is a power-conversion stage I had not explicitly accounted for. My response — that combined MPPT + charger units exist — was accepted by Simon ("use it for two purposes", `22:32`).

**What I need to change/do:** Specify a combined MPPT/charge-controller unit sized for the panel and the lead-acid battery, and confirm its output voltage matches the battery.

**Status:** Correction, resolved in-meeting by the combined-unit approach

**Transcript location:** `21:30`–`22:37`

---

### 🟢 Lead-acid battery accepted

**What the supervisor said:** I proposed lead acid because it's "easier to characterize… when you're calculating the state of charge". Simon: *"Okay."* Chris: *"Okay, that makes sense."*

**What this means:** Mild acceptance, not enthusiastic endorsement. No one challenged it, and no one specified capacity or voltage.

**What I need to change/do:** Nothing to change, but capacity/voltage remain undecided and must be sized against the load and the panel.

**Status:** Positive confirmation (weak)

**Transcript location:** `22:37`–`23:01`

---

### 🔴 Supplementing architecture is probably out of scope; OR-ing is the simpler path

**What the supervisor said:** Chris laid out the distinction: OR-ing (source switching — either PV or battery powers the load) vs supplementing (PV powers the load and the battery tops up the shortfall). He noted supplementing "requires more specialized hardware." I chose OR-ing. He then pointed out OR-ing's real cost: *"if you're drawing power exclusively from your battery, then any power that your solar panel's technically producing, you can't [use]… you're having a loss on your solar panel there."* I agreed supplementing would be ideal. **Simon: *"But that's possibly beyond the scope of your project."*** Chris agreed: *"Yeah, yeah, yeah. So just look at the scope of what's going on… If that gets too complicated, that adds a whole avenue to your project."*

**What this means:** Both supervisors flagged supplementing as a scope risk. OR-ing is the fallback, and it is acknowledged to be lossy. This is a genuine engineering trade-off that must be stated in the thesis rather than hidden.

**What I need to change/do:** Decide OR-ing vs supplementing explicitly, document the reasoning, and state the wasted-PV consequence of OR-ing openly. Chris's later advice (`55:25`) offers a third option: assume supplementing hardware exists, don't build it, and simulate from that assumption.

**Status:** Supervisor scope warning — **undecided**, needs a documented decision from me

**Transcript location:** `23:46`–`26:50`

---

### 🔴 Cross-house power routing is "over-complicating things"

**What the supervisor said:** Chris floated a basic sharing idea — if one house's load is high and it's pulling from battery while a neighbour's load is low, push that neighbour's PV power across. **Simon: *"I still think it could be a bit out of scope, but that's worth mentioning in your thesis… But I think that's kind of over complicating things."***

**What this means:** The primary supervisor considers **physically routing power between houses** to be out of scope, but considers it worth discussing in the thesis. Note the distinction carefully: he is talking about physical power transfer, not about the bartering logic itself, which he had already endorsed at `16:02`.

**What I need to change/do:** Keep physical inter-house power transfer out of the build. Keep it in the thesis as discussion/future work. The simulated allocation layer already built is unaffected by this — it is exactly the "mention it in the thesis" version.

**Status:** Explicit scope warning (supervisor)

**Transcript location:** `27:xx`–`28:21`

---

### 🟠 Take one hour, no more, to check whether a better-integrated MCU exists

**What the supervisor said:** Chris: *"you might want to just take a look at other embedded chips… you'd be surprised if you just take a look and see if maybe there's already a sort of low cost programmable embedded device that has sort of sensors already built into them like your Coulomb counter. It might make things easier but **I wouldn't spend long on that. So just take a quick squish for like 30 minutes to an hour.** Check that something doesn't exist. Otherwise stick to using the INA226… with the ESP32. That's a pretty solid, solid way to go."*

**What this means:** Time-boxed investigation with an explicit default. The ESP32 + INA226 combination is pre-approved as "solid"; the search is a due-diligence formality, not a redesign.

**What I need to change/do:** Spend a maximum of one hour checking for an MCU with integrated coulomb counting. Write down what you checked and the conclusion. Then stop.

**Status:** Recommendation with explicit time limit; default direction positively confirmed

**Transcript location:** `33:51`–`36:40`

---

### 🟢 ESP32-S3 + INA226 + LoRa + central server is "a solid honours project"

**What the supervisor said:** Chris: *"the communication side is kind of you set up your nodes, you have a central server, you collect information, you're sending that to that central server. It's interesting. It's a solid honours project. It's going to require a fair bit of dealing with firmware tinkering."* And later: *"that's a pretty solid, solid way to go."*

**What this means:** The architecture I have been building — nodes, LoRa, gateway, central server, database — is explicitly endorsed as sufficient and appropriate. This directly validates the packet format, firmware and backend work already done.

**What I need to change/do:** Nothing. Keep going. Quote this when defending scope.

**Status:** Positive confirmation

**Transcript location:** `32:38`–`33:10`, `36:00`

---

### 🔴 Grid/AC integration would "shoot complexity way over the top"

**What the supervisor said:** Chris: *"if you have external power coming from Eskom, okay, that adds a completely different dynamic. Now you've got AC to deal with. So if you throw that out the window, that's going to now shoot complexity even way over the top."* Earlier I had said of my DC-bus-plus-grid idea: *"I realize, oh, that might actually be so complicated. So if I were to actually make it a full on system like that, maybe just if I simulate it, not actually build it."*

**What this means:** Physical grid/AC integration is firmly out. Simulating grid availability is fine and was my own proposal, unchallenged.

**What I need to change/do:** Keep grid interaction simulation-only. This matches the existing simulation design and the previous meeting's safety-based exclusion.

**Status:** Explicit warning (co-supervisor); consistent with Meeting 2's AC exclusion

**Transcript location:** `32:00`–`32:38`, `36:40`

---

### 🔴 Transmission interval: minutes, not seconds

**What the supervisor said:** I raised a concern that the power-monitoring loop needs to be faster than the community-manager decision loop, and that LoRa may be too slow. Chris: *"someone's battery isn't gonna go to zero in two seconds. You don't need communication to flow that quickly using LoRa. **You only need this information once every two, three minutes, once even 10 minutes.** I don't know to what resolution you would like it."*

**What this means:** This resolves my own stated worry and gives an explicit guideline. It also implicitly confirms the local-vs-network rate split: sample fast locally, transmit slowly. My current design (60 s) is *faster* than what he considers necessary, which is comfortable rather than problematic — and slowing it further would ease the LoRa duty-cycle constraint already documented.

**What I need to change/do:** Justify the chosen transmission interval explicitly against this guidance (60 s is defensible; 2–10 min is what he suggested). Document the local sample rate separately.

**Status:** Recommendation (co-supervisor), directly answering my question

**Transcript location:** `45:42`–`46:53`

---

### 🟢 Powering the ESP32 from the battery with a 20% SoC floor "makes sense"

**What the supervisor said:** I explained the ESP32 is powered locally from the battery, with a floor at ~20% SoC so base functionality survives. Chris: *"Yeah, no, no, that makes sense. That does make sense."*

**What this means:** Design detail accepted without objection.

**Status:** Positive confirmation

**Transcript location:** `46:53`–`47:29`

---

### 🔴 "Think long and hard about the scoping" — repeated three times

**What the supervisor said:** At `29:30`: *"based on what I've read on the project, the scoping could become a bit of an issue… you can make it very complex and meet a lot of technical issues, or you can kind of keep it more constrained."* At `47:29`: *"you need to think long and hard about the scoping on exactly what you want to put in and what you don't want to put in. Because technically this can get really complex."* At `50:48`: *"you've got to try to figure out where the sweet spot is in terms of what you can handle for this honours project and try not to over scope."*

**What this means:** The co-supervisor raised scope risk three separate times in one meeting. That is not a passing remark; it is the dominant theme of his contribution. I also conceded the point myself: *"that's really been an issue for some time, I won't lie."*

**What I need to change/do:** Produce a written, explicit scope boundary document — in/out/simulated/future — and get Simon to sign off on it. This is the highest-priority deliverable coming out of this meeting.

**Status:** Explicit requirement (repeated)

**Transcript location:** `29:30`, `47:29`, `50:48`

---

### 🟠 Co-supervisor's personal recommendation: data collection + networking is enough; power distribution is Masters work

**What the supervisor said:** (Chris alone, 22 minutes after Simon left.) *"I'm more inclined with — if I were you, I'd focus more on the data collection and networking side. If you're really interested in the power side, that would be sort of phase two on a larger project. So deal with the data collection, actually having that information. Phase two would be taking that and say okay now how do we use that to actually now distribute this power… That would be if you did like a Masters."* He also warned: *"run your scope through with him [Simon]. And then also try to make sure because sometimes he'll push it… sometimes he just adds in [things]. Try to keep it as focused as you possibly can."*

**What this means:** This is the strongest scope-narrowing statement in the meeting — and it is **one co-supervisor's opinion, delivered when the primary supervisor was not present**, with an explicit acknowledgement that Simon may disagree ("sometimes he'll push it"). It is *not* an agreed decision. Taken literally it would cut the entire allocation/bartering layer — which contradicts Simon's own `16:02` framing of "IoT **bartering** type system".

**What I need to change/do:** Do **not** unilaterally act on this by deleting the bartering work. Instead, write the scope boundary, and put the disagreement to Simon explicitly at the next meeting: *"Chris suggests the networking layer alone is sufficient and the bartering belongs in a Masters. You described the project as a metering and IoT bartering system. Which do you want?"* This is the single most important question to resolve.

**Status:** Recommendation (co-supervisor only) — **conflicts with supervisor's `16:02` framing; unresolved**

**Transcript location:** `51:30`–`53:03`

---

### 🟡 You can assume power-management hardware exists and simulate from there

**What the supervisor said:** Chris: *"even if you don't set up the actual power side of things and you focus just on the communications, if the hardware exists, you can say in your scope this hardware does exist. So a bartering algorithm, if you assume that this hardware would be used… you can look at the hardware and say we're not setting this up, but technically this hardware is here for the supplementing setup and then you can simulate from that point instead of actually having to buy anything."* Earlier, same idea: *"you'd be sort of modeling it more in maths and in simulation."*

**What this means:** This is the reconciling move, and it is the most useful sentence in the second half of the meeting. It legitimises exactly what the project already does: build the real measurement/networking layer, assume the power-electronics layer, and simulate the allocation on top. It means the existing simulation work is defensible — provided the hardware assumption is stated explicitly rather than glossed over.

**What I need to change/do:** State the hardware assumption explicitly in the scope document and the thesis: *"a supplementing power-management stage is assumed to exist; a candidate device class is identified; it is not built."* Then cite a real part family as evidence the assumption is realistic.

**Status:** Suggestion (co-supervisor) — recommended by me as the scope-reconciling position

**Transcript location:** `39:xx`–`40:56`, `55:25`–`57:06`

---

### 🟠 Verify that battery "supplementing" hardware exists at household power levels

**What the supervisor said:** Chris, on the supplementing architecture: *"I know it happens in embedded. Don't know what happens for houses. I feel like it should and it would make sense that it would but **there's no guarantee. So just check that yourself.**"* He referenced the TI **BQ25xxx** family (which I raised, having used power-path management before) and said: *"you need to just check if there's an alternative for the high power."*

**What this means:** A concrete, bounded research task with a named starting point. It underpins the "assume the hardware exists" position above — that assumption is only defensible if you can name a real device class.

**What I need to change/do:** Find and document at least one real power-path/supplementing device or reference design rated for the voltage/current you'd need. One page, with part numbers.

**Status:** Explicit instruction to investigate

**Transcript location:** `54:15`–`55:15`

---

### 🟡 Opt-in consent is a viable answer to the fairness/social problem

**What the supervisor said:** Chris raised that a household could be unknowingly powering neighbours: *"you have these certain individuals that don't even know that they're now actually powering other houses. And from a social perspective, some people might not be happy with that."* His proposed answer: *"from the application's perspective you could turn around and say you have a choice. You either only deal with yourself or you join the larger network. And if you join the larger network… the automated structure will take control and distribute the power accordingly."*

**What this means:** Fairness came up as a **consent and ownership** question, not a mathematical one. Note carefully: **no fairness metric, index, or optimisation was discussed by either supervisor at any point in this meeting.** The existing Jain's-index / Gini / gamma trade-off work was neither validated nor criticised — it simply never came up.

**What I need to change/do:** Add an opt-in/participation flag to the system model (a household either participates or does not). This is cheap to implement and directly answers a supervisor-raised concern. Keep the fairness-metric work, but be aware it is not something either supervisor has yet asked for or seen.

**Status:** Suggestion (co-supervisor)

**Transcript location:** `42:23`–`44:42`

---

### 🟡 "You can't just push power to places" — receiving households must be able to accept it

**What the supervisor said:** Chris: *"Also because you can't just push power to places, that's not quite how it works. Their house has to be in a situation where they can actually [accept] the power."*

**What this means:** A physical constraint on any allocation logic: a household can only receive if its own state permits it (battery not full, load present, converter available). An allocation algorithm that ignores receiver-side feasibility is physically wrong.

**What I need to change/do:** Check that the allocation model constrains received energy by receiver-side capacity, not just by a share of the available pool. (The existing model does cap received energy at each household's own deficit — this is worth confirming and stating explicitly as the receiver-feasibility constraint.)

**Status:** Correction / design constraint

**Transcript location:** `44:42`–`45:01`

---

### 🟡 Household load modelling is optional extra depth

**What the supervisor said:** Chris: *"Depending on where you take the project, you could start modeling the family's load requirements."* I replied: *"I actually did that."* He: *"Yeah. So that would now add into it. So the system would know more to deal with when it gets to the power distribution side."*

**What this means:** Load modelling was raised as an optional enhancement, and it's already done. No further requirement was placed on it.

**Status:** Positive acknowledgement of existing work

**Transcript location:** `50:25`–`50:48`

---

### 🟢 Ordering hardware can now proceed

**What the supervisor said:** Me: *"I can actually order things now because I didn't want to order stuff before we actually have a conversation… this irons it out."* Simon: *"Okay, good. But you definitely need some sensory components."*

**Status:** Positive confirmation / green light (subject to defining ranges first — see the INA226 item)

**Transcript location:** `16:46`–`17:12`

---

## 3. Design-Changing Feedback

| Supervisor feedback | Current design affected | What should change | Why it matters | Priority |
|---|---|---|---|---|
| Full irradiance/temperature/IV modelling is "too in depth" (`05:51`) | `pv_model.py`, `cloud_model.py` — clear-sky + stochastic cloud model | Stop extending. Reframe as a synthetic profile source, not a modelling contribution | Effort is going into a component neither supervisor values at that depth | 🔴 |
| Record a real panel and replay it on a programmable supply (`06:13`) | `hardware/pv_emulator/` custom MOSFET emulator circuit | Check lab programmable supplies first; the custom circuit may be unnecessary | Avoids building analogue hardware nobody asked for | 🔴 |
| "Can the INA226 handle the load?" (`17:39`) | Sensor selection, packet field scaling (centiamp resolution) | Define current ranges per measurement point, then pick shunt/sensor | Wrong range = saturated or low-resolution data; also affects packet scaling | 🔴 |
| Sampling rate never considered (`19:05`) | Firmware `main.cpp` acquisition loop | Specify conversion time, averaging, local sample rate from the datasheet | Determines whether accumulated energy is accurate | 🔴 |
| Measure all three points, don't subtract (`21:17`) | Three-channel packet format | Keep three sensors — already matches the packet design | Confirms an existing decision; prevents a false cost saving | 🟠 |
| Supplementing likely out of scope (`26:45`) | Physical power architecture (unbuilt) | Choose OR-ing, or assume-and-simulate. Document the wasted-PV consequence | Determines whether power electronics enter the build at all | 🔴 |
| Cross-house power routing "over-complicating" (`28:06`) | Any physical inter-house transfer | Keep physical transfer out; thesis discussion only | Primary supervisor's explicit scope line | 🔴 |
| Transmission every 2–10 min is sufficient (`46:27`) | 60 s TX cadence in packet format | Justify 60 s, or relax it — eases LoRa duty cycle | Directly affects airtime/duty-cycle compliance and node power budget | 🟠 |
| Opt-in / consent choice (`43:52`) | Community model — no participation flag exists | Add a per-household participate/don't-participate flag | Answers a supervisor-raised fairness concern cheaply | 🟡 |
| Receivers must be able to accept power (`44:44`) | Allocation logic | Confirm and state the receiver-side feasibility constraint | Physical realism of the allocation | 🟡 |
| "Assume the hardware exists and simulate from there" (`55:25`) | Whole scope framing | Adopt explicitly as the project's stated position | Reconciles the built simulation work with the hardware-light scope | 🔴 |
| Chris: networking alone is enough; distribution = Masters (`51:30`) | Entire Phase 4/5 allocation and optimisation layer | **Do not act unilaterally.** Escalate to Simon for a ruling | Conflicts with Simon's own "IoT bartering" framing; wrong call either way is expensive | 🔴 |

### The 5–10 design decisions I absolutely cannot ignore

1. **The project is a metering + IoT bartering system, not a power-transfer study** (Simon, `16:02`). This is the scope anchor.
2. **Physical power transfer between houses is out of scope** (Simon, `28:06`) — thesis discussion only.
3. **Assume the power-management hardware exists; simulate from that assumption** (Chris, `55:25`). This is how the built simulation work stays defensible.
4. **Define current ranges before ordering sensors** (`17:39`).
5. **Sampling rate must be specified from the datasheet — it is the main firmware problem** (`19:05`).
6. **Three independent measurement points, no subtraction** (Simon, `21:17`).
7. **PV: record a real panel, replay it — don't over-model, and check the lab supplies before building a custom emulator** (`06:13`, `08:28`).
8. **Grid/AC stays simulated** (`36:40`).
9. **Transmission interval of minutes is sufficient; sample fast locally, transmit slowly** (`46:27`).
10. **Write the scope boundary down and get Simon to sign it off** (`29:30`, `47:29`, `50:48`, `51:30`).

---

## 4. Project Scope

### What appears to be IN scope

- Physical sensing node: PV, battery and load measurement (three points) — `20:40`–`21:30`
- ESP32-S3 firmware, including a properly specified sampling strategy — `18:45`, `33:51`
- LoRa communication from node to a central community manager — `32:38`
- Central server, data collection and storage — `32:38`, `45:02`
- Bartering / coordination logic built on the collected information — Simon, `16:02` (**but see the Chris conflict**)
- A real panel measured outdoors to produce a replay profile — `06:13`
- Lab replay of that profile via a programmable power supply — `07:08`
- Battery (lead-acid), MPPT + DC-DC charger — `21:30`–`23:00`

### What appears to be OUT of scope

- Physical power transfer between houses — Simon, `28:06`
- AC / Eskom / grid integration — `36:40`, and Meeting 2's safety exclusion
- Highly detailed multi-dimensional PV modelling — `05:51`
- Setting up cross-house physical power routing infrastructure — "way too intense for your honours project", `44:44`
- Full efficiency-optimisation across MPPT + battery + load — "completely out of scope", `36:40`–`40:56`
- Supplementing power architecture as a *build* — Simon, `26:45` (as an *assumption*, it's fine)

### What could be simplified

- PV representation: one measured day, replayed with controlled noise, rather than a physics model — `09:08`
- Panel size: small panel, scaled up by area — `14:01`
- Power architecture: OR-ing instead of supplementing — `25:20`
- MPPT: cheap combined MPPT/charger unit, not a Victron — `15:03`
- Transmission rate: minutes rather than seconds — `46:27`

### What could be simulated instead of physically implemented

- The supplementing power-management stage — assume the hardware, simulate the behaviour (`55:25`)
- Grid availability / import (my own proposal at `32:00`, unchallenged)
- Inter-house power distribution and its efficiencies (`39:xx`–`40:56`)
- Multiple households (only one physical node was discussed — `16:12`, "only have one node and then you just take performance for one node")

### What could be left for future work / Phase 2 / Masters

- Physical power distribution between households — Chris, `51:30`
- Community battery — `36:40`
- Physical battery swapping — `48:xx`
- Full efficiency-optimisation bartering — `40:56`
- Monetary/payment dimension of trading — raised only as a complication at `48:xx`

### What is currently causing scope creep

Honestly assessed against the transcript:

- **The custom PV emulator circuit.** Neither supervisor asked for it. The recommended path (`06:13`) is measure-and-replay on an existing programmable supply.
- **The depth of the PV/cloud physics modelling.** Explicitly called "too in depth" (`05:51`).
- **The DC-bus-plus-grid interface idea.** I raised it myself and immediately recognised it as too complicated (`32:00`).
- **Ambition around physical power management.** I admitted I was "leaning on the power management side" and had been told to focus on IoT (`30:18`).
- **Breadth generally.** Three separate scope warnings from the co-supervisor in one meeting.

### Recommended Project Boundary

> **The Power Barter Honours project will physically implement** a single instrumented node — PV input (a real panel, profiled outdoors and replayed in the lab via a programmable power supply), MPPT/charge controller, lead-acid battery and load, with three-point current/voltage sensing on an ESP32-S3 — **plus the LoRa communication path to a central community manager with data collection, storage and an API.**
>
> **The following will be simulated or abstracted:** the multi-household community (only one node is built physically), the power-management/supplementing stage (assumed to exist as identifiable hardware, not built), grid availability and import, and the bartering/allocation logic operating over the collected data.
>
> **The following is future work:** physical power transfer between households, a community battery, physical battery swapping, full MPPT/battery/load efficiency optimisation, and any monetary settlement layer.

**Is this agreed?** **No — this is my interpretation.** Its individual components are each supported by the transcript, and the "assume the hardware, simulate from there" framing is Chris's own (`55:25`). But the boundary as a whole was never stated or agreed in the meeting, and there is an unresolved disagreement inside it: **Simon** described the project as a metering and IoT bartering system (`16:02`), while **Chris** — after Simon left — suggested the bartering belongs in a Masters (`51:30`). **This boundary must be put to Simon for explicit sign-off before development continues.**

---

## 5. Power Barter System Architecture

Reconstructed strictly from what the meeting supports:

```
HOUSEHOLD / NODE  (one built physically; others simulated)
  PV            - real panel, profiled outdoors; replayed in lab via programmable PSU
  MPPT + DC-DC charger  - combined unit
  Battery       - lead acid; also powers the ESP32 (floor ~20% SoC)
  Load          - not specified in the meeting
  Sensors       - INA226/INA219 class, three points: PV, battery, load
  MCU           - ESP32-S3, powered from the battery
  Comms         - LoRa
        |
        v
NETWORK  - LoRa, node -> community manager, update interval 2-10 min (Chris) / 60 s (current design)
        |
        v
COMMUNITY MANAGER / CENTRAL SYSTEM
  data collection      - explicitly discussed, "step one" (45:02)
  database             - "storing the information" (15:09)
  energy information   - PV output, battery state, load draw per household (49:xx)
  coordination         - discussed
  bartering logic      - Simon: in scope (16:02); Chris: Masters (51:30)  <-- CONFLICT
  allocation decisions - constrained by receiver feasibility (44:44)
```

| Subsystem | What was discussed | Required? | Physical / Software / Simulation | Decision |
|---|---|---|---|---|
| PV panel | Small real panel, profiled outdoors, scaled by area | Yes | Physical (profiling) | ✅ Agreed approach |
| PV replay | Programmable power supply replaying the recorded day + noise | Yes | Physical | 🟦 Recommended; supply availability unverified |
| Custom PV emulator circuit | **Not discussed in this meeting** | No | — | ❓ Not supported by this meeting |
| MPPT | Cheap combined MPPT/charger; Victron "excessive" | Yes | Physical | 🟦 Recommended |
| DC-DC charger | Needed between MPPT and battery | Yes | Physical | 🟦 Recommended (combined unit accepted) |
| Battery | Lead acid, easier SoC characterisation | Yes | Physical | ✅ Accepted (capacity/voltage undecided) |
| Load | Mentioned as a measurement point only | Yes | Physical | ❓ Nature of load undefined |
| Current/voltage sensing | INA226 vs INA219; range must be verified | Yes | Physical | ❓ Part undecided pending range analysis |
| ESP32-S3 | Student has experience; endorsed as solid | Yes | Physical | ✅ Confirmed |
| Alternative MCUs | Worth a 30–60 min check, no more | No | — | 🟦 Time-boxed investigation |
| Sampling strategy | Named as the biggest firmware issue; not yet done | Yes | Firmware | ❓ Undecided — must be specified |
| LoRa | Node → community manager; minutes-scale updates fine | Yes | Physical + firmware | ✅ Confirmed |
| Central server / DB | Collect and store; "step one" | Yes | Software | ✅ Confirmed |
| Power management (OR-ing) | Simpler option; wastes PV when on battery | ? | Physical or assumed | ❓ Undecided |
| Power management (supplementing) | Better, needs special hardware, "beyond scope" | No | Assumed + simulated | 🚫 Not to be built |
| Multi-household physical network | "Way too intense for an honours project" | No | Simulation | 🚫 Out of scope |
| Bartering algorithm | Four interpretations, none chosen | ? | Software/simulation | ❓ **Conflict between supervisors** |
| Grid / AC | Complexity "way over the top" | No | Simulation | 🚫 Physical build excluded |
| Opt-in participation | Suggested as the consent mechanism | ? | Software | 🟦 Suggestion |

### Unresolved architectural decisions

1. Is the bartering/allocation layer in the Honours scope, or is it Masters work? (**Simon vs Chris conflict**)
2. OR-ing vs supplementing vs assume-and-simulate.
3. Which INA part, at what current range, per measurement point.
4. Local sampling rate and averaging configuration.
5. Battery capacity and voltage; nature and size of the load.
6. Whether the custom PV emulator circuit survives at all.
7. How many nodes physically exist (one was assumed at `16:12`; Meeting 2 mentioned up to three).

---

## 6. Hardware Requirements

### Power measurement

| Item | Status |
|---|---|
| INA226 as the primary candidate | **Recommended** — "stick to using the INA226… with the ESP32. That's a pretty solid way to go" (`36:00`) |
| INA219 as a cheaper/faster-to-source alternative | **Undecided** — my proposal; noted as less accurate (`17:12`) |
| Whether the chosen part handles the actual load current | **Investigate** — explicitly questioned (`17:39`) |
| 1 A vs 10 A breakout variant | **Undecided** — 1 A ≈ R150; I was looking at the 10 A version (`18:28`) |
| Three measurement points (PV, battery, load) | **Confirmed** — don't infer by subtraction (`21:17`) |
| Coulomb-counter-type devices for profiling the panel | **Recommended** — same hardware reused for profiling (`10:17`, `19:47`) |
| Accuracy / resolution / safety margin | **Investigate** — not quantified in the meeting |
| Sampling rate | **Investigate** — flagged as the biggest firmware issue (`19:05`) |

### Microcontroller

| Item | Status |
|---|---|
| ESP32-S3 | **Confirmed** — prior experience, endorsed as solid |
| Alternative MCUs (STM, AI-accelerator chips, integrated-sensor boards) | **Investigate, time-boxed to 30–60 min** (`35:24`) |
| Powering the ESP32 from the system battery | **Confirmed** — "that makes sense" (`47:27`) |
| 20% SoC floor to keep the node alive | **Confirmed** (`47:27`) |

### PV

| Item | Status |
|---|---|
| Buy a real (small) panel | **Recommended** — needed to build the profile (`09:08`) |
| Portable/foldable panel from Makro | **Suggestion** (Simon, `13:27`) — link to be re-found |
| Profile a small panel and scale by area | **Recommended** (`14:01`) |
| Programmable power supply to replay the profile | **Recommended** — check lab units first (`07:08`, `08:28`) |
| Lab supply capability (white lab vs Sasol lab) | **Investigate** (`08:28`) |
| Cheap external programmable supplies | **Suggestion** — "not expensive… doesn't give all that much power" (`08:28`) |
| Detailed physics-based PV model | **Out of scope / discouraged** (`05:51`) |
| Custom analogue PV emulator circuit | **Not discussed** — no supervisor support in this meeting |

### Battery

| Item | Status |
|---|---|
| Lead acid | **Accepted** (`22:47`) |
| Chemistry rationale (SoC characterisation) | **Accepted** |
| Capacity | **Undecided** — never discussed |
| Voltage | **Undecided** — never discussed |
| BMS | **Not discussed** for the main battery |
| MPPT + charger combined unit | **Recommended/accepted** (`22:32`) |
| Cheap MPPT (~R400, Takealot) vs Victron | **Cheap acceptable**; Victron "excessive" (`15:03`) |
| SoC estimation method | **Undecided** — implied by lead-acid choice, not specified |

### Load

| Item | Status |
|---|---|
| Load as a measured point | **Confirmed** |
| Nature/size of the physical load | **Undecided** — never specified |
| Modelling family/household demand | **Optional extra** — already done (`50:25`) |

### Power electronics

| Item | Status |
|---|---|
| MPPT | **Required** (`14:23`) |
| DC-DC battery charger | **Required** (`21:30`) — satisfied by combined unit |
| OR-ing structure | **Undecided** — my stated preference (`25:20`), with a known PV-waste penalty |
| Supplementing structure | **Out of scope to build** (Simon, `26:45`); may be **assumed** (`55:25`) |
| BQ25xxx-class power-path devices | **Investigate** — find a high-power equivalent (`54:58`) |
| AC/grid interface | **Out of scope** (`36:40`) |

---

## 7. Measurement & Data Acquisition

### What must be measured (the irreducible core)

Chris stated this plainly at `49:xx`: *"regardless of how the power management or the bartering goes, you still need to know how much power is the load pulling, how much is the house pulling, how much power does the solar panel generate, and how much power does the battery have at any instantaneous point."*

So: **PV power, battery power/state, load power — instantaneously, per household.**

### Where

Three separate measurement points, each with its own sensor (`21:17`): on the PV output, on the battery, and on the load. Simon explicitly rejected inferring the third by subtraction.

### Local measurement rate vs network transmission rate

These are **different rates**, and the meeting supports the distinction directly:

- **Local measurement rate** — how fast the INA sensor samples and the ESP32 accumulates energy. Never specified; flagged as the biggest open firmware question (`19:05`). It must be fast enough that integrated energy (`E = ∫P dt`) is accurate despite load and irradiance transients.
- **Network transmission rate** — how often the node reports to the community manager. Chris: *"You only need this information once every two, three minutes, once even 10 minutes"* (`46:27`).

The reasoning he gave: *"someone's battery isn't gonna go to zero in two seconds."* State-of-charge and energy balance evolve on a timescale of minutes to hours, so the coordination layer does not need second-level freshness — but the *local* accumulation does need to catch fast events, or the energy totals are wrong. Sample fast, transmit slow, and send accumulated energy rather than instantaneous snapshots.

| Parameter | Requirement discussed | Current decision | Still need to investigate |
|---|---|---|---|
| PV power | Must be measured (`49:xx`) | 3-point sensing | Current range, sensor part |
| Battery power/SoC | Must be known instantaneously (`49:xx`) | Lead acid, 20% floor | SoC estimation method, capacity |
| Load power | Must be measured, not inferred (`21:17`) | Dedicated sensor | Load definition and size |
| Voltage | Measured alongside current by the INA device (`10:17`) | INA-class device | Voltage range per point |
| Local sampling rate | Named as the key firmware issue (`19:05`) | **None** | Conversion time, averaging, achievable rate |
| Transmission interval | 2–10 minutes sufficient (`46:27`) | 60 s (current design) | Justify 60 s or relax it |
| Data resolution | "what resolution you would like it" — left open (`46:39`) | Undecided | Decide and justify |
| Data storage | Central server + database (`15:09`, `32:38`) | Built | — |
| PV profiling rate | Needed to build the replay profile (`10:17`) | Undecided | Resolution of the recorded day |

---

## 8. Communication & Networking

### What the communication system is supposed to accomplish

From `32:38` and `45:02`: get each node's measured energy information — PV output, battery state, load draw — to a central community manager reliably enough that coordination decisions can be made from it. Chris: *"once you know that you can actually see this person's battery and this person's solar power output and this person's load, you have to have that in order to do any of the sort of optimization networking stuff."* The network is the enabling layer for everything else, and he considers it substantial enough to be the project on its own.

### What each node needs to send

**Explicitly discussed** (`49:xx`): PV generated power, battery state/available power, load power draw.

**Interpretation (not explicitly stated in this meeting):** node identity, timestamp/sequence, voltage per channel, accumulated energy rather than instantaneous samples, and SoC. These follow from the requirement to accumulate energy locally and transmit infrequently, but no supervisor listed them.

### Networking parameters

| Item | Status |
|---|---|
| LoRa as the link | **Confirmed** (in use, unchallenged) |
| Topology: nodes → central server | **Confirmed** (`32:38`) |
| Node-to-node communication | **Not discussed** |
| Update interval | **2–10 min sufficient** (`46:27`); current design 60 s |
| Latency requirements | Explicitly relaxed — no fast loop needed (`46:20`) |
| Packet loss / reliability | **Not discussed in this meeting** |
| Scalability / number of nodes | One physical node assumed (`16:12`); no count agreed |
| Wi-Fi | **Not discussed** |

Note: my own concern that the power-control loop needs to be faster than the communication loop (`45:42`) was raised and **answered** — the two loops are decoupled, and LoRa's slowness is not a problem for the coordination layer.

---

## 9. Battery & Power Management

### Proposed energy flow (as discussed)

PV → MPPT → DC-DC charger → battery, with the load served first and surplus charging the battery (my description at `23:24`). Chris then reframed the question as OR-ing vs supplementing.

- **OR-ing:** the load is powered by either the PV or the battery, switched. Simple, cheap, and **wastes PV** whenever the load is on battery (`25:34`).
- **Supplementing:** PV powers what it can and the battery makes up the difference. Better utilisation, needs specialised power-management hardware, and the battery acts as a buffer.

### Assumptions of mine that were challenged

1. **That I could measure two points and subtract for the third** — corrected by Simon (`21:17`).
2. **That MPPT output feeds the battery directly** — corrected by Chris; a DC-DC charging stage is needed (`21:30`).
3. **That OR-ing was straightforwardly fine** — Chris pointed out the PV waste; I conceded supplementing would be ideal (`26:21`).
4. **That supplementing might be achievable** — Simon: "possibly beyond the scope of your project" (`26:45`).
5. **Implicitly, that a DC bus interfacing with the grid was feasible** — I withdrew it myself as too complicated (`32:00`).

### Simplest defensible battery architecture

> **The supervisors did not select one.** Simon flagged supplementing as beyond scope; Chris explained both, warned OR-ing wastes PV, and later offered the third route of assuming supplementing hardware and simulating from it (`55:25`).

**My recommendation (clearly labelled as mine, not theirs):** build the physical node with a simple OR-ing or straightforward charge/discharge arrangement sufficient for measurement, and in the *simulation* assume an idealised supplementing stage — stating that assumption explicitly and naming a real device class that would implement it. This satisfies Simon's scope line, follows Chris's `55:25` suggestion, and keeps the existing simulation defensible.

---

## 10. PV Modelling / PV Simulation

| Approach | Advantages | Disadvantages | Complexity | Supervisor support |
|---|---|---|---|---|
| **1. Detailed mathematical PV model** (irradiance + temperature + IV curve) | Physically faithful; parameterisable | Multi-dimensional; time-consuming | High | ❌ Explicitly discouraged — "going a little bit too far… too in depth for what you would kind of need" (`05:51`) |
| **2. Real PV measurements** | Ground truth; uses hardware you're buying anyway | Weather-dependent; needs outdoor logging | Medium | ✅ Required as the input to approach 3 (`09:08`) |
| **3. Recorded profile replayed** ("pretend that day happens again on repeat") | Simple, realistic, repeatable; one day is enough | Only represents the days you captured | Low–Medium | ✅ **Clearly the recommended approach** (`06:13`, `09:08`) |
| **4. Programmable power supply replay** | Real electrical behaviour in the lab; no analogue design work | Depends on lab supply capability; limited power | Low | ✅ Recommended, subject to checking what the labs have (`07:08`, `08:28`) |
| **5. Controlled variability / noise** | Avoids a single sterile repeated day; cheap to add | Not physically derived | Low | ✅ Suggested — "add some variability to it, some noise or whatever, controlled noise" (`09:08`) |
| **6. Custom analogue emulator circuit** | Full control over the source characteristic | Real analogue design effort; not requested | High | ⚪ **Never discussed in this meeting** |

### Most appropriate approach based on this meeting

**Approach 2 → 3 → 4 → 5 in sequence:** measure a real (small) panel outdoors for a day using the same INA-class sensor you're buying anyway, store that profile, replay it through a programmable power supply in the lab, and add controlled noise for variability. Both supervisors converged on this and it was the most concrete recommendation of the meeting.

This does **not** mean the existing software PV model is worthless — it is a legitimate, tested profile generator and can supply the replay sequence. But it should be presented as a means to an end, not as a modelling contribution, and it should not be developed further.

---

## 11. Household Load Modelling

**What was discussed:** very little, and late. At `50:25` Chris said: *"Depending on where you take the project, you could start modeling the family's load requirements."* I said I had already done it. He acknowledged it adds value on the distribution side. Earlier, at `39:xx`, he referenced *"my household load, which you would collect through the network, on average only requires X amount of power"* as an input to an efficiency-based bartering algorithm.

**Temporal resolution, real vs synthetic data, occupancy behaviour:** none of this was discussed.

**How it fits Power Barter:** the load model supplies the demand side of the allocation problem — you cannot decide who should receive surplus without knowing what each household needs. Chris's framing is that it is an *enhancement* to the distribution logic, not a prerequisite for the measurement layer.

**Classification: useful, not essential.** It is already built, it was positively acknowledged, and no further requirement was placed on it. Do not invest more time here.

---

## 12. P2P Trading / Power Bartering

This section matters most, because **"bartering" was never given a precise technical definition in this meeting.** Four distinct interpretations were raised and none was chosen.

### Interpretations discussed

1. **Redirect PV to another house (OR-ing-based)** (`27:xx`, `36:40`) — if house A's load is high and it's on battery while house B's load is low, push B's PV to A. Chris called this *"the most basic setup"*. Simon called it *"a bit out of scope… over complicating things"* (`28:06`).
2. **Community battery** (`36:40`) — excess solar from everyone charges a shared central battery; anyone short draws from it. Chris raised the contention problem: *"multiple people trying to draw at the same time."*
3. **Efficiency-optimisation bartering** (`36:40`–`40:56`) — an algorithmic trade-off across MPPT efficiency, battery charging efficiency, and household load, deciding where surplus should go. Chris: *"if you really get into nitty gritty details, this would be completely out of scope."*
4. **Physical battery swapping** (`47:29`–`50:25`) — modular batteries physically carried between neighbours and swapped. Raises theft and payment complications. Presented as an "out of the box" idea, not a recommendation.

### Answering the definitional questions

- **What exactly is being exchanged?** Undecided. Candidates raised: instantaneous PV power, stored battery energy, whole physical batteries. No decision.
- **Between whom?** Between households in a community, mediated by a central community manager.
- **At what level?** Undecided — physical power, stored energy, or information/credits.
- **Is physical electricity actually transferred?** **Not in this project.** Simon called cross-house routing out of scope (`28:06`); Chris called building it "way too intense" (`44:44`).
- **Is the exchange simulated?** Yes — this is the direction both supervisors' comments converge on, made explicit at `55:25`.
- **Is there a marketplace?** Never discussed.
- **Is there bidding?** **Never mentioned once in the entire meeting.**
- **Is there pricing?** Only obliquely, as a complication of battery swapping (*"people are asking for money"*, `50:00`). No pricing mechanism was discussed.
- **Is there a central authority / community manager?** Yes — consistently assumed throughout. Chris also raised how much control it should have over a household's battery (`42:53`), and the opt-in answer (`43:52`).
- **What remains undecided?** Essentially everything about the mechanism itself: what is traded, on what basis, by what rule, with what incentive, and whether it belongs in Honours at all.

### Blunt assessment

The single most important term in the project title is the least well-defined thing in the project. Simon confirmed the project *is* an "IoT bartering type system" (`16:02`), and Chris — after Simon left — suggested the bartering may belong in a Masters (`51:30`). Until you write a one-sentence technical definition of what Power Barter exchanges and get Simon to agree with it, this ambiguity will keep resurfacing.

---

## 13. Trading / Bidding / Matching Algorithm

**What was actually discussed:** only interpretation 3 above — an efficiency-based algorithmic allocation trading off PV efficiency, battery charging efficiency and household load (`38:xx`–`40:56`). Chris's description ends with: *"you would then develop an algorithm which now pushes the power accordingly based on that setup. And that would probably be good enough."*

**What was not discussed at all:** bidding, auctions, matching, price discovery, market mechanisms, fairness indices, optimisation formulations, centralised vs distributed algorithm architecture. None of these terms appear in the transcript.

**Level of sophistication actually justified:** Chris's own framing sets it — collect the data, assume the power hardware, and write an algorithm that decides where surplus should go. He described this as *"probably good enough"* and as *"modeling it more in maths and in simulation"*. That is a considerably lower bar than a formal constrained-optimisation formulation.

> **What is the simplest bartering mechanism that still demonstrates the concept?**
>
> A rule-based allocation over the collected data: each node reports PV output, battery state and load; the community manager identifies who has surplus and who has deficit; surplus is allocated to deficit households by a documented rule, subject to receiver-side feasibility (`44:44`); the resulting energy movements are recorded as credits/accounting rather than physically transferred.

**Label: recommended interpretation.** Chris's `39:xx`–`40:56` and `55:25` comments support the general shape of it, but neither supervisor specified or approved a mechanism. This is my reading of the lowest defensible bar — not a supervisor decision.

---

## 14. Fairness, Ownership & Social Issues

**What was raised (`42:23`–`44:42`), by Chris:**

- **Ownership of stored energy** — one household's fully-charged battery could be used to charge a neighbour's battery more efficiently. *"the one house might be losing, but they're losing power they're never going to use."*
- **Consent and awareness** — *"you have these certain individuals that don't even know that they're now actually powering other houses. And from a social perspective, some people might not be happy with that."*
- **My own contribution** — I raised the control question directly: how much control does the community manager have over your house, and someone may want their battery reserved strictly for their own use, *"so from a social perspective it adds a little bit of complexity in trying to determine what fairness looks like."*
- **The proposed answer — opt-in** (`43:52`): *"you have a choice. You either only deal with yourself or you join the larger network. And if you join the larger network… the automated structure will take control and distribute the power accordingly."* He added that participants might reasonably remain unaware of the detail: *"it might be beneficial if they just remain ignorant of that specific."*

**How this affects design:** it introduces a **participation flag** per household and a notion of a reserved/private battery allocation. Both are cheap to model and both are already partially present in the existing simulation (a battery reserve floor exists; an explicit opt-in flag does not).

**Implement vs acknowledge:**

- **Implement:** the opt-in/participation choice, and the reserved-battery concept. Both were explicitly discussed and both are trivial to add.
- **Acknowledge/research only:** the broader social-acceptance literature. Neither supervisor asked for a social-science treatment.

**Important negative finding:** **no quantitative fairness metric was discussed by either supervisor at any point.** Jain's index, Gini, and the efficiency/fairness trade-off parameter — the centre of gravity of the existing Phase 5 work — did not come up. That work is neither endorsed nor rejected by this meeting; it is simply unexamined. Do not assume it is what they are expecting.

---

## 15. Grid Integration

**What was said:**

- Simon (`12:36`): *"I thought it was only sharing DC not 220 AC, which kind of can make things a bit easier."* He then noted the voltage-matching issue between sources: *"you want to try and get the voltages kind of equivalent… otherwise one's drawing from the source with a higher voltage more than the one with the low voltage."*
- Me (`32:00`): I described wanting a DC bus interfacing with the grid for import when solar is insufficient, then withdrew it: *"I realize, oh, that might actually be so complicated. So if I were to actually make it a full on system like that, maybe just if I simulate it, not actually build it."*
- Chris (`36:40`): *"if you have external power coming from Eskom, okay, that adds a completely different dynamic. Now you've got AC to deal with. So if you throw that out the window, that's going to now shoot complexity even way over the top."*

**Determination: simulate, do not implement.** Physical grid/AC integration is excluded on complexity grounds by the co-supervisor and on safety grounds from Meeting 2. Simulated grid availability and import were my own proposal and drew no objection — Simon's DC-only framing (`12:36`) is consistent with it.

**Additional technical point worth carrying forward:** Simon's remark about source voltage matching (`12:36`) is a real physical constraint on any DC sharing arrangement, and it is a good detail to include in the thesis discussion of why physical sharing is non-trivial.

---

## 16. Research & Literature Requirements

Only tasks actually assigned or implied in the meeting. **No papers were mentioned by either supervisor.**

| Research topic | Why they raised it | What I need to find out | Expected output |
|---|---|---|---|
| Lab power supply capability | Needed to replay the PV profile (`07:28`, `08:28`) | Which supplies exist in the white lab and Sasol lab; can they follow a programmed V/I curve over time; what resolution and power limit | One page: model numbers, programmability, verdict |
| INA226 current range vs actual load | Direct question: can it handle the load (`17:39`) | Expected current at PV, battery and load points; shunt rating of 1 A vs 10 A variants; accuracy and resolution at those ranges | Sensor selection table with safety margin |
| INA226 sampling configuration | Named the biggest firmware issue (`19:05`) | Conversion time, averaging modes, achievable sample rate, effect on energy-integration accuracy | Documented sampling strategy |
| Alternative MCUs with integrated sensing | Might simplify hardware (`35:24`) | Whether a low-cost MCU exists with built-in coulomb counting. **Time-boxed to 30–60 minutes** | Short note + decision to stay with ESP32-S3 |
| High-power power-path / supplementing devices | "I know it happens in embedded. Don't know what happens for houses… check that yourself" (`54:15`) | Whether a BQ25xxx-class supplementing device exists at household voltage/current; if not, what does | Part numbers + one-page justification for the "assume the hardware" position |
| MPPT + charger combined units | Needed between panel and battery (`21:30`, `22:15`) | Available combined MPPT/charge-controller units; voltage compatibility with the panel and lead-acid battery | Selected part with specs |
| Small/portable PV panel sourcing | Needed to build the profile (`13:27`) | The Makro panel Simon mentioned; price; power rating; whether area-scaling is valid for the target profile | Panel selection with scaling justification |

---

## 17. Problems With My Current Approach

**Problem → Evidence → Consequence → Correction**

### 🔴 The bartering mechanism has no technical definition

- **Evidence:** four different interpretations discussed (`36:40`–`50:25`), none chosen. Bidding and pricing never mentioned. Chris asked what the focus even was (`15:09`).
- **Consequence:** the project's title names a mechanism that isn't defined. Everything downstream — metrics, algorithms, the demonstration — rests on an undefined foundation, and supervisors may each be imagining something different.
- **Correction:** write one sentence defining what is exchanged, between whom, on what basis. Get Simon to agree to it in writing before building anything else on top.

### 🔴 Effort has gone into components neither supervisor asked for

- **Evidence:** detailed PV physics modelling called "too in depth" (`05:51`); the custom PV emulator circuit was never discussed at all, while the recommended approach was measure-and-replay (`06:13`).
- **Consequence:** time spent on a custom analogue circuit and elaborate cloud modelling is time not spent on sampling, sensor selection and the measurement layer — which is exactly where the co-supervisor says the difficulty actually lies.
- **Correction:** freeze the PV emulator circuit until the lab supplies are checked. Freeze the PV/cloud model at its current state. Move the effort to firmware and sensing.

### 🔴 The firmware/sampling layer is the weakest part and was called out as the most important

- **Evidence:** *"Your biggest thing is actually the firmware… Have you looked into the different sampling rates?"* → *"No, not the sampling"* (`19:05`).
- **Consequence:** firmware exists but has never been flashed, and the acquisition strategy underneath it is unspecified. Accumulated energy figures are only as good as the sampling behind them.
- **Correction:** datasheet work on the INA part, a written sampling strategy, then flash and measure something real.

### 🔴 Scope has been a known problem for a long time and is still unresolved

- **Evidence:** three separate warnings from Chris (`29:30`, `47:29`, `50:48`), plus my own admission: *"that's really been an issue for some time, I won't lie"* (`51:11`), and *"in the beginning I really struggled also with the scope"* (`30:18`).
- **Consequence:** without a written boundary, every meeting reopens the same questions and work continues in directions that may not count.
- **Correction:** the scope document is now the single highest-priority deliverable.

### 🟠 The Phase 5 fairness/optimisation work is unvalidated by either supervisor

- **Evidence:** no fairness metric, index, or optimisation formulation was mentioned by anyone in 57 minutes. Fairness came up only as a consent/ownership question.
- **Consequence:** substantial work exists that the supervisors have not seen, have not asked for, and may consider Masters-level (per Chris at `51:30`).
- **Correction:** present it at the next meeting explicitly and ask directly whether it belongs in this project. Do not assume silence is approval.

### 🟠 One physical node was assumed; the multi-node question is unsettled

- **Evidence:** Chris (`16:12`): *"I'm assuming each of the node by itself or only have one node and then you just take performance for one node."* I agreed. Meeting 2 discussed up to three nodes.
- **Consequence:** the demonstration's shape is undefined, and node count drives cost and build time.
- **Correction:** decide the node count as part of the scope document.

### 🟡 The physical load is undefined

- **Evidence:** the load appears only as a measurement point. Nothing about what it physically is.
- **Consequence:** you cannot size the battery, sensors or panel without it.
- **Correction:** specify the physical test load early — it gates the sensor range analysis.

---

## 18. Questions the Supervisors Raised

### Technical

| Question | Why they asked | Did I answer? | What still needs answering |
|---|---|---|---|
| "Have you looked much into your PVs at all… IV curves?" (`02:59`) | Gauge understanding of PV behaviour | Partly — I identified the current-source behaviour and MPP problem | Nothing outstanding |
| "Can the INA226 handle the load?" (`17:39`) | Sensor range concern | **No** — deflected to price/availability | Actual current ranges at each point |
| "Have you looked into the different sampling rates?" (`19:05`) | Firmware capability | **No** — explicitly admitted | Full sampling strategy |
| "What are you going to send? How are you going to be measuring the power?" (`20:12`) | Understand the measurement architecture | Yes — three points | Sensor specifics |
| "Have you narrowed down what type of battery?" (`22:37`) | Battery selection | Yes — lead acid | Capacity, voltage |
| "Is your solar panel being pumped directly into the battery…?" (`23:01`) | Understand energy flow | Yes — load first, then charge | — |
| "Is it an OR-ing structure or is it actually supplementing?" (`23:46`) | Power architecture | Yes — chose OR-ing | Whether OR-ing survives, given the PV waste |
| "How are you gonna power the ESP32?" (`46:39`) | Node power budget | Yes — from the battery, 20% floor | — |
| "Have you dealt much with ESP32s?" (`32:38`) | Capability check | Yes — prior S3 experience | — |

### Design / Scope

| Question | Why they asked | Did I answer? | What still needs answering |
|---|---|---|---|
| "Is the focus more the app side… or how you're going to distribute and barter this energy?" (`15:09`) | Establish the project's centre of gravity | Yes — information/coordination | — (Simon confirmed) |
| "Are you angling more on the power management side or the embedded IoT side?" (`29:30`) | Scope | Partly — said I'd defer to Simon's IoT preference | The written boundary |
| "Is that the sort of structure you're going for?" [OR-ing] (`25:20`) | Confirm architecture | Yes | Whether it's the right choice |

### Research / Implementation

| Question | Why they asked | Did I answer? | What still needs answering |
|---|---|---|---|
| "Check what [lab power supplies] can do" (`08:17`) | Feasibility of replay approach | Not yet | Lab supply capability |
| "Check if there's an alternative for the high power [BQ25xxx]" (`55:15`) | Justify the assume-the-hardware position | Not yet | Named part family |
| "Take a quick squish… check that something doesn't exist" [MCUs] (`35:24`) | Due diligence | Not yet | 30–60 min check |

**Pattern worth noticing:** every question I could not answer was about the **physical measurement layer** — sensor range, sampling rate, lab equipment. Every question I answered confidently was about architecture and software. That asymmetry is precisely the gap the co-supervisor identified.

---

## 19. Unanswered Questions

### 🔴 Must answer before development continues

1. **Is the bartering/allocation layer in Honours scope, or Masters?** (Simon `16:02` vs Chris `51:30` — direct conflict)
2. **What, precisely, does "bartering" exchange in this project?** (four interpretations, none chosen)
3. **What are the actual current/voltage ranges at each of the three measurement points?** (gates the sensor order)
4. **Which INA part and which shunt variant?** (`17:39`)
5. **What is the local sampling rate and averaging configuration?** (`19:05`)
6. **OR-ing, supplementing, or assume-and-simulate?** (`26:45`, `55:25`)
7. **What is the physical load?** (undefined; gates everything else)
8. **Does the custom PV emulator circuit survive, given the measure-and-replay recommendation?**

### 🟠 Should answer soon

9. Do the lab power supplies support programmed replay? (`08:28`)
10. Battery capacity and voltage (never discussed)
11. How many physical nodes? (one assumed at `16:12`; three mentioned in Meeting 2)
12. Transmission interval — keep 60 s or relax toward 2–10 min? (`46:27`)
13. Does a high-power power-path/supplementing device exist? (`54:15`)
14. Which panel, and is area-scaling valid for the intended profile? (`14:01`)
15. SoC estimation method for lead acid
16. Is the existing Phase 5 fairness/optimisation work wanted at all?

### 🟡 Can decide later

17. Resolution/rate of the recorded PV profile
18. Opt-in participation mechanics
19. Whether a monetary/credit dimension exists at all
20. Testing and validation methodology
21. Whether a community battery is worth discussing in the thesis

---

## 20. Decisions & Requirements Table

| Decision / Requirement | Raised by | What was said/agreed | Status | Impact | Priority |
|---|---|---|---|---|---|
| Project is metering + IoT bartering, not power transfer | Supervisor | "It's kind of metering and IoT bartering type system" | ✅ | Defines the whole project | 🔴 |
| Physical cross-house power transfer excluded | Supervisor | "A bit out of scope… over complicating things" | ✅ | Removes power routing from the build | 🔴 |
| Supplementing architecture beyond scope to build | Supervisor | "Possibly beyond the scope of your project" | ✅ | Simplifies hardware | 🔴 |
| Grid/AC integration excluded | Co-supervisor | "Shoot complexity way over the top" | ✅ | Grid stays simulated | 🔴 |
| Detailed PV physics modelling excessive | Co-supervisor | "Going a little bit too far… too in depth" | 🟦 | Freeze PV model work | 🔴 |
| Measure a real panel, replay via programmable PSU | Co-supervisor | "Pretend like that day happens again on repeat" | 🟦 | Replaces custom emulator approach | 🔴 |
| Add controlled noise to the replayed profile | Co-supervisor | "Add some variability… controlled noise" | 🟦 | Profile realism | 🟡 |
| Profile a small panel, scale by area | Co-supervisor | Scale by area for a rough estimate | 🟦 | Cuts panel cost | 🟡 |
| Three measurement points, no subtraction | Supervisor | "You want to be consistent on that" | ✅ | Confirms 3-channel design | 🟠 |
| Verify sensor current range | Co-supervisor | "Can the INA226 handle the load?" | ❓ | Gates the order | 🔴 |
| Specify sampling rate | Co-supervisor | "Your biggest thing is actually the firmware" | ❓ | Data accuracy | 🔴 |
| ESP32-S3 + INA226 is solid | Co-supervisor | "A pretty solid, solid way to go" | ✅ | Confirms MCU choice | 🟢 |
| Time-boxed MCU alternatives check | Co-supervisor | "30 minutes to an hour", then stick with ESP32 | 🟦 | Due diligence only | 🟠 |
| Lead-acid battery | Student | Accepted without objection | ✅ | Battery choice | 🟠 |
| Combined MPPT + charger | Student | "Use it for two purposes" | ✅ | Simplifies hardware | 🟠 |
| Cheap MPPT acceptable; Victron excessive | Supervisor | "Excessive for the current needs" | ✅ | Cost control | 🟡 |
| Transmission every 2–10 min sufficient | Co-supervisor | "Once every two, three minutes, even 10" | 🟦 | Relaxes LoRa constraint | 🟠 |
| ESP32 powered from battery, 20% SoC floor | Student | "That makes sense" | ✅ | Node availability | 🟡 |
| Nodes → central server architecture | Co-supervisor | "It's a solid honours project" | ✅ | Confirms backend work | 🟢 |
| Opt-in participation for consent | Co-supervisor | "You either only deal with yourself or you join" | 🟦 | Adds a participation flag | 🟡 |
| Receivers must be able to accept power | Co-supervisor | "You can't just push power to places" | 🟦 | Constrains allocation logic | 🟡 |
| Assume power hardware exists; simulate from there | Co-supervisor | "This hardware is here… simulate from that point" | 🟦 | Reconciles the scope | 🔴 |
| Verify high-power supplementing hardware exists | Co-supervisor | "No guarantee. So just check that yourself" | ❓ | Underpins the assumption | 🟠 |
| Networking alone is enough; distribution = Masters | Co-supervisor | "That would be sort of phase two" | ❓ | **Conflicts with supervisor** | 🔴 |
| Household load modelling | Co-supervisor | "You could start modeling the family's load" | 🔮 | Already done; optional | 🟡 |
| Community battery | Co-supervisor | Raised, contention problem noted | 🔮 | Future work | 🟡 |
| Physical battery swapping | Co-supervisor | "Out of the box" idea | 🔮 | Future work | 🟡 |
| Full efficiency-optimisation bartering | Co-supervisor | "Completely out of scope" | 🚫 | Excluded | 🟡 |
| Write the scope boundary and confirm with Simon | Co-supervisor | "Run your scope through with him" | 🟦 | Highest-priority action | 🔴 |
| Bartering mechanism definition | — | Four options, none chosen | ❓ | Project-defining | 🔴 |
| Number of physical nodes | Co-supervisor | One assumed | ❓ | Demonstration shape | 🟠 |
| Battery capacity/voltage; physical load | — | Never discussed | ❓ | Gates sizing | 🟠 |

---

## 21. Plan of Action

### 🔴 IMMEDIATE — before the next supervisor meeting

| Priority | Task | Why | Expected output | Dependency |
|---|---|---|---|---|
| 1 | Write a one-page scope boundary: physically built / simulated / assumed / future work, with the hardware assumption stated explicitly | Asked for three times; blocks everything else | `docs/SCOPE.md`, one page | None |
| 2 | Write a one-sentence technical definition of what Power Barter exchanges, between whom, on what basis | The title's central term is undefined | One paragraph in the scope doc | Task 1 |
| 3 | Specify the physical test load (type, power, voltage) and the expected current range at PV, battery and load points | Gates sensor selection and every order | Table of ranges with safety margins | None |
| 4 | Compare INA226 (1 A and 10 A variants) and INA219 against those ranges: accuracy, resolution, interface, shunt rating, availability, price | Direct supervisor question I could not answer | Sensor comparison table + selection | Task 3 |
| 5 | Read the INA226 datasheet's conversion-time and averaging sections; specify a local sampling strategy and justify it against energy-integration accuracy | Named as the biggest firmware issue | Documented sampling strategy | Task 4 |
| 6 | Physically check the white-lab and Sasol-lab power supplies: model numbers, programmability over time, V/I limits, resolution | Determines whether the whole replay approach works | One page with model numbers and verdict | None |
| 7 | Decide the fate of the custom PV emulator circuit given task 6's outcome | Effort currently going into something not requested | Documented go/no-go | Task 6 |
| 8 | Time-boxed (≤1 h) check for an MCU with integrated coulomb counting | Explicitly instructed, with a time limit | Short note + decision | None |

### 🟠 SHORT TERM

| Priority | Task | Why | Expected output | Dependency |
|---|---|---|---|---|
| 9 | Find and document a real high-power power-path/supplementing device (start at TI BQ25xxx and look upward) | Underpins the "assume the hardware" position | Part numbers + one page | Task 2 |
| 10 | Select and price the full BOM: panel, MPPT/charger, battery, sensors, load | Ordering was cleared in this meeting | BOM with costs | Tasks 3, 4 |
| 11 | Decide and document OR-ing vs supplementing vs assume-and-simulate, including the wasted-PV consequence | Supervisor-flagged scope decision | Design decision record | Tasks 1, 9 |
| 12 | Flash the existing firmware to a real ESP32-S3 with a real sensor and log something | Firmware has never run on hardware | Working bench measurement | Tasks 4, 10 |
| 13 | Profile a real panel outdoors for one day and store the profile | Input to the entire replay approach | Recorded profile + method note | Tasks 6, 10, 12 |
| 14 | Justify or relax the 60 s transmission interval against the 2–10 min guidance and the duty-cycle table | Direct supervisor guidance | Short justification note | Task 5 |

### 🟡 LATER

| Priority | Task | Why | Expected output | Dependency |
|---|---|---|---|---|
| 15 | Add an opt-in participation flag to the community model | Answers the consent concern cheaply | Code + test | Task 2 |
| 16 | Confirm and document the receiver-side feasibility constraint in the allocation logic | Physical realism | Short note + test | Task 2 |
| 17 | Replay the recorded profile through the programmable supply into the node | Closes the emulation loop | Working lab demonstration | Tasks 12, 13 |
| 18 | Decide the number of physical nodes and build out accordingly | Demonstration shape | Updated scope doc | Tasks 1, 12 |
| 19 | Present the Phase 5 fairness/optimisation work to Simon and ask whether it belongs | Currently unvalidated | Decision | Task 1 |

---

## 22. Development Roadmap

| Stage | Status | Note |
|---|---|---|
| Research | 🟡 In progress | Literature review drafted; but the specific hardware research assigned in this meeting is not started |
| Requirements | 🔴 Not started | Current ranges, sampling rate, load definition all undefined |
| System scope | ❓ Requires supervisor decision | Written boundary doesn't exist; Simon/Chris conflict unresolved |
| Architecture | 🟡 In progress | Software architecture solid; physical power architecture undecided |
| Measurement | 🔴 Not started | The weakest link, and the one the co-supervisor cares most about |
| Hardware | 🔴 Not started | Nothing ordered; ordering was cleared in this meeting |
| Firmware | 🟡 In progress | Written and unit-tested; never flashed; sampling unspecified |
| Communication | 🟡 In progress | Packet format designed and cross-verified; never transmitted over real radio |
| Backend / Community Manager | 🟢 Complete | FastAPI + SQLite + API + tests, running against replayed data |
| Energy data model | 🟢 Complete | Household/community models built and tested |
| Trading / Bartering | ❓ Requires supervisor decision | Implemented in simulation, but the mechanism is undefined in supervisor terms and its scope is disputed |
| Integration | 🔴 Not started | No hardware to integrate yet |
| Testing | 🟡 In progress | Software test suite strong; no hardware validation |
| Validation | 🔴 Not started | Requires hardware |
| Final demonstration | 🔴 Not started | Shape undefined pending scope |

### Where am I currently?

Software is far ahead of hardware — the backend, energy models and allocation logic are built and tested, while the measurement layer that everything is supposed to rest on has not been started. The project is strong on the parts I find comfortable and empty on the parts the co-supervisor identified as hardest. Formally, the project is stuck at **System scope**, which is a gate everything else depends on and which the meeting explicitly asked me to close.

### The single most important next stage

**System scope.** Write the boundary, define bartering in one sentence, and get Simon's sign-off — specifically resolving whether the bartering layer is Honours or Masters work. Everything downstream (what to order, what to build, what to demonstrate) is currently blocked behind that one decision, and both supervisors asked for it in different words.

---

## 23. What the Final Demonstration Should Probably Show

Based strictly on this meeting:

### Must demonstrate physically

- A working sensing node measuring PV, battery and load power and voltage (`49:xx` — the irreducible requirement)
- Data transmitted over LoRa to a community manager (`32:38`)
- Data collected, stored and viewable centrally (`15:09`, `45:02`)
- A PV profile recorded from a real panel and replayed in the lab (`06:13`)

### Can demonstrate through simulation

- The multi-household community (only one node was assumed physically — `16:12`)
- Power-management/supplementing behaviour, assuming the hardware (`55:25`)
- Grid availability and import (`32:00`)
- Allocation/bartering decisions and their consequences (`40:56`, `55:25`)

### Can demonstrate through software

- The community manager interface and stored energy information
- Load modelling (already built — `50:25`)
- Opt-in participation (`43:52`)

### Should NOT be necessary

- Physical power transfer between houses (`28:06`, `44:44`)
- AC/grid connection (`36:40`)
- A physical community battery (`36:40`)
- Physical battery swapping (`48:xx`)
- A built supplementing power-management stage (`26:45`)
- Multiple fully-instrumented physical households

---

# Meeting 4 Preparation

### Documents I should have ready

- [ ] **One-page scope boundary** — built / simulated / assumed / future work (the central deliverable)
- [ ] **One-sentence technical definition of Power Barter** — what is exchanged, between whom, on what basis
- [ ] Current/voltage range analysis per measurement point, with the physical load defined
- [ ] Sensor comparison table (INA226 1 A vs 10 A vs INA219) with a selection and justification
- [ ] Documented sampling strategy from the INA datasheet
- [ ] Lab power supply capability report (model numbers, programmability, verdict)
- [ ] Full BOM with costs
- [ ] Short note on high-power power-path devices (BQ25xxx and upward)
- [ ] Go/no-go decision on the custom PV emulator circuit
- [ ] MCU alternatives check (one page, time-boxed)

### Things I should have implemented

- [ ] Firmware flashed to a real ESP32-S3 reading a real sensor (even on the bench)
- [ ] One logged measurement session, however small
- [ ] Opt-in participation flag in the community model (cheap, and directly answers a raised concern)

### Things I should be able to explain

- Why the chosen sensor and shunt suit the measured ranges
- Why the chosen sampling rate is sufficient for accurate energy integration
- Why the transmission interval is what it is, against the 2–10 min guidance
- The OR-ing vs supplementing decision and the wasted-PV consequence of OR-ing
- Exactly which parts of the system are physical, which are assumed, and which are simulated
- What the existing Phase 4/5 simulation work is, and why it belongs (or doesn't)

### Things I should demonstrate

- A real measurement from real hardware, however modest
- The community manager showing collected data
- The simulation comparison results (with an explicit question about whether they're wanted)

### The 5 questions I must ask to prevent a major redesign later

1. **Chris suggested the networking/data-collection layer alone is a sufficient Honours project, with power distribution as Masters phase two. You described the project as a "metering and IoT bartering system". Which is it — does the bartering/allocation layer stay in this project?**
2. **Is this definition of bartering what you have in mind: [one sentence]? If not, what is being exchanged?**
3. **Is it acceptable to assume a supplementing power-management stage exists and simulate from that, rather than building it — as Chris suggested?**
4. **How many physical nodes do you expect in the final demonstration — one, or two to three as discussed in Meeting 2?**
5. **I have built a simulation comparing sharing mechanisms, including a fairness-versus-efficiency trade-off analysis. Is that within what you want, or is it beyond the Honours scope?**

---

## WHAT I NEED TO DO NOW

### 1. Scope

Write the boundary — physically built vs simulated vs assumed vs future work — in one page. Resolve the Simon/Chris disagreement about whether bartering is Honours or Masters. Nothing else is safe to build until this is signed off.

### 2. Architecture

Decide OR-ing vs supplementing vs assume-and-simulate, and fix the number of physical nodes.

### 3. Hardware

Define the physical load, then select the sensor against real current ranges. Check the lab power supplies. Price the BOM. Decide whether the custom PV emulator circuit lives or dies.

### 4. Measurement

Specify the local sampling rate and averaging from the datasheet, and separate it explicitly from the transmission interval.

### 5. Communication

Justify or relax the 60 s transmission interval against the 2–10 minute guidance and the duty-cycle constraint.

### 6. Energy / PV / Battery

Freeze the PV physics modelling. Plan the one-day outdoor panel profiling. Size the battery and pick the combined MPPT/charger.

### 7. Bartering

Write the one-sentence definition. Add the opt-in participation flag. Confirm the receiver-feasibility constraint.

### 8. Software

Stop adding simulation depth. Flash the firmware to real hardware and log one real measurement.

### 9. Research

The time-boxed MCU check (≤1 h) and the high-power power-path device search.

### 10. Before the next meeting

Scope document, bartering definition, sensor selection with ranges, sampling strategy, lab supply report, and one real hardware measurement.

> **If I only have time to complete five things before the next meeting, they should be:**
>
> 1. The one-page scope boundary, with the Simon/Chris conflict flagged for a ruling.
> 2. The one-sentence technical definition of what Power Barter exchanges.
> 3. Current-range analysis and sensor selection (defines the physical load along the way).
> 4. The sampling strategy from the INA datasheet.
> 5. Lab power supply check, plus the go/no-go on the custom PV emulator circuit.

---

# 🔥 The Big Picture

- **What I appeared to be building:** a full end-to-end community energy system — physical power management, cross-house sharing, grid interfacing, a physics-grade PV emulator, and an optimisation-based fairness engine. Broad, ambitious, and spread thin.
- **What the supervisors think is realistic:** an instrumented node that accurately measures PV, battery and load, gets that data over LoRa to a community manager, and coordinates on top of it. Simon called it "a metering and IoT bartering type system"; Chris called the networking layer alone "a solid honours project."
- **What should stay in the Honours project:** sensing, firmware, LoRa, the community manager and database, and — pending Simon's ruling — a simulated allocation layer built on the collected data.
- **What should be simplified:** the PV representation (record one real day, replay it, add noise — not a physics model), the power architecture (OR-ing or assumed), and the panel (small, scaled by area).
- **What should be simulated:** the multi-household community, the supplementing power stage, grid availability, and the bartering decisions themselves. Chris handed you the framing to justify this: assume the hardware exists, name it, and simulate from there.
- **What should be removed or paused:** the custom analogue PV emulator circuit (never requested; a programmable lab supply was the recommendation), further PV/cloud modelling depth (explicitly "too in depth"), and any thought of physical inter-house power transfer or AC/grid work.
- **Where the main engineering contribution should lie:** the measurement and data pipeline — accurate three-point sensing with a properly justified sampling strategy, reliable LoRa transport, and a community manager that turns it into usable energy information. That is the part both supervisors independently identified as substantial and necessary.
- **What I need to stop spending time on:** simulation depth. The software is comfortably ahead of the hardware, and the hardest questions asked in this meeting — sensor range, sampling rate, lab equipment — are all on the side I have not touched.
- **What I should start doing immediately:** write the scope boundary and the bartering definition, then do the sensor/sampling/lab-supply work that unblocks ordering and the first real measurement.
- **The uncomfortable truth to sit with:** the two supervisors are not aligned on whether the bartering layer belongs in this project, and the disagreement surfaced only after one of them had left the call. Resolving that with Simon directly, early, is worth more than any code written this month.
