# Bibliography entries needed by `stage8b_secured_telemetry.tex`

Four new `references.bib` entries. Three energy-side citations the section
uses (`tushar2020`, `chen2022`, `chatel2026`) are **already in
references.bib** and need no addition.

## Verification status — read this first

The NIST and RFC citations below were supplied from a ChatGPT-assisted
draft (the source URLs carried `utm_source=chatgpt.com`). I have **not**
independently verified them in this session. SP 800-38A and SP 800-38B are
long-standing, very widely cited documents and the descriptions given match
what those documents are for, so confidence there is high. NIST IR 8459 and
RFC 4230 need checking against the primary record before submission — same
`% VERIFY` discipline used in `f0_f2_literature_map.md`.

## BibTeX

```bibtex
@techreport{nist80038a,
  author      = {Dworkin, Morris J.},
  title       = {Recommendation for Block Cipher Modes of Operation: Methods and Techniques},
  institution = {National Institute of Standards and Technology},
  number      = {NIST Special Publication 800-38A},
  year        = {2001},
  doi         = {10.6028/NIST.SP.800-38A}  % VERIFY
}

@techreport{nist80038b,
  author      = {Dworkin, Morris J.},
  title       = {Recommendation for Block Cipher Modes of Operation: The {CMAC} Mode for Authentication},
  institution = {National Institute of Standards and Technology},
  number      = {NIST Special Publication 800-38B},
  year        = {2005},
  note        = {Updated 2016 (SP 800-38B Update 1)},
  doi         = {10.6028/NIST.SP.800-38B}  % VERIFY - check which revision to cite
}

@techreport{nistir8459,
  author      = {Mouha, Nicky and Dworkin, Morris J.},
  title       = {Report on the Block Cipher Modes of Operation in the {NIST} {SP} 800-38 Series},
  institution = {National Institute of Standards and Technology},
  number      = {NIST Internal Report 8459},
  year        = {2024}
  % VERIFY - author list, exact title and year all need confirming
}
```

## On the replay-protection citation

The draft proposed **RFC 4230 (RSVP Security Properties)** to support
sequence-number-based replay rejection. That RFC is real and does discuss
sequence state, but it is an analysis of security properties in RSVP
specifically, which makes it a tangential citation for a design that has
nothing to do with RSVP. Two stronger options, in order of preference:

1. **RFC 4303, *IP Encapsulating Security Payload (ESP)*, §3.4.3** — the
   canonical specification of sequence-number anti-replay checking,
   including the windowed variant. Directly on point, and it is the
   document most anti-replay designs are measured against. Note that our
   implementation is the degenerate case of this with window size 1
   (strictly-greater-than only), which the section already states as a
   limitation.
2. **The LoRaWAN specification** — arguably the most apt citation of all,
   since `SECURITY.md` §3 states outright that the two-key separation
   mirrors LoRaWAN's `NwkSKey`/`AppSKey` split and §6 that CMAC was chosen
   partly because it is the primitive LoRaWAN builds its MIC on. Citing the
   thing the design was actually modelled on is more honest than citing a
   generic reference for the same idea.

Recommendation: cite RFC 4303 for the anti-replay mechanism and the LoRaWAN
specification for the key-separation and MAC-choice lineage; drop RFC 4230
unless a specific claim in the text genuinely needs it.

## Note on `nistir8459` usage

The draft used this to support "the importance of authentication when using
confidentiality-only modes." The section as written makes a deliberately
narrower claim than the draft did — that unauthenticated material never
reaches the application, rather than that CTR decryption of unverified
ciphertext is itself hazardous. If the IR 8459 citation is retained, check
that what it actually says supports the narrow claim; if it only supports
the broader one, the safer course is to drop it, since the narrow claim
stands on the encrypt-then-MAC construction alone and needs no external
support.
