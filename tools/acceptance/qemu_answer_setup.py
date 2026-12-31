"""Answers the screens of the setup of Windows with the keys.

The setup of Windows asks a few questions before it starts, and a machine
that nobody watches cannot answer them.  The program that runs the machine
accepts keys over its monitor, so the questions are answered from here.

The screens that are answered are the ones that are seen in a run of the
setup: the choice of the language, the confirmation to start, the terms of
the licence, and the choice of the kind of the installation.

The program takes the port of the monitor and the number of screens it may
answer.
"""

from __future__ import annotations

import argparse
import socket
import sys
import time


def send(port: int, command: str) -> str:
    """Send one command to the monitor of the program."""
    with socket.create_connection(("127.0.0.1", port), timeout=10) as channel:
        channel.settimeout(3)
        try:
            channel.recv(4096)
        except socket.timeout:
            pass
        channel.sendall((command + "\n").encode("utf-8", errors="replace"))
        time.sleep(0.8)
        answer = b""
        try:
            while True:
                piece = channel.recv(65536)
                if not piece:
                    break
                answer += piece
                if len(answer) > 40000:
                    break
        except socket.timeout:
            pass
        return answer.decode("utf-8", errors="replace")


def press(port: int, key: str, pause: float = 1.0) -> None:
    send(port, f"sendkey {key}")
    time.sleep(pause)


#: The keys that answer the screens, in the order the setup asks them.
ANSWERS = (
    ("tab", "tab", "tab", "ret"),      # the language, then the next button
    ("ret",),                            # the confirmation to start
    ("tab", "spc", "tab", "ret"),        # the terms of the licence
    ("down", "tab", "ret"),              # the kind of the installation
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=4444)
    parser.add_argument("--screens", type=int, default=len(ANSWERS))
    parser.add_argument("--pause", type=float, default=12.0)
    args = parser.parse_args()
    for index, keys in enumerate(ANSWERS[: args.screens]):
        print(f"answering screen {index + 1}")
        for key in keys:
            press(args.port, key)
        time.sleep(args.pause)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except OSError as exc:
        print(f"the monitor did not answer: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
