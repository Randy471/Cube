"""
Bricklet_ID_Configuration.py

Centralized Bricklet UID and hardware configuration loader.

This module loads the correct Config<version>.json file based on the MVP
version reported by SharedState. It exposes the same global variable names used
by the existing application modules, so this file can be used as a drop-in
replacement for the earlier Bricklet_ID_Configuration.py.

Main improvements:
    1. Proper function/class comments and docstrings.
    2. Defensive exception handling around path detection, MVP version parsing,
       JSON loading, and global configuration access.
    3. Helper APIs for safe nested JSON access.
    4. Fix for duplicated MasterBrick3_Device_Name assignment.
    5. Added MasterBrick4_Device_Name extraction.
    6. Safer MFC serial-port generation when UID is missing.
    7. Import-time failures are avoided where possible; missing configuration
       values are reported clearly instead of crashing the full application.
"""

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from PyQt5.QtCore import QObject


try:
    from SharedState import SharedState
except Exception as import_error:
    SharedState = None
    print(f"ERROR: Failed to import SharedState: {import_error}")


DEFAULT_MVP_VERSION = "1.0"
DEFAULT_CONFIG_FILE = "Config1.0.json"


# ====================================================
# PATH HANDLING
# ====================================================

def get_app_path() -> str:
    """
    Get application base path.

    The application can run either as a normal Python script or as a packaged
    executable. This function returns the directory where the configuration
    JSON files are expected to be present.

    Returns:
        str: Application base path.
    """
    try:
        if getattr(sys, "frozen", False):
            base_path = os.path.dirname(sys.executable)

            # In packaged mode, climb up until the CubexApp folder is reached.
            # A safety condition is added to avoid an infinite loop if the
            # expected folder name is not present in the path.
            previous_path = None
            while base_path and not base_path.endswith("CubexApp"):
                if previous_path == base_path:
                    break
                previous_path = base_path
                parent_path = os.path.dirname(base_path)
                if parent_path == base_path:
                    break
                base_path = parent_path
        else:
            base_path = os.path.dirname(os.path.abspath(__file__))

        return base_path

    except Exception as error:
        print(f"ERROR: Failed to determine application path: {error}")
        return os.getcwd()


# ====================================================
# CONFIGURATION CLASS
# ====================================================

