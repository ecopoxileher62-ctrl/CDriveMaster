"""Asks the program that runs a machine for a picture of its screen.

The monitor of the program answers on a socket, and it knows a command that
writes the screen of the machine to a file.  This script sends that command
and waits for the file to appear.

The program takes the port of the monitor, the name of the file that the
picture is written to and how long it may take.
"""

from __future__ import annotations

import argparse
import socket
import sys
import time
from pathlib import Path


def send_command(port: int, command: str, timeout: float = 10.0) -> str:
    """Send one command to the monitor and read what it answers."""
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as channel:
        channel.settimeout(timeout)
        try:
            channel.recv(4096)
        except socket.timeout:
            pass
        channel.sendall((command + "\n").encode("utf-8", errors="replace"))
        time.sleep(0.5)
        try:
            return channel.recv(8192).decode("utf-8", errors="replace")
        except socket.timeout:
            return ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=4444)
    parser.add_argument("--target", required=True)
    parser.add_argument("--wait", type=float, default=30.0)
    args = parser.parse_args()
    target = Path(args.target)
    if target.exists():
        target.unlink()
    try:
        answer = send_command(args.port, f"screendump {target}")
    except OSError as exc:
        print(f"the monitor did not answer: {exc}", file=sys.stderr)
        return 1
    deadline = time.time() + args.wait
    while time.time() < deadline:
        if target.exists() and target.stat().st_size > 0:
            print(f"wrote {target} ({target.stat().st_size} bytes)")
            return 0
        time.sleep(1.0)
    print("the screen dump did not appear", file=sys.stderr)
    if answer:
        print(answer.strip(), file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
