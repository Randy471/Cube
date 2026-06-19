"""
TinkerforgeShdlcPort
====================

A drop-in replacement for ``sensirion_shdlc_driver.port.ShdlcSerialPort`` that
talks to a Sensirion SHDLC device (e.g. SFC5xxx MFC) **through a Tinkerforge
RS485 Bricklet** instead of a local pyserial device.

Why this exists
---------------
The stock ``ShdlcSerialPort`` is a pyserial wrapper. It cannot open a
Tinkerforge address such as ``localhost/4223/2ga9`` and it cannot read back
data from the bricklet. The transmit/parse/checksum logic, however, is fine.

So this class:
  * subclasses ``ShdlcPort`` and implements the same ``transceive()`` contract
    that ``ShdlcChannel`` / ``ShdlcConnection`` rely on, and
  * reuses Sensirion's own ``ShdlcSerialMosiFrameBuilder`` /
    ``ShdlcSerialMisoFrameBuilder`` so framing and checksums are byte-identical
    to the library, and
  * swaps only the wire transport to the RS485 Bricklet, using the
    **read-callback** path (the one your raw test proved works) instead of
    polling ``rs485.read()``. The read callback runs on the IPConnection
    thread and accumulates bytes into a buffer; ``transceive()`` drains that
    buffer. This removes the read/poll race that was timing out before.

Usage (drop-in)
---------------
Anywhere you currently do::

    from sensirion_shdlc_driver import ShdlcSerialPort
    port = ShdlcSerialPort(port="localhost/4223/2ga9", baudrate=115200,
                           additional_response_time=2.0)

replace it with::

    from tinkerforge_shdlc_port import TinkerforgeShdlcPort
    port = TinkerforgeShdlcPort(port="localhost/4223/2ga9", baudrate=115200,
                                additional_response_time=2.0)

Everything downstream (ShdlcChannel / ShdlcConnection / the SFC5xxx device,
product_type, set point, flow read, valve, ...) stays exactly the same.

Address format: ``host/tcp_port/bricklet_uid``  e.g. ``localhost/4223/2ga9``.
"""

from __future__ import absolute_import, division, print_function

import time
import threading

from sensirion_shdlc_driver.port import ShdlcPort
from sensirion_shdlc_driver.errors import ShdlcTimeoutError
from sensirion_shdlc_driver.serial_frame_builder import (
    ShdlcSerialMosiFrameBuilder,
    ShdlcSerialMisoFrameBuilder,
)

from tinkerforge.ip_connection import IPConnection
from tinkerforge.bricklet_rs485 import BrickletRS485


