// Power measurement via INA219 current/voltage sensors.
//
// Three sensors measure: PV panel (source), battery (storage), load (consumption).
// Stage 10 begins with load sensor only; others reserved for later stages.
//
// Adafruit INA219 datasheet: 16-bit ADC, 0.1Ω onboard shunt, ±3.2A range,
// I2C addressable via A0/A1 pins (four possible addresses per board).

#ifndef SENSORS_POWER_H
#define SENSORS_POWER_H

#include <stdint.h>

namespace sensors {

// Sensor readings: bus voltage (supply) and shunt current.
struct PowerReading {
    float bus_voltage_v;      // Supply voltage to the load (volts)
    float shunt_current_ma;   // Current through load (milliamps)
};

namespace power {

// Initialize I2C and the load sensor. Call once from setup().
// Returns true if sensor is found and responds, false if init fails.
bool init_load_sensor();

// Read current bus voltage and shunt current from load sensor.
// Safe to call every loop iteration. Returns false if I2C read fails.
bool read_load_sensor(PowerReading &out);

// Diagnostic: calculate expected current given measured voltage and load resistance.
// Used for validation: if actual ≈ expected, sensor is working correctly.
// load_ohms: resistance value (e.g., 220 for 220Ω test load)
inline float expected_current_ma(float measured_voltage_v, float load_ohms) {
    return (measured_voltage_v / load_ohms) * 1000.0f;  // V/R * 1000 to get mA
}

}  // namespace power

}  // namespace sensors

#endif  // SENSORS_POWER_H
