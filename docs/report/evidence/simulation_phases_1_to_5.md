# Evidence: Simulation & Modelling (Phases 1–5)

**Period:** 2026-08-17 → 2026-09-01
**Primary sources:** git commit bodies (the simulation-era commits carry detailed
rationale and results in their message bodies), `simulation/` source docstrings,
`docs/PROJECT_STRUCTURE.md`.
**Feeds report chapters:** Methodology, Results, Discussion.

> Every numeric result below is quoted from the commit that produced it, with the
> commit hash so it can be traced back. Test counts are the full-suite figure at
> that commit, which is why they grow monotonically.

---

## 1. Phase 1 — Household energy model

**Commit:** `2c9ef76` (2026-08-17) — *Initial commit: Phase1 household energy model + project structure*

Establishes the per-household physical model: PV, load, battery and grid on a DC
bus, with an energy-conservation identity that later phases extend rather than
replace. The conservation identity becomes a running correctness check for every
subsequent mechanism — see Phase 4.3, where it is verified exact to 1e-16.

---

## 2. Phase 2 — Community engine and real load data

**Commits:** `e756fbe`, `7900dfc`, `0b5234e` (2026-08-19)

Community simulation engine over N households. Real household load data
introduced from the **Low Carbon London** dataset, alongside synthetic profiles.

*Report note:* using a published real-world load dataset alongside synthetic
profiles is a methodological strength worth stating explicitly — results are not
purely synthetic.

---

## 3. Phase 3 — No-sharing baseline

**Commit:** `064aaa9` (2026-08-19)

Establishes the counterfactual against which every sharing mechanism is later
measured, plus the metrics module. Without this, "sharing helped" would be an
unquantified claim.

---

## 4. Grid-outage modelling (load shedding)

**Commit:** `04bb1b8` (2026-08-23)

Households and Community can simulate a **down grid** via a `grid_available`
flag/array rather than assuming the grid is always up.

- New `simulation/loadshedding.py`: Eskom-style stage schedules and per-zone
  offset schedules, calibrated to published stage-hours
- When the grid is unavailable, surplus/deficit appear as `p_pv_curtailed` /
  `p_unmet` instead of export/import
- The energy-conservation identity was generalised to account for both
- New metrics: `unmet_demand_kwh`, `curtailed_pv_kwh`, `service_level_frac`

**Defect found and fixed during this work:** `barter.py`'s
`classify_surplus_deficit()` read only grid columns, and would therefore have
gone **blind to curtailment and unmet demand during an outage** — precisely the
condition under which sharing matters most.

**Verification:** 73 tests passing; backward compatible, with default
`grid_available=True` reproducing prior behaviour exactly.

*Report note:* the South African load-shedding context is a genuine
differentiator for this project versus the European P2P-trading literature, and
this is where it enters the model.

---

## 5. Phase 4.2 — Rule-based allocation mechanism

**Commit:** `a0f685c` (2026-08-23)

`rule_based_allocate()` — pooled, dynamic, symmetric pro-rata allocation of
community surplus across deficit households.

**Literature basis (cite directly):**
- Chatel et al. 2026, *RSER* 239:117139, §2.5 "RB energy sharing"
- arXiv:2009.05411

**Claimed original contribution:** the dynamic allocation key on the *deficit*
side is taken from that literature; **applying it symmetrically on the surplus
side is this project's own extension**, since those papers model one shared
producer rather than many simultaneous ones. This is a defensible novelty claim
and should be stated as such in the report.

**Design details:**
- Two explicit regimes: full coverage (D ≤ S) and shortfall (D > S, scarce
  surplus rationed pro-rata)
- Optional `priority_weights` hook lets a household declare elevated need for a
  window without requiring a bidding/auction mechanism. Weights affect only the
  shortfall regime — *"you can't prioritise your way past physical limits"*
- Works unchanged during grid outages, since classification already routes
  curtailment/unmet into surplus/deficit
- Deliberately deferred fairness extensions flagged in the docstring: minimum-
  service floor, history-aware weighting, share cap

**Known issue at time of commit:** `test_rule_based_allocate_during_outage`
failing — zero traded energy. See §6, which is the more interesting result.

---

## 6. The zero-trade finding — community composition, not algorithm

**Commit:** `7347d66` (2026-08-23) — *Add consumer household classes so the community has a functioning market*

This is the single most report-worthy debugging narrative in the simulation work.