class Bricklet_ID_Config(QObject):
    """
    Loads Bricklet ID and device configuration from the MVP JSON config file.

    Attributes:
        shared_state:
            SharedState instance, if available.
        mvp_version_full:
            Full MVP version string returned from SharedState.
        mvp_version:
            Extracted MVP version number used for config-file selection.
        config_file:
            Final JSON configuration file path used.
        config:
            Parsed JSON configuration dictionary.
    """

    def __init__(self) -> None:
        """
        Initialize Bricklet ID configuration.

        The constructor reads the MVP version, selects Config<version>.json,
        falls back to Config1.0.json if needed, and loads the JSON content.
        """
        super().__init__()

        self.shared_state = None
        self.mvp_version_full = ""
        self.mvp_version = DEFAULT_MVP_VERSION
        self.config_file: Optional[Path] = None
        self.config: Dict[str, Any] = {}

        try:
            self.mvp_version_full = self._read_mvp_version_full()
            self.mvp_version = self._extract_mvp_version(self.mvp_version_full)
            self.config_file = self._select_config_file(self.mvp_version)
            self.config = self._load_json_config(self.config_file)
            self._validate_loaded_config()

        except Exception as error:
            # This catch prevents a full application crash during import.
            # The individual global values below will safely become None.
            print(f"ERROR: Unexpected Bricklet configuration init failure: {error}")
            self.config = {}

    def _read_mvp_version_full(self) -> str:
        """
        Read the full MVP version string from SharedState.

        Returns:
            str: Full MVP version string. Defaults to MVP_1.0 on failure.
        """
        try:
            if SharedState is None:
                print("WARNING: SharedState unavailable. Defaulting MVP version to 1.0")
                return f"MVP_{DEFAULT_MVP_VERSION}"

            self.shared_state = SharedState()
            version_full = self.shared_state.get_MVP_Device_Version()

            if not version_full:
                print("WARNING: Empty MVP version from SharedState. Defaulting to 1.0")
                return f"MVP_{DEFAULT_MVP_VERSION}"

            print("Full MVP Version String:", version_full)
            return str(version_full)

        except Exception as error:
            print(f"ERROR: Failed to read MVP version from SharedState: {error}")
            return f"MVP_{DEFAULT_MVP_VERSION}"

    def _extract_mvp_version(self, version_full: str) -> str:
        """
        Extract only the numeric MVP version from the full version string.

        Example:
            "MVP_1.5" -> "1.5"

        Args:
            version_full: Full MVP version string.

        Returns:
            str: Extracted MVP version string.
        """
        try:
            version = str(version_full).split("_")[-1].strip()
            if not version:
                raise ValueError("empty version after parsing")

            print("MVP Version only:", version)
            return version

        except Exception as error:
            print(f"ERROR: Failed to extract MVP version: {error}. Defaulting to {DEFAULT_MVP_VERSION}")
            return DEFAULT_MVP_VERSION

    def _select_config_file(self, mvp_version: str) -> Path:
        """
        Select the JSON configuration file based on MVP version.

        Args:
            mvp_version: MVP version string.

        Returns:
            Path: Selected configuration file path.
        """
        try:
            base_path = Path(get_app_path())
            config_path = base_path / f"Config{mvp_version}.json"

            print(f"Looking for config file at: {config_path}")

            if not config_path.exists():
                print(
                    f"WARNING: Config file not found for MVP {mvp_version}. "
                    f"Loading default {DEFAULT_CONFIG_FILE}"
                )
                config_path = base_path / DEFAULT_CONFIG_FILE

            print("Loading configuration from:", config_path)
            return config_path

        except Exception as error:
            print(f"ERROR: Failed to select config file: {error}")
            return Path(get_app_path()) / DEFAULT_CONFIG_FILE

    def _load_json_config(self, config_file: Path) -> Dict[str, Any]:
        """
        Load and parse JSON configuration file.

        Args:
            config_file: JSON config file path.

        Returns:
            dict: Parsed JSON dictionary. Empty dict on failure.
        """
        try:
            with open(config_file, "r", encoding="utf-8") as file_obj:
                config_data = json.load(file_obj)

            if not isinstance(config_data, dict):
                print("ERROR: Configuration root must be a JSON object/dictionary")
                return {}

            print("Configuration loaded successfully")
            return config_data

        except FileNotFoundError:
            print("ERROR: Configuration file not found:", config_file)
        except json.JSONDecodeError as error:
            print(f"ERROR: Invalid JSON format in {config_file}: {error}")
        except PermissionError as error:
            print(f"ERROR: Permission denied while reading {config_file}: {error}")
        except Exception as error:
            print(f"ERROR: Unexpected error while loading config {config_file}: {error}")

        return {}

    def _validate_loaded_config(self) -> None:
        """
        Perform basic validation on loaded configuration.

        This function intentionally does not raise an exception. It only prints
        warnings so that the GUI/application can continue and report hardware
        issues clearly.
        """
        try:
            if not self.config:
                print("WARNING: Bricklet configuration is empty")
                return

            expected_sections = [
                "airQ",
                "dual_gen",
                "dual_relay",
                "N2_Gas",
                "MFC",
                "solenoid",
                "Pinch_Valve",
                "Thermocouple",
                "Master_Brick",
                "vialbase",
                "pump1",
                "pump2",
            ]

            for section in expected_sections:
                if section not in self.config:
                    print(f"WARNING: Missing configuration section: {section}")

        except Exception as error:
            print(f"ERROR: Failed during configuration validation: {error}")


# ====================================================
# SAFE CONFIG ACCESS HELPERS
# ====================================================

def cfg_get(config: Dict[str, Any], *keys: str, default: Any = None) -> Any:
    """
    Safely read nested values from the configuration dictionary.

    Args:
        config: Root configuration dictionary.
        *keys: Nested keys to access.
        default: Value returned when a key is missing or invalid.

    Returns:
        Any: Requested value or default.
    """
    try:
        value: Any = config
        for key in keys:
            if not isinstance(value, dict):
                return default
            value = value.get(key)
            if value is None:
                return default
        return value

    except Exception as error:
        print(f"ERROR: Failed to read config path {'/'.join(keys)}: {error}")
        return default


def make_mfc_serial_port(uid: Optional[str]) -> Optional[str]:
    """
    Build MFC serial port string from UID.

    Args:
        uid: MFC UID from configuration.

    Returns:
        str | None: Serial port string, or None if UID is missing.
    """
    try:
        if not uid:
            return None
        return f"localhost/4223/{uid}"

    except Exception as error:
        print(f"ERROR: Failed to create MFC serial port for UID {uid}: {error}")
        return None


# ====================================================
# GLOBAL CONFIG LOAD
# ====================================================

try:
    brick_config = Bricklet_ID_Config()
except Exception as error:
    print(f"ERROR: Failed to create Bricklet_ID_Config object: {error}")
    brick_config = None

CONFIG: Dict[str, Any] = brick_config.config if brick_config is not None else {}


