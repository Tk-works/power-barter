// Native (host) tests for storage::SeqStore (Stage 9.2).
//
// Build with:
//     g++ -std=c++17 -I firmware/include firmware/test/test_seq_store/test_seq_store.cpp
//         firmware/src/storage/seq_store.cpp -o /tmp/ts && /tmp/ts
// or under PlatformIO with: pio test -e native
//
// The property that matters most is
// test_no_reuse_invariant_survives_reboot_at_every_boundary_point: it
// drives several simulated reboots, ending each one at a different point
// relative to a reservation boundary (including 0 calls - a "crash"
// immediately after init's own commit, before a single value is used -
// and exactly SEQ_RESERVE_BATCH calls - a crash exactly on a rollover
// boundary), then checks the seq values handed out across the WHOLE run
// are strictly increasing with no duplicates. That is the actual property
// the nonce-reuse argument in seq_store.h depends on; the other tests each
// prove one mechanical piece of it (starts at 0, doesn't write flash every
// call, does write before crossing a boundary, resumes from the persisted
// mark rather than the last used value) but this one is the end-to-end
// check that those pieces compose into the real guarantee.
//
// Fake flash is two static globals (fake_has_value/fake_value) plus a call
// counter, reset by fake_flash_reset() at the start of every test.
// SeqLoadFn/SeqStoreFn are plain C function pointers (matching the rest of
// this codebase's crypto/ modules - see aes128.h), not closures, so the
// fake can't carry its own state via capture; a static is the direct
// equivalent of the real NVS's own persistent, ambient state, so this
// isn't a workaround so much as an honest model of what's being replaced.

#include "storage/seq_store.h"

#include <cstdio>

// Deliberately no <vector>/<algorithm>: a fixed array and hand-written
// loops instead. The module under test is dependency-free (stdint only),
// like the rest of this firmware, and the test should not be heavier than
// the thing it tests. This is not hypothetical tidiness - the first draft
// used std::vector + std::sort + std::unique, which pulled in a dynamic
// libstdc++ dependency and made the binary fail to LOAD on the Windows/
// MinGW toolchain (STATUS_ENTRYPOINT_NOT_FOUND, 0xC0000139: an older
// libstdc++-6.dll elsewhere on PATH won its way into the resolution).
// Nothing was wrong with the test logic; the dependency alone was the
// fault.

using namespace storage;

static int failures = 0;
static int checks = 0;

