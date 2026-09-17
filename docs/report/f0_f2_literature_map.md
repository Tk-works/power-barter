# F0–F2 literature map — ingredients for the backend/security write-up

**Purpose:** the report's Chapter 2 covers energy sharing, fairness, LoRa and the
South African context. It does not yet cover anything the F0–F2 backend work
rests on: access control, session security, password hashing, accountability
logging, or the verification methodology. This file is the triaged reading list
for that gap — **metadata only**, to be pulled in full through UCT access.

**Status: searched and triaged 2026-09-17. Prose not yet written.**

**How to use this:** each entry below maps to a decision already made and
already recorded in `docs/FRONTEND_ROADMAP.md`. The citation is not decoration —
in each case the source either grounds the decision or names the attack the
decision defends against. Where the literature does *not* actually support the
design, or is practitioner-dominated rather than academic, that is stated
explicitly rather than glossed (same convention as Chapter 2's "RESEARCH GAP"
notes).

---

## 1. Decision → literature map

| Decision (where it lives) | What the citation is for | Source |
|---|---|---|
| Member/manager role model (`auth/scoping.py`) | The formal RBAC model this informally implements — roles as an indirection between users and permissions | Sandhu et al. 1996 |
| Same, for the standardised version | The NIST RBAC reference model; useful for stating precisely *which* RBAC level this system implements (flat RBAC, no hierarchy, no separation of duty) | Ferraiolo et al. 2001 |
| Argon2id over bcrypt/PBKDF2 (`auth/password.py`) | Memory-hardness as the property that devalues GPU/ASIC attack; PHC winner | Biryukov et al. 2016 |
| Password policy: length over composition rules, ≥12 chars (`scripts/create_user.py`) | The standard that actually says composition rules are counterproductive | NIST SP 800-63B |
| CSRF double-submit cookie (`auth/deps.py`, `auth/service.py`) | The paper that analyses double-submit and its failure modes; also the origin of the login-CSRF attack | Barth et al. 2008 |
| Username enumeration resistance: byte-identical responses + dummy verification (`auth/service.py`) | The attack being defended against | **Gap — see §3** |
| 403-before-404 ordering (`api/telemetry.py`) | Same enumeration principle applied at the resource layer rather than the login layer | **Gap — see §3** |
| Manager routine access + audit log instead of restriction (`models/audit.py`, `FRONTEND_ARCHITECTURE.md` §6.1) | The strongest single citation for this project's whole privacy argument: when access control cannot be enforced, accountability is the substitute | Weitzner et al. 2008 |
| Why household telemetry is sensitive at all — the premise under all of F2 | Load curves reveal occupancy and appliance-level activity; this is what makes scoping a privacy control rather than a UI nicety | Tang et al. 2016; Farokhi 2020 (survey) |
| Small-N aggregate suppression (designed in `FRONTEND_ARCHITECTURE.md` §5, built in F7) | k-anonymity as the formal notion behind "with two households, community-total-minus-mine *is* the other household" | Sweeney 2002 |
| Mutation testing as the project's verification standard (F0–F2 throughout) | Foundational paper: the coupling effect, why simple mutants are informative | DeMillo et al. 1978 |
| Same | The survey to cite for the method's standing and terminology (mutation score, equivalent mutants) | Jia & Harman 2011 |
| `PRAGMA user_version` migrations (F0, `models/db.py`) | Evolutionary database design; schema change as a first-class, versioned, testable operation | Ambler & Sadalage 2006 |

---

## 2. BibTeX — ready to append to `references.bib`

Key convention matches the existing file (lowercase surname + year). **DOIs
marked `% VERIFY` were not confirmable from public metadata — check on the
full text before submitting.**

