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


class MFCProductReader:
    def __init__(self, uid):
        self.uid = uid
        self.rx_data = []

        self.ipcon = IPConnection()
        self.rs485 = BrickletRS485(uid, self.ipcon)

    def _rx_callback(self, message):
        for item in message:
            if isinstance(item, int):
                self.rx_data.append(item)
            elif isinstance(item, str):
                for ch in item:
                    self.rx_data.append(ord(ch))

    def connect(self):
        self.ipcon.connect(HOST, PORT)

        self.rs485.register_callback(
            self.rs485.CALLBACK_READ,
            self._rx_callback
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

        time.sleep(1)

    def disconnect(self):
        self.ipcon.disconnect()

    def read_product_type(self):
        self.rx_data = []

        print(f"\nUID: {self.uid}")
        print("TX:", " ".join(f"{b:02X}" for b in CMD_PRODUCT_TYPE))

        self.rs485.write(CMD_PRODUCT_TYPE)

        time.sleep(3)

        if not self.rx_data:
            print("ERROR: No response")
            return None

        print("RX:", " ".join(f"{b:02X}" for b in self.rx_data))

        # Expected frame:
        # 7E 00 D0 00 09 30 30 30 32 30 30 30 30 00 A4 7E
        try:
            start = self.rx_data.index(0x7E)
            end = len(self.rx_data) - 1 - self.rx_data[::-1].index(0x7E)

            frame = self.rx_data[start:end + 1]

            if len(frame) < 8:
                print("ERROR: Invalid short frame")
                return None

            error_code = frame[3]
            data_len = frame[4]

            if error_code != 0x00:
                print(f"ERROR: SHDLC error code: {error_code}")
                return None

            payload = frame[5:5 + data_len]

            # Product type contains ASCII string + NULL
            product_type = bytes(payload).split(b'\x00')[0].decode("ascii")

            print("Product Type:", product_type)
            return product_type

        except Exception as e:
            print("ERROR: Failed to parse response:", e)
            return None


def main():
    for uid in MFC_UIDS:
        reader = MFCProductReader(uid)

        try:
            reader.connect()
            reader.read_product_type()
        finally:
            reader.disconnect()

        time.sleep(1)


if __name__ == "__main__":
    main() 
