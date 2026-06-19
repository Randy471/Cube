#!/usr/bin/env python3

import time
from tinkerforge.ip_connection import IPConnection
from tinkerforge.bricklet_rs485 import BrickletRS485

HOST = "localhost"
PORT = 4223
UID = "2gad"   # change to 2ga9, 2gad after testing

CMD_PRODUCT_TYPE = [0x7E, 0x00, 0xD0, 0x01, 0x00, 0x2E, 0x7E]
#CMD_PRODUCT_TYPE = [0x7E, 0x02, 0xD0, 0x01, 0x00, 0x2C, 0x7E]
def normalize_to_bytes(message):
    data = []

    for item in message:
        if isinstance(item, int):
            data.append(item)
        elif isinstance(item, str):
            for ch in item:
                data.append(ord(ch))
        else:
            print("Unknown item:", item, type(item))

    return data

def cb_read(message):
    data = normalize_to_bytes(message)

    print("RX HEX  :", " ".join(f"{b:02X}" for b in data))
    print("RX ASCII:", "".join(chr(b) if 32 <= b <= 126 else "." for b in data))

def main():
    ipcon = IPConnection()
    rs485 = BrickletRS485(UID, ipcon)

    try:
        ipcon.connect(HOST, PORT)
        print(f"Using RS485 Bricklet UID: {UID}")

        rs485.register_callback(rs485.CALLBACK_READ, cb_read)
        rs485.enable_read_callback()

        rs485.set_mode(BrickletRS485.MODE_RS485)
        rs485.set_rs485_configuration(
            115200,
            BrickletRS485.PARITY_NONE,
            BrickletRS485.STOPBITS_1,
            BrickletRS485.WORDLENGTH_8,
            BrickletRS485.DUPLEX_HALF
        )

        time.sleep(2)

        print("TX HEX  :", " ".join(f"{b:02X}" for b in CMD_PRODUCT_TYPE))
        rs485.write(CMD_PRODUCT_TYPE)

        time.sleep(5)

    finally:
        ipcon.disconnect()

if __name__ == "__main__":
    main() 