```bibtex
@article{sandhu1996,
  author  = {Sandhu, Ravi S. and Coyne, Edward J. and Feinstein, Hal L. and Youman, Charles E.},
  title   = {Role-Based Access Control Models},
  journal = {Computer},
  volume  = {29},
  number  = {2},
  pages   = {38--47},
  year    = {1996},
  doi     = {10.1109/2.485845}
}

@article{ferraiolo2001,
  author  = {Ferraiolo, David F. and Sandhu, Ravi and Gavrila, Serban and Kuhn, D. Richard and Chandramouli, Ramaswamy},
  title   = {Proposed {NIST} Standard for Role-Based Access Control},
  journal = {ACM Transactions on Information and System Security},
  volume  = {4},
  number  = {3},
  pages   = {224--274},
  year    = {2001},
  doi     = {10.1145/501978.501980}
}

@inproceedings{biryukov2016,
  author    = {Biryukov, Alex and Dinu, Daniel and Khovratovich, Dmitry},
  title     = {Argon2: New Generation of Memory-Hard Functions for Password Hashing and Other Applications},
  booktitle = {2016 IEEE European Symposium on Security and Privacy (EuroS\&P)},
  pages     = {292--302},
  year      = {2016},
  doi       = {10.1109/EuroSP.2016.14}
}

@inproceedings{barth2008,
  author    = {Barth, Adam and Jackson, Collin and Mitchell, John C.},
  title     = {Robust Defenses for Cross-Site Request Forgery},
  booktitle = {Proceedings of the 15th ACM Conference on Computer and Communications Security (CCS '08)},
  pages     = {75--88},
  year      = {2008},
  doi       = {10.1145/1455770.1455782}
}

@article{weitzner2008,
  author  = {Weitzner, Daniel J. and Abelson, Harold and Berners-Lee, Tim and Feigenbaum, Joan and Hendler, James and Sussman, Gerald Jay},
  title   = {Information Accountability},
  journal = {Communications of the ACM},
  volume  = {51},
  number  = {6},
  pages   = {82--87},
  year    = {2008},
  doi     = {10.1145/1349026.1349043}
}

@article{demillo1978,
  author  = {DeMillo, Richard A. and Lipton, Richard J. and Sayward, Frederick G.},
  title   = {Hints on Test Data Selection: Help for the Practicing Programmer},
  journal = {Computer},
  volume  = {11},
  number  = {4},
  pages   = {34--41},
  year    = {1978},
  doi     = {10.1109/C-M.1978.218136}
}

@article{jia2011,
  author  = {Jia, Yue and Harman, Mark},
  title   = {An Analysis and Survey of the Development of Mutation Testing},
  journal = {IEEE Transactions on Software Engineering},
  volume  = {37},
  number  = {5},
  pages   = {649--678},
  year    = {2011},
  doi     = {10.1109/TSE.2010.62}
}

@article{sweeney2002,
  author  = {Sweeney, Latanya},
  title   = {k-Anonymity: A Model for Protecting Privacy},
  journal = {International Journal of Uncertainty, Fuzziness and Knowledge-Based Systems},
  volume  = {10},
  number  = {5},
  pages   = {557--570},
  year    = {2002},
  doi     = {10.1142/S0218488502001648}  % VERIFY - not confirmed from public metadata
}

@inproceedings{tang2016,
  author    = {Tang, Guoming and Wu, Kui and Lei, Jingsheng and Bi, Zhongqin and Tang, Jiuyang},
  title     = {The Meter Tells You Are at Home! Non-Intrusive Occupancy Detection via Load Curve Data},
  booktitle = {2015 IEEE International Conference on Smart Grid Communications (SmartGridComm)},
  year      = {2015},
  note      = {IEEE Xplore document 7436415},
  doi       = {}  % VERIFY - author list, year and venue all need confirming from the full record
}

@article{farokhi2020,
  author  = {Farokhi, Farhad},
  title   = {Review of Results on Smart-Meter Privacy by Data Manipulation, Demand Shaping, and Load Scheduling},
  journal = {IET Smart Grid},
  volume  = {3},
  number  = {5},
  year    = {2020},
  doi     = {10.1049/iet-stg.2020.0129}
}

@techreport{nist80063b,
  author      = {Grassi, Paul A. and Fenton, James L. and Newton, Elaine M. and Perlner, Ray A. and Regenscheid, Andrew R. and Burr, William E. and Richer, Justin P.},
  title       = {Digital Identity Guidelines: Authentication and Lifecycle Management},
  institution = {National Institute of Standards and Technology},
  number      = {NIST Special Publication 800-63B},
  year        = {2017},
  doi         = {10.6028/NIST.SP.800-63b}  % VERIFY - note SP 800-63B has since been revised/withdrawn in favour of a newer revision; check which edition to cite
}

@book{ambler2006,
  author    = {Ambler, Scott W. and Sadalage, Pramod J.},
  title     = {Refactoring Databases: Evolutionary Database Design},
  publisher = {Addison-Wesley Professional},
  year      = {2006},
  isbn      = {0321293533}
}
```

---

## 3. Where the literature runs thin — state this, don't paper over it

