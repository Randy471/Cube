"""
Peristaltic Pump 1 Base Unit test application.

This module provides reusable APIs to initialize, configure, home, move,
start, stop, and measure using Peristaltic Pump 1 connected through a
Tinkerforge Silent Stepper Bricklet 2.0.

UID: 2akw

Important design notes:
    1. Every public function is protected with try/except.
    2. Stepper access is guarded using _is_stepper_ready().
    3. Long-running movement loops include timeout protection to avoid
       the application hanging forever if the motor, Bricklet, GPIO, or
       cable connection fails.
    4. Functions return True/False or a useful value wherever possible.
"""

import time
from typing import Optional

from tinkerforge.bricklet_silent_stepper_v2 import BrickletSilentStepperV2
from TinkerForge.Bricklet_ID_Configuration import (
    PUMP1_UID,
    PUMP1_MOTOR_CONFIG,
    PUMP1_UPPER_LIMIT,
    PUMP1_LOWER_LIMIT,
    PUMP1_STEP_RESOLUTION,
)

# ====================================================
# GLOBAL STEPPER OBJECT
# ====================================================

stepper: Optional[BrickletSilentStepperV2] = None


# ====================================================
# INTERNAL HELPER FUNCTIONS
# ====================================================

def _is_stepper_ready() -> bool:
    """
    Check whether the global stepper object is initialized.

    Returns:
        bool: True if the stepper object is available, otherwise False.
    """
    if stepper is None:
        print("ERROR: Peristaltic Pump 1 stepper is not initialized.")
        return False

    return True


def _safe_disable_stepper() -> None:
    """
    Safely stop and disable the stepper.

    This helper is used inside exception handlers and timeout paths so that
    motor power is not left enabled after a failure.
    """
    global stepper

    if stepper is None:
        return

    try:
        stepper.stop()
        stepper.set_enabled(False)
    except Exception as exc:
        print(f"WARNING: Failed to safely disable Peristaltic Pump 1 stepper: {exc}")


def _validate_target_position(target_position: int) -> bool:
    """
    Validate whether the requested target position is within configured limits.

    Args:
        target_position (int): Target stepper position in steps.

    Returns:
        bool: True if the target is valid, otherwise False.
    """
    if target_position > PUMP1_UPPER_LIMIT or target_position < PUMP1_LOWER_LIMIT:
        print(
            f"ERROR: Position out of range. "
            f"Allowed range: {PUMP1_LOWER_LIMIT} to {PUMP1_UPPER_LIMIT}, "
            f"requested: {target_position}."
        )
        return False

    return True


# ====================================================
# INITIALIZATION
# ====================================================

def peristaltic_pump_1_initialize_stepper(ipcon):
    """
    Initialize the Peristaltic Pump 1 Silent Stepper Bricklet.

    Args:
        ipcon: Active Tinkerforge IPConnection object.

    Returns:
        BrickletSilentStepperV2 | None: Stepper object on success, None on failure.
    """
    global stepper

    try:
        if stepper is not None:
            return stepper

        stepper = BrickletSilentStepperV2(PUMP1_UID, ipcon)

        if not peristaltic_pump_1_configure_stepper():
            stepper = None
            return None

        print("Peristaltic Pump 1 Stepper Initialized")
        return stepper

    except Exception as exc:
        stepper = None
        print(f"ERROR: Peristaltic Pump 1 stepper initialization failed: {exc}")
        return None


def peristaltic_pump_1_configure_stepper() -> bool:
    """
    Configure step resolution, motor current, max velocity, and ramping.

    Returns:
        bool: True on success, False on failure.
    """
    global stepper

    try:
        if not _is_stepper_ready():
            return False

        try:
            resolution = getattr(
                BrickletSilentStepperV2,
                f"STEP_RESOLUTION_{PUMP1_STEP_RESOLUTION}",
            )
        except AttributeError:
            print(f"ERROR: Invalid step resolution: {PUMP1_STEP_RESOLUTION}")
            return False

        stepper.set_step_configuration(resolution, 0)
        stepper.set_motor_current(PUMP1_MOTOR_CONFIG["run_current"])
        stepper.set_max_velocity(PUMP1_MOTOR_CONFIG["max_velocity"])
        stepper.set_speed_ramping(
            PUMP1_MOTOR_CONFIG["acceleration"],
            PUMP1_MOTOR_CONFIG["deceleration"],
        )

        print("Peristaltic Pump 1 motor configured.")
        return True

    except KeyError as exc:
        print(f"ERROR: Missing motor configuration key: {exc}")
        return False

    except Exception as exc:
        print(f"ERROR: Failed to configure Peristaltic Pump 1 motor: {exc}")
        return False


# ====================================================
# STATUS
# ====================================================

