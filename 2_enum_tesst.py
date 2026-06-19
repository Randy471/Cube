#!/usr/bin/env python3

from tinkerforge.ip_connection import IPConnection

HOST = "localhost"
PORT = 4223

def cb_enumerate(uid, connected_uid, position,
                 hardware_version, firmware_version,
                 device_identifier, enumeration_type):

    print(f"UID           : {uid}")
    print(f"Connected UID : {connected_uid}")
    print(f"Position      : {position}")
    print(f"HW Version    : {hardware_version}")
    print(f"FW Version    : {firmware_version}")
    print(f"Device ID     : {device_identifier}")
    print("-" * 60)

ipcon = IPConnection()

ipcon.register_callback(
    IPConnection.CALLBACK_ENUMERATE,
    cb_enumerate
)

ipcon.connect(HOST, PORT)

print("Enumerating devices...\n")

ipcon.enumerate()

input("Press Enter to exit...\n")

ipcon.disconnect()