**Username enumeration and response-uniformity defences.** Searched and found
almost entirely *practitioner* sources: PortSwigger's Web Security Academy,
OWASP guidance, CVE-style advisories (a good concrete one: a Wazuh advisory
describing bcrypt's ~125 ms cost creating a timing gap between valid and
invalid usernames large enough to enumerate accounts). There is a rich academic
literature on timing side-channels in *cryptography*, but the specific
web-authentication enumeration case is dominated by practitioner writing. Two
honest options for the report: cite the practitioner sources as practitioner
sources and say so, or frame the defence via the general timing-side-channel
literature and note the application is a practitioner pattern rather than a
published result. **Do not** dress a PortSwigger lab up as a peer-reviewed
finding.

**403-before-404 ordering at the resource layer.** Same situation, worse — this
is an application of the enumeration principle that I could not find treated
directly in the literature at all. It is defensible from first principles (and
the reasoning is already written out in `api/telemetry.py` and
`FRONTEND_ROADMAP.md`), but it should be presented as *reasoned design*, not as
following an established published result.

**WebSocket authorisation (F2.3).** Not searched in depth — expected to be
practitioner-dominated for the same reasons. Worth one targeted IEEE Xplore
search before writing that subsection; if nothing turns up, present the
per-subscriber filtering design on its own reasoning.

---

## 4. Suggested IEEE Xplore searches still worth running

Run these through UCT access, where the full-text and citation-chaining will be
better than public metadata search:

- `"role-based access control" AND ("web application" OR REST) AND row-level` — for anything closer to the per-row scoping case than the abstract RBAC model
- `"smart grid" AND privacy AND ("energy community" OR "peer-to-peer trading")` — domain-specific privacy work; would sit directly alongside the existing `sousa2019` / `tushar2020` / `mengelkamp2018` cluster in `references.bib` and is the most likely place to find work that treats *both* halves of this project at once
- `"audit log" AND accountability AND access control` — to find anything that has developed Weitzner's argument into concrete system design since 2008
- `mutation testing AND ("security" OR "access control")` — mutation testing applied specifically to security properties, which is exactly what F1/F2 did; if this exists it is a strong methodological citation
- `WebSocket AND authorization AND ("real-time" OR streaming)` — the F2.3 gap above

---

## 5. Recent work (added 2026-09-17 after tk asked why everything was pre-2011)

The list above is deliberately weighted to foundational sources — for a
canonical concept you cite its origin, not a recent paper restating it, and an
examiner would expect Sandhu for RBAC and DeMillo for mutation testing. But the
first pass searched *only* to verify citations already known, never for current
work, which left a real gap: the rest of `references.bib` is full of 2024–2026
energy-side sources, so a security section stopping at 2011 would look odd in
the same bibliography. These fill it.

### 5.1 Mutation testing is not a 1978 curiosity — cite the industrial validation

**Petrović et al., "Practical Mutation Testing at Scale: A View from Google",
IEEE TSE, 2021, DOI 10.1109/TSE.2021.3107634.** Deployed across >24,000
developers and >1,000 projects, using incremental mutation of changed code
during review plus mutant filtering and selection. This is the citation that
turns "we used mutation testing" from *an idea from 1978* into *a technique
validated at industrial scale in 2021*, which is a materially stronger claim
for the verification chapter. Pair it with `demillo1978` (origin) and
`jia2011` (survey): origin, survey, current practice.

Also worth pulling: Beller et al.'s Facebook/Meta study on what it takes to use
mutation testing in industry (ICSE-SEIP 2021 — **VERIFY** exact title, venue and
authors), and Meta's 2025 work combining mutation testing with LLM-based test
generation (arXiv:2501.12862) if a "future work" note is wanted.

### 5.2 Energy-data privacy is an active 2024–2025 field — but solving a *different* problem

This is the more important finding, and it is a positioning argument rather
than just a citation.

The recent privacy work in peer-to-peer energy is dominated by *cryptographic*
privacy in *market* settings: secure multi-party computation, homomorphic
encryption and blockchain applied to hiding bids, prices and trade positions
during market clearing. Representative recent examples:

- "Privacy-Preserving Peer-to-Peer Energy Trading via Hybrid Secure
  Computations", IEEE Xplore doc 10176288 / arXiv:2505.20577 (**VERIFY**
  authors, venue, year — sources disagreed)
- "PP-LEM: Efficient and Privacy-Preserving Clearance Mechanism for Local
  Energy Markets", arXiv:2411.17758 (**VERIFY**)
