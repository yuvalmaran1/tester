"""
example_tester.py
=================
Smart Sensor Board — Production Tester

A realistic reference implementation of the tester framework for a hypothetical
IoT "Smart Sensor Board" (Wi-Fi + BLE, temperature/humidity sensors, 3.3 V / 1.8 V
/ 5 V supply rails).

To adapt this for real hardware:
  1. Replace SimulatedPSU / SimulatedDMM / SimulatedDUT / SimulatedReferenceSensor
     with real instrument drivers (GPIB, USB-TMC, UART, etc.).
  2. Update SensorBoardStationConfig with the fields your hardware needs.
  3. Adjust tolerances in duts.json to match your DUT spec.

Run from the example_tester directory:
    python example_tester.py

Station maintenance: production programs need a passing "Daily Self-Test" (DUT
"Test Station") the same day, the PSU rail tests need "PSU Calibration" (log in
as admin) and the Sensors suite needs "Golden Unit Verification". Run those
first, untick the tests that need them, or use the admin override. See the
"calibrations" list in duts.json and tests/station_tests.py.
"""
from dataclasses import dataclass

from pydantic import Field

from tester import Tester
from tester.TesterConfig import TesterConfig
from tester.StationConfig import StationConfig
from tester.TestUtil import RunMetadata
from tester.paths import app_path, data_path

from instruments.simulated_instruments import (
    SimulatedPSU,
    SimulatedDMM,
    SimulatedDUT,
    SimulatedReferenceSensor,
)
from instruments.manual_controls import (
    SimulatedPsuControl,
    SimulatedDmmControl,
    SimulatedDutControl,
)


# ── Station configuration ──────────────────────────────────────────────────────
# Each test station supplies its own station.json with these values.
# The defaults below match the bundled station.json for a simulator run.

class SensorBoardStationConfig(StationConfig):
    """Per-station hardware addresses and calibration constants.

    In a multi-station factory each station has a different station.json;
    the Python code never changes between stations. Field titles and
    descriptions are shown in the Station Settings form of the web UI.
    """
    psu_address: str = Field("192.168.1.10", title="PSU address",
                             description="SCPI-over-LAN address of the power supply")
    dmm_address: str = Field("192.168.1.11", title="DMM address",
                             description="SCPI-over-LAN address of the multimeter")
    dut_port: str = Field("COM3", title="DUT port", description="Serial port of the DUT test jig",
                          pattern=r"^COM\d+$")
    reference_temp: float = Field(25.0, title="Reference temperature (°C)",
                                  description="Ambient temperature of the reference sensor", ge=-40, le=85)


# ── Assets dataclass ───────────────────────────────────────────────────────────
# One field per instrument.  Type annotations allow IDEs to auto-complete
# inside every _execute(self, config, assets: SensorBoardAssets, run_data).

@dataclass
class SensorBoardAssets:
    psu:       SimulatedPSU
    dmm:       SimulatedDMM
    dut:       SimulatedDUT
    reference: SimulatedReferenceSensor


# ── Tester subclass ────────────────────────────────────────────────────────────

class SensorBoardTester(Tester):
    """Production tester for the Smart Sensor Board.

    Before each run, set the unit serial number either via the UI "Unit Serial
    Number" input or programmatically::

        tester.serial_number = 'SN-2026-00001'

    The serial number and a SHA-256 hash of duts.json are recorded with every
    run for ISO 9001 traceability.
    """

    def __init__(self, ui: bool = True) -> None:
        # app_path: read-only program files; data_path: per-station data that survives
        # upgrades (C:\ProgramData\<app_id> when installed, this folder when run from source)
        cfg = TesterConfig(
            name="Smart Sensor Board Production Tester",
            description="Production test system for the Smart Sensor Board (Wi-Fi + BLE, temp/humidity)",
            version="1.0.0",
            db_config=data_path("TestDB.db"),
            duts_file=app_path("duts.json"),
            log_dir=None,
            ui=ui,
            station_config_file=data_path("station.json"),
            station_config_class=SensorBoardStationConfig,
            company_name="Example Corp",
            company_logo=app_path("assets", "company_logo.svg"),
        )
        super().__init__(cfg)

    def _init(self, station_config: SensorBoardStationConfig) -> SensorBoardAssets:
        """Open all instrument connections and return typed assets.

        Replace each Simulated* class with a real driver to move from
        simulation to production.
        """
        # Station-level metadata is stored with every run (DB + report). Real
        # drivers would read these from the instrument (e.g. *IDN?).
        RunMetadata().update({
            "psu": f"SimulatedPSU @ {station_config.psu_address}",
            "dmm": "SimulatedDMM SN-DMM-0001 (cal. due 2027-06-30)",
        })
        psu = SimulatedPSU(ip=station_config.psu_address)
        dmm = SimulatedDMM()
        dut = SimulatedDUT(port=station_config.dut_port)
        reference = SimulatedReferenceSensor(
            reference_temp=station_config.reference_temp
        )

        # Register manual control panels so admins can operate each instrument
        # directly from the sidebar's Manual Control menu.
        self.register_manual_control(SimulatedPsuControl(psu))
        self.register_manual_control(SimulatedDmmControl(dmm))
        self.register_manual_control(SimulatedDutControl(dut))

        return SensorBoardAssets(
            psu=psu,
            dmm=dmm,
            dut=dut,
            reference=reference,
        )


if __name__ == "__main__":
    # Serial number can be set from the UI or programmatically:
    # tester.serial_number = 'SN-2026-00001'
    SensorBoardTester()