**Symptom:** Phase 4.2 produced **zero traded energy at every timestep**.

**Root cause — not the allocation rule, but the community composition.** Every
household class owned PV. Under a battery-first control policy, a prosumer is
essentially never in deficit while the sun is up; at night nobody has surplus.
Surplus and deficit were therefore **structurally disjoint in time**, making
`min(total_surplus, total_deficit) = 0` everywhere. *The market had sellers and
no buyers.*

**Fix:** introduced `consumer_no_pv` and `consumer_small_pv` classes.

**Literature and context supporting the fix:**
- Tushar et al. (2020), *IEEE Trans. Smart Grid* — lists market participants as
  consumers, prosumers and generators, noting only a subgroup needs generation
  capacity
- Near-zero rooftop PV ownership is also the realistic South African case

**Methodological care:** `CLASS_MIX_UNIT` in `baseline.py` was rebalanced so
~half the community are consumers, and `phase3_baseline_sweep.csv` was
**regenerated against it**, so Phase 4 is compared against a like-for-like
no-sharing reference rather than a stale one.

**Negative result worth reporting:** timing diversity (`peak_shift_h`, per-class
offsets, per-household jitter) was added for realism but **was not the fix** —
cleared volume stayed at zero with timing diversity alone. Recording what did
*not* solve it is as valuable as what did.

**Regression tests pinning the finding itself:** a prosumer-only community
trades nothing (expected, not a bug); a mixed one does.

**Result:** cleared volume 4.81 / 14.65 / 38.30 kW-steps at 5 / 10 / 20
households, holding under a Stage 4 outage. 84 tests passing.

---

## 7. Phase 4.3 — Settlement with transfer losses

**Commit:** `1f06d0c` (2026-08-23)

Applies the 4.2 allocation back onto each household's timeseries to produce
corrected post-barter outcomes. Received energy displaces grid import when
connected, or unmet demand when the grid is down; given energy displaces export,
or curtailed PV during an outage.

- `transfer_efficiency` default **0.95**, matching real bidirectional DC-DC
  converters plus cable losses
- Under full coverage the givers supply D/η and absorb the loss; under shortfall
  they are already giving everything, so the loss comes out of what arrives
- η = 1.0 reduces exactly to the previous lossless behaviour
- Efficiency can also flip which regime applies
- `check_settled_conservation()`: the Phase 1 bus identity extended with
  `p2p_received` as inflow and `p2p_given` as outflow

**Two assumptions explicitly documented — both belong in the report's
assumptions section:**

1. **Local DC interconnect.** Sharing works during a grid outage because
   households are joined by a local DC interconnect independent of the utility
   network. *"The load-shedding results depend on it."*
2. **Ex-post settlement.** Received energy offsets import/unmet but is never
   stored in the receiver's battery. This is **what Virtual Net Billing actually
   does in practice** (Chatel et al. 2026, RSER 239:117139, §2.5.2) — documented
   as a modelling choice with precedent, not a shortcut. Integrated
   co-simulation is noted as a natural Phase 5 difference.

**Result:** 20 households over a day under Stage 4 shedding — unmet demand
54.77 → 50.99 kWh; grid import 183.31 → 168.07 kWh. 98 tests passing,
conservation exact to 1e-16.

---

## 8. Phase 4.4 — Points ledger

**Commit:** `36b7b3f` (2026-08-23)

`Points_i(t) = k · (E_given_i(t) − E_received_i(t))`, kept as a **running
balance** per household rather than a single final scalar — a household's
standing is about accumulated reciprocity over time, and a running series is what
a dashboard points view would plot.

- Default **k = 1**: one point per kWh, *deliberately not tied to Rand* so it
  reads as a community-internal credit rather than a shadow currency. This is the
  concrete implementation of the "non-monetary credits" scope decision.
- **Not exactly zero-sum when η < 1:** total community points drift positive by
  exactly `k × total transfer loss`. Documented as intentional — a giver is
  credited for everything it actually supplied (including the share lost in
  transit), a receiver debited only for what it actually got. Exactly zero-sum at
  η = 1, which doubles as a pipeline sanity check.

**Tests:** zero-sum at η=1; positive drift matching loss at η<1; running balance
is the cumulative sum of deltas; pure giver/receiver balances end strictly
positive/negative; linear scaling in k. 105 tests passing.

---

## 9. Phase 4.5 — Comparison sweep vs. baseline

**Commit:** `474bac2` (2026-08-23)

