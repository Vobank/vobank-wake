"""Command line: ``python -m vobank_wake {doctor,setup,undo,wake,relay} ...``."""

import argparse
import sys
from typing import List, Optional

from . import __version__, magic

_PC_COMMANDS = ("doctor", "setup", "undo")
USAGE = """usage: python -m vobank_wake <command> [options]

commands:
  doctor   check this Windows PC for Wake-on-LAN / Remote Desktop readiness (read-only)
  setup    apply the fixes (needs an elevated prompt; --dry-run shows what it would do)
  undo     restore what setup changed
  wake     send a Wake-on-LAN magic packet:  wake --mac MAC [--broadcast ADDR] [--count 3]
  relay    always-on helper:  relay init|serve|status|rotate ...
  checkin  no device at home: Sleep + check-in:  checkin enable|run|status|disable|test|release ...
"""


def _wake(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(prog="vobank_wake wake", description="Send a Wake-on-LAN magic packet.")
    ap.add_argument("--mac", required=True, help="MAC address of the PC (aa:bb:cc:dd:ee:ff, aa-bb-..., aabbcc...)")
    ap.add_argument("--broadcast", default=magic.DEFAULT_BROADCAST,
                    help="broadcast address (default %(default)s; a subnet broadcast such as 192.168.1.255 also works)")
    ap.add_argument("--count", type=int, default=3, help="rounds of packets, 1 s apart (default 3)")
    args = ap.parse_args(argv)
    try:
        targets = magic.send_magic(args.mac, args.broadcast, count=args.count)
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    where = ", ".join(f"{a}:{p}" for a, p in targets)
    print(f"Sent {args.count} magic packet round(s) for {magic.format_mac(magic.parse_mac(args.mac))} to {where}.")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):      # a piped cp1252 console must never crash on a character
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(USAGE)
        return 0 if argv else 2
    if argv[0] == "--version":
        print(__version__)
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd in _PC_COMMANDS:
        try:
            from vobank_wake import pcsetup   # imported lazily: Windows-only module
        except ImportError as e:
            print(f"error: the Windows setup module could not be loaded ({e}); "
                  f"`{cmd}` is not available here", file=sys.stderr)
            return 2
        return pcsetup.main([cmd] + rest)
    if cmd == "wake":
        return _wake(rest)
    if cmd == "checkin":
        from vobank_wake import checkin
        return checkin.main(rest)
    if cmd == "relay":
        from vobank_wake import relay
        return relay.main(rest)
    print(f"error: unknown command {cmd!r}\n\n{USAGE}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
