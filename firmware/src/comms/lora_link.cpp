#include "comms/lora_link.h"

#include <Arduino.h>
#include <SPI.h>

#include "config.h"

namespace lora_link {

namespace {

// SX1276/77/78 reset timing (datasheet section 7.2.2): hold RESET low for
// at least 100 us, then wait at least 5 ms after release before the chip
// will accept SPI commands. Margins added on both since a probe like this
// should be robust rather than exactly minimal.
const uint32_t RESET_LOW_US = 200;
const uint32_t RESET_RECOVERY_MS = 10;

// 1 MHz is conservative - the SX1276/77/78 SPI interface supports up to
// 10 MHz, but there is no reason to run fast for a register probe, and a
// slower clock tolerates messier bring-up wiring (breadboard, long leads).
const uint32_t SPI_CLOCK_HZ = 1000000;

}  // namespace

void init() {
    pinMode(PIN_LORA_NSS, OUTPUT);
    digitalWrite(PIN_LORA_NSS, HIGH);  // deselected

    // Manual power-on reset pulse, independent of whatever state the module
    // was left in - important because this diagnostic may run after a
    // warm MCU reset without power having been removed from the module.
    pinMode(PIN_LORA_RESET, OUTPUT);
    digitalWrite(PIN_LORA_RESET, HIGH);
    delay(10);
    digitalWrite(PIN_LORA_RESET, LOW);
    delayMicroseconds(RESET_LOW_US);
    digitalWrite(PIN_LORA_RESET, HIGH);
    delay(RESET_RECOVERY_MS);

    SPI.begin(PIN_LORA_SCK, PIN_LORA_MISO, PIN_LORA_MOSI, PIN_LORA_NSS);
}

uint8_t read_register(uint8_t addr) {
    SPI.beginTransaction(SPISettings(SPI_CLOCK_HZ, MSBFIRST, SPI_MODE0));
    digitalWrite(PIN_LORA_NSS, LOW);

    // Bit 7 = 0 selects a read, per the SX1276/77/78 SPI protocol.
    SPI.transfer(addr & 0x7F);
    uint8_t value = SPI.transfer(0x00);

    digitalWrite(PIN_LORA_NSS, HIGH);
    SPI.endTransaction();

    return value;
}

}  // namespace lora_link
