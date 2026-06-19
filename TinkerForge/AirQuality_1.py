"""
AirQuality_1.py

AirQuality Bricklet 1 unit-test / reusable API module.

This module provides helper APIs to initialize, read, monitor, and test the
AirQuality Bricklet configured by ``AirQuality1_UID``.

Design goals:
    1. Keep the existing public function names unchanged.
    2. Add proper comments and docstrings.
    3. Protect every hardware-facing function with try/except handling.
    4. Return safe default values when the Bricklet is disconnected or fails.
    5. Avoid application crashes during unit testing or runtime reconnection.

Note:
    Tinkerforge AirQuality ``get_all_values()`` returns:
        [0] IAQ index
        [1] IAQ accuracy
        [2] Temperature
        [3] Humidity
        [4] Air pressure
"""

from tinkerforge.bricklet_air_quality import BrickletAirQuality
from tinkerforge.ip_connection import IPConnection

from TinkerForge.tforge_con import create_connection
from TinkerForge.Bricklet_ID_Configuration import AirQuality1_UID
import integrate


# ====================================================
# GLOBAL STATE
# ====================================================

reinit = False
ipcon = None


# ====================================================
# INTERNAL HELPERS
# ====================================================

def aq1_is_valid(aq):
    """
    Validate the AirQuality Bricklet object before accessing hardware.

    Args:
        aq (BrickletAirQuality): AirQuality Bricklet object.

    Returns:
        bool: True if the object appears valid, otherwise False.
    """
    if aq is None:
        print("ERROR: AirQuality1 Bricklet object is None.")
        return False

    return True


def aq1_get_values_safe(aq):
    """
    Safely read all values from the AirQuality Bricklet.

    Args:
        aq (BrickletAirQuality): AirQuality Bricklet object.

    Returns:
        tuple | None:
            Returns tuple:
                (iaq_index, accuracy, temperature, humidity, air_pressure)
            Returns None if reading fails.
    """
    try:
        if not aq1_is_valid(aq):
            return None

        return aq.get_all_values()

    except Exception as e:
        print(f"ERROR: Failed to read AirQuality1 values ({AirQuality1_UID}): {e}")
        return None


def aq1_accuracy_to_text(accuracy):
    """
    Convert IAQ accuracy value to readable text.

    Args:
        accuracy (int): IAQ accuracy value from Bricklet.

    Returns:
        str: Accuracy description.
    """
    try:
        if accuracy == BrickletAirQuality.ACCURACY_UNRELIABLE:
            return "Unreliable"
        if accuracy == BrickletAirQuality.ACCURACY_LOW:
            return "Low"
        if accuracy == BrickletAirQuality.ACCURACY_MEDIUM:
            return "Medium"
        if accuracy == BrickletAirQuality.ACCURACY_HIGH:
            return "High"

        return "Unknown"

    except Exception as e:
        print(f"ERROR: Failed to decode AirQuality1 accuracy: {e}")
        return "Unknown"


# ====================================================
# INDIVIDUAL READ APIs
# ====================================================

def aq1_get_iaq_index(aq):
    """
    Read IAQ index from AirQuality1 Bricklet.

    Args:
        aq (BrickletAirQuality): AirQuality Bricklet object.

    Returns:
        float: IAQ index. Returns 0.0 on failure.
    """
    try:
        values = aq1_get_values_safe(aq)
        if values is None:
            return 0.0

        iaq_index = values[0] / 100.0
        print(f"IAQ Index: {iaq_index:.2f}")
        return iaq_index

    except Exception as e:
        print(f"ERROR: aq1_get_iaq_index failed ({AirQuality1_UID}): {e}")
        return 0.0


def aq1_get_accuracy(aq):
    """
    Read IAQ accuracy from AirQuality1 Bricklet.

    Args:
        aq (BrickletAirQuality): AirQuality Bricklet object.

    Returns:
        int: IAQ accuracy. Returns 0 on failure.
    """
    try:
        values = aq1_get_values_safe(aq)
        if values is None:
            return 0

        accuracy = values[1]
        print(f"Accuracy: {accuracy} ({aq1_accuracy_to_text(accuracy)})")
        return accuracy

    except Exception as e:
        print(f"ERROR: aq1_get_accuracy failed ({AirQuality1_UID}): {e}")
        return 0