def peristaltic_pump_1_status():
    """
    Read the enabled/disabled status of the stepper.

    Returns:
        bool | None: Stepper enabled state on success, None on failure.
    """
    global stepper

    try:
        if not _is_stepper_ready():
            return None

        return stepper.get_enabled()

    except Exception as exc:
        print(f"ERROR: Failed to read Peristaltic Pump 1 status: {exc}")
        return None


# ====================================================
# OFF / STOP
# ====================================================

def peristaltic_pump_1_off() -> bool:
    """
    Stop and disable the Peristaltic Pump 1 motor.

    Returns:
        bool: True on success, False on failure.
    """
    global stepper

    try:
        if not _is_stepper_ready():
            return False

        stepper.stop()
        stepper.set_enabled(False)

        print("Peristaltic Pump 1 is turned off")
        return True

    except Exception as exc:
        _safe_disable_stepper()
        print(f"ERROR: Failed to turn off Peristaltic Pump 1: {exc}")
        return False


def peristaltic_pump_1_stop() -> bool:
    """
    Stop the running motor and disable the stepper output.

    Returns:
        bool: True on success, False on failure.
    """
    global stepper

    try:
        if not _is_stepper_ready():
            return False

        stepper.stop()
        stepper.set_enabled(False)

        print("Peristaltic Pump 1 STOPPED")
        return True

    except Exception as exc:
        _safe_disable_stepper()
        print(f"ERROR: Failed to stop Peristaltic Pump 1: {exc}")
        return False


# ====================================================
# HOME POSITION / GPIO CHECK
# ====================================================

def peristaltic_pump_1_is_home_position() -> bool:
    """
    Check whether the pump is currently at the home position.

    GPIO0 is assumed to be connected to the home sensor/limit switch.
    The original logic treats gpio0_state == False as home position.

    Returns:
        bool: True if home position is detected, otherwise False.
    """
    global stepper

    try:
        if not _is_stepper_ready():
            return False

        gpio0_state, _ = stepper.get_gpio_state()

        # Home is active-low in the existing implementation.
        return not gpio0_state

    except Exception as exc:
        print(f"ERROR: Failed to read Peristaltic Pump 1 home GPIO state: {exc}")
        return False


def peristaltic_pump_1_start_home(timeout: float = 15.0) -> bool:
    """
    Move the pump toward the home sensor and reset current position to zero.

    Args:
        timeout (float): Maximum time in seconds allowed for homing.

    Returns:
        bool: True if home position is reached, False otherwise.
    """
    global stepper

    try:
        if not _is_stepper_ready():
            return False

        stepper.set_enabled(True)

        # Preserve the existing logic: move by the absolute upper-limit count.
        home_step = abs(PUMP1_UPPER_LIMIT)
        stepper.set_steps(home_step)

        start_time = time.time()

        while True:
            gpio0_state, _ = stepper.get_gpio_state()

            if not gpio0_state:
                print(f"GPIO0 state: {gpio0_state}")
                stepper.stop()
                stepper.set_enabled(False)
                stepper.set_current_position(0)
                print("Peristaltic Pump 1 position set to zero")
                return True

            if (time.time() - start_time) > timeout:
                print("ERROR: Peristaltic Pump 1 homing timeout.")
                _safe_disable_stepper()
                return False

            time.sleep(0.05)

    except Exception as exc:
        _safe_disable_stepper()
        print(f"ERROR: Peristaltic Pump 1 start-home failed: {exc}")
        return False


# ====================================================
# POSITION
# ====================================================

def peristaltic_pump_1_position():
    """
    Read the current stepper position.

    Returns:
        int | None: Current position in steps on success, None on failure.
    """
    global stepper

    try:
        if not _is_stepper_ready():
            return None

        return stepper.get_current_position()

    except Exception as exc:
        print(f"ERROR: Failed to read Peristaltic Pump 1 position: {exc}")
        return None


# ====================================================
# BASIC MOVEMENT
# ====================================================

def peristaltic_pump_1_move_stepper(target_position: int, timeout: float = 15.0) -> bool:
    """
    Move the pump to a requested target position.

    Args:
        target_position (int): Target stepper position in steps.
        timeout (float): Maximum time in seconds allowed for the movement.

    Returns:
        bool: True if movement completes, False on range error, timeout, or failure.
    """
    global stepper

    try:
        if not _is_stepper_ready():
            return False

        if not _validate_target_position(target_position):
            return False

        stepper.set_enabled(True)
        stepper.set_target_position(target_position)

        start_time = time.time()

        while stepper.get_current_position() != stepper.get_target_position():
            if (time.time() - start_time) > timeout:
                print("ERROR: Peristaltic Pump 1 movement timeout.")
                _safe_disable_stepper()
                return False

            time.sleep(0.1)

        stepper.set_enabled(False)
        print(f"Movement complete. Current Position: {stepper.get_current_position()} steps.")
        return True

    except Exception as exc:
        _safe_disable_stepper()
        print(f"ERROR: Peristaltic Pump 1 movement failed: {exc}")
        return False