`simulation/barter_sweep.py` scores rule-based barter against the no-sharing
baseline across household count (5/10/20/50) × grid scenario (normal,
stage4_outage) × mechanism.

**Methodology — the key methodological point for the report:** for each
(n, scenario) the community is simulated **once**, then scored two ways off that
same run. Same households, same weather, same randomness for both mechanisms, so
any difference is attributable to the mechanism and not to simulation noise.
**Verified directly:** a test reruns the no-sharing row through Phase 3's own
`run_baseline_sweep()` and asserts an exact match.

- `MECHANISMS = {"no_sharing": ..., "rule_based": ...}` — the mechanism registry
  promised by `PROJECT_STRUCTURE.md` §9 becomes real code, so Phase 5's optimiser
  is added as an entry rather than replacing anything
- `fairness_*_points` measured over **|final points balance|** (evenness of
  reliance on the pool in either direction), not the signed balance — a giver and
  a receiver cannot both net to equal, so the signed version would not be a
  meaningful fairness statement

**Headline result, 50 households, Stage 4 shedding:**

| Metric | No sharing | Rule-based |
|---|---|---|
| Unmet demand | 152.66 kWh | 142.22 kWh |
| Service level | 85.1% | 86.1% |
| Community cost | R2053 | R1884 |
| Cost fairness (Jain) | 0.752 | 0.774 |

112 tests passing.

---

## 10. Battery-aware sharing

**Commit:** `3f67a5f` (2026-08-23)

**Motivated by a direct measurement, not speculation:** on a 20-household Stage 4
outage day, **64.66 kWh of demand went unmet while the community held an average
of 25.87 kWh of spare battery charge at those exact moments** — completely
inaccessible to sharing.

A household's own self-service is **unchanged** — it always fully uses its own
battery for its own load first. What is new is `battery_shareable_kw`:

- **Reserve target:** energy expected to be needed during any announced outage
  window plus the evening peak (18:00–21:00), capped at capacity. Nothing below
  this is ever offered.
- Above the reserve: capped at one third of *current* SOC, further rate-limited
  by remaining discharge headroom
- **Documented simplification:** does not propagate to the household's own future
  timesteps if a neighbour draws on it (`soc_kwh` is not retroactively reduced) —
  same simplification tier as ex-post settlement, *"documented plainly in both
  modules rather than hidden"*

`settle()` draws down PV-derived surplus first (otherwise wasted either way),
then increases `p_batt_discharge` for the remainder, so the per-step energy
balance stays exact even when a battery contributes — verified to 1e-9 across a
full realistic sweep.

**Result, 50 households / Stage 4 outage:** unmet demand 142.22 → 135.02 kWh;
service level 86.1% → 86.8% versus PV-only barter. Normal-day community cost
benefit roughly doubled (R2472 → R2165 versus no sharing). 119 tests passing.

---

## 11. Phase 5.1–5.3 — VoLL-aware optimisation engine

**Commit:** `25657d7` (2026-08-23)

- `metrics.py`: `household_cost_with_voll()` adds a **NERSA CoUE penalty of
  R91.72/kWh** for unmet demand, so community cost becomes sensitive to *who* is
  blacked out, not merely to total billed Rand
- `optimization.py`: `optimized_allocate()` solves each timestep's receiving-side
  split to minimise VoLL-priced community cost plus `γ · Var(cumulative net
  benefit)`
- Giving side stays plain pro-rata (unchanged from `barter.py`), since giving
  carries no direct Rand reward under `export_tariff = 0`
- **Cumulative** (not per-timestep) fairness scope, carried forward as running
  state across the day

### The solver defect — strong report material

**A real bug found during verification:** SLSQP with a numerical gradient
**silently converged to a *worse* (higher-variance) split at high γ**, and
`result.success` was never being checked.

- Switched to **trust-constr with an explicit analytic gradient**
- Re-verified convergence and correct fairness saturation across **six orders of
  magnitude of γ**
- **Confirmed SLSQP is unsafe even with the exact gradient** — so trust-constr is
  a deliberate choice, not incidental

Also added a dimensionality-reduction pass: only households with nonzero deficit
each step are passed to the solver.

**Tests:** 10 new, including an **independent greedy-oracle cross-check at γ=0**
and a regression test pinned to the exact convergence bug. Full suite: 129 passed.

---

## 12. Phase 5.4 — Efficiency/fairness trade-off curve

**Commit:** `9358f95` (2026-08-23)

