"""
mfc_sfc5
========

MFC (Sensirion SFC5xxx) access over a Tinkerforge RS485 Bricklet.

This module exposes the same functional, serial-port-keyed API your test
harness uses (``connect`` / ``product_type`` / ``disconnect`` and friends),
but the transport is the bricklet-backed ``TinkerforgeShdlcPort`` instead of
the stock ``ShdlcSerialPort``. That is the change that makes the reads work:
the old port could not read back from the bricklet and timed out on every
request, even on a healthy device.

It talks SHDLC directly through ``port.transceive(...)`` using the exact
command IDs from the Sensirion SFC5xxx driver, so it does NOT import any
Sensirion device class and is therefore immune to the
sensirion-shdlc-driver 0.1.5 vs 1.0.x version conflict.

Address format: ``host/tcp_port/bricklet_uid``  e.g. ``localhost/4223/2ga9``.

Placement: keep ``tinkerforge_shdlc_port.py`` next to this file (in
``TinkerForge/SFC5xxx/``) or anywhere on the Python path.
"""

from __future__ import absolute_import, division, print_function

try:
    from tinkerforge_shdlc_port_1 import TinkerforgeShdlcPort
except ImportError:  # when imported as part of the TinkerForge.SFC5xxx package
    from .tinkerforge_shdlc_port_1 import TinkerforgeShdlcPort


# --------------------------------------------------------------------------- #
# SHDLC command IDs (from the Sensirion SFC5xxx driver)
# --------------------------------------------------------------------------- #
_CMD_DEVICE_INFO = 0xD0          # sub-command byte selects which field
_SUB_PRODUCT_TYPE = 0x00         # -> ASCII string, e.g. "00020000"
_SUB_PRODUCT_NAME = 0x01         # -> ASCII string
_SUB_SERIAL_NUMBER = 0x03        # -> ASCII string
_SUB_PRODUCT_SUBTYPE = 0x04      # -> uint8

_CMD_GET_VERSION = 0xD1          # -> 7 bytes (fw/hw/protocol versions)
_CMD_DEVICE_RESET = 0xD3         # -> no payload

_DEFAULT_TIMEOUT = 2.0


# --------------------------------------------------------------------------- #
# Connection registry: serial_port string -> handle dict
# --------------------------------------------------------------------------- #
_devices = {}


def connect(serial_port, baudrate=115200, additional_response_time=2.0,
            slave_address=0):
    """
    Open the bricklet-backed SHDLC port for this MFC.

    :param str serial_port: "host/tcp_port/uid", e.g. "localhost/4223/2ga9".
    :param baudrate: RS485 baudrate (accepts str or int).
    :param additional_response_time: extra SHDLC response wait (str or float).
    :param slave_address: SHDLC slave address (default 0).
    :return: ``None`` on success, or an error string on failure.
    """
    if isinstance(baudrate, str):
        baudrate = int(baudrate)
    if isinstance(additional_response_time, str):
        additional_response_time = float(additional_response_time)

    # Idempotent: drop any existing handle for this port first.
    if serial_port in _devices:
        disconnect(serial_port)

    try:
        port = TinkerforgeShdlcPort(
            port=serial_port,
            baudrate=baudrate,
            additional_response_time=additional_response_time,
        )
    except Exception as e:
        return "Failed to open serial port: {}".format(e)

    _devices[serial_port] = {
        "port": port,
        "addr": int(slave_address),
        "timeout": float(additional_response_time),
    }
    return None


def disconnect(serial_port):
    """Close and forget the port for ``serial_port``. Safe if not connected."""
    dev = _devices.pop(serial_port, None)
    if dev is None:
        return
    try:
        dev["port"].close()
    except Exception:
        pass


def is_connected(serial_port):
    """True if there is an open handle for ``serial_port``."""
    return serial_port in _devices


# --------------------------------------------------------------------------- #
# Low-level transceive
# --------------------------------------------------------------------------- #
def _txrx(serial_port, command_id, data=b"", timeout=None):
    """Send one SHDLC command and return the response payload (bytes).

    :raise RuntimeError: if not connected or the device reports an error state.
    :raise ShdlcTimeoutError: if no response (propagated from the port).
    """
    dev = _devices.get(serial_port)
    if dev is None:
        raise RuntimeError("Not connected: {}".format(serial_port))

    if timeout is None:
        timeout = _DEFAULT_TIMEOUT

    _addr, _cmd, state, payload = dev["port"].transceive(
        slave_address=dev["addr"],
        command_id=command_id,
        data=data,
        response_timeout=timeout,
    )

    if state & 0x7F:
        raise RuntimeError(
            "SHDLC device error state 0x{:02X} (cmd 0x{:02X})".format(
                state, command_id
            )
        )
    return payload


def command(serial_port, command_id, data=b"", timeout=None):
    """Generic escape hatch: issue any SHDLC command and get the raw payload.

    Use this to add SFC5xxx-specific operations (setpoint, measured flow,
    valve control, ...) without changing this module.
    """
    return _txrx(serial_port, command_id, data, timeout)


# --------------------------------------------------------------------------- #
# Identification / reset
# --------------------------------------------------------------------------- #
def product_type(serial_port):
    """Return the product type as an ASCII string, e.g. "00020000"."""
    data = _txrx(serial_port, _CMD_DEVICE_INFO, bytes([_SUB_PRODUCT_TYPE]))
    return data.split(b"\x00")[0].decode("ascii", "replace")


def product_name(serial_port):
    """Return the product name as an ASCII string."""
    data = _txrx(serial_port, _CMD_DEVICE_INFO, bytes([_SUB_PRODUCT_NAME]))
    return data.split(b"\x00")[0].decode("ascii", "replace")


def serial_number(serial_port):
    """Return the serial number as an ASCII string."""
    data = _txrx(serial_port, _CMD_DEVICE_INFO, bytes([_SUB_SERIAL_NUMBER]))
    return data.split(b"\x00")[0].decode("ascii", "replace")


def product_subtype(serial_port):
    """Return the product subtype as an int, or None if empty."""
    data = _txrx(serial_port, _CMD_DEVICE_INFO, bytes([_SUB_PRODUCT_SUBTYPE]))
    return data[0] if data else None


def version(serial_port):
    """Return firmware/hardware/protocol versions as a dict, or None."""
    d = _txrx(serial_port, _CMD_GET_VERSION)
    if len(d) < 7:
        return None
    return {
        "firmware": "{}.{}".format(d[0], d[1]),
        "firmware_debug": bool(d[2]),
        "hardware": "{}.{}".format(d[3], d[4]),
        "protocol": "{}.{}".format(d[5], d[6]),
    }


def device_reset(serial_port):
    """Soft-reset the device. The device may reset before sending a full
    acknowledge, so a timeout here is not treated as an error."""
    try:
        _txrx(serial_port, _CMD_DEVICE_RESET, b"", timeout=1.0)
    except Exception:
        pass
    return None

