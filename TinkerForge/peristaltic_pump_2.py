"""
Peristaltic Pump 2 Base Unit test application.

This module provides reusable APIs to initialize, configure, move,
home, stop, and run measurement movement for Peristaltic Pump 2.

Important design rules used in this file:
    1. Every public function is protected with try/except.
    2. The stepper object is validated before use.
    3. Motor movement loops include timeout protection to avoid infinite blocking.
    4. On error, the motor is safely disabled wherever possible.

UID: PUMP2_UID from Bricklet_ID_Configuration
"""

import time

from tinkerforge.bricklet_silent_stepper_v2 import BrickletSilentStepperV2
from TinkerForge.Bricklet_ID_Configuration import (
    PUMP2_UID,
    PUMP2_MOTOR_CONFIG,
    PUMP2_UPPER_LIMIT,
    PUMP2_LOWER_LIMIT,
    PUMP2_STEP_RESOLUTION,
)


# ====================================================
# GLOBAL STEPPER OBJECT
# ====================================================

# This object is created once during initialization and reused by all APIs.
stepper = None


# ====================================================
# INTERNAL HELPER FUNCTIONS
# ====================================================

def _is_stepper_initialized():
    """
    Check whether the global stepper object is initialized.

    Returns:
        bool: True if initialized, False otherwise.
    """
    global stepper

    if stepper is None:
        print("ERROR: Peristaltic Pump 2 stepper is not initialized.")
        return False

    return True


def _safe_disable_stepper():
    """
    Safely stop and disable the stepper motor.

    This helper is used inside exception paths also. It catches its own
    exceptions so that original errors are not hidden by cleanup failures.

    Returns:
        None
    """
    global stepper

    try:
        if stepper is not None:
            stepper.stop()
            stepper.set_enabled(False)
    except Exception as error:
        print(f"ERROR: Failed to safely disable Peristaltic Pump 2 stepper: {error}")


# ====================================================
# INITIALIZATION
# ====================================================

def peristaltic_pump_2_initialize_stepper(ipcon):
    """
    Initialize the Peristaltic Pump 2 Silent Stepper Bricklet.

    Args:
        ipcon: Active Tinkerforge IPConnection object.

    Returns:
        BrickletSilentStepperV2 | None: Stepper object on success, None on failure.
    """
    global stepper

    try:
        # Avoid creating the same Bricklet object multiple times.
        if stepper is not None:
            return stepper

        stepper = BrickletSilentStepperV2(PUMP2_UID, ipcon)
        if not peristaltic_pump_2_configure_stepper():
            stepper = None
            return None

        print("Peristaltic Pump 2 Stepper Initialized")
        return stepper

    except Exception as error:
        print(f"ERROR: Peristaltic Pump 2 stepper initialization failed: {error}")
        stepper = None
        return None


def peristaltic_pump_2_configure_stepper():
    """
    Configure motor current, velocity, acceleration, deceleration, and step resolution.

    Returns:
        bool: True on success, False on failure.
    """
    global stepper

    try:
        if not _is_stepper_initialized():
            return False

        # Convert configured resolution value into the Tinkerforge constant name.
        # Example: PUMP2_STEP_RESOLUTION = 64 -> STEP_RESOLUTION_64
        try:
            resolution = getattr(
                BrickletSilentStepperV2,
                f"STEP_RESOLUTION_{PUMP2_STEP_RESOLUTION}",
            )
        except AttributeError:
            print(f"ERROR: Invalid step resolution: {PUMP2_STEP_RESOLUTION}")
            return False

        stepper.set_step_configuration(resolution, 0)
        stepper.set_motor_current(PUMP2_MOTOR_CONFIG["run_current"])
        stepper.set_max_velocity(PUMP2_MOTOR_CONFIG["max_velocity"])
        stepper.set_speed_ramping(
            PUMP2_MOTOR_CONFIG["acceleration"],
            PUMP2_MOTOR_CONFIG["deceleration"],
        )

        print("Peristaltic Pump 2 motor configured.")
        return True

    except Exception as error:
        print(f"ERROR: Peristaltic Pump 2 motor configuration failed: {error}")
        _safe_disable_stepper()
        return False


# ====================================================
# STATUS
# ====================================================

def peristaltic_pump_2_status():
    """
    Read whether the Peristaltic Pump 2 stepper motor is enabled.

    Returns:
        bool | None: True/False if read succeeds, None on failure.
    """
    global stepper

    try:
        if not _is_stepper_initialized():
            return None

        return stepper.get_enabled()

    except Exception as error:
        print(f"ERROR: Failed to read Peristaltic Pump 2 status: {error}")
        return None


