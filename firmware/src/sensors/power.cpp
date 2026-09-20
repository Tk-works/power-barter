#include "sensors/power.h"

#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_INA219.h>

#include "config.h"

namespace sensors {
namespace power {

// Load sensor I2C instance. Adafruit INA219 breakout defaults to 0x40 when
// A0/A1 pins are floating or tied to GND. If your breakout has different pin
// settings, adjust this address accordingly.
static Adafruit_INA219 load_sensor(0x40);

bool init_load_sensor() {
    // Initialize I2C on the pins specified in config.h.
    Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);

    // Initialize the sensor. This configures the shunt voltage range, bus
    // voltage range, ADC resolution, and operating mode. Adafruit's begin()
    // does all of this with sensible defaults.
    if (!load_sensor.begin()) {
        Serial.println("[power] Load sensor init FAILED - not found on I2C bus");
        return false;
    }

    Serial.println("[power] Load sensor initialized OK (address 0x40)");
    return true;
}

bool read_load_sensor(PowerReading &out) {
    // Read bus voltage (supply voltage to the load).
    out.bus_voltage_v = load_sensor.getBusVoltage_V();

    // Read shunt current. INA219 measures voltage across its onboard 0.1Ω
    // shunt and converts to current. Adafruit's library does the scaling.
    out.shunt_current_ma = load_sensor.getCurrent_mA();

    // Sanity check: both readings should be reasonable.
    // Bus voltage should be between 0 and ~20V for typical bench use.
    // Current should be non-negative (no reverse current in this config).
    if (out.bus_voltage_v < 0 || out.bus_voltage_v > 20.0f ||
        out.shunt_current_ma < 0) {
        Serial.printf("[power] Read failed - voltage=%.2fV current=%.1fmA (unreasonable)\n",
                      out.bus_voltage_v, out.shunt_current_ma);
        return false;
    }

    return true;
}

}  // namespace power
}  // namespace sensors
