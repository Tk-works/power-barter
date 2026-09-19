#include "storage/seq_store_nvs.h"

#include <Preferences.h>

namespace storage {
namespace nvs {

namespace {
// NVS identifiers, not display strings - kept short deliberately (the ESP32
// NVS library limits both namespace and key names to 15 characters).
const char *NAMESPACE = "pbarter";
const char *KEY = "seq_hwm";  // "high-water mark"
}  // namespace

bool load(uint32_t *out) {
    Preferences prefs;
    if (!prefs.begin(NAMESPACE, /*readOnly=*/true)) {
        // Namespace doesn't exist yet - equivalent to "key not found" for
        // our purposes: nothing has ever been persisted.
        return false;
    }
    bool found = prefs.isKey(KEY);
    if (found) {
        *out = prefs.getUInt(KEY, 0);
    }
    prefs.end();
    return found;
}

bool store(uint32_t mark) {
    Preferences prefs;
    if (!prefs.begin(NAMESPACE, /*readOnly=*/false)) {
        return false;
    }
    size_t written = prefs.putUInt(KEY, mark);
    prefs.end();
    return written == sizeof(mark);
}

}  // namespace nvs
}  // namespace storage
