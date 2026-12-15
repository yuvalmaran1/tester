"""Manual control plugins for the Smart Sensor Board example tester.

Shows how to wrap standalone instrument drivers in :class:`tester.ManualControl`
subclasses without coupling the drivers themselves to the tester framework.
"""
from __future__ import annotations

from enum import Enum
from typing import Annotated

from pydantic import Field
from tester import ManualControl, manual_action, manual_console, manual_reading

from instruments.simulated_instruments import (
    SimulatedDMM,
    SimulatedDUT,
    SimulatedPSU,
)


class RailChannel(str, Enum):
    V3_3 = "3v3"
    V1_8 = "1v8"
    V5_0 = "5v"


class SimulatedPsuControl(ManualControl):
    """Manual control panel for the simulated bench power supply."""

    id = "psu"
    name = "Power Supply"
    description = "Set voltage/current limits, toggle output, monitor live readings, or send SCPI commands."
    poll_interval_s = 1.5

    def __init__(self, psu: SimulatedPSU) -> None:
        super().__init__()
        self._psu = psu

    @manual_reading("Output Enabled", order=1)
    def output_enabled(self) -> bool:
        return self._psu._enabled

    @manual_reading("Measured Voltage", unit="V", order=2)
    def voltage(self) -> float:
        return round(self._psu.measure_voltage("main"), 4) if self._psu._enabled else 0.0

    @manual_reading("Measured Current", unit="mA", order=3)
    def current(self) -> float:
        return round(self._psu.measure_current_ma("idle"), 2) if self._psu._enabled else 0.0

    @manual_action("Set Voltage", description="Program the output voltage setpoint.", order=1)
    def set_voltage(
        self,
        volts: Annotated[float, Field(ge=0.0, le=30.0, title="Voltage (V)")] = 5.0,
    ) -> float:
        self._psu.set_voltage(volts)
        return volts

    @manual_action("Set Current Limit", description="Program the current limit setpoint.", order=2)
    def set_current_limit(
        self,
        amps: Annotated[float, Field(ge=0.0, le=5.0, title="Current Limit (A)")] = 1.0,
    ) -> float:
        self._psu.set_current_limit(amps)
        return amps

    @manual_action("Enable Output", description="Close the output relay and power the DUT.", order=3)
    def enable(self) -> dict:
        self._psu.enable()
        return {"enabled": True, "set_voltage_v": self._psu._set_voltage}

    @manual_action("Disable Output", description="Turn off the power supply output.", danger=True, order=4)
    def disable(self) -> dict:
        self._psu.disable()
        return {"enabled": False}

    @manual_console("SCPI Console", placeholder="*IDN? | MEAS:VOLT? | MEAS:CURR? | OUTP ON | OUTP OFF")
    def scpi(self, command: str) -> str:
        cmd = command.strip().upper()
        if cmd == "*IDN?":
            return f"ExampleCorp,SimulatedPSU,{self._psu.ip},1.0"
        if cmd == "MEAS:VOLT?":
            return f"{self.voltage():.4f}"
        if cmd == "MEAS:CURR?":
            return f"{self.current():.2f}"
        if cmd == "OUTP ON":
            self._psu.enable()
            return "OK"
        if cmd == "OUTP OFF":
            self._psu.disable()
            return "OK"
        raise ValueError(f"Unsupported simulated SCPI command: {command}")

    def safe_state(self) -> None:
        self._psu.disable()


class SimulatedDmmControl(ManualControl):
    """Manual control panel for the simulated digital multimeter."""

    id = "dmm"
    name = "Digital Multimeter"
    description = "Independent DC voltage measurements on the 3.3 V, 1.8 V, and 5.0 V rails."
    poll_interval_s = 2.0

    def __init__(self, dmm: SimulatedDMM) -> None:
        super().__init__()
        self._dmm = dmm

    @manual_reading("3.3 V Rail", unit="V", order=1)
    def rail_3v3(self) -> float:
        return round(self._dmm.measure_dc_voltage("3v3"), 4)

    @manual_reading("1.8 V Rail", unit="V", order=2)
    def rail_1v8(self) -> float:
        return round(self._dmm.measure_dc_voltage("1v8"), 4)

    @manual_reading("5.0 V Rail", unit="V", order=3)
    def rail_5v0(self) -> float:
        return round(self._dmm.measure_dc_voltage("5v"), 4)

    @manual_action("Measure DC Voltage", description="Take a single reading on the selected rail.", order=1)
    def measure_channel(
        self,
        channel: Annotated[RailChannel, Field(title="Rail Channel")] = RailChannel.V3_3,
    ) -> dict:
        return {"channel": channel.value, "volts": round(self._dmm.measure_dc_voltage(channel.value), 4)}


class SimulatedDutControl(ManualControl):
    """Manual control panel for the Smart Sensor Board DUT interface."""

    id = "dut"
    name = "Smart Sensor DUT"
    description = "Read firmware identity, on-chip sensors, and run memory diagnostics directly."

    def __init__(self, dut: SimulatedDUT) -> None:
        super().__init__()
        self._dut = dut

    @manual_reading("Temperature", unit="°C", group="Sensors", order=1)
    def temperature(self) -> float:
        return round(self._dut.get_temperature_c(), 2)

    @manual_reading("Humidity", unit="%RH", group="Sensors", order=2)
    def humidity(self) -> float:
        return round(self._dut.get_humidity_pct(), 2)

    @manual_action("Read Firmware Versions", group="Identity", order=1)
    def versions(self) -> dict:
        return {
            "firmware": self._dut.get_firmware_version(),
            "bootloader": self._dut.get_bootloader_version(),
            "flash_crc_ok": self._dut.flash_crc_ok(),
        }

    @manual_action("RAM Self-Test", group="Memory", order=1)
    def ram_test(self) -> dict:
        return {"passed": self._dut.ram_test()}

    @manual_action("EEPROM Write/Verify", group="Memory", order=2)
    def eeprom_test(self) -> dict:
        return {"passed": self._dut.eeprom_write_verify()}

    @manual_action(
        "Flash Write/Verify",
        group="Memory",
        description="Erase, write, and verify the DUT test flash sector.",
        confirm="This will overwrite the DUT test flash sector. Continue?",
        danger=True,
        order=3,
    )
    def flash_test(self) -> dict:
        return {"passed": self._dut.flash_write_verify()}