def aq1_get_temperature(aq):
    """
    Read temperature from AirQuality1 Bricklet.

    Args:
        aq (BrickletAirQuality): AirQuality Bricklet object.

    Returns:
        float: Temperature in degree Celsius. Returns 0.0 on failure.
    """
    try:
        values = aq1_get_values_safe(aq)
        if values is None:
            return 0.0

        temperature = values[2] / 100.0
        print(f"Temperature: {temperature:.2f} °C")
        return temperature

    except Exception as e:
        print(f"ERROR: aq1_get_temperature failed ({AirQuality1_UID}): {e}")
        return 0.0


def aq1_get_humidity(aq):
    """
    Read humidity from AirQuality1 Bricklet.

    Args:
        aq (BrickletAirQuality): AirQuality Bricklet object.

    Returns:
        float: Relative humidity in %RH. Returns 0.0 on failure.
    """
    try:
        values = aq1_get_values_safe(aq)
        if values is None:
            return 0.0

        humidity = values[3] / 100.0
        print(f"Humidity: {humidity:.2f} %RH")
        return humidity

    except Exception as e:
        print(f"ERROR: aq1_get_humidity failed ({AirQuality1_UID}): {e}")
        return 0.0


def aq1_get_air_pressure(aq):
    """
    Read air pressure from AirQuality1 Bricklet.

    Args:
        aq (BrickletAirQuality): AirQuality Bricklet object.

    Returns:
        float: Air pressure in hPa. Returns 0.0 on failure.

    Important:
        Air pressure is index 4 in get_all_values(), not index 3.
    """
    try:
        values = aq1_get_values_safe(aq)
        if values is None:
            return 0.0

        air_pressure = values[4] / 100.0
        print(f"Air Pressure: {air_pressure:.2f} hPa")
        return air_pressure

    except Exception as e:
        print(f"ERROR: aq1_get_air_pressure failed ({AirQuality1_UID}): {e}")
        return 0.0


# ====================================================
# CALLBACK
# ====================================================

def cb_all_values(iaq_index, iaq_index_accuracy, temperature, humidity, air_pressure):
    """
    Callback for AirQuality Bricklet all-values update.

    Args:
        iaq_index (int): IAQ index scaled by 100.
        iaq_index_accuracy (int): IAQ accuracy enum.
        temperature (int): Temperature scaled by 100.
        humidity (int): Humidity scaled by 100.
        air_pressure (int): Air pressure scaled by 100.

    Returns:
        None
    """
    try:
        iaq_index_value = iaq_index / 100.0
        temperature_value = temperature / 100.0
        humidity_value = humidity / 100.0
        air_pressure_value = air_pressure / 100.0

        print(f"IAQ Index: {iaq_index_value:.2f}")
        print(f"IAQ Index Accuracy: {aq1_accuracy_to_text(iaq_index_accuracy)}")

        # Update shared integration layer values.
        integrate.set_air_quality_temperature(temperature_value)
        integrate.set_air_quality_humidity(humidity_value)
        integrate.set_air_quality_pressure(air_pressure_value)

        print(f"AIRQ Temperature: {temperature_value:.2f} °C")
        print(f"AIRQ Humidity: {humidity_value:.2f} %RH")
        print(f"Air Pressure: {air_pressure_value:.2f} hPa")

    except Exception as e:
        print(f"ERROR: AirQuality1 callback failed ({AirQuality1_UID}): {e}")


# ====================================================
# INITIALIZATION
# ====================================================

def aq1_initialize(ipcon):
    """
    Initialize AirQuality1 Bricklet and configure callback.

    Args:
        ipcon (IPConnection): Active Tinkerforge IPConnection object.

    Returns:
        BrickletAirQuality | None:
            Initialized AirQuality Bricklet object, or None on failure.
    """
    try:
        if ipcon is None:
            print("ERROR: IPConnection is None. Cannot initialize AirQuality1.")
            return None

        aq = BrickletAirQuality(AirQuality1_UID, ipcon)

        aq.register_callback(aq.CALLBACK_ALL_VALUES, cb_all_values)
        aq.set_all_values_callback_configuration(2000, False)

        print(f"AirQuality1 Bricklet initialized successfully. UID: {AirQuality1_UID}")
        return aq

    except Exception as e:
        print(f"ERROR: aq1_initialize failed ({AirQuality1_UID}): {e}")
        return None


