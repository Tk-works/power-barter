# Power Barter — LoRa payload security design

Design decision locked in with tk (2026-09-09), documented here before any
code is written (Stage 7 of `FIRMWARE_ROADMAP.md`). Stage 8 implements this;
Stage 9 proves it over real hardware. Nothing in this document is code yet.

## 1. Scope and precise framing

**This is LoRaWAN-*inspired*, not a LoRaWAN implementation.** Power Barter
uses raw point-to-point LoRa (`PACKET_FORMAT.md` section 1), not LoRaWAN —
there is no network server, no join procedure, no LoRaWAN-conformant frame
format. What is borrowed is LoRaWAN's general *approach* to payload
security: AES-128 in a counter-mode construction for confidentiality, and
AES-CMAC for integrity/authenticity, with separate keys for each purpose.
The report should describe it this way — citing the specific mechanisms
below, not "the protocol uses AES-CTR" as a loose, generic description, and
never claiming LoRaWAN compliance.

**References for precise citation:**
- LoRa Alliance, *LoRaWAN Specification* — payload encryption scheme (the
  counter-block construction section 1's design is adapted from).
- RFC 4493, *The AES-CMAC Algorithm* — the exact MAC construction used
  (LoRaWAN also builds its MIC on this same IETF-standardised primitive,
  not a bespoke one).

## 2. Threat model and why this shape

Named explicitly, since "add security" is otherwise underspecified: the
main asset at risk is not the confidentiality of a single wattage reading —
it's the integrity of the energy-accounting data a bartering system's trust
rests on. A spoofed or replayed "I exported energy" packet is a direct path
to unearned trade credit. That puts **authenticity and anti-replay ahead of
confidentiality** in priority, even though this design provides both (per
tk's explicit choice to want both, accepting the airtime cost).

## 3. Keys

Two independent AES-128 (16-byte) keys per node, **never reused across
purposes** — mirrors LoRaWAN's own `NwkSKey`/`AppSKey` separation:

| Key | Purpose | Used by |
|---|---|---|
| `K_enc` | Payload encryption (CTR keystream) | Node (encrypt), gateway (decrypt) |
| `K_mac` | Frame authentication (CMAC) | Node (generate), gateway (verify) |

**Provisioning (explicit limitation, stated plainly rather than implied
away):** one pre-shared key pair per node, baked into firmware at compile
time. No rotation, no secure provisioning at manufacture. A real deployment
would provision per-device keys at manufacture, optionally backed by a
secure element (e.g. ATECC608A) so the key material never sits in plain
flash. This is named as future work in the report, not implemented here —
that is a more credible position than implying this is production-grade.

**Git hygiene:** at Stage 8, actual key bytes go in
`firmware/include/security_keys.h`, which is `.gitignore`d — never
committed, even as a lab-only placeholder, since the habit matters more than
the stakes here. A committed `security_keys.h.example` shows the expected
layout with obvious dummy values (`0x00` repeated), so the build fails
loudly with a clear message if a real key file is missing, rather than
silently compiling insecure defaults.

## 4. Frame layout (v3 — implemented at Stage 8)

Extends v2's 40-byte frame (`PACKET_FORMAT.md` section 2) with 4 bytes of
MAC. `version` bumps to `3`, since this changes what a receiver must do with
the frame — encryption/MAC changes are exactly the kind of change section 6
of `PACKET_FORMAT.md` already requires a version bump for.

| Region | Bytes | Contents | Treatment |
|---|---:|---|---|
| Header (associated data) | 8 | `version`, `flags`, `node_id`, `seq` | Sent in the clear, authenticated |
| Payload | 32 | `uptime_s` through `temp_c` (identical fields to v2) | Encrypted in place (CTR doesn't change length) |
| MAC tag | 4 | Truncated AES-CMAC | Appended |
| **Total** | **44** | | v1: 36, v2: 40, v3: 44 |

The header must stay in the clear: a receiver needs `node_id` and `seq`
before it can even select the right key and reconstruct the nonce — this
mirrors LoRaWAN's own `MHDR`/`FHDR` being unencrypted for the same reason.

32 bytes of payload is exactly 2 AES blocks (16 bytes each) — no partial
block, no padding scheme needed.

## 5. Encryption: AES-128-CTR with a LoRaWAN-style counter block

For each 16-byte payload block `i` (1 or 2), build a 16-byte counter block
`A_i`, encrypt it with `K_enc`, and XOR the result with that plaintext block
— standard CTR-mode construction, with the block format adapted from
LoRaWAN's own `A_i` layout (LoRaWAN Specification, encryption section) to
this project's actual fields rather than `DevAddr`/`FCnt`:

| Byte | Field | Value |
|---:|---|---|
| 0 | Block type | `0x01` (encryption block, mirrors LoRaWAN's convention) |
| 1–3 | Reserved | `0x00 0x00 0x00` |
| 4 | Direction | `0x00` = uplink (node→gateway, the only direction implemented now). `0x01` reserved for a future downlink (e.g. config commands) — reserved now specifically so adding it later doesn't require another nonce-format break. |
| 5–6 | `node_id` | `uint16`, little-endian |
| 7–10 | `seq` | `uint32`, little-endian — the persistent, NVS-backed counter from packet v2 |
| 11–14 | Reserved | `0x00 0x00 0x00 0x00` |
| 15 | Block counter | `1` for the first payload block, `2` for the second |

**Why this doesn't reuse a nonce:** `node_id` + `seq` is unique per
transmission as long as firmware honours the v2 persistence requirement
(NVS-backed, incrementing before every TX, surviving reboots) — the entire
reason that requirement exists. The block-counter byte (15) then makes each
of the two blocks within one packet distinct from each other, so the same
16-byte keystream is never reused even within a single frame.

## 6. Authentication: AES-CMAC, truncated to 4 bytes

`MAC = truncate_4_bytes(AES-CMAC(K_mac, header_bytes || ciphertext_bytes))`

Deliberately simpler than LoRaWAN's own MIC computation, and the difference
is worth explaining rather than glossing over: LoRaWAN prepends a synthetic
metadata block (`B0`) to the MIC input because some of the fields it binds
in (like a full 32-bit frame counter) are not always literally present on
the wire at full width. Here, `node_id` and `seq` **are** literally
transmitted at full width as the plaintext header — so feeding the real,
literal header bytes plus the real ciphertext directly into CMAC already
binds the MAC to exactly what's on the wire, with no synthetic
reconstruction needed. AES-CMAC (RFC 4493) is specifically designed to
handle variable-length inputs securely via its subkey/padding scheme, so no
explicit length field is needed either.

4-byte truncation matches LoRaWAN's own 4-byte MIC length — enough to make
forgery impractical (1 in 2³² chance per blind attempt) while keeping the
airtime cost proportionate to what's actually being protected here.

## 7. Replay protection

The gateway tracks the last-accepted `seq` per `node_id` and rejects any
frame whose `seq` is not strictly greater than the last accepted value for
that node — cheap, stateless beyond one integer per known node, and doesn't
require the MAC construction to do anything extra (the MAC already
authenticates `seq` itself, so a replayed frame's `seq` can't be tampered
with to slip past this check).

## 8. Airtime impact — smaller than expected

Recomputing the same Semtech time-on-air formula used to validate Stage 5's
measured 290 ms (40 bytes, SF9): a 44-byte frame at SF9/125 kHz/CR4-5 comes
out to the **same symbol count as 40 bytes** — LoRa's payload-length-to-
symbol-count formula includes a ceiling function, and both 40 and 44 bytes
happen to round up to the same value at SF9. Practically: **the MAC costs
close to zero additional airtime at SF9**, not the proportional ~10% one
might assume from the byte-count increase alone. Worth re-verifying by
measurement at Stage 9 rather than trusting the formula alone (same
discipline as Stage 5), but this is a good sign that the "scale down if
airtime is compromised" contingency probably won't be needed.

## 8a. Implementation note — why a portable AES, not mbedtls

Decided at Stage 8, recorded here because it is the kind of choice a
reviewer will reasonably ask about.

ESP-IDF bundles mbedtls, and the ESP32-S3 has a hardware AES accelerator,
so mbedtls is the obvious default. It was not used, for one reason:
mbedtls is not available in the `native` host test environment, so using it
would mean the crypto verified by `pio test -e native` is a *different
implementation* from the one that ships on the device. That directly
undermines the reason PlatformIO was chosen at Stage 1.

The counter-argument is performance, and it does not survive contact with
the numbers here: one secured frame costs 2 AES blocks for CTR plus 3 for
CMAC — roughly 5 block operations, once per transmission interval.
Software AES on a 240 MHz Xtensa is microseconds per block. Hardware
acceleration matters for TLS at megabytes per second, not five blocks a
minute, so the accelerator would be buying nothing measurable in exchange
for a real loss of testability.

AES-128 is also exactly specified (FIPS-197), so "is this implementation
correct?" has a definitive answer rather than an argued one: the host tests
pin it against the specification's own known-answer vector, and CMAC
against all four RFC 4493 vectors. A bespoke-but-wrong cipher would pass
any round-trip test; only a standard vector catches that.

Encryption direction only is implemented — CTR uses the forward cipher for
both directions and CMAC only ever encrypts, so the AES inverse cipher is
dead code for this protocol and is not written.

## 9. What Stage 8 and 9 actually test

- **Stage 8 (host-tested, `native` env, no hardware):** AES-CTR encrypt/
  decrypt round-trip against known test vectors, CMAC generation/
  verification, a deliberately tampered frame (flipped ciphertext or header
  bit → MAC check fails), and the replay case (gateway-side logic rejects a
  non-increasing `seq`).
- **Stage 9 (real hardware, two nodes):** a legitimate encrypted exchange,
  then the same demo run again with a captured frame replayed verbatim
  (must be rejected) and a single bit flipped in a captured frame (MAC
  check must fail). This is also the strongest artifact for the report demo.
