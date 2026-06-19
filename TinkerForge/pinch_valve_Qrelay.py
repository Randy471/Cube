"""
Pinch Valve Qrelay Unit test application.

This module provides reusable APIs for controlling the Pinch Valve
Industrial Quad Relay Bricklet.

Hardware:
    Device : Tinkerforge Industrial Quad Relay Bricklet 2.0
    UID    : Pinch_Valve_Qrelay_UID from Bricklet_ID_Configuration

Notes:
    - Relay indexes are zero-based.
    - All hardware access functions are protected with try/except blocks.
    - Functions return True on success and False on failure wherever applicable.
"""

import integrate
from tinkerforge.bricklet_industrial_quad_relay_v2 import BrickletIndustrialQuadRelayV2
from TinkerForge.tforge_con import create_connection
from TinkerForge.Bricklet_ID_Configuration import Pinch_Valve_Qrelay_UID, Pinch_Valve_NUM_RELAYS
from tinkerforge.ip_connection import IPConnection

from TinkerForge.tforge_con import create_connection
from TinkerForge.Bricklet_ID_Configuration import (
    Pinch_Valve_Qrelay_UID,
    Pinch_Valve_NUM_RELAYS,
)


# ====================================================
# GLOBAL STATE
# ====================================================

# Used to detect whether the relay was already initialized once.
# During later enumeration events, this flag allows automatic reinitialization.
reinit = False


# ====================================================
# INTERNAL HELPER FUNCTIONS
# ====================================================

def _is_valid_relay_object(relay):
    """
    Validate that a relay object is available before accessing hardware.

    Args:
        relay: BrickletIndustrialQuadRelayV2 object.

    Returns:
        bool: True if relay object is valid, otherwise False.
    """
    if relay is None:
        print("ERROR: Pinch Valve relay object is None. Initialize relay first.")
        return False

    return True


def _is_valid_relay_index(relay_index):
    """
    Validate relay index range.

    Args:
        relay_index (int): Zero-based relay index.

    Returns:
        bool: True if relay index is valid, otherwise False.
    """
    if not isinstance(relay_index, int):
        print(f"ERROR: Relay index must be an integer. Received: {relay_index}")
        return False

    if relay_index < 0 or relay_index >= Pinch_Valve_NUM_RELAYS:
        print(
            f"ERROR: Relay index {relay_index} out of range. "
            f"Valid range: 0 to {Pinch_Valve_NUM_RELAYS - 1}"
        )
        return False

    return True


def _safe_all_relays_off(relay):
    """
    Best-effort safety helper to switch off all relays.

    Args:
        relay: BrickletIndustrialQuadRelayV2 object.

    Returns:
        bool: True if relays were switched off, otherwise False.
    """
    try:
        if not _is_valid_relay_object(relay):
            return False

        relay.set_value([False] * Pinch_Valve_NUM_RELAYS)
        return True

    except Exception as e:
        print(f"ERROR: Failed to switch OFF all pinch valve relays: {e}")
        return False


# ====================================================
# INITIALIZATION
# ====================================================

def pinch_valve_initialize_relay(ipcon):
    """
    Initialize the Pinch Valve Industrial Quad Relay Bricklet.

    Args:
        ipcon: Active Tinkerforge IPConnection object.

    Returns:
        BrickletIndustrialQuadRelayV2 | None:
            Relay object on success, None on failure.
    """
    try:
        if ipcon is None:
            print("ERROR: IPConnection object is None.")
            return None

        relay = BrickletIndustrialQuadRelayV2(Pinch_Valve_Qrelay_UID, ipcon)

        # Store relay object in shared integration layer for use by other modules.
        integrate.set_pinch_valve_relay(relay)
        print("Pinch Valve Qrelay initialized successfully.")
        return relay

    except Exception as e:
        print(f"ERROR: Failed to initialize Pinch Valve Qrelay: {e}")
        return None


def pinch_valve_reinitialize_relay(uid, device_id, enum_type, ipcon):
    """
    Reinitialize relay when Tinkerforge enumeration reports the device as connected.

    Args:
        uid (str): Enumerated device UID.
        device_id (int): Enumerated device identifier.
        enum_type (int): Enumeration event type.
        ipcon: Active Tinkerforge IPConnection object.

    Returns:
        bool: True when relay is available/reinitialized, otherwise False.
    """
    global reinit

    try:
        if device_id == BrickletIndustrialQuadRelayV2.DEVICE_IDENTIFIER:
            if enum_type in (
            IPConnection.ENUMERATION_TYPE_CONNECTED,
            IPConnection.ENUMERATION_TYPE_AVAILABLE
            ):
                

                print(f"💡Pinch Valve Qrelay ({uid}) connected.")

                if reinit == True:
                    print(f"🔄 Reinitializing Pinch Valve Qrelay ({uid}).")
                    pinch_valve_initialize_relay(ipcon)

                reinit = True


    except Exception as e:
        print(f"ERROR: Failed during Pinch Valve Qrelay reinitialization: {e}")
        return False


# ====================================================
# RELAY STATUS
# ====================================================

def pinch_valve_backflush_relay(relay):
    """
    Check whether the relay is currently in backflush state.

    Expected backflush state:
        Relay 0 = OFF
        Relay 1 = ON
        Relay 2 = ON
        Relay 3 = ON

    Args:
        relay: BrickletIndustrialQuadRelayV2 object.

    Returns:
        bool: True if relay state matches backflush state, otherwise False.
    """
    relay_states = [False, False, False, False]

    try:

        relay_states = list(relay.get_value())
        print(f"relay state of bkf : {relay_states}")

        backflush_states = [False, True, True, True]
        
        if relay_states == backflush_states:
            return True


    except Exception as e:
        
        print(f"Exception Backflush Relay States: {e}")
        return False
    return False



