#!/usr/bin/env python3

import time
from TinkerForge.SFC5xxx import mfc_sfc5

BAUDRATE = 115200
SLAVE_ADDRESS = 0
ADDITIONAL_RESPONSE_TIME = 2.0

mfc1_serial_port = "localhost/4223/2ga2"   # Change this
mfc2_serial_port = "localhost/4223/2g9Z"   # Change this

serial_ports = [
    mfc1_serial_port,
    mfc2_serial_port,
]


def read_product_type(serial_port):
    print("\n-----------------------------")
    print(f"Testing MFC on RS485 Bricklet UID: {serial_port}")

    try:
        ret = mfc_sfc5.connect(
            serial_port,
            baudrate=BAUDRATE,
            additional_response_time=ADDITIONAL_RESPONSE_TIME,
            slave_address=SLAVE_ADDRESS,
        )

        print(f"connect() return = {ret}")

        if ret == "Connect failed":
            print(f"ERROR: Connect failed for {serial_port}")
            return None

        #time.sleep(2)

        ptype = mfc_sfc5.product_type(serial_port)
        print(f"Product type = {ptype}")

        #time.sleep(2)
        ptype = mfc_sfc5.product_type(serial_port)
        print(f"Product type = {ptype}")
        return ptype

    except Exception as e:
        print(f"ERROR while reading product type from {serial_port}: {e}")
        return None


def main():
    for serial_port in serial_ports:
        ptype = read_product_type(serial_port)

        if ptype is None:
            print(f"FAILED: No product type from {serial_port}")
        else:
            print(f"SUCCESS: {serial_port} product type = {ptype}")

        time.sleep(1)


if __name__ == "__main__":
    main()