- Privacy-preserving and accountable billing in P2P markets using homomorphic
  encryption and blockchain, *Energy Reports* / ScienceDirect
  S2352467724002984 (**VERIFY**)
- "Data Sharing, Privacy and Security Considerations in the Energy Sector: A
  Review from Technical Landscape to Regulatory Specifications",
  arXiv:2503.03539 (**VERIFY**) — the broadest recent review, good for framing

**Why this matters for positioning:** every one of those assumes a market with
bids to conceal. This project has no market, no bids and no prices — the
no-market decision is recorded and dated in `FRONTEND_ARCHITECTURE.md`. So the
privacy problem here is not the one that literature solves. There is nothing to
hide during clearing, because there is no clearing; what actually needs
protecting is the *consumption trace itself* — who can see whose load curve,
and with what granularity, given `tang2016`'s result that those curves reveal
occupancy and appliance activity.

That is a genuine gap statement for Chapter 2's "Research gap and positioning"
section (§2.11 in the current file): **the P2P energy privacy literature
protects trade positions in market designs; a non-market pooled-allocation
community still has a privacy problem, and it is a data-visibility and
accountability problem rather than a cryptographic one.** That sentence is
arguably the single most useful thing this whole search produced, and it makes
F2's design a positioned contribution rather than routine engineering.

### 5.3 Passwords in 2026 — anticipate the "why not passkeys?" question

FIDO2/WebAuthn passkeys are now mainstream: NIST recognises them as syncable
authenticators at AAL2, and FIDO Alliance 2024–2025 consumer research reports
awareness around 74–75% with roughly half of respondents having enabled them on
at least one account. An examiner may reasonably ask why this system uses
passwords at all.

Two defensible answers, both grounded in the project's own context rather than
in inertia:

1. **Deployment context.** Passkeys need a platform authenticator — Face ID,
   Touch ID, Windows Hello or a hardware key — which assumes modern personal
   device ownership per user. That assumption sits badly with a low-income
   community-microgrid deployment whose entire premise is supply insecurity and
   cost sensitivity, and where a household may share one device or none.
2. **It would not change F2 anyway.** Passkeys replace the *credential*, not
   the authorisation model. Session handling, role scoping, per-subscriber
   WebSocket filtering and audit logging would all be unchanged — F1's
   `password.py` is the only module that would be touched. Worth saying
   explicitly, because it shows the architecture's layering is sound.

Candidate sources to pull: FIDO Alliance 2024/2025 consumer research (industry,
cite as such); "Device-Bound vs. Synced Credentials: A Comparative Evaluation of
Passkey Authentication", arXiv:2501.07380 (**VERIFY**); "Passkeys in Practice:
An Empirical Evaluation of FIDO2/WebAuthn Compliance and Interoperability"
(**VERIFY** venue). Note honestly that this strand is newer and thinner in
peer-reviewed venues than the password-hashing literature it would replace.

### 5.4 BibTeX for the one confirmed recent source

```bibtex
@article{petrovic2021,
  author  = {Petrovi\'{c}, Goran and Ivankovi\'{c}, Marko and Fraser, Gordon and Just, Ren\'{e}},
  title   = {Practical Mutation Testing at Scale: A View from Google},
  journal = {IEEE Transactions on Software Engineering},
  year    = {2021},
  doi     = {10.1109/TSE.2021.3107634}
  % VERIFY volume/issue/pages - confirmed DOI, title, venue and year only
}
```

The rest of §5 is deliberately left as identifiers plus **VERIFY** markers
rather than fabricated BibTeX: several returned inconsistent author lists or
years across sources, and a wrong citation in a submitted report is worse than
a missing one.

---

## 6. Note on fit

Two of these (Weitzner and Tang) are not merely supporting citations — they
carry actual argumentative weight:

- **Tang et al. / Farokhi** establish the *premise* of the entire F2 stage. Without
  the NILM result that load curves reveal occupancy and appliance activity,
  "household telemetry is sensitive" is an assertion. With it, the scoping work
  has a cited justification for existing at all.
- **Weitzner et al.** is the closest thing in the literature to this project's
  most uncomfortable design decision — that the manager keeps routine access
  because restricting it on hardware they own is unenforceable, so the control
  becomes accountability instead of prevention. That paper's thesis is almost
  exactly that argument, made for a different domain. It should be cited
  prominently in §6.1 of the architecture write-up, not buried.

The rest are conventional grounding citations: they establish that the choices
made are the standard ones, which is what they need to do.
