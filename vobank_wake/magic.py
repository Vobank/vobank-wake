"""Wake-on-LAN magic packets: parse a MAC address, build the packet, send it over UDP broadcast.

A magic packet is 6 bytes of 0xFF followed by the target MAC repeated 16 times (102 bytes). It only wakes a
machine when it arrives inside the same LAN as the machine, as a broadcast.
"""

import socket
import time
from typing import Callable, Iterable, List, Optional, Sequence, Tuple

DEFAULT_BROADCAST = "255.255.255.255"
DEFAULT_PORTS = (9, 7)


def parse_mac(text: str) -> bytes:
    """Return the 6 bytes of a MAC written as ``aa:bb:cc:dd:ee:ff``, ``aa-bb-...`` or ``aabbccddeeff``.

    Raises ValueError for anything else (wrong length, non-hex digits, mixed separators).
    """
    if not isinstance(text, str):
        raise ValueError("MAC address must be a string")
    s = text.strip()
    for sep in (":", "-"):
        if sep in s:
            parts = s.split(sep)
            if len(parts) != 6 or any(len(p) != 2 for p in parts) or any(c in s for c in ":-".replace(sep, "")):
                raise ValueError(f"not a MAC address: {text!r}")
            s = "".join(parts)
            break
    if len(s) != 12 or any(c not in "0123456789abcdefABCDEF" for c in s):
        raise ValueError(f"not a MAC address: {text!r}")
    return bytes.fromhex(s)


def format_mac(mac: bytes) -> str:
    """``aa:bb:cc:dd:ee:ff`` for 6 bytes."""
    return ":".join(f"{b:02x}" for b in mac)


def build_packet(mac: "bytes | str") -> bytes:
    """The 102-byte magic packet for `mac` (bytes or text)."""
    raw = parse_mac(mac) if isinstance(mac, str) else bytes(mac)
    if len(raw) != 6:
        raise ValueError("MAC address must be 6 bytes")
    return b"\xff" * 6 + raw * 16


def send_magic(mac: "bytes | str", broadcast: str = DEFAULT_BROADCAST, ports: Iterable[int] = DEFAULT_PORTS,
               count: int = 3, interval: float = 1.0,
               destinations: Optional[Sequence[Tuple[str, int]]] = None,
               sleep: Callable[[float], None] = time.sleep) -> List[Tuple[str, int]]:
    """Send `count` rounds of the magic packet, `interval` seconds apart, to every destination.

    Destinations are (`broadcast`, port) for each port by default; pass `destinations` to override (tests send to
    127.0.0.1). Returns the destinations used. Broadcast is enabled on the socket; no shell, no subprocess.
    """
    packet = build_packet(mac)
    if count < 1:
        raise ValueError("count must be at least 1")
    targets = list(destinations) if destinations is not None else [(broadcast, int(p)) for p in ports]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for i in range(count):
            for addr in targets:
                sock.sendto(packet, addr)
            if i + 1 < count and interval > 0:
                sleep(interval)
    return targets
