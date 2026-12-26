# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Starts Veil. Everyday users never need the options below."""

from __future__ import annotations

import sys

from veil.core.packaged import is_packaged, run_part, without_window

if __name__ == "__main__" and run_part(sys.argv[1:]):
    raise SystemExit(0)

import argparse
import getpass
import http.client
import importlib
import json
import logging
import os
import signal
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

import veil
from veil import __version__
from veil.core.backup.swap import TRYING
from veil.core.browser import open_page
from veil.core.database import DatabaseError
from veil.core.diagnostics.crash import CrashBook, Watch
from veil.core.diagnostics.trail import Trail
from veil.core.errors import Problem
from veil.core.folders import Folders
from veil.core.household.keys import forget_all_keys
from veil.core.i18n import speaking, t
from veil.core.process import become
from veil.core.shortcut import DesktopIcon, for_this_desktop, opening_command
from veil.core.start_options import DEFAULT_PORT, StartOptions
from veil.core.startup import BackgroundService, for_this_system, own_command
from veil.core.system_language import system_language
from veil.core.versions import READY, WARM_UP, Versions, launcher_command
from veil.desktop import uninstall
from veil.desktop.companion import RESTART, Companion, server_command
from veil.desktop.control import Control
from veil.desktop.instance import Instance
from veil.desktop.tray import tray_for_this_system
from veil.security.auth import OwnerPassword, check_new_password
from veil.security.files import write_private
from veil.security.redact import configure_logging
from veil.security.requests import is_loopback
from veil.security.secrets import system_keepers

if TYPE_CHECKING:
    from veil.app import Application

PORTS_TO_TRY = 10
# Not next to this file: in an installed copy, the file that starts Veil is somewhere else.
LOGO = Path(veil.__file__).with_name("web") / "static" / "favicon.svg"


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
    parser.add_argument(
        "--tray", action=argparse.BooleanOptionalAction, default=None, help="show an icon next to the clock"
    )
    parser.add_argument("--headless", action="store_true", help="for servers: no icon and no browser")
    # Only the tray program uses this. It then talks to Veil through its input and output.
    parser.add_argument("--supervised", action="store_true", help=argparse.SUPPRESS)
    # Loads what Veil needs and ends. The version before it uses this while it installs an update.
    parser.add_argument(WARM_UP, action="store_true", help=argparse.SUPPRESS)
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