def peristaltic_pump_1_home_stepper(timeout: float = 15.0) -> bool:
    """
    Home the pump by moving toward position zero until the home sensor is active.

    Args:
        timeout (float): Maximum time in seconds allowed for homing.

    Returns:
        bool: True if home is reached, False otherwise.
    """
    global stepper

    try:
        if not _is_stepper_ready():
            return False

        print("Starting Homing Process...")

        if peristaltic_pump_1_is_home_position():
            stepper.set_current_position(0)
            print("Already Reached Home Position.")
            return True

        stepper.set_enabled(True)
        stepper.set_target_position(0)

        start_time = time.time()

        while stepper.get_current_position() != stepper.get_target_position():
            if peristaltic_pump_1_is_home_position():
                stepper.stop()
                stepper.set_current_position(0)
                break

            if (time.time() - start_time) > timeout:
                print("ERROR: Peristaltic Pump 1 home-stepper timeout.")
                _safe_disable_stepper()
                return False

            time.sleep(0.1)

        stepper.set_enabled(False)

        if peristaltic_pump_1_is_home_position():
            stepper.set_current_position(0)
            print("Reached Home Position.")
            return True

        print("ERROR: Peristaltic Pump 1 is not in home position.")
        return False

    except Exception as exc:
        _safe_disable_stepper()
        print(f"ERROR: Peristaltic Pump 1 homing failed: {exc}")
        return False


# ====================================================
# CONTINUOUS FORWARD / BACKWARD
# ====================================================

def peristaltic_pump_1_forward(user_velocity: int) -> bool:
    """
    Start continuous forward rotation at the requested velocity.

    Args:
        user_velocity (int): Stepper velocity in steps/second.

    Returns:
        bool: True on success, False on failure.
    """
    global stepper

    try:
        if not _is_stepper_ready():
            return False

        if user_velocity <= 0:
            print("ERROR: Forward velocity must be greater than zero.")
            return False

        stepper.set_enabled(True)
        stepper.set_max_velocity(user_velocity)
        stepper.drive_forward()

        print("Peristaltic Pump 1 moving continuously FORWARD")
        return True

    except Exception as exc:
        _safe_disable_stepper()
        print(f"ERROR: Peristaltic Pump 1 forward movement failed: {exc}")
        return False


def peristaltic_pump_1_backward(user_velocity: int) -> bool:
    """
    Start continuous backward rotation at the requested velocity.

    Args:
        user_velocity (int): Stepper velocity in steps/second.

    Returns:
        bool: True on success, False on failure.
    """
    global stepper

    try:
        if not _is_stepper_ready():
            return False

        if user_velocity <= 0:
            print("ERROR: Backward velocity must be greater than zero.")
            return False

        stepper.set_enabled(True)
        stepper.set_max_velocity(user_velocity)
        stepper.drive_backward()

        print("Peristaltic Pump 1 moving continuously BACKWARD")
        return True

    except Exception as exc:
        _safe_disable_stepper()
        print(f"ERROR: Peristaltic Pump 1 backward movement failed: {exc}")
        return False


# ====================================================
# MEASUREMENT
# ====================================================

def peristaltic_pump_1_measurement(timeout: float = 10.0) -> bool:
    """
    Move the pump to the configured measurement/end position.

    Args:
        timeout (float): Maximum time in seconds allowed for the measurement move.

    Returns:
        bool: True if measurement position is reached, False otherwise.
    """
    global stepper

    try:
        if not _is_stepper_ready():
            return False

        print("Starting Peristaltic Pump 1 Measurement...")

        current_position = stepper.get_current_position()
        print(f"Current Position: {current_position}")

        if not peristaltic_pump_1_is_home_position():
            if current_position > PUMP1_UPPER_LIMIT:
                print("ERROR: Current position is beyond upper limit.")
                return False

            if current_position < PUMP1_LOWER_LIMIT:
                print("ERROR: Current position is below lower limit.")
                return False

        stepper.set_enabled(True)
        stepper.set_target_position(PUMP1_UPPER_LIMIT)

        start_time = time.time()

        while stepper.get_current_position() < PUMP1_UPPER_LIMIT:
            if (time.time() - start_time) > timeout:
                print("ERROR: Peristaltic Pump 1 measurement move timeout.")
                _safe_disable_stepper()
                return False

            time.sleep(0.05)

        stepper.set_enabled(False)
        print("Measurement position reached successfully.")
        return True

    except Exception as exc:
        _safe_disable_stepper()
        print(f"ERROR: Peristaltic Pump 1 measurement failed: {exc}")
        return False
