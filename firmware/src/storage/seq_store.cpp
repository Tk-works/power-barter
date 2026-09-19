#include "storage/seq_store.h"

namespace storage {

namespace {

// Commits a reservation up to `new_mark` and, only on success, updates the
// in-memory high-water mark to match. Kept as one function so the two call
// sites (init, and the rollover branch of next()) cannot drift into
// updating reserved_up_to on a path that didn't actually persist it -
// which is precisely the bug that would reopen nonce reuse.
bool commit_reservation(SeqStore *s, uint32_t new_mark) {
    if (!s->store(new_mark)) {
        return false;
    }
    s->reserved_up_to = new_mark;
    return true;
}

}  // namespace

bool seq_store_init(SeqStore *s, SeqLoadFn load, SeqStoreFn store) {
    s->load = load;
    s->store = store;

    uint32_t persisted = 0;
    if (!load(&persisted)) {
        persisted = 0;  // first boot / blank NVS - explicit, not a fallthrough default
    }

    s->next_value = persisted;
    s->reserved_up_to = persisted;  // forces the commit below rather than assuming it happened
    return commit_reservation(s, persisted + SEQ_RESERVE_BATCH);
}

bool seq_store_next(SeqStore *s, uint32_t *out) {
    if (s->next_value >= s->reserved_up_to) {
        if (!commit_reservation(s, s->reserved_up_to + SEQ_RESERVE_BATCH)) {
            return false;
        }
    }
    *out = s->next_value;
    s->next_value++;
    return true;
}

}  // namespace storage