def warm_up() -> None:
    """Load the parts with machine code, so that the system has checked them before they are needed."""
    parts = ("veil.app", "cryptography.hazmat.primitives.asymmetric.ed25519", "PIL.Image", "pillow_heif")
    for name in (*parts, "pypdfium2"):
        importlib.import_module(name)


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
    """Tell whether a Veil of this computer answers on the port."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        connection.request("GET", "/api/health")
        return bool(json.loads(connection.getresponse().read(100)) == {"ok": True})
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def passed_on(args: argparse.Namespace) -> list[str]:
    """Return the options that also count for the next start."""
    options = ["--debug"] if args.debug else []
    if args.data_dir or os.environ.get("VEIL_DATA_DIR"):
        options += ["--data-dir", str(Folders.for_user(args.data_dir).data)]
    for name, value in (("--port", args.port), ("--host", args.host)):
        options += [name, str(value)] if value else []
    for name in args.allow_host:
        options += ["--allow-host", name]
    return [*options, *(["--lan"] if args.lan else [])]


def start_again(args: argparse.Namespace) -> None:
    """Let the launcher start the newest version."""
    ways = [name for name in ("headless", "background") if getattr(args, name)]
    become(
        [*launcher_command(), *(f"--{name}" for name in ways or ["background"]), *passed_on(args)], os.environ
    )


def main() -> None:
    args = parse_arguments()
    with speaking(system_language()):
        begin(args)


def begin(args: argparse.Namespace) -> None:
    """Do what the options say. Until a page is open, Veil speaks the language of this computer."""
    if args.warm_up:
        warm_up()
        return
    if args.set_password:
        set_password(args.data_dir)
        return
    folders = Folders.for_user(args.data_dir)
    control = Control.take_over() if args.supervised else None
    if args.headless:
        args.open = False
    if args.background or control:
        # The tray program and Veil itself write to different files.
        name = "veil.log" if control or args.headless else "tray.log"
        write_to_log_file(folders.create().logs / name)
        args.open = False
    configure_logging(args.debug)
    wanted = args.tray if args.tray is not None else bool(launcher_command())
    if control is None and wanted and not args.headless and (make := tray_for_this_system()):
        code = RESTART
        while code == RESTART:
            companion = Companion(
                server_command(passed_on(args)), folders.create().data, make, open_at_start=args.open,
                book=CrashBook(folders.logs),
            )  # fmt: skip
            if (code := companion.run()) == RESTART and launcher_command():
                start_again(args)
            args.open = False
        raise SystemExit(code)
    try:
        serve(args, folders, control)
    except SystemExit as exc:
        if control and isinstance(exc.code, str):
            control.report_problem(exc.code)
        raise


def serve(args: argparse.Namespace, folders: Folders, control: Control | None) -> None:
    host = "127.0.0.1" if args.host == "localhost" else args.host
    if args.lan and not host:
        host = "0.0.0.0"  # noqa: S104 - the user asked for it
    if host and not is_loopback(host) and not args.lan:
        raise SystemExit("Other devices can reach this address. Add --lan if you want that.")
    port = args.port or StartOptions.read(folders.data).usual_port
    if control:
        watched(host, port, args, control)
        return
    instance = Instance(folders.create().data)
    if not instance.acquire() or ((args.open or args.background) and is_veil(port)):
        # A second click on the icon only shows the Veil that is already running.
        if not instance.ring("open") and args.open:
            open_page(f"http://127.0.0.1:{port}/")
        return
    try:
        # Without an installer, there is no launcher, and Veil starts again in here.
        while (again := watched(host, port, args, None, instance)) and not launcher_command():
            args.open = False
    finally:
        instance.release()
    if again:
        start_again(args)


def announce(file: Path, port: int) -> None:
    """Tell the launcher that this version works, as soon as it really answers."""

    def check() -> None:
        while not is_veil(port):
            time.sleep(0.05)
        write_private(file, json.dumps({"version": __version__, "port": port}).encode())

    threading.Thread(target=check, daemon=True).start()


def watched(
    host: str, port: int, args: argparse.Namespace, control: Control | None, instance: Instance | None = None
) -> bool:
    """Run Veil, and write down what happened if it ends by an error."""
    folders = Folders.for_user(args.data_dir).create()
    trail = Trail(folders.logs / "trail.jsonl")
    log = logging.getLogger("veil")
    log.addHandler(trail)
    watch = Watch(CrashBook(folders.logs), trail.add)
    careful = watch.begin()
    try:
        again = run(host, port, args, control, instance, careful=careful)
    except (SystemExit, KeyboardInterrupt):
        watch.end()  # It says what is wrong itself, or somebody wanted it.
        raise
    except BaseException as exc:
        watch.fail(exc)
        raise
    finally:
        log.removeHandler(trail)
    watch.end()
    return again


def run(
    host: str, port: int, args: argparse.Namespace, control: Control | None, instance: Instance | None = None,
    *, careful: bool = False,
) -> bool:  # fmt: skip
    """Run Veil until it ends. Return whether it should start again. ``careful`` is the safe mode, see ``CrashBook``."""
    # Loaded late, so that --help and a second start are quick.
    try:
        from veil.app import Application
    except ModuleNotFoundError as exc:
        raise SystemExit("Veil is not set up completely. Run the setup again.") from exc

    folders, root = Folders.for_user(args.data_dir), Path(__file__).resolve().parents[2]
    # The switch in the settings starts Veil like now, but with the network as chosen in the settings.
    options = ["--port", str(args.port)] if args.port else []
    if args.data_dir or os.environ.get("VEIL_DATA_DIR"):
        options += ["--data-dir", str(folders.data)]
    command = own_command(options)
    background = BackgroundService(for_this_system(), command)
    # Up to 0.12.0, a file that no longer exists was registered.
    background.update([command[0], str(root / "app.py"), *command[3:]])
    page = f"http://127.0.0.1:{args.port or DEFAULT_PORT}/"
    icon = DesktopIcon(for_this_desktop(LOGO, folders.data, page), opening_command(options))
    versions = Versions.of_this_process()
    shows_pages = bool(args.open or args.background or control) and not args.headless
    try:
        app = Application.open(
            folders,
            old=None if is_packaged() else root,
            announce=show_setup_code,
            open_browser=open_page if shows_pages else None,
            background=background,
            desktop_icon=icon,
            versions=versions,
            careful=careful,
        )
    except (OSError, ValueError, DatabaseError) as exc:
        raise SystemExit(t("Veil could not start. {problem}", problem=exc)) from exc
    try:
        if args.lan and not app.owner.is_set:
            raise SystemExit("Set an owner password before using --lan: run Veil with --set-password.")
        # If another program uses the usual port, take the next free one.
        usual = range(DEFAULT_PORT, DEFAULT_PORT + PORTS_TO_TRY)
        candidates = [port] if args.port or args.host else dict.fromkeys([port, *usual])
        app.network.fixed_port = bool(args.port)
        for candidate in candidates:
            try:
                server = app.listen(candidate, host, args.allow_host)
                break
            except (OSError, ValueError, OverflowError):
                continue
        else:
            raise SystemExit(
                t(
                    "Another program is using the port that Veil needs ({port}). Close other programs or restart the computer, then open Veil again.",
                    port=port,
                )
            )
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
            open_page(app.local_url)
        if control:
            control.serve(app, open_page)
        if instance:
            instance.listen(lambda word: heard(app, word))
        if app.swap.state == TRYING:
            here = server.port
            threading.Thread(target=app.check_restored, args=(lambda: is_veil(here),), daemon=True).start()
        if ready := os.environ.get(READY):
            announce(Path(ready), server.port)
        # A stop request from the system cleans up like Ctrl+C.
        signal.signal(signal.SIGTERM, signal.default_int_handler)
        try:
            server.run()
        except KeyboardInterrupt:
            print("\nStopped.")
    finally:
        app.close()
        logging.shutdown()
    if app.removing:
        remove(app.removing == "everything", folders, versions)
    if app.restarting and control:
        raise SystemExit(RESTART)
    return app.restarting


def heard(app: Application, word: str) -> None:
    """Do what a second start asks for."""
    if word == "open" and app.opens_browser:
        open_page(app.local_url)
    elif word == "quit":
        app.server.stop()
    elif word == "restart" and app.updates.public()["installed"]:
        app.restart()


def remove(everything: bool, folders: Folders, versions: Versions | None) -> None:
    """Remove Veil from this computer. The owner chose this in the settings."""
    from veil.desktop import dialogs

    problem = ""
    if versions and (launcher := launcher_command()):
        try:
            uninstall.remove_program(Path(launcher[0]), versions, delete_data=everything)
        except Problem as exc:
            problem = str(exc)
    if everything:
        forget_all_keys(folders, system_keepers)
        uninstall.remove_data(folders)
    else:
        uninstall.remove_program_files(folders)
    if problem:
        dialogs.tell(t("One more step"), problem)


if __name__ == "__main__":
    without_window(main)
