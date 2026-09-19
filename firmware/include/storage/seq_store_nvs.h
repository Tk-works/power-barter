// Power Barter - Preferences.h (ESP32 NVS) adapter for storage::SeqStore.
//
// Deliberately thin: two functions, each a direct call into Preferences.h,
// matching storage::SeqLoadFn / SeqStoreFn exactly so they can be passed
// straight to seq_store_init() with no wrapper closures. All of the logic
// that actually has to be correct - the reservation arithmetic, the
// commit-before-use ordering - lives in seq_store.{h,cpp} and is host-
// tested there.
//
// This file has nothing of its own worth unit-testing, and couldn't be
// even if it did: ESP-IDF's NVS is not available under `pio test -e
// native` (see platformio.ini's native env, which builds seq_store.cpp
// but deliberately not this file). Its correctness is verified on real
// hardware instead - Stage 9.5's bench test includes a power-cycle step
// specifically to exercise this adapter, not just the logic in
// seq_store.cpp. Do not add branching logic here beyond the Preferences.h
// calls; anything worth reasoning about belongs in seq_store.cpp, where it
// can be tested.

#ifndef STORAGE_SEQ_STORE_NVS_H
#define STORAGE_SEQ_STORE_NVS_H

#include <stdint.h>

namespace storage {
namespace nvs {

// storage::SeqLoadFn. Returns false if the key has never been written
// (Preferences::isKey()'s "not found" case), which seq_store_init()
// already treats as "start from 0".
bool load(uint32_t *out);

// storage::SeqStoreFn. Returns false if Preferences::putUInt() reports it
// wrote fewer bytes than a uint32_t - how this library surfaces a failed
// commit.
bool store(uint32_t mark);

}  // namespace nvs
}  // namespace storage

#endif  // STORAGE_SEQ_STORE_NVS_H
