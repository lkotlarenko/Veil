# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Measures what Veil needs, and says under which conditions. For Linux, because it reads /proc.

``python -m tests.benchmark [--program FILE] [--starts 21] [--idle 60] [--page]
[--gallery 50000]``. Without ``--program`` it measures this
source code. ``--page`` also opens the homepage and ten tools in the browser of the tests.
``--gallery`` makes that many small pictures, 10 in each folder, and measures the Gallery with them.
Everything happens in a temporary folder. Close other programs before, or the numbers say more about them.
"""

from __future__ import annotations

import argparse
import http.client
import io
import os
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import NamedTuple

from PIL import Image

from tests.helpers import PASSWORD, Browser
from veil.core.folders import Folders
from veil.security.auth import OwnerPassword

ROOT = Path(__file__).resolve().parents[1]
PORT = 18865
TOOLS = ("gallery", "folio", "editor", "pdf", "cards", "notes", "calendar", "scan", "meds", "kana")
TICKS = 100  # Linux tells programs the time in hundredths of a second, whatever its own clock does.
SETTLED = 20.0  # Seconds until everything of a start is over.


class Memory(NamedTuple):
    """Megabytes. ``own`` is what would be free again without Veil."""

    resident: float
    own: float

    @classmethod
    def of(cls, pid: int) -> Memory:
        text = Path(f"/proc/{pid}/smaps_rollup").read_text()
        values = {name: int(size) / 1024 for name, size in re.findall(r"^(\w+):\s+(\d+) kB", text, re.M)}
        return cls(values["Rss"], values["Private_Dirty"] + values["Private_Clean"])

    def __str__(self) -> str:
        return f"{self.resident:.1f} MB, of that {self.own:.1f} MB only for Veil"


def work(pid: int) -> tuple[float, int]:
    """Return the processor time in ms, and how often one of the threads woke up."""
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    time_used = (int(fields[11]) + int(fields[12])) * 1000 / TICKS
    wakes = 0
    for task in Path(f"/proc/{pid}/task").iterdir():
        found = re.search(r"^voluntary_ctxt_switches:\s+(\d+)", (task / "status").read_text(), re.M)
        wakes += int(found[1]) if found else 0
    return time_used, wakes


class Subject:
    """The Veil that is measured."""

    def __init__(self, program: Path | None, base: Path) -> None:
        self.data = Folders.for_user(str(base / "data")).create().data
        OwnerPassword(self.data, load=False).set(PASSWORD)
        self._program = program
        self._output = base / "output.txt"
        self._environment = {
            **os.environ, "VEIL_KEY_STORE": "file", "HOME": str(base), "XDG_CONFIG_HOME": str(base / "config"),
            "XDG_DATA_HOME": str(base / "share"), "XDG_CACHE_HOME": str(base / "cache"),
        }  # fmt: skip
        for name in ("PYTHONPATH", "PYTHONDONTWRITEBYTECODE", "DBUS_SESSION_BUS_ADDRESS"):
            self._environment.pop(name, None)
        if program is None:
            self._environment["PYTHONPATH"] = str(ROOT / "src")

    def start(self) -> tuple[subprocess.Popen[bytes], float]:
        """Return the process, and the ms until its first answer."""
        command = [str(self._program)] if self._program else [sys.executable, "-m", "veil"]
        options = ["--headless", "--port", str(PORT), "--data-dir", str(self.data)]
        with self._output.open("ab") as output:
            began = time.perf_counter()
            process = subprocess.Popen(
                [*command, *options], env=self._environment, cwd=self.data, stdout=output, stderr=output
            )
        while True:
            connection = http.client.HTTPConnection("127.0.0.1", PORT, timeout=1)
            try:
                connection.request("GET", "/api/health")
                connection.getresponse().read()
                return process, (time.perf_counter() - began) * 1000
            except OSError:
                if process.poll() is not None:
                    raise SystemExit(self._output.read_text()[-800:]) from None
                time.sleep(0.002)
            finally:
                connection.close()


def end(process: subprocess.Popen[bytes]) -> None:
    process.terminate()
    process.wait(30)


def say(what: str, value: object) -> None:
    print(f"| {what} | {value} |", flush=True)


def conditions(program: Path | None, browser: Browser) -> None:
    info = Path("/proc/cpuinfo").read_text()
    model = re.search(r"^model name\s*:\s*(.+)$", info, re.M)
    ram = re.search(r"^MemTotal:\s+(\d+)", Path("/proc/meminfo").read_text(), re.M)
    addons = browser.get("/api/addons").json["addons"]
    print("| Condition | |\n|---|---|")
    say("Veil", f"{browser.get('/api/update').json['version']}, {'installed' if program else 'source code'}")
    say("System", f"{platform.system()} {platform.release()}, {platform.machine()}")
    say("Processor", f"{model[1] if model else 'unknown'}, {os.cpu_count()} threads")
    say("Memory of the computer", f"{int(ram[1]) / 1024**2:.0f} GB" if ram else "unknown")
    say("Python", "the one of the package" if program else platform.python_version())
    say("Addons switched on", f"{sum(bool(one.get('enabled', True)) for one in addons)} of {len(addons)}")
    say("Profiles", "1, without files")
    say("Icon next to the clock, start with the computer", "neither, only the server")
    print("\n| Measured | |\n|---|---|")


def rest(pid: int, seconds: float) -> str:
    before = work(pid)
    time.sleep(seconds)
    after = work(pid)
    return f"{after[0] - before[0]:.0f} ms of processor time, {after[1] - before[1]} wake-ups"


def use_pages(process: subprocess.Popen[bytes], browser: Browser) -> None:
    from playwright.sync_api import sync_playwright  # type: ignore[import-not-found,unused-ignore]

    name, value = browser.cookie.split("=", 1)
    address = f"http://127.0.0.1:{PORT}/"
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch()
        context = chromium.new_context(viewport={"width": 1280, "height": 800})
        context.add_cookies([{"name": name, "value": value, "url": address}])
        page = context.new_page()
        loaded = []
        page.on("response", lambda reply: loaded.append(reply))
        page.goto(address)
        page.wait_for_selector(".addon-card")
        time.sleep(3)
        for ending, what in ((".js", "JavaScript"), (".css", "Styles")):
            files = [one for one in loaded if one.url.split("?")[0].endswith(ending)]
            size = sum(one.request.sizes()["responseBodySize"] for one in files) / 1024
            say(f"{what} of the homepage", f"{len(files)} files, {size:.0f} KB")
        ready = page.evaluate("performance.getEntriesByType('navigation')[0].domContentLoadedEventEnd")
        say("Homepage ready in the browser", f"{ready:.0f} ms")
        for tool in TOOLS:
            page.goto(f"{address}#/{tool}")
            time.sleep(3)
        say(f"Memory after {len(TOOLS)} tools were open", Memory.of(process.pid))
        chromium.close()


def ask(browser: Browser, times: int, path: str, body: object) -> str:
    """Return the median time of an answer."""
    found = []
    for _ in range(times):
        began = time.perf_counter()
        assert browser.post(path, body).status == 200
        found.append((time.perf_counter() - began) * 1000)
    return f"{statistics.median(found):.0f} ms"


def look(browser: Browser, path: str, body: object, name: str) -> str:
    """Let the Gallery look for files, and return how long it took."""
    began = time.perf_counter()
    job = browser.post(path, body).json[name]["id"]
    while True:
        state = next(one["state"] for one in browser.get("/api/jobs").json["jobs"] if one["id"] == job)
        if state not in {"queued", "running"}:
            assert state == "succeeded", state
            return f"{(time.perf_counter() - began) * 1000:.0f} ms"
        time.sleep(0.01)


def use_gallery(browser: Browser, base: Path, count: int) -> None:
    small = io.BytesIO()
    Image.new("RGB", (32, 24), "teal").save(small, "JPEG")
    for number in range(count):
        folder = base / "pictures" / f"{number // 1000:03}" / f"{number // 10 % 100:02}"
        if number % 10 == 0:
            folder.mkdir(parents=True)
        (folder / f"picture {number:06}.jpg").write_bytes(small.getvalue())
    time.sleep(3)  # Veil does not rely on folders that changed a moment ago.
    chosen = browser.post("/api/folders", {"address": str(base / "pictures")}).json["id"]
    values = {"addon": "gallery", "values": {"folders": [chosen], "previews": False}}
    assert browser.post("/api/settings", values).status == 200
    gallery = "/api/addons/gallery"
    say(f"Gallery: first look at {count:,} files", look(browser, f"{gallery}/scan", {}, "job"))
    say("Gallery: complete look again", look(browser, f"{gallery}/scan", {}, "job"))
    time.sleep(61)  # Within a minute, opening it again does not look again.
    say("Gallery: look when it opens, nothing changed", look(browser, f"{gallery}/browse", {}, "scan"))
    say("Gallery: list of all files", ask(browser, 9, f"{gallery}/browse", {}))
    say("Gallery: search for a name", ask(browser, 9, f"{gallery}/browse", {"search": "picture 0123"}))


def main() -> None:
    if sys.platform != "linux":
        raise SystemExit("This program reads /proc, so it needs Linux.")
    parser = argparse.ArgumentParser(description="Measure what Veil needs.")
    parser.add_argument("--program", type=Path)
    parser.add_argument("--starts", type=int, default=21)
    parser.add_argument("--idle", type=float, default=60)
    parser.add_argument("--page", action="store_true")
    parser.add_argument("--gallery", type=int, default=0, metavar="FILES")
    options = parser.parse_args()
    program = options.program.resolve() if options.program else None
    with tempfile.TemporaryDirectory(prefix="veil-benchmark-") as base:
        subject = Subject(program, Path(base))
        end(subject.start()[0])  # The first one makes the database and the files that Python prepares.
        times = []
        for _ in range(options.starts):
            process, needed = subject.start()
            times.append(needed)
            end(process)
        process, _ = subject.start()
        try:
            time.sleep(SETTLED)
            memory, quiet = Memory.of(process.pid), rest(process.pid, options.idle)
            browser = Browser(PORT)
            browser.login()
            conditions(program, browser)
            say(f"Start until the first answer, median of {len(times)}", f"{statistics.median(times):.0f} ms")
            say(f"Memory (RSS) {SETTLED:.0f} seconds after the start", memory)
            say(f"Idle for {options.idle:.0f} seconds, no page open", quiet)
            if options.page:
                use_pages(process, browser)
                time.sleep(SETTLED)
                say(f"Idle for {options.idle:.0f} seconds after use", rest(process.pid, options.idle))
            if options.gallery:
                use_gallery(browser, Path(base), options.gallery)
        finally:
            end(process)


if __name__ == "__main__":
    main()