def pinch_valve_get_relay_status(relay):
    """
    Read current relay states.

    Args:
        relay: BrickletIndustrialQuadRelayV2 object.

    Returns:
        list[bool]: Relay state list. On failure, returns fail-safe ON-like state
                    [True, True, ...] to indicate unknown/unsafe status.
    """
    relay_states = [False, False]

    try:
        relay_states = relay.get_value()


    except Exception as e:
        print(f"Error fetching pinch valve relay status: {e}")
        relay_states = [True, True]
    return relay_states




# ====================================================
# INDIVIDUAL RELAY CONTROL
# ====================================================

def pinch_valve_turn_on_relay(relay, relay_index):
    """
    Turn ON a selected relay without changing other relay states.

    Args:
        relay: BrickletIndustrialQuadRelayV2 object.
        relay_index (int): Zero-based relay index.

    Returns:
        bool: True on success, False on failure.
    """
    try:

        relay_states = list(relay.get_value())
        relay_states[relay_index] = True
        relay.set_value(relay_states)

        print(f"✅ Relay {relay_index} is now ON.")


    except Exception as e:
        
        print(f"Error turning ON relay {relay_index}: {e}")

        return False 
    return True




def pinch_valve_turn_off_relay(relay, relay_index):
    """
    Turn OFF a selected relay without changing other relay states.

    Args:
        relay: BrickletIndustrialQuadRelayV2 object.
        relay_index (int): Zero-based relay index.

    Returns:
        bool: True on success, False on failure.
    """
    try:

        relay_states = list(relay.get_value())
        relay_states[relay_index] = False
        relay.set_value(relay_states)

        print(f"✅ Relay {relay_index} is now OFF.")


    except Exception as e:
        
        print(f"Error turning OFF relay {relay_index}: {e}")

        return False

    return True
# ====================================================
# BACKFLUSH CONTROL
# ====================================================

def pinch_valve_backflush_on(relay):
    """
    Enable backflush relay state.

    Backflush ON state:
        Relay 0 = OFF
        Relay 1 = ON
        Relay 2 = ON
        Relay 3 = ON

    Args:
        relay: BrickletIndustrialQuadRelayV2 object.

    Returns:
        bool: True on success, False on failure.
    """

    try:
        """
        relay_states_temp = relay.get_value()
        relay.set_value(relay_states)
        print("Backflush ON | Relay States:", relay_states)
        """
        pinch_valve_turn_on_relay(relay,0)

    except Exception as e:
        print(f"Exception Backflush ON Relay States: {e}")
        return False

    return True

def pinch_valve_backflush_off(relay):
    """
    Disable backflush and switch OFF all relay outputs.

    Args:
        relay: BrickletIndustrialQuadRelayV2 object.

    Returns:
        bool: True on success, False on failure.
    """
    relay_states = [False, False, False, False]

    try:
        """
        relay_states_temp = relay.get_value()
        relay.set_value(relay_states)
        print("Backflush OFF | Relay States:", relay_states)
        """
        pinch_valve_turn_off_relay(relay,0)
        
    except Exception as e:

        print(f"Exception Backflush OFF Relay States: {e}")
        return False

    return True

# ====================================================
# RELAY MENU
# ====================================================

def pinch_valve_relay_control_menu(relay):
    """
    Command-line relay control menu for manual relay testing.

    Args:
        relay: BrickletIndustrialQuadRelayV2 object.

    Returns:
        bool: True when menu exits normally, False on error.
    """

    while True:

        pinch_valve_get_relay_status(relay)
        print("\n🔹 Pinch Valve Relay Control Menu:")

        for i in range(Pinch_Valve_NUM_RELAYS):
            print(f"{i*2+1}. Turn ON Relay {i}")
            print(f"{i*2+2}. Turn OFF Relay {i}")

        print(f"{Pinch_Valve_NUM_RELAYS*2+1}. Exit")

        choice = input(f"Enter your choice (1-{Pinch_Valve_NUM_RELAYS*2+1}): ")

        try:
            choice = int(choice)

            if 1 <= choice <= Pinch_Valve_NUM_RELAYS * 2:
                relay_index = (choice - 1) // 2
                if choice % 2 == 1:
                    pinch_valve_turn_on_relay(relay, relay_index)
                else:
                    pinch_valve_turn_off_relay(relay, relay_index)

            elif choice == Pinch_Valve_NUM_RELAYS * 2 + 1:
                print("🚪 Exiting program.")
                break

            else:
                print(f"❌ Invalid choice! Please enter a number between 1 and {Pinch_Valve_NUM_RELAYS*2+1}.")

        except ValueError:
            print("❌ Invalid input! Please enter a valid number.")



# ====================================================
# MAIN
# ====================================================

def pinch_valve_main():
    """
    Standalone test entry point.

    Creates Tinkerforge connection, initializes relay, starts control menu,
    and disconnects safely at the end.

    Returns:
        bool: True on normal completion, False on failure.
    """
    ip_con = None
    relay = None

    try:
        ip_con = create_connection()
        if ip_con is None:
            print("ERROR: Failed to create Tinkerforge IP connection.")
            return False

        relay = pinch_valve_initialize_relay(ip_con)
        if relay is None:
            return False

        pinch_valve_relay_control_menu(relay)
        print("Pinch Valve Relay Control Completed.")
        return True

    except Exception as e:
        print(f"ERROR: Pinch Valve main failed: {e}")
        _safe_all_relays_off(relay)
        return False

    finally:
        try:
            if ip_con is not None:
                ip_con.disconnect()
                print("Tinkerforge IP connection disconnected.")

        except Exception as e:
            print(f"ERROR: Failed to disconnect Tinkerforge IP connection: {e}")


if __name__ == "__main__":
    pinch_valve_main()
