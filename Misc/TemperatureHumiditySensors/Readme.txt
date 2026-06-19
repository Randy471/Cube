Test procedure:
===============
Please find the below test procedure to verify the I2C-based temperature sensor on the Raspberry Pi.

Initial configuration:
======================
1. Edit config

sudo nano /boot/firmware/config.txt

Add at end:

dtoverlay=i2c-gpio,bus=3,i2c_gpio_sda=17,i2c_gpio_scl=27

There are two sensors connected to the Raspberry Pi device
a. Connected to the I2C Bus ( Connected to 40 pin GPIO header Pin1 , Pin3, Pin5 and Pin7)
b. Connected to the GPIO17-Pin11 and GPIO27-Pin13 simulate as I2C protocol. (Power Pin17 and Ground Pin20)

3. Reboot the device

Run the application:
====================
1. Go to the MVP1.5 or MVP1.0 source code directory.

2. Copy the attached file into this source directory.

3. Activate the virtual environment using the below command:

	source venv/bin/activate

4. Run the i2ctemp.py script using Python:

	Sensor Number 1:
	================
	python i2ctemp_humidity.py 1 0x44

	Sensor Number 2:
	================
	python i2ctemp_humidity.py 3 0x44


5. You should see logs similar to the below output:

I2C Bus    = 1
I2C Addr   = 0x44
Temperature = 24.74 C
Humidity    = 48.12 %
-------------------------
I2C Bus    = 1
I2C Addr   = 0x44
Temperature = 24.77 C
Humidity    = 48.16 %
-------------------------
I2C Bus    = 1
I2C Addr   = 0x44
Temperature = 24.75 C
Humidity    = 48.15 %
-------------------------
I2C Bus    = 1
I2C Addr   = 0x44
Temperature = 24.77 C
Humidity    = 48.14 %