# ====================================================
# AIR QUALITY
# ====================================================

AirQuality_UID = cfg_get(CONFIG, "airQ", "UID")
AirQuality_Callback_Period = cfg_get(CONFIG, "airQ", "Callback_Period")
AirQuality_Device_Name = cfg_get(CONFIG, "airQ", "Device_Name")

AirQuality1_UID = cfg_get(CONFIG, "AirQuality1", "AirQuality1_UID")
AirQuality1_Callback_Period = cfg_get(CONFIG, "AirQuality1", "Callback_Period")
AirQuality1_Device_Name = cfg_get(CONFIG, "AirQuality1", "Device_Name")


# ====================================================
# DUAL GENERATOR
# ====================================================

Dual_Gen_Relay_UID = cfg_get(CONFIG, "dual_gen", "UID")
DUAL_GEN_NUM_RELAYS = cfg_get(CONFIG, "dual_gen", "Number_of_relay")
Dual_Gen_Device_Name = cfg_get(CONFIG, "dual_gen", "Device_Name")


# ====================================================
# DUAL RELAY
# ====================================================

Dual_Relay_UID = cfg_get(CONFIG, "dual_relay", "UID")
DUAL_NUM_RELAYS = cfg_get(CONFIG, "dual_relay", "Number_of_relay")
Dual_Relay_Device_Name = cfg_get(CONFIG, "dual_relay", "Device_Name")


# ====================================================
# N2 GAS
# ====================================================

N2_GAS_UID = cfg_get(CONFIG, "N2_Gas", "N2_Gas_UID")
N2_GAS_PWM_FREQUENCY = cfg_get(CONFIG, "N2_Gas", "N2_GAS_PWM_FREQUENCY")
N2_GAS_ACCELERATION = cfg_get(CONFIG, "N2_Gas", "N2_GAS_ACCELERATION")
N2_GAS_DECELERATION = cfg_get(CONFIG, "N2_Gas", "N2_GAS_DECELERATION")
N2_GAS_VELOCITY = cfg_get(CONFIG, "N2_Gas", "N2_GAS_VELOCITY")
N2_GAS_FREQ_STEP = cfg_get(CONFIG, "N2_Gas", "N2_GAS_FREQ_STEP")
N2_Gas_Device_Name = cfg_get(CONFIG, "N2_Gas", "N2_Gas_Device_Name")


# ====================================================
# MFC
# ====================================================

MFC1_UID = cfg_get(CONFIG, "MFC", "MFC1", "UID")
MFC2_UID = cfg_get(CONFIG, "MFC", "MFC2", "UID")
MFC3_UID = cfg_get(CONFIG, "MFC", "MFC3", "UID")
MFC4_UID = cfg_get(CONFIG, "MFC", "MFC4", "UID")

MFC1_Device_Name = cfg_get(CONFIG, "MFC", "MFC1", "Device_Name")
MFC2_Device_Name = cfg_get(CONFIG, "MFC", "MFC2", "Device_Name")
MFC3_Device_Name = cfg_get(CONFIG, "MFC", "MFC3", "Device_Name")
MFC4_Device_Name = cfg_get(CONFIG, "MFC", "MFC4", "Device_Name")

mfc1_serial_port = make_mfc_serial_port(MFC1_UID)
mfc2_serial_port = make_mfc_serial_port(MFC2_UID)
mfc3_serial_port = make_mfc_serial_port(MFC3_UID)
mfc4_serial_port = make_mfc_serial_port(MFC4_UID)


# ====================================================
# SOLENOID
# ====================================================

SolenoidValve_Qrelay1_UID = cfg_get(CONFIG, "solenoid", "UID")
SV1_NUM_RELAYS = cfg_get(CONFIG, "solenoid", "Number_of_relay")
Solenoid_Device_Name = cfg_get(CONFIG, "solenoid", "Device_Name")


# ====================================================
# PINCH VALVE
# ====================================================

Pinch_Valve_Qrelay_UID = cfg_get(CONFIG, "Pinch_Valve", "Pinch_Valve_Qrelay_UID")
Pinch_Valve_NUM_RELAYS = cfg_get(CONFIG, "Pinch_Valve", "Pinch_Valve_NUM_RELAYS")
Pinch_Valve_Device_Name = cfg_get(CONFIG, "Pinch_Valve", "Device_Name")


# ====================================================
# THERMOCOUPLE
# ====================================================

ThermoCouple1_UID = cfg_get(CONFIG, "Thermocouple", "Thermocouple1", "UID")
Thermocouple1_Device_Name = cfg_get(CONFIG, "Thermocouple", "Thermocouple1", "Device_Name")