class TinkerforgeShdlcPort(ShdlcPort):
    """SHDLC transceiver backed by a Tinkerforge RS485 Bricklet."""

    def __init__(self, port, baudrate, additional_response_time=0.1,
                 do_open=True, host=None, tcp_port=None, uid=None):
        """
        :param str port:  "host/tcp_port/uid", e.g. "localhost/4223/2ga9".
                          (host / tcp_port / uid kwargs override the parsed
                          values if you prefer to pass them explicitly.)
        :param int baudrate: RS485 baudrate (e.g. 115200).
        :param float additional_response_time: extra wait added to the response
                          timeout, same meaning as in ShdlcSerialPort.
        :param bool do_open: open immediately (default True).
        """
        super(TinkerforgeShdlcPort, self).__init__()

        p_host, p_tcp, p_uid = self._parse_port(port)
        self._host = host if host is not None else p_host
        self._tcp_port = int(tcp_port if tcp_port is not None else p_tcp)
        self._uid = uid if uid is not None else p_uid

        self._baudrate = int(baudrate)
        self._additional_response_time = float(additional_response_time)

        self._lock = threading.RLock()       # guards transceive() round-trips
        self._rx_lock = threading.Lock()     # guards the rx buffer only
        self._rx_buffer = bytearray()

        self._ipcon = None
        self._rs485 = None
        self._is_open = False

        if do_open:
            self.open()

    # ------------------------------------------------------------------ #
    # Address parsing
    # ------------------------------------------------------------------ #
    @staticmethod
    def _parse_port(port):
        """Split 'host/tcp_port/uid' -> (host, tcp_port, uid)."""
        parts = str(port).split("/")
        if len(parts) != 3:
            raise ValueError(
                "Invalid Tinkerforge port '{}'. Expected 'host/tcp_port/uid', "
                "e.g. 'localhost/4223/2ga9'.".format(port)
            )
        host, tcp_port, uid = parts
        return host, tcp_port, uid

    # ------------------------------------------------------------------ #
    # RS485 read callback (runs on the IPConnection thread)
    # ------------------------------------------------------------------ #
    def _cb_read(self, message):
        """Accumulate incoming bytes. ``message`` may be ints or 1-char strs."""
        with self._rx_lock:
            for item in message:
                if isinstance(item, int):
                    self._rx_buffer.append(item & 0xFF)
                else:  # single-character string
                    for ch in item:
                        self._rx_buffer.append(ord(ch) & 0xFF)

    def _drain_rx(self):
        """Atomically take and clear everything received so far."""
        with self._rx_lock:
            if not self._rx_buffer:
                return b""
            data = bytes(self._rx_buffer)
            self._rx_buffer = bytearray()
            return data

    # ------------------------------------------------------------------ #
    # ShdlcPort interface
    # ------------------------------------------------------------------ #
    @property
    def description(self):
        return "{}:{}/{}@{}".format(
            self._host, self._tcp_port, self._uid, self._baudrate
        )

    @property
    def bitrate(self):
        return self._baudrate

    @bitrate.setter
    def bitrate(self, bitrate):
        self._baudrate = int(bitrate)
        if self._is_open:
            self._apply_rs485_config()

    @property
    def lock(self):
        return self._lock

    @property
    def is_open(self):
        return self._is_open

    def open(self):
        """Connect to brickd, grab the RS485 bricklet, configure it, and start
        the read callback. Idempotent."""
        if self._is_open:
            return

        self._ipcon = IPConnection()
        self._rs485 = BrickletRS485(self._uid, self._ipcon)

        self._ipcon.connect(self._host, self._tcp_port)

        # Receive via callback (the proven-working path), not polling read().
        self._rs485.register_callback(self._rs485.CALLBACK_READ, self._cb_read)
        self._rs485.enable_read_callback()

        self._rs485.set_mode(BrickletRS485.MODE_RS485)
        self._apply_rs485_config()

        # Give the bricklet a moment to apply the configuration.
        time.sleep(0.2)
        self._is_open = True

    def _apply_rs485_config(self):
        self._rs485.set_rs485_configuration(
            self._baudrate,
            BrickletRS485.PARITY_NONE,
            BrickletRS485.STOPBITS_1,
            BrickletRS485.WORDLENGTH_8,
            BrickletRS485.DUPLEX_HALF,
        )

    def close(self):
        """Disconnect from brickd. Idempotent."""
        if not self._is_open:
            return
        try:
            self._ipcon.disconnect()
        except Exception:
            pass
        finally:
            self._is_open = False
            self._rs485 = None
            self._ipcon = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    # ------------------------------------------------------------------ #
    # The actual round-trip
    # ------------------------------------------------------------------ #
    def transceive(self, slave_address, command_id, data, response_timeout):
        """
        Send one SHDLC request and return the response frame.

        :return: (rx_address, rx_command, rx_state, rx_payload)
        :raise ShdlcTimeoutError: if no complete frame arrives in time.
        """
        with self._lock:
            if not self._is_open:
                self.open()

            # Build the exact same MOSI frame the stock driver would send.
            tx = ShdlcSerialMosiFrameBuilder(
                slave_address, command_id, data
            ).to_bytes()

            # Flush any stale bytes, then transmit.
            self._drain_rx()
            self._write_all(tx)

            return self._receive_frame(response_timeout)

    def _write_all(self, tx_bytes):
        """Write the whole frame to the bricklet (handles partial writes)."""
        remaining = list(bytearray(tx_bytes))   # list of ints, like the raw test
        while remaining:
            written = self._rs485.write(remaining)
            if not written:
                # Bricklet TX buffer full; let it drain and retry.
                time.sleep(0.005)
                continue
            remaining = remaining[written:]

    def _receive_frame(self, response_timeout):
        """Drain the rx buffer into the MISO builder until a frame completes
        or we time out. Mirrors ShdlcSerialPort._receive_frame timing."""
        start_time = time.time()
        response_timeout = response_timeout + self._additional_response_time
        total_timeout = response_timeout + self._max_frame_time()

        builder = ShdlcSerialMisoFrameBuilder()
        while True:
            chunk = self._drain_rx()
            if chunk:
                if builder.add_data(chunk):
                    return builder.interpret_data()
            else:
                time.sleep(0.002)

            elapsed = time.time() - start_time
            timeout = total_timeout if builder.start_received \
                else response_timeout
            if elapsed > timeout:
                raise ShdlcTimeoutError()

    def _max_frame_time(self):
        """Time to transmit the longest possible frame, plus slack."""
        return (600.0 * 10.0) / float(self._baudrate) + 0.2

