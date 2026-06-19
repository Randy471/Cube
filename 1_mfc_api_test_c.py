#!/usr/bin/env python3
"""
Smoke test: read MFC product type via the mfc_sfc5 standard API.

NOTE: this passes only if mfc_sfc5 builds its SHDLC port with the
Tinkerforge-backed TinkerforgeShdlcPort. With the stock ShdlcSerialPort it
cannot reach the bricklet and every read times out.
"""

import time
from TinkerForge.SFC5xxx import mfc_sfc5

BAUDRATE = 115200
SLAVE_ADDRESS = 0
ADDITIONAL_RESPONSE_TIME = 2.0

# Known-good UID first.
SERIAL_PORTS = [
    "localhost/4223/2ga9",
    "localhost/4223/2gad",
]


def read_product_type(serial_port):
    print("\n-----------------------------")
    print(f"Testing MFC on RS485 Bricklet UID: {serial_port}")

    connected = False
    try:
        ret = mfc_sfc5.connect(
            serial_port,
            baudrate=BAUDRATE,
            additional_response_time=ADDITIONAL_RESPONSE_TIME,
            slave_address=SLAVE_ADDRESS,
        )

        # Wrapper returns None on success, an error string on failure.
        if ret is not None:
            print(f"ERROR: connect failed for {serial_port}: {ret}")
            return None
        connected = True

        time.sleep(2)  # settle (safe even if connect() already reset+waited)

        ptype = mfc_sfc5.product_type(serial_port)
        print(f"Product type = {ptype}")
        return ptype

    except Exception as e:
        print(f"ERROR while reading product type from {serial_port}: {e}")
        return None

    finally:
        if connected:
            try:
                mfc_sfc5.disconnect(serial_port)
            except Exception:
                pass


def main():
    results = {}
    for serial_port in SERIAL_PORTS:
        ptype = read_product_type(serial_port)
        results[serial_port] = ptype
        if ptype is None:
            print(f"FAILED: No product type from {serial_port}")
        else:
            print(f"SUCCESS: {serial_port} product type = {ptype}")
        time.sleep(1)

    print("\n=============================")
    print("Summary")
    print("=============================")
    for sp, pt in results.items():
        print(f"{sp}: {'PASS - ' + str(pt) if pt else 'FAIL'}")


if __name__ == "__main__":
    main()

