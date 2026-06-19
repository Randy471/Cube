#!/usr/bin/env python3
"""
Validate TinkerforgeShdlcPort by reading the MFC product type (SHDLC cmd 0xD0)
through it — the same command as the raw bricklet test, but via the new port.

Run with Brick Viewer CLOSED.
"""

import time
from tinkerforge_shdlc_port import TinkerforgeShdlcPort

BAUDRATE = 115200
SLAVE_ADDRESS = 0
ADDITIONAL_RESPONSE_TIME = 2.0
CMD_PRODUCT_TYPE = 0xD0

PORTS = [
    "localhost/4223/2ga9",
    "localhost/4223/2gad",
]


def read_product_type(port_str):
    print("\n-----------------------------")
    print(f"Testing via TinkerforgeShdlcPort: {port_str}")

    port = TinkerforgeShdlcPort(
        port=port_str,
        baudrate=BAUDRATE,
        additional_response_time=ADDITIONAL_RESPONSE_TIME,
    )
    try:
        # Sub-command/index byte 0x00, exactly like the raw frame.
        addr, cmd, state, payload = port.transceive(
            slave_address=SLAVE_ADDRESS,
            command_id=CMD_PRODUCT_TYPE,
            data=b"\x00",
            response_timeout=2.0,
        )
        product_type = payload.split(b"\x00")[0].decode("ascii", "replace")
        print(f"addr=0x{addr:02X} cmd=0x{cmd:02X} state=0x{state:02X}")
        print(f"RESULT: PASS - Product Type = {product_type}")
        return product_type
    except Exception as e:
        print(f"RESULT: FAIL - {e}")
        return None
    finally:
        port.close()


def main():
    print("Close Brick Viewer before running this test.\n")
    results = {}
    for p in PORTS:
        results[p] = read_product_type(p)
        time.sleep(1)

    print("\n=============================")
    print("Final Summary")
    print("=============================")
    for p, pt in results.items():
        print(f"{p}: {'PASS - ' + pt if pt else 'FAIL'}")


if __name__ == "__main__":
    main()

