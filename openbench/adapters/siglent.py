"""Supervised SDM3055 stored-reading preview, isolated from simulation and CI."""

import ipaddress
import math
import re
from contextlib import ExitStack

NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"


def observed_preview(session, confirm):
    identity = session.query("*IDN?").strip().split(",")
    if (
        len(identity) < 4
        or not identity[0].strip().upper().startswith("SIGLENT")
        or identity[1].strip().upper() != "SDM3055"
    ):
        raise ValueError("The connected instrument did not identify as a Siglent SDM3055.")
    config = session.query("CONF?").strip().strip('"')
    configured = re.fullmatch(rf"VOLT(?::DC)?\s+({NUMBER})", config, re.I)
    if not configured or not 0 < float(configured[1]) < 1e37:
        raise ValueError("The meter must already be configured for a finite DC voltage range.")
    if not confirm(float(configured[1])):
        raise ValueError("Preview canceled.")
    reply = session.query("DATA:LAST?").strip()
    match = re.fullmatch(rf"({NUMBER})\s+VDC", reply, re.I)
    if not match:
        raise ValueError("The meter did not return one DC voltage reading.")
    value = float(match[1])
    if not math.isfinite(value) or abs(value) >= 9.9e37:
        raise ValueError("The meter reported overload or no stored reading.")
    return value


def preview(address, confirm):
    host = ipaddress.IPv4Address(address)
    if host.is_multicast or host.is_unspecified or host.is_reserved or not host.is_private:
        raise ValueError("Enter the private IPv4 address of the selected bench meter.")
    try:
        import pyvisa
    except ImportError as exc:
        raise ValueError("Install the bench extra to preview a stored meter reading.") from exc
    with ExitStack() as stack:
        manager = pyvisa.ResourceManager("@py")
        stack.callback(manager.close)
        session = manager.open_resource(
            f"TCPIP0::{host}::5025::SOCKET",
            open_timeout=2000,
            timeout=2000,
            read_termination="\n",
            write_termination="\n",
        )
        stack.callback(session.close)
        session.timeout = 2000
        return observed_preview(session, confirm)
