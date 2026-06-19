import sys
import time
from smbus2 import SMBus, i2c_msg

# ------------------------------------------------------------
# Validate command line arguments
# Usage:
#   python i2ctemp.py <i2c_bus> <sensor_address>
#
# Example:
#   python i2ctemp.py 1 0x44
# ------------------------------------------------------------

if len(sys.argv) != 3:
    print("Usage: python i2ctemp.py <i2c_bus> <sensor_address>")
    print("Example: python i2ctemp.py 1 0x44")
    sys.exit(1)

# Read arguments
I2C_BUS = int(sys.argv[1])
SENSOR_ADDR = int(sys.argv[2], 16)

# ------------------------------------------------------------
# Read Temperature and Humidity
# ------------------------------------------------------------

def read_temp_humidity(i2c_bus, sensor_addr):

    with SMBus(i2c_bus) as bus:

        # Send measurement command: 0x24 0x00
        write = i2c_msg.write(sensor_addr, [0x24, 0x00])
        bus.i2c_rdwr(write)

        time.sleep(0.1)

        # Read 6 bytes
        read = i2c_msg.read(sensor_addr, 6)
        bus.i2c_rdwr(read)

        data = list(read)

        print("RAW:", [hex(x) for x in data])

        temp_raw = (data[0] << 8) | data[1]
        hum_raw  = (data[3] << 8) | data[4]

        temperature = -45.0 + (175.0 * temp_raw / 65535.0)
        humidity = 100.0 * hum_raw / 65535.0

        return temperature, humidity

# ------------------------------------------------------------
# Main Loop
# ------------------------------------------------------------

while True:

    try:
        temp, hum = read_temp_humidity(I2C_BUS, SENSOR_ADDR)

        print(f"I2C Bus    = {I2C_BUS}")
        print(f"I2C Addr   = 0x{SENSOR_ADDR:02X}")
        print(f"Temperature = {temp:.2f} C")
        print(f"Humidity    = {hum:.2f} %")
        print("-------------------------")

    except Exception as e:
        print("I2C Error:", e)

    time.sleep(1)