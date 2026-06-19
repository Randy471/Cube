#! python
# -*- coding: utf-8 -*-
"""
sensor_2_Argon_MFC.py

Manual unit-test application for Argon MFC.

This file intentionally keeps hardware execution inside main(), so importing it
from another module will not open the device automatically.
"""

import time

from TinkerForge.Bricklet_ID_Configuration import mfc3_serial_port
from MFC_def import Sfc6


FLOW_PERCENTAGES = (0, 30, 50, 100)
FLOW_STABILIZE_DELAY_SEC = 2.0
AVERAGE_SAMPLE_COUNT = 5


def _safe_read_average(mfc_sfc6: Sfc6, serial_port: str, sample_count: int = AVERAGE_SAMPLE_COUNT):
    """
    Read averaged measured flow value safely.

    Args:
        mfc_sfc6: Sfc6 wrapper object.
        serial_port: MFC serial-port string.
        sample_count: Number of values used for averaging.

    Returns:
        Averaged flow value, or None on failure.
    """
    try:
        value = mfc_sfc6.read_average_value(serial_port, sample_count)
        print(f"Average Flow = {value}")
        return value

    except Exception as exc:
        print(f"ERROR: Failed to read average flow: {exc}")
        return None


def _set_flow_percentage(mfc_sfc6: Sfc6, serial_port: str, percentage: float) -> bool:
    """
    Set MFC flow percentage and print measured values.

    Args:
        mfc_sfc6: Sfc6 wrapper object.
        serial_port: MFC serial-port string.
        percentage: Target flow percentage.

    Returns:
        True on success, otherwise False.
    """
    try:
        result = mfc_sfc6.setpoint_percentage(serial_port, percentage)
        if result != 1:
            print(f"ERROR: Failed to set MFC flow to {percentage}%.")
            return False

        print(f"Flow rate set to {percentage}%.")
        time.sleep(FLOW_STABILIZE_DELAY_SEC)

        raw_flow = mfc_sfc6.measure_raw_flow(serial_port)
        print(f"Raw Flow = {raw_flow}")

        _safe_read_average(mfc_sfc6, serial_port)
        return True

    except Exception as exc:
        print(f"ERROR: Failed while setting flow percentage {percentage}: {exc}")
        return False


def run_menu(mfc_sfc6: Sfc6, serial_port: str) -> None:
    """
    Show MFC unit-test menu.

    Args:
        mfc_sfc6: Connected Sfc6 wrapper.
        serial_port: MFC serial-port string.
    """
    while True:
        try:
            print("\nMFC Test Options:")
            print("1. MFC 0%")
            print("2. MFC 30%")
            print("3. MFC 50%")
            print("4. MFC 100%")
            print("5. Exit")

            choice = input("Enter your choice (1/2/3/4/5): ")

            if choice in ("1", "2", "3", "4"):
                percentage = FLOW_PERCENTAGES[int(choice) - 1]
                _set_flow_percentage(mfc_sfc6, serial_port, percentage)

            elif choice == "5":
                print("Exiting MFC test.")
                break

            else:
                print("Invalid choice. Please enter 1, 2, 3, 4, or 5.")

        except KeyboardInterrupt:
            print("\nMFC menu interrupted by user.")
            break

        except Exception as exc:
            print(f"ERROR: MFC menu failed: {exc}")


def main() -> None:
    """
    Connect to MFC, set calibration, and run manual menu.
    """
    serial_port = mfc3_serial_port
    mfc_sfc6 = Sfc6()

    try:
        rc = mfc_sfc6.connect(serial_port, baudrate=115200)
        if rc is not None:
            print(rc)
            return

        # Calibration index 4 is preserved from the original script.
        mfc_sfc6.set_calibration(serial_port, 4)
        run_menu(mfc_sfc6, serial_port)

    except Exception as exc:
        print(f"ERROR: MFC test failed: {exc}")

    finally:
        try:
            mfc_sfc6.disconnect(serial_port)
        except Exception as exc:
            print(f"ERROR: Failed to disconnect MFC: {exc}")


if __name__ == "__main__":
    main()