ThermoCouple2_UID = cfg_get(CONFIG, "Thermocouple", "Thermocouple2", "UID")
Thermocouple2_Device_Name = cfg_get(CONFIG, "Thermocouple", "Thermocouple2", "Device_Name")


# ====================================================
# MASTER BRICK
# ====================================================

MasterBrick1_UID = cfg_get(CONFIG, "Master_Brick", "Master_Brick1", "UID")
MasterBrick2_UID = cfg_get(CONFIG, "Master_Brick", "Master_Brick2", "UID")
MasterBrick3_UID = cfg_get(CONFIG, "Master_Brick", "Master_Brick3", "UID")
MasterBrick4_UID = cfg_get(CONFIG, "Master_Brick", "Master_Brick4", "UID")

MasterBrick1_Device_Name = cfg_get(CONFIG, "Master_Brick", "Master_Brick1", "Device_Name")
MasterBrick2_Device_Name = cfg_get(CONFIG, "Master_Brick", "Master_Brick2", "Device_Name")
MasterBrick3_Device_Name = cfg_get(CONFIG, "Master_Brick", "Master_Brick3", "Device_Name")
MasterBrick4_Device_Name = cfg_get(CONFIG, "Master_Brick", "Master_Brick4", "Device_Name")


# ====================================================
# VIAL BASE CONFIG
# ====================================================

Vial_Base_UID = cfg_get(CONFIG, "vialbase", "Vial_Base_UID")

VIAL_STEPS_PER_TURN = cfg_get(CONFIG, "vialbase", "VIAL_STEPS_PER_TURN")
VIAL_LEAD_SCREW_PITCH = cfg_get(CONFIG, "vialbase", "VIAL_LEAD_SCREW_PITCH")
VIAL_STEP_RESOLUTION = cfg_get(CONFIG, "vialbase", "VIAL_STEP_RESOLUTION")
VIAL_STEPS_PER_MM = cfg_get(CONFIG, "vialbase", "VIAL_STEPS_PER_MM")
VIAL_UPPER_LIMIT = cfg_get(CONFIG, "vialbase", "VIAL_UPPER_LIMIT")
VIAL_LOWER_LIMIT = cfg_get(CONFIG, "vialbase", "VIAL_LOWER_LIMIT")
VIAL_1_3RD_POSITION = cfg_get(CONFIG, "vialbase", "VIAL_1_3RD_POSITION")
VIAL_MOTOR_CONFIG = cfg_get(CONFIG, "vialbase", "VIAL_MOTOR_CONFIG", default={})

VIAL_MAX_VELOCITY = cfg_get(VIAL_MOTOR_CONFIG, "max_velocity")
VIAL_ACCELERATION = cfg_get(VIAL_MOTOR_CONFIG, "acceleration")
VIAL_DECELERATION = cfg_get(VIAL_MOTOR_CONFIG, "deceleration")
VIAL_RUN_CURRENT = cfg_get(VIAL_MOTOR_CONFIG, "run_current")
VIAL_STANDSTILL_CURRENT = cfg_get(VIAL_MOTOR_CONFIG, "standstill_current")
VIAL_POWER_DOWN_TIME = cfg_get(VIAL_MOTOR_CONFIG, "power_down_time")
VIAL_STEALTH_THRESHOLD = cfg_get(VIAL_MOTOR_CONFIG, "stealth_threshold")
VIAL_COOLSTEP_THRESHOLD = cfg_get(VIAL_MOTOR_CONFIG, "coolstep_threshold")
VIAL_CLASSIC_THRESHOLD = cfg_get(VIAL_MOTOR_CONFIG, "classic_threshold")


# ====================================================
# PUMP 1 CONFIG
# ====================================================

PUMP1_UID = cfg_get(CONFIG, "pump1", "PUMP1_UID")

PUMP1_STEPS_PER_TURN = cfg_get(CONFIG, "pump1", "PUMP1_STEPS_PER_TURN")
PUMP1_LEAD_SCREW_PITCH = cfg_get(CONFIG, "pump1", "PUMP1_LEAD_SCREW_PITCH")
PUMP1_STEP_RESOLUTION = cfg_get(CONFIG, "pump1", "PUMP1_STEP_RESOLUTION")
PUMP1_STEPS_PER_MM = cfg_get(CONFIG, "pump1", "PUMP1_STEPS_PER_MM")
PUMP1_UPPER_LIMIT = cfg_get(CONFIG, "pump1", "PUMP1_UPPER_LIMIT")
PUMP1_LOWER_LIMIT = cfg_get(CONFIG, "pump1", "PUMP1_LOWER_LIMIT")
PUMP1_1_3RD_POSITION = cfg_get(CONFIG, "pump1", "PUMP1_1_3RD_POSITION")
PUMP1_MOTOR_CONFIG = cfg_get(CONFIG, "pump1", "PUMP1_MOTOR_CONFIG", default={})