def aq1_reinitialize(uid, device_id, enum_type, ipcon):
    """
    Reinitialize AirQuality1 Bricklet after Tinkerforge enumeration event.

    Args:
        uid (str): Enumerated device UID.
        device_id (int): Tinkerforge device identifier.
        enum_type (int): Enumeration event type.
        ipcon (IPConnection): Active Tinkerforge IPConnection object.

    Returns:
        bool: True if handled successfully, otherwise False.
    """
    global reinit

    try:
        if device_id != BrickletAirQuality.DEVICE_IDENTIFIER:
            return False

        if enum_type not in (
            IPConnection.ENUMERATION_TYPE_CONNECTED,
            IPConnection.ENUMERATION_TYPE_AVAILABLE,
        ):
            return False

        print(f"AirQuality1 Bricklet ({uid}) connected.")

        if reinit:
            print(f"Reinitializing AirQuality1 Bricklet ({uid}).")
            aq1_initialize(ipcon)

        reinit = True
        return True

    except Exception as e:
        print(f"ERROR: aq1_reinitialize failed ({uid}): {e}")
        return False


# ====================================================
# READINGS
# ====================================================

def aq1_get_all_readings(aq):
    """
    Read and print all AirQuality1 measurements.

    Args:
        aq (BrickletAirQuality): AirQuality Bricklet object.

    Returns:
        dict:
            Dictionary containing all readings. Returns safe default values
            if read fails.
    """
    default_readings = {
        "iaq_index": 0.0,
        "accuracy": 0,
        "temperature": 0.0,
        "humidity": 0.0,
        "air_pressure": 0.0,
    }

    try:
        values = aq1_get_values_safe(aq)
        if values is None:
            return default_readings

        iaq_index, accuracy, temperature, humidity, air_pressure = values

        readings = {
            "iaq_index": iaq_index / 100.0,
            "accuracy": accuracy,
            "temperature": temperature / 100.0,
            "humidity": humidity / 100.0,
            "air_pressure": air_pressure / 100.0,
        }

        print("\nCurrent AirQuality1 Readings:")
        print(f"  IAQ Index    : {readings['iaq_index']:.2f}")
        print(f"  Accuracy     : {readings['accuracy']} ({aq1_accuracy_to_text(accuracy)})")
        print(f"  Temperature  : {readings['temperature']:.2f} °C")
        print(f"  Humidity     : {readings['humidity']:.2f} %RH")
        print(f"  Air Pressure : {readings['air_pressure']:.2f} hPa")

        return readings

    except Exception as e:
        print(f"ERROR: aq1_get_all_readings failed ({AirQuality1_UID}): {e}")
        return default_readings


# ====================================================
# MENU
# ====================================================

def aq1_display_menu(aq):
    """
    Display command-line menu for AirQuality1 unit testing.

    Args:
        aq (BrickletAirQuality): AirQuality Bricklet object.

    Returns:
        None
    """
    try:
        while True:
            print("\nAirQuality1 Menu:")
            print("1. Show current readings")
            print("2. Exit")

            choice = input("Enter your choice (1-2): ").strip()

            if choice == "1":
                aq1_get_all_readings(aq)

            elif choice == "2":
                print("Exiting AirQuality1 Bricklet application.")
                break

            else:
                print("Invalid choice. Please select 1 or 2.")

    except KeyboardInterrupt:
        print("\nAirQuality1 menu interrupted by user.")

    except Exception as e:
        print(f"ERROR: aq1_display_menu failed: {e}")


# ====================================================
# MAIN
# ====================================================

def aq1_main():
    """
    Unit-test entry point for AirQuality1 Bricklet.

    Returns:
        bool: True if completed successfully, otherwise False.
    """
    global ipcon

    try:
        ipcon = create_connection()

        if ipcon is None:
            print("ERROR: Failed to create IPConnection.")
            return False

        if ipcon.get_connection_state() != IPConnection.CONNECTION_STATE_CONNECTED:
            ipcon.connect("192.168.150.15", 4223)
        else:
            print("Already connected to Brick Daemon.")

        aq = aq1_initialize(ipcon)
        if aq is None:
            print("ERROR: AirQuality1 initialization failed.")
            return False

        aq1_display_menu(aq)
        return True

    except Exception as e:
        print(f"ERROR: aq1_main failed: {e}")
        return False

    finally:
        try:
            if ipcon is not None:
                ipcon.disconnect()
                print("Disconnected from Brick Daemon.")

        except Exception as e:
            print(f"ERROR: Failed to disconnect IPConnection: {e}")


if __name__ == "__main__":
    aq1_main()