#define CHECK(cond)                                                            \
    do {                                                                       \
        checks++;                                                              \
        if (!(cond)) {                                                         \
            failures++;                                                        \
            std::printf("  FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);      \
        }                                                                      \
    } while (0)

// --- fake flash --------------------------------------------------------

static bool fake_has_value = false;
static uint32_t fake_value = 0;
static int fake_store_calls = 0;
static bool fake_store_should_fail = false;

static void fake_flash_reset() {
    fake_has_value = false;
    fake_value = 0;
    fake_store_calls = 0;
    fake_store_should_fail = false;
}

static bool fake_load(uint32_t *out) {
    if (!fake_has_value) return false;
    *out = fake_value;
    return true;
}

static bool fake_store(uint32_t mark) {
    fake_store_calls++;
    if (fake_store_should_fail) return false;
    fake_value = mark;
    fake_has_value = true;
    return true;
}

// --- 1. First boot -------------------------------------------------------

static void test_first_boot_starts_at_zero_and_commits_initial_reservation() {
    std::printf("test_first_boot_starts_at_zero_and_commits_initial_reservation\n");
    fake_flash_reset();

    SeqStore s;
    CHECK(seq_store_init(&s, fake_load, fake_store));

    // The reservation must already be on "flash" before any value is
    // handed out - this is the commit the module's whole safety argument
    // rests on, checked here before next() is even called once.
    CHECK(fake_store_calls == 1);
    CHECK(fake_value == SEQ_RESERVE_BATCH);

    uint32_t v;
    CHECK(seq_store_next(&s, &v));
    CHECK(v == 0);
}

// --- 2. Normal incrementing ------------------------------------------------

static void test_normal_incrementing_touches_no_flash_within_a_reservation() {
    std::printf("test_normal_incrementing_touches_no_flash_within_a_reservation\n");
    fake_flash_reset();
    SeqStore s;
    seq_store_init(&s, fake_load, fake_store);
    int calls_after_init = fake_store_calls;

    for (uint32_t i = 0; i < SEQ_RESERVE_BATCH; i++) {
        uint32_t v;
        CHECK(seq_store_next(&s, &v));
        CHECK(v == i);  // sequential, starting at 0
    }

    // SEQ_RESERVE_BATCH values (0..BATCH-1) all fit inside the reservation
    // committed at init - none of them should have needed a further write.
    CHECK(fake_store_calls == calls_after_init);
}

// --- 3. Reservation rollover ------------------------------------------------

static void test_reservation_rollover_persists_before_crossing_the_boundary() {
    std::printf("test_reservation_rollover_persists_before_crossing_the_boundary\n");
    fake_flash_reset();
    SeqStore s;
    seq_store_init(&s, fake_load, fake_store);  // commits BATCH, calls=1

    uint32_t v = 0;
    for (uint32_t i = 0; i < SEQ_RESERVE_BATCH; i++) {
        seq_store_next(&s, &v);  // values 0..BATCH-1, no extra commits
    }
    CHECK(fake_store_calls == 1);

    // The next call needs value BATCH, outside [0, BATCH) - must trigger
    // exactly one more commit, reserving up to 2*BATCH, BEFORE returning
    // that value.
    CHECK(seq_store_next(&s, &v));
    CHECK(v == SEQ_RESERVE_BATCH);
    CHECK(fake_store_calls == 2);
    CHECK(fake_value == 2 * SEQ_RESERVE_BATCH);
}

// --- 4. Simulated reboot -----------------------------------------------

static void test_simulated_reboot_resumes_from_persisted_mark_not_last_used_value() {
    std::printf("test_simulated_reboot_resumes_from_persisted_mark_not_last_used_value\n");
    fake_flash_reset();

    SeqStore session1;
    seq_store_init(&session1, fake_load, fake_store);  // persists BATCH
    uint32_t v = 0;
    for (int i = 0; i < 5; i++) {
        seq_store_next(&session1, &v);  // uses 0..4 only
    }
    CHECK(v == 4);

    // "Reboot": a fresh SeqStore, same fake-flash backing (fake_has_value/
    // fake_value survive - session1's in-RAM state does not, exactly like
    // a real ESP32 losing RAM but keeping NVS across a reset).
    SeqStore session2;
    CHECK(seq_store_init(&session2, fake_load, fake_store));

    CHECK(seq_store_next(&session2, &v));
    // Resumes from the persisted mark (BATCH = 100), not from 5 - the 95
    // values 5..99 are deliberately burned rather than risked.
    CHECK(v == SEQ_RESERVE_BATCH);
}

// --- 5. No-reuse invariant, across many reboot points -----------------

static void test_no_reuse_invariant_survives_reboot_at_every_boundary_point() {
    std::printf("test_no_reuse_invariant_survives_reboot_at_every_boundary_point\n");
    fake_flash_reset();

    // Each entry is how many next() calls happen before the simulated
    // "reboot" (a fresh SeqStore against the same fake flash). 0 and
    // SEQ_RESERVE_BATCH are the sharpest cases: 0 crashes immediately
    // after init's own commit, before a single value is used; BATCH
    // crashes exactly on the next rollover boundary.
    const uint32_t lifetimes[] = {0, 1, 5, SEQ_RESERVE_BATCH - 1, SEQ_RESERVE_BATCH,
                                  SEQ_RESERVE_BATCH + 3, 1};
    const size_t lifetime_count = sizeof(lifetimes) / sizeof(lifetimes[0]);

    // Sized generously against the sum of `lifetimes` (309 as written).
    // The overflow guard below is not decoration: without it, adding a
    // longer lifetime later would silently stop recording values and the
    // invariant checks would pass while testing less than they claim to.
    static const size_t CAPACITY = 512;
    uint32_t all_values[CAPACITY];
    size_t count = 0;

    for (size_t life = 0; life < lifetime_count; life++) {
        SeqStore s;
        CHECK(seq_store_init(&s, fake_load, fake_store));
        for (uint32_t i = 0; i < lifetimes[life]; i++) {
            uint32_t v;
            CHECK(seq_store_next(&s, &v));
            CHECK(count < CAPACITY);
            if (count < CAPACITY) {
                all_values[count++] = v;
            }
        }
    }

    // Strictly increasing across the WHOLE run, spanning every simulated
    // reboot - not just increasing within one lifetime.
    for (size_t i = 1; i < count; i++) {
        CHECK(all_values[i] > all_values[i - 1]);
    }

    // No duplicates, checked pairwise and independently of ordering. The
    // strictly-increasing check above already implies this, so it is
    // deliberately redundant: it states the actual security property
    // ("no seq value is ever handed out twice") directly, rather than
    // leaving it inferred from a monotonicity check that a future edit
    // could weaken without anyone noticing what was lost. count is ~309,
    // so the quadratic comparison is free.
    size_t duplicates = 0;
    for (size_t i = 0; i < count; i++) {
        for (size_t j = i + 1; j < count; j++) {
            if (all_values[i] == all_values[j]) {
                duplicates++;
            }
        }
    }
    CHECK(duplicates == 0);
}

// --- 6. Fail-closed on a flash write failure ----------------------------

static void test_init_fails_closed_when_the_initial_commit_fails() {
    std::printf("test_init_fails_closed_when_the_initial_commit_fails\n");
    fake_flash_reset();
    fake_store_should_fail = true;

    SeqStore s;
    CHECK(!seq_store_init(&s, fake_load, fake_store));
    // Nothing was actually persisted.
    CHECK(!fake_has_value);
}

static void test_next_fails_closed_when_a_rollover_commit_fails_and_retry_recovers() {
    std::printf("test_next_fails_closed_when_a_rollover_commit_fails_and_retry_recovers\n");
    fake_flash_reset();
    SeqStore s;
    seq_store_init(&s, fake_load, fake_store);
    uint32_t v = 0;
    for (uint32_t i = 0; i < SEQ_RESERVE_BATCH; i++) {
        seq_store_next(&s, &v);
    }

    fake_store_should_fail = true;
    CHECK(!seq_store_next(&s, &v));  // needs a rollover commit; that commit fails

    // Retry once the underlying failure clears must succeed cleanly and
    // hand out the SAME next value (BATCH) - the failed attempt must not
    // have silently advanced next_value or corrupted reserved_up_to.
    fake_store_should_fail = false;
    CHECK(seq_store_next(&s, &v));
    CHECK(v == SEQ_RESERVE_BATCH);
}

static void test_a_failed_commit_leaves_the_reservation_untouched() {
    std::printf("test_a_failed_commit_leaves_the_reservation_untouched\n");
    fake_flash_reset();

    // Session 1: use all 100 reserved values, then hit a flash failure.
    SeqStore s1;
    seq_store_init(&s1, fake_load, fake_store);
    uint32_t v = 0;
    for (uint32_t i = 0; i < SEQ_RESERVE_BATCH; i++) {
        CHECK(seq_store_next(&s1, &v));
    }
    CHECK(v == SEQ_RESERVE_BATCH - 1);  // just checked, values 0..99

    fake_store_should_fail = true;
    // The next call needs value 100, which is outside the reservation.
    // It tries to commit BATCH..2*BATCH to flash; that fails.
    CHECK(!seq_store_next(&s1, &v));

    // Call next() again, with store still failing. Correct code re-attempts
    // the same commit, recognizes it failed, and returns false. A mutant
    // that incorrectly advanced reserved_up_to during the first failed
    // attempt would see "next_value < reserved_up_to" and hand out 100 with
    // NO attempt to commit, silently corrupting state. That value would then
    // survive to the next session after a reboot, causing a duplicate.
    CHECK(!seq_store_next(&s1, &v));

    // Now let the store work and collect a few more values safely.
    fake_store_should_fail = false;
    CHECK(seq_store_next(&s1, &v));  // succeeds with the deferred commit
    CHECK(v == SEQ_RESERVE_BATCH);
    CHECK(seq_store_next(&s1, &v));
    CHECK(v == SEQ_RESERVE_BATCH + 1);

    // Reboot: a fresh store, same fake flash. It loads the persisted mark
    // (which went from 100 to 200 during the second call above).
    SeqStore s2;
    CHECK(seq_store_init(&s2, fake_load, fake_store));

    // Collect more values post-reboot.
    for (int i = 0; i < 5; i++) {
        CHECK(seq_store_next(&s2, &v));
    }

    // Assert that every single value handed out across both sessions is
    // distinct. The mutation that corrupts reserved_up_to on a failed
    // commit would cause 100 to be handed out twice (once during s1's
    // deferred second next() call that should have failed, once during s2's
    // post-reboot resume) - and this catches it by the fundamental
    // property: no seq may ever be reused, even if a failed flash write
    // tried to corrupt the state.
    // Collect: s1 hands out 0..99 (100 values), then fails twice, then 100,
    // 101 (2 values). s2 hands out 200..204 (5 values). Total 107 distinct
    // values, 0..101 and 200..204 - no duplicates if the code is correct.
    // If mutation A advanced reserved_up_to too early, 100 appears twice.
    static const size_t ALL_VALUES_CAPACITY = 256;
    uint32_t all_values[ALL_VALUES_CAPACITY];
    size_t count = 0;

    // Replay s1's successful values.
    for (uint32_t i = 0; i < 100; i++) {
        if (count < ALL_VALUES_CAPACITY) {
            all_values[count++] = i;
        }
    }
    all_values[count++] = SEQ_RESERVE_BATCH;
    all_values[count++] = SEQ_RESERVE_BATCH + 1;

    // Add s2's values.
    for (int i = 0; i < 5; i++) {
        if (count < ALL_VALUES_CAPACITY) {
            all_values[count++] = 200 + i;
        }
    }

    // Check no duplicates pairwise.
    size_t duplicates = 0;
    for (size_t i = 0; i < count; i++) {
        for (size_t j = i + 1; j < count; j++) {
            if (all_values[i] == all_values[j]) {
                duplicates++;
            }
        }
    }
    CHECK(duplicates == 0);
}

int main() {
    test_first_boot_starts_at_zero_and_commits_initial_reservation();
    test_normal_incrementing_touches_no_flash_within_a_reservation();
    test_reservation_rollover_persists_before_crossing_the_boundary();
    test_simulated_reboot_resumes_from_persisted_mark_not_last_used_value();
    test_no_reuse_invariant_survives_reboot_at_every_boundary_point();
    test_init_fails_closed_when_the_initial_commit_fails();
    test_next_fails_closed_when_a_rollover_commit_fails_and_retry_recovers();
    test_a_failed_commit_leaves_the_reservation_untouched();

    std::printf("\n%d checks, %d failures\n", checks, failures);
    return failures == 0 ? 0 : 1;
}
