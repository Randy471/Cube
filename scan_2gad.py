#!/usr/bin/env python3
"""
Scan SHDLC address x baudrate on a single bricklet bus to find a silent MFC.

Use when a device answers nothing at address 0 / 115200 (like 2gad). Each
bricklet is point-to-point, so exactly one device is on this bus -- if it is
powered, wired correctly (A/B not swapped), and at one of these bauds, this
will find the address it actually answers on.

If NOTHING is found at any address/baud, the fault is physical:
A/B polarity swapped, no power, loose connector, or wrong bricklet UID.

Run with Brick Viewer CLOSED.
"""

from tinkerforge_shdlc_port import TinkerforgeShdlcPort

PORT = "localhost/4223/2gad"          # the silent bricklet
BAUDS = [115200, 57600, 38400, 19200, 9600]
ADDR_RANGE = range(0, 255)            # SHDLC addresses 0..254
CMD_PRODUCT_TYPE = 0xD0
PROBE_TIMEOUT = 0.15                  # short -> fast scan


def scan():
    print(f"Scanning {PORT} ...\n")
    for baud in BAUDS:
        # short additional_response_time so misses fail fast
        port = TinkerforgeShdlcPort(
            port=PORT, baudrate=baud, additional_response_time=0.05
        )
        try:
            print(f"--- baud {baud} ---")
            for addr in ADDR_RANGE:
                try:
                    a, c, s, payload = port.transceive(
                        slave_address=addr,
                        command_id=CMD_PRODUCT_TYPE,
                        data=b"\x00",
                        response_timeout=PROBE_TIMEOUT,
                    )
                    pt = payload.split(b"\x00")[0].decode("ascii", "replace")
                    print(f"  HIT  addr=0x{addr:02X} ({addr})  "
                          f"baud={baud}  product_type={pt}")
                    print("\nFound it. Use this address/baud in your config.")
                    return
                except Exception:
                    pass  # no answer at this addr; keep going
        finally:
            port.close()

    print("\nNo response at any address/baud.")
    print("=> Physical fault. Check, in order:")
    print("   1. A/B (D+/D-) polarity -- swap the two RS485 lines and rescan.")
    print("   2. Power and ground to the MFC.")
    print("   3. Connector seating / cable.")
    print("   4. Confirm UID 2gad is the bricklet actually wired to this MFC.")


if __name__ == "__main__":
    scan()

