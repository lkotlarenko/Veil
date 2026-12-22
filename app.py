#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Starts Veil from the command line."""

from __future__ import annotations

import argparse
import getpass
import signal
import socket
import sys
import webbrowser
from pathlib import Path

from veil_media import __version__
from veil_media.application import Application
from veil_media.config import ConfigStore
from veil_media.security.auth import OwnerPassword, check_new_password
from veil_media.security.files import data_dir, scratch_dir
from veil_media.security.redact import configure_logging
from veil_media.security.requests import is_loopback
from veil_media.web import VeilServer

ROOT = Path(__file__).resolve().parent


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="veil", description="Run Veil")
    parser.add_argument(
        "--lan", action="store_true", help="allow other devices on your network (unencrypted HTTP)"
    )
    parser.add_argument(
        "--host", default="", help="address to listen on (default: 127.0.0.1, with --lan: 0.0.0.0)"
    )
    parser.add_argument("--port", type=int, default=8765, help="port to listen on (default: 8765)")
    parser.add_argument(
        "--allow-host",
        action="append",
        default=[],
        metavar="NAME",
        help="also accept this host name, such as my-pc.local",
    )
    parser.add_argument(
        "--set-password", action="store_true", help="set a new owner password in the terminal and exit"
    )
    parser.add_argument(
        "--open", action=argparse.BooleanOptionalAction, default=False, help="open Veil in the browser"
    )
    parser.add_argument("--debug", action="store_true", help="print requests and errors")
    parser.add_argument("--version", action="version", version=__version__)
    return parser.parse_args()


def set_password() -> None:
    owner = OwnerPassword(data_dir(), load=False)
    password = getpass.getpass("New owner password: ")
    try:
        check_new_password(password)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    if getpass.getpass("Repeat it: ") != password:
        raise SystemExit("The passwords do not match.")
    owner.set(password)
    print("The password is set. Restart Veil if it is running, which also logs out every device.")


def migrate_password(config: ConfigStore, owner: OwnerPassword) -> None:
    """Replace the plain-text password of older versions by a hash."""
    password = config.plain_password(ROOT)
    if password and not owner.is_set:
        owner.set(password)
        print("Your Local password is now the owner password of Veil. Its plain text was deleted.")
        if len(password) < 8:
            print("It is short. Choose a longer one with --set-password.")
    config.erase_plain_password(ROOT)


def network_address() -> str:
    """Return this computer's address in the network. No data is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))
            return str(probe.getsockname()[0])
        except OSError:
            return ""


def show_setup_code(code: str) -> None:
    print(
        f"\n  First start: open Veil and enter this code: {code}\n  It works once, for 10 minutes.\n",
        flush=True,
    )


def main() -> None:
    args = parse_arguments()
    configure_logging(args.debug)
    if args.set_password:
        set_password()
        return
    host = args.host or ("0.0.0.0" if args.lan else "127.0.0.1")  # noqa: S104 - only with --lan
    if host == "localhost":
        host = "127.0.0.1"
    if not is_loopback(host) and not args.lan:
        raise SystemExit("Other devices can reach this address. Add --lan if you want that.")
    try:
        owner = OwnerPassword(data_dir())
        config = ConfigStore(ROOT / "sources.json", ROOT / "sources.example.json")
        config.import_legacy_path(ROOT)
        migrate_password(config, owner)
        if args.lan and not owner.is_set:
            raise SystemExit("Set an owner password before using --lan: run Veil with --set-password.")
        app = Application(config, owner, scratch_dir(), announce=show_setup_code)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Could not start: {exc}") from exc
    try:
        server = VeilServer((host, args.port), app, args.allow_host)
    except (OSError, ValueError, OverflowError) as exc:
        app.close()
        raise SystemExit(f"Could not listen on {host} port {args.port}: {exc}") from exc
    port = server.policy.port
    everywhere = host in {"0.0.0.0", "::"}  # noqa: S104 - a comparison
    shown = "127.0.0.1" if everywhere else host
    url = f"http://{f'[{shown}]' if ':' in shown else shown}:{port}/"
    print(f"Veil {__version__}\n  Open:  {url}")
    if args.lan:
        address = network_address() if everywhere else host
        if address:
            print(f"  Other devices:  http://{f'[{address}]' if ':' in address else address}:{port}/")
        print("  Warning: network traffic is not encrypted. Use --lan only in networks you trust.")
    print("  Stop:  Ctrl+C", flush=True)
    if not owner.is_set:
        app.setup_code.ensure()
    if args.open:
        webbrowser.open(url)
    # A stop request from the system cleans up like Ctrl+C.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        # Requests and signals wake the server at once. The interval is for Ctrl+C on Windows,
        # and for a signal that arrives just before the server starts waiting.
        server.serve_forever(poll_interval=0.5 if sys.platform == "win32" else 5.0)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
        app.close()


if __name__ == "__main__":
    main()