PUMP1_MAX_VELOCITY = cfg_get(PUMP1_MOTOR_CONFIG, "max_velocity")
PUMP1_ACCELERATION = cfg_get(PUMP1_MOTOR_CONFIG, "acceleration")
PUMP1_DECELERATION = cfg_get(PUMP1_MOTOR_CONFIG, "deceleration")
PUMP1_RUN_CURRENT = cfg_get(PUMP1_MOTOR_CONFIG, "run_current")
PUMP1_STANDSTILL_CURRENT = cfg_get(PUMP1_MOTOR_CONFIG, "standstill_current")
PUMP1_POWER_DOWN_TIME = cfg_get(PUMP1_MOTOR_CONFIG, "power_down_time")
PUMP1_STEALTH_THRESHOLD = cfg_get(PUMP1_MOTOR_CONFIG, "stealth_threshold")
PUMP1_COOLSTEP_THRESHOLD = cfg_get(PUMP1_MOTOR_CONFIG, "coolstep_threshold")
PUMP1_CLASSIC_THRESHOLD = cfg_get(PUMP1_MOTOR_CONFIG, "classic_threshold")


# ====================================================
# PUMP 2 CONFIG
# ====================================================

PUMP2_UID = cfg_get(CONFIG, "pump2", "PUMP2_UID")

PUMP2_STEPS_PER_TURN = cfg_get(CONFIG, "pump2", "PUMP2_STEPS_PER_TURN")
PUMP2_LEAD_SCREW_PITCH = cfg_get(CONFIG, "pump2", "PUMP2_LEAD_SCREW_PITCH")
PUMP2_STEP_RESOLUTION = cfg_get(CONFIG, "pump2", "PUMP2_STEP_RESOLUTION")
PUMP2_STEPS_PER_MM = cfg_get(CONFIG, "pump2", "PUMP2_STEPS_PER_MM")
PUMP2_UPPER_LIMIT = cfg_get(CONFIG, "pump2", "PUMP2_UPPER_LIMIT")
PUMP2_LOWER_LIMIT = cfg_get(CONFIG, "pump2", "PUMP2_LOWER_LIMIT")
PUMP2_1_3RD_POSITION = cfg_get(CONFIG, "pump2", "PUMP2_1_3RD_POSITION")
PUMP2_MOTOR_CONFIG = cfg_get(CONFIG, "pump2", "PUMP2_MOTOR_CONFIG", default={})

PUMP2_MAX_VELOCITY = cfg_get(PUMP2_MOTOR_CONFIG, "max_velocity")
PUMP2_ACCELERATION = cfg_get(PUMP2_MOTOR_CONFIG, "acceleration")
PUMP2_DECELERATION = cfg_get(PUMP2_MOTOR_CONFIG, "deceleration")
PUMP2_RUN_CURRENT = cfg_get(PUMP2_MOTOR_CONFIG, "run_current")
PUMP2_STANDSTILL_CURRENT = cfg_get(PUMP2_MOTOR_CONFIG, "standstill_current")
PUMP2_POWER_DOWN_TIME = cfg_get(PUMP2_MOTOR_CONFIG, "power_down_time")
PUMP2_STEALTH_THRESHOLD = cfg_get(PUMP2_MOTOR_CONFIG, "stealth_threshold")
PUMP2_COOLSTEP_THRESHOLD = cfg_get(PUMP2_MOTOR_CONFIG, "coolstep_threshold")
PUMP2_CLASSIC_THRESHOLD = cfg_get(PUMP2_MOTOR_CONFIG, "classic_threshold")


# ====================================================
# DEBUG / STANDALONE TEST
# ====================================================

if __name__ == "__main__":
    try:
        print("AirQuality_UID:", AirQuality_UID)
        print("AirQuality_Callback_Period:", AirQuality_Callback_Period)
        print("Dual_Relay_UID:", Dual_Relay_UID)
        print("Pinch_Valve_Qrelay_UID:", Pinch_Valve_Qrelay_UID)
        print("PUMP1_UID:", PUMP1_UID)
        print("PUMP2_UID:", PUMP2_UID)
    except Exception as error:
        print(f"ERROR: Failed during standalone configuration print: {error}")



# ====================================================
# DATABASE CONFIGURATION
# ====================================================

DATABASE_NAME = brick_config.config.get("Database", {}).get("Name", "DEV")
