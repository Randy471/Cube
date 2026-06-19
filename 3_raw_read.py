#!/usr/bin/env python3

import time
from tinkerforge.ip_connection import IPConnection
from tinkerforge.bricklet_rs485 import BrickletRS485

HOST = "localhost"
PORT = 4223

MFC_UIDS = [
    "2ga9",
    "2gad",
]

CMD_PRODUCT_TYPE = [0x7E, 0x00, 0xD0, 0x01, 0x00, 0x2E, 0x7E]


def normalize_to_bytes(message):
    data = []

    for item in message:
        if isinstance(item, int):
            data.append(item)
        elif isinstance(item, str):
            for ch in item:
                data.append(ord(ch))

    return data


class RS485MfcTester:
    def __init__(self, uid):
        self.uid = uid
        self.rx_data = []

        self.ipcon = IPConnection()
        self.rs485 = BrickletRS485(uid, self.ipcon)

    def cb_read(self, message):
        data = normalize_to_bytes(message)
        self.rx_data.extend(data)

    def connect(self):
        self.ipcon.connect(HOST, PORT)

        self.rs485.register_callback(
            self.rs485.CALLBACK_READ,
            self.cb_read
        )

        self.rs485.enable_read_callback()

        self.rs485.set_mode(BrickletRS485.MODE_RS485)

        self.rs485.set_rs485_configuration(
            115200,
            BrickletRS485.PARITY_NONE,
            BrickletRS485.STOPBITS_1,
            BrickletRS485.WORDLENGTH_8,
            BrickletRS485.DUPLEX_HALF
        )

        time.sleep(2)

    def disconnect(self):
        try:
            self.ipcon.disconnect()
        except Exception:
            pass

    def read_product_type(self):
        self.rx_data = []

        print("\n-----------------------------")
        print(f"Testing RS485 Bricklet UID: {self.uid}")
        print("TX HEX:", " ".join(f"{b:02X}" for b in CMD_PRODUCT_TYPE))

        self.rs485.write(CMD_PRODUCT_TYPE)

        time.sleep(5)

        if not self.rx_data:
            print("RESULT: FAIL - No response")
            return None

        print("RX HEX:", " ".join(f"{b:02X}" for b in self.rx_data))
        print("RX ASCII:", "".join(chr(b) if 32 <= b <= 126 else "." for b in self.rx_data))

        product_type = self.parse_product_type(self.rx_data)

        if product_type:
            print(f"RESULT: PASS - Product Type = {product_type}")
        else:
            print("RESULT: FAIL - Response received but parsing failed")

        return product_type

    @staticmethod
    def parse_product_type(rx_data):
        try:
            start = rx_data.index(0x7E)
            end = len(rx_data) - 1 - rx_data[::-1].index(0x7E)
            frame = rx_data[start:end + 1]

            if len(frame) < 8:
                return None

            address = frame[1]
            command = frame[2]
            error_code = frame[3]
            data_len = frame[4]

            if command != 0xD0:
                print(f"Unexpected command: 0x{command:02X}")
                return None

            if error_code != 0x00:
                print(f"SHDLC error code: 0x{error_code:02X}")
                return None

            payload = frame[5:5 + data_len]
            product_type = bytes(payload).split(b"\x00")[0].decode("ascii")

            print(f"Address: {address}")
            return product_type

        except Exception as e:
            print(f"Parse error: {e}")
            return None


def main():
    print("Close Brick Viewer before running this test.\n")

    results = {}

    for uid in MFC_UIDS:
        tester = RS485MfcTester(uid)

        try:
            tester.connect()
            results[uid] = tester.read_product_type()
        finally:
            tester.disconnect()

        time.sleep(2)

    print("\n=============================")
    print("Final Summary")
    print("=============================")

    for uid, product_type in results.items():
        if product_type:
            print(f"{uid}: PASS - Product Type = {product_type}")
        else:
            print(f"{uid}: FAIL - No valid Product Type")


if __name__ == "__main__":
    main()
