#!/usr/bin/env python3

import time
from tinkerforge.ip_connection import IPConnection
from tinkerforge.bricklet_rs485 import BrickletRS485

HOST = "localhost"
PORT = 4223
UID = "2ga9"

CMD_PRODUCT_TYPE = [0x7E, 0x00, 0xD0, 0x01, 0x00, 0x2E, 0x7E]

def cb_read(message):
    data = list(message)
    print("RX:", " ".join(f"{b:02X}" for b in data))

ipcon = IPConnection()
rs485 = BrickletRS485(UID, ipcon)

ipcon.connect(HOST, PORT)

rs485.set_rs485_configuration(
    115200,
    BrickletRS485.PARITY_NONE,
    BrickletRS485.STOPBITS_1,
    BrickletRS485.WORDLENGTH_8,
    BrickletRS485.DUPLEX_HALF
)

rs485.set_mode(BrickletRS485.MODE_RS485)

rs485.register_callback(rs485.CALLBACK_READ, cb_read)
rs485.enable_read_callback()

time.sleep(1)

print("TX:", " ".join(f"{b:02X}" for b in CMD_PRODUCT_TYPE))
rs485.write(CMD_PRODUCT_TYPE)

time.sleep(5)
ipcon.disconnect()

