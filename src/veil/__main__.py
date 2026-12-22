# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Starts Veil. Everyday users never need the options below."""

from __future__ import annotations

import argparse
import getpass
import http.client
import json
import logging
import os
import signal
import sys
import webbrowser
from pathlib import Path

from veil import __version__
from veil.core.database import DatabaseError
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.startup import BackgroundService, for_this_system, own_command
from veil.security.auth import OwnerPassword, check_new_password
from veil.security.redact import configure_logging
from veil.security.requests import is_loopback

DEFAULT_PORT = 8765
PORTS_TO_TRY = 10


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="veil", description="Run Veil. All settings are also in the app itself."
    )
    parser.add_argument(
        "--open", action=argparse.BooleanOptionalAction, default=False, help="open Veil in the browser"
    )
    parser.add_argument(
        "--background", action="store_true", help="run without a window, for automatic starts"
    )
    parser.add_argument("--data-dir", default="", metavar="FOLDER", help="keep all data in this folder")
    parser.add_argument("--port", type=int, default=0, help=f"port to listen on (default: {DEFAULT_PORT})")
    parser.add_argument("--lan", action="store_true", help="allow other devices on your network, over HTTPS")
    parser.add_argument("--host", default="", help="listen on this address only (other devices: add --lan)")
    parser.add_argument(
        "--allow-host", action="append", default=[], metavar="NAME", help="also accept this host name"
    )
    parser.add_argument("--set-password", action="store_true", help="set a new owner password here and exit")
    parser.add_argument("--debug", action="store_true", help="print requests and errors")
    parser.add_argument("--version", action="version", version=__version__)
    return parser.parse_args()


def set_password(folder: str) -> None:
    owner = OwnerPassword(Folders.for_user(folder).create().data, load=False)
    password = getpass.getpass("New owner password: ")
    try:
        check_new_password(password)
    except Problem as exc:
        raise SystemExit(str(exc)) from exc
    if getpass.getpass("Repeat it: ") != password:
        raise SystemExit("The passwords do not match.")
    owner.set(password)
    print("The password is set. Restart Veil if it is running, which also logs out every device.")


def show_setup_code(code: str) -> None:
    print(
        f"\n  First start: open Veil and enter this code: {code}\n  It works once, for 10 minutes.\n",
        flush=True,
    )


def write_to_log_file(path: Path) -> None:
    """Without a window there is nowhere to print. Only the last two starts are kept."""
    if path.exists():
        path.replace(path.with_suffix(".old.log"))
    sys.stdout = sys.stderr = path.open("w", encoding="utf-8", buffering=1)


def is_veil(port: int) -> bool:
    """Tell whether another Veil of this computer already answers on the port."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        connection.request("GET", "/api/health")
        return bool(json.loads(connection.getresponse().read(100)) == {"ok": True})
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def main() -> None:
    args = parse_arguments()
    if args.background:
        write_to_log_file(Folders.for_user(args.data_dir).create().logs / "veil.log")
        args.open = False
    configure_logging(args.debug)
    if args.set_password:
        set_password(args.data_dir)
        return
    host = "127.0.0.1" if args.host == "localhost" else args.host
    if args.lan and not host:
        host = "0.0.0.0"  # noqa: S104 - the user asked for it
    if host and not is_loopback(host) and not args.lan:
        raise SystemExit("Other devices can reach this address. Add --lan if you want that.")
    port = args.port or DEFAULT_PORT
    if (args.open or args.background) and is_veil(port):
        # A second click on the icon only shows the Veil that is already running.
        if args.open:
            webbrowser.open(f"http://127.0.0.1:{port}/")
        return
    run(host, port, args)


def run(host: str, port: int, args: argparse.Namespace) -> None:
    # Loaded late, so that --help and a second start are quick.
    try:
        from veil.app import Application
    except ModuleNotFoundError as exc:
        raise SystemExit("Veil is not set up completely. Run the setup again.") from exc

    folders, root = Folders.for_user(args.data_dir), Path(__file__).resolve().parents[2]
    options = ["--port", str(args.port)] if args.port else []
    if args.data_dir or os.environ.get("VEIL_DATA_DIR"):
        options += ["--data-dir", str(folders.data)]
    command = own_command(options)
    background = BackgroundService(for_this_system(), command)
    # Up to 0.12.0, a file that no longer exists was registered.
    background.update([command[0], str(root / "app.py"), *command[3:]])
    try:
        app = Application(
            folders,
            old=root,
            announce=show_setup_code,
            open_browser=(lambda url: void(webbrowser.open(url))) if args.open or args.background else None,
            background=background,
        )
    except (OSError, ValueError, DatabaseError) as exc:
        raise SystemExit(f"Veil could not start. {exc}") from exc
    try:
        if args.lan and not app.owner.is_set:
            raise SystemExit("Set an owner password before using --lan: run Veil with --set-password.")
        # If another program uses the usual port, take the next free one.
        candidates = [port] if args.port or args.host else range(port, port + PORTS_TO_TRY)
        for candidate in candidates:
            try:
                server = app.listen(candidate, host, args.allow_host)
                break
            except (OSError, ValueError, OverflowError) as exc:
                problem = exc
        else:
            raise SystemExit(f"Veil could not open port {port}: {problem}")
        for note in app.notes:
            print(note)
        print(f"Veil {__version__}\n  Open:  {app.local_url}")
        if address := app.network.public()["address"]:
            print(f"  Other devices:  {address}")
        print("  Stop:  Ctrl+C", flush=True)
        app.start()
        if not app.owner.is_set:
            app.setup_code.ensure()
        elif args.open:
            webbrowser.open(app.local_url)
        # A stop request from the system cleans up like Ctrl+C.
        signal.signal(signal.SIGTERM, signal.default_int_handler)
        try:
            server.run()
        except KeyboardInterrupt:
            print("\nStopped.")
    finally:
        app.close()
        logging.shutdown()


def void(value: object) -> None:
    """Ignore a result."""


if __name__ == "__main__":
    main()