**Dimensionless γ.** `benefit_scale()` normalises γ, which raw had units of
1/Rand — making its useful range (0.003–0.05) unplottable and not transferable
between runs. Normalising by the per-household value of all deliverable energy
puts the transition over γ ∈ [0, 1.5] and, since the scale converges with
community size, **makes a given γ mean the same stance across household counts.**

`gamma_sweep.py` sweeps γ over both grid scenarios, scoring every γ off one
shared simulation per scenario so the curve cannot pick up between-run noise.
Reports fairness over all households and over receivers only.

**Results — and the interpretation is the valuable part:**

| Scenario | Finding |
|---|---|
| Normal grid | Community cost is **invariant to the split** (identical to 8 s.f.) — fairness costs nothing. Jain 0.465 → 0.622 |
| Stage 4 outage | A real trade-off appears: **+4.76% cost for −37.9% benefit inequality** |

**Interpretation for the discussion chapter:** the efficiency/fairness tension is
created by the **VoLL gap between blacked-out and importing households**, not by
sharing per se.

*Implementation note:* the plot guards against matplotlib autoscaling onto
round-off when cost is invariant, which would otherwise render numerical noise as
a visible trend.

---

## 13. Phase 5.5 — Full comparison sweep

**Commit:** `cfa0ac7` (2026-09-01)

Four mechanisms compared: `no_sharing` / `rule_based` / `optimized_eff` /
`optimized_fair`. Artifacts: `phase5_optimization_sweep.csv`.

Earlier, `cbc57c8` extended `barter_sweep.py` with VoLL/benefit columns and
regenerated `phase4_barter_sweep.csv` — **verified identical to the prior
committed values on all 15 shared columns (max abs diff 4.5e-13)**, i.e. the
extension provably did not perturb existing results.

---

## 14. Supporting models

**Stochastic cloud model** — `6a4840c` (2026-09-01)
Two-level regime model plus an Ornstein–Uhlenbeck process for the clear-sky
index. 26 tests. **Includes a fix for OU decorrelation at coarse sampling**:
integration at fine resolution, then block-averaged down — a naive coarse-step OU
would have produced the wrong autocorrelation structure.

**Clear-sky profile** — `eba256a`
Optional `clearsky_index` parameter added, backward-compatible: default `None`
preserves every prior committed result exactly (regression-tested).

**PV emulator setpoint generator** — `622fd2a`
Single-diode I–V model, for driving a programmable supply to replay a PV profile.
(Note: this is the capability later blocked at Meeting 4 by the lab's programmable
supplies being analogue — see the hardware evidence file.)

---

## 15. Test-suite growth (verification narrative)

A single, traceable line for the report's verification section:

| Milestone | Commit | Tests passing |
|---|---|---:|
| Grid-outage modelling | `04bb1b8` | 73 |
| Consumer classes / zero-trade fix | `7347d66` | 84 |
| Phase 4.3 settlement | `1f06d0c` | 98 |
| Phase 4.4 points ledger | `36b7b3f` | 105 |
| Phase 4.5 comparison sweep | `474bac2` | 112 |
| Battery-aware sharing | `3f67a5f` | 119 |
| Phase 5.1–5.3 optimisation | `25657d7` | 129 |

Plus, separately: 26 cloud-model tests, 35 backend tests, 54 native C++ packet
codec checks, 76 native crypto checks.

---

## 16. Cross-cutting themes worth drawing out in the write-up

1. **Bugs were found by verification, not by luck.** The outage-blind
   classifier, the zero-trade composition problem, and the SLSQP convergence
   failure were each caught by a test or a cross-check written for the purpose.
2. **Negative results are recorded.** Timing diversity did not fix zero-trade;
   SLSQP was unsafe even given an exact gradient; cost is invariant to the split
   under a normal grid. Each is stated plainly rather than omitted.
3. **Simplifications are declared, not hidden.** Ex-post settlement, non-
   propagating battery lending, and the local DC interconnect assumption are all
   documented in-code and flagged as belonging in the assumptions section.
4. **Comparisons are like-for-like by construction.** One simulation scored
   multiple ways, with an explicit test asserting the baseline path reproduces
   Phase 3 exactly.
5. **Literature is used to justify design, not just to fill a chapter.** Chatel
   et al. for the allocation rule and for Virtual Net Billing precedent; Tushar
   et al. for community composition; NERSA CoUE for the VoLL figure.
