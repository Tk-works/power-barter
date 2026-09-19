// Power Barter - persisted uplink sequence counter (Stage 9.2).
//
// Why this exists: secure_frame.cpp's build_counter_block() copies
// node_id || seq straight into the AES-CTR nonce (see that file, and
// crypto/secure_frame.h's module comment). AES-CTR's security depends on a
// (key, nonce) pair never repeating - NIST SP 800-38A. A `seq` that resets
// to 0 on every reboot, under an unrotated key, reuses exactly the
// keystream it used before: a textbook two-time-pad break. Separately, the
// gateway's ReplayWindow demands strictly-increasing seq per node, so a
// reset also looks indistinguishable from a replay attack and permanently
// locks the node out. This module exists so `seq` survives reboot, closing
// both failure modes at once.
//
// Design: reserve-ahead batching, not write-every-frame (see
// docs/report/evidence/alternatives_considered.md for the alternatives
// this was weighed against). On init, and whenever the in-RAM counter
// reaches the previously reserved limit, a new high-water mark
// SEQ_RESERVE_BATCH ahead is committed to flash BEFORE any value in that
// new range is handed out. That ordering is the entire safety property:
// resuming after ANY reboot - including one that happens the instant after
// a commit, before a single value from the new batch was used - starts
// from the persisted mark, which by construction is already past every
// value the previous session could possibly have used. The cost is up to
// SEQ_RESERVE_BATCH-1 seq values burned per reboot, irrelevant against the
// 32-bit seq range even under a pathological reboot-every-frame fault.
//
// Layering: this file is dependency-free (stdint only) and holds no
// notion of NVS or Preferences.h, so it builds and is tested under
// `pio test -e native` the same way crypto/ does - the actual persistence
// call is injected as a function pointer, and storage/seq_store_nvs.h
// supplies the real ESP32 implementation of that pointer's signature. That
// split is deliberate: the reservation arithmetic is where a bug would
// silently reopen the nonce-reuse hole, so it is the part that must be
// host-testable; the NVS calls themselves are a thin, mechanical wrapper
// that only real hardware can verify (a Stage 9.5 bench test, not this
// suite - see seq_store_nvs.h).

#ifndef STORAGE_SEQ_STORE_H
#define STORAGE_SEQ_STORE_H

#include <stdint.h>

namespace storage {

// How many seq values are reserved (and committed to flash) per NVS
// write. Larger = fewer flash writes, more seq range burned per reboot.
// 100 against a 32-bit seq space is not a meaningful scarcity concern.
static const uint32_t SEQ_RESERVE_BATCH = 100;

// Reads the persisted high-water mark into *out. Returns false if none
// has ever been persisted (first boot / blank NVS namespace) - the caller
// must treat that as "start from 0", not as an error.
typedef bool (*SeqLoadFn)(uint32_t *out);

// Persists `mark` as the new high-water mark. Returns false if the write
// could not be committed (e.g. an NVS error) - the caller MUST NOT hand
// out any seq value that depended on this commit succeeding.
typedef bool (*SeqStoreFn)(uint32_t mark);

struct SeqStore {
    SeqLoadFn load;
    SeqStoreFn store;
    uint32_t next_value;      // next seq that next() will hand out
    uint32_t reserved_up_to;  // exclusive: next_value may reach this without a new commit
};

// Initialises `s`: loads the persisted mark (0 if none), then immediately
// commits a fresh reservation SEQ_RESERVE_BATCH past it, before returning.
// Returns false if that initial commit fails - the caller must not
// transmit in that case (see module comment for why).
bool seq_store_init(SeqStore *s, SeqLoadFn load, SeqStoreFn store);

// Returns the next seq value via *out and advances by one. Transparently
// commits a new reservation first, exactly when next_value would
// otherwise exceed the currently reserved range - so most calls touch no
// flash at all, and the ones that do, do so before handing out the value
// that needed it.
// Returns false (and does not advance state or write *out) if a needed
// reservation commit fails - the caller must not transmit in that case.
// A later call (once the underlying failure clears) resumes cleanly at
// the same next_value, since nothing was mutated on the failed attempt.
bool seq_store_next(SeqStore *s, uint32_t *out);

}  // namespace storage

#endif  // STORAGE_SEQ_STORE_H