# ====================================================
# OFF
# ====================================================

def peristaltic_pump_2_off():
    """
    Stop and disable the Peristaltic Pump 2 stepper motor.

    Returns:
        bool: True on success, False on failure.
    """
    try:
        if not _is_stepper_initialized():
            return False

        _safe_disable_stepper()
        print("Peristaltic Pump 2 is turned off")
        return True

    except Exception as error:
        print(f"ERROR: Failed to turn off Peristaltic Pump 2: {error}")
        _safe_disable_stepper()
        return False


# ====================================================
# START HOME
# ====================================================

def peristaltic_pump_2_start_home(timeout=20):
    """
    Move the pump towards the home sensor and set current position to zero.

    Args:
        timeout (int | float): Maximum allowed homing time in seconds.

    Returns:
        bool: True if home is reached, False otherwise.
    """
    global stepper

    try:
        if not _is_stepper_initialized():
            return False

        stepper.set_enabled(True)

        # Move enough steps to reach the home sensor. Direction depends on the
        # mechanical setup and configured limit value.
        home_step = abs(PUMP2_UPPER_LIMIT)
        stepper.set_steps(home_step)

        start_time = time.time()

        while True:
            if (time.time() - start_time) > timeout:
                print("ERROR: Peristaltic Pump 2 homing timeout.")
                _safe_disable_stepper()
                return False

            gpio0_state, _ = stepper.get_gpio_state()

            # Home switch is assumed active LOW.
            if not gpio0_state:
                print(f"GPIO 0-state: {gpio0_state}")
                stepper.set_current_position(0)
                print("Peristaltic Pump 2 position set to zero")
                _safe_disable_stepper()
                time.sleep(0.2)
                return True

            time.sleep(0.05)

    except Exception as error:
        print(f"ERROR: Peristaltic Pump 2 start-home failed: {error}")
        _safe_disable_stepper()
        return False


# ====================================================
# HOME POSITION CHECK
# ====================================================

def peristaltic_pump_2_is_home_position():
    """
    Check whether Peristaltic Pump 2 is at the home position.

    Returns:
        bool: True if home switch is active, False otherwise.
    """
    global stepper

    try:
        if not _is_stepper_initialized():
            return False

        gpio0_state, _ = stepper.get_gpio_state()

        # The home sensor is assumed to be active LOW.
        return not gpio0_state

    except Exception as error:
        print(f"ERROR: Failed to read Peristaltic Pump 2 home sensor: {error}")
        return False


# ====================================================
# POSITION
# ====================================================

def peristaltic_pump_2_position():
    """
    Read current stepper motor position.

    Returns:
        int | None: Current position in steps if successful, None on failure.
    """
    global stepper

    try:
        if not _is_stepper_initialized():
            return None

        return stepper.get_current_position()

    except Exception as error:
        print(f"ERROR: Failed to read Peristaltic Pump 2 position: {error}")
        return None


# ====================================================
# BASIC MOVEMENT
# ====================================================

def peristaltic_pump_2_move_stepper(target_position, timeout=20):
    """
    Move Peristaltic Pump 2 to the requested absolute target position.

    Args:
        target_position (int): Target position in steps.
        timeout (int | float): Maximum allowed movement time in seconds.

    Returns:
        bool: True if target is reached, False otherwise.
    """
    global stepper

    try:
        if not _is_stepper_initialized():
            return False

        if target_position > PUMP2_UPPER_LIMIT or target_position < PUMP2_LOWER_LIMIT:
            print(
                f"ERROR: Position out of range "
                f"({PUMP2_LOWER_LIMIT} to {PUMP2_UPPER_LIMIT})!"
            )
            return False

        stepper.set_enabled(True)
        stepper.set_target_position(target_position)

        start_time = time.time()

        while stepper.get_current_position() != stepper.get_target_position():
            if (time.time() - start_time) > timeout:
                print("ERROR: Peristaltic Pump 2 movement timeout.")
                _safe_disable_stepper()
                return False

            time.sleep(0.1)

        current_position = stepper.get_current_position()
        _safe_disable_stepper()

        print(f"Movement complete. Current Position: {current_position} steps.")
        return True

    except Exception as error:
        print(f"ERROR: Peristaltic Pump 2 movement failed: {error}")
        _safe_disable_stepper()
        return False


def peristaltic_pump_2_home_stepper(timeout=20):
    """
    Home the stepper by moving towards zero/home and resetting current position.

    Args:
        timeout (int | float): Maximum allowed homing time in seconds.

    Returns:
        bool: True if homed successfully, False otherwise.
    """
    global stepper

    try:
        if not _is_stepper_initialized():
            return False

        print("Starting Peristaltic Pump 2 homing process...")

        if peristaltic_pump_2_is_home_position():
            stepper.set_current_position(0)
            print("Already reached home position.")
            return True

        stepper.set_enabled(True)
        stepper.set_target_position(0)

        start_time = time.time()

        while stepper.get_current_position() != stepper.get_target_position():
            if (time.time() - start_time) > timeout:
                print("ERROR: Peristaltic Pump 2 home-stepper timeout.")
                _safe_disable_stepper()
                return False

            if peristaltic_pump_2_is_home_position():
                stepper.set_current_position(0)
                _safe_disable_stepper()
                print("Reached home position.")
                return True

            time.sleep(0.1)

        _safe_disable_stepper()

        if peristaltic_pump_2_is_home_position():
            stepper.set_current_position(0)
            print("Reached home position.")
            return True

        print("ERROR: Peristaltic Pump 2 is not in home position.")
        return False

    except Exception as error:
        print(f"ERROR: Peristaltic Pump 2 homing failed: {error}")
        _safe_disable_stepper()
        return False


# ====================================================
# CONTINUOUS FORWARD
# ====================================================

def peristaltic_pump_2_forward(user_velocity):
    """
    Run Peristaltic Pump 2 continuously in the forward direction.

    Args:
        user_velocity (int): Stepper velocity in steps/second.

    Returns:
        bool: True on success, False on failure.
    """
    global stepper

    try:
        if not _is_stepper_initialized():
            return False

        stepper.set_enabled(True)
        stepper.set_max_velocity(user_velocity)
        stepper.drive_forward()

        print("Peristaltic Pump 2 moving continuously FORWARD")
        return True

    except Exception as error:
        print(f"ERROR: Peristaltic Pump 2 forward movement failed: {error}")
        _safe_disable_stepper()
        return False


# ====================================================
# CONTINUOUS BACKWARD
# ====================================================

def peristaltic_pump_2_backward(user_velocity):
    """
    Run Peristaltic Pump 2 continuously in the backward direction.

    Args:
        user_velocity (int): Stepper velocity in steps/second.

    Returns:
        bool: True on success, False on failure.
    """
    global stepper

    try:
        if not _is_stepper_initialized():
            return False

        stepper.set_enabled(True)
        stepper.set_max_velocity(user_velocity)
        stepper.drive_backward()

        print("Peristaltic Pump 2 moving continuously BACKWARD")
        return True

    except Exception as error:
        print(f"ERROR: Peristaltic Pump 2 backward movement failed: {error}")
        _safe_disable_stepper()
        return False


# ====================================================
# STOP MOTOR
# ====================================================

def peristaltic_pump_2_stop():
    """
    Stop and disable Peristaltic Pump 2 motor.

    Returns:
        bool: True on success, False on failure.
    """
    try:
        if not _is_stepper_initialized():
            return False

        _safe_disable_stepper()
        print("Peristaltic Pump 2 STOPPED")
        return True

    except Exception as error:
        print(f"ERROR: Failed to stop Peristaltic Pump 2: {error}")
        _safe_disable_stepper()
        return False


# ====================================================
# MEASUREMENT
# ====================================================

def peristaltic_pump_2_measurement(timeout=10):
    """
    Move Peristaltic Pump 2 to the configured measurement position.

    Args:
        timeout (int | float): Maximum allowed movement time in seconds.

    Returns:
        bool: True if measurement position is reached, False otherwise.
    """
    global stepper

    try:
        if not _is_stepper_initialized():
            return False

        print("Starting Peristaltic Pump 2 Measurement...")

        current_position = stepper.get_current_position()
        print(f"Current Position: {current_position}")

        # Reject unsafe movement if current position is already beyond max limit.
        if not peristaltic_pump_2_is_home_position():
            if current_position > PUMP2_UPPER_LIMIT:
                print("ERROR: Current position beyond MAX limit.")
                _safe_disable_stepper()
                return False

        stepper.set_enabled(True)
        stepper.set_target_position(PUMP2_UPPER_LIMIT)

        start_time = time.time()

        while stepper.get_current_position() < PUMP2_UPPER_LIMIT:
            if (time.time() - start_time) > timeout:
                print("ERROR: Peristaltic Pump 2 measurement move timeout.")
                _safe_disable_stepper()
                return False

            time.sleep(0.05)

        _safe_disable_stepper()
        print("Measurement position reached successfully.")
        return True

    except Exception as error:
        print(f"ERROR: Peristaltic Pump 2 measurement failed: {error}")
        _safe_disable_stepper()
        return False
