# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dependencies point inward: web -> addons -> core and security."""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

from veil.core.media import picture_worker, pictures

SOURCE = Path(__file__).resolve().parents[1] / "src" / "veil"
MODULES = {
    ".".join(("veil", *path.relative_to(SOURCE).with_suffix("").parts)).removesuffix(".__init__"): path
    for path in SOURCE.rglob("*.py")
}
ALLOWED = {
    "core": {"core", "security"},
    "security": {"core", "security"},
    "addons": {"core", "security"},  # And its own addon, see below.
    "web": {"core", "security", "web"},
    "desktop": {"core", "security", "desktop"},
}


def imports(path: Path, *, at_start: bool) -> set[str]:
    """Return imported Veil modules, only those loaded at once if ``at_start``."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skipped = set()
    for node in ast.walk(tree):
        checking = isinstance(node, ast.If) and "TYPE_CHECKING" in ast.unparse(node.test)
        if checking or (at_start and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))):
            skipped |= {id(child) for child in ast.walk(node) if child is not node}
    found = set()
    for node in ast.walk(tree):
        if id(node) in skipped:
            continue
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path.name}: use full names for imports"
            names = {f"{node.module}.{alias.name}" for alias in node.names}
            found |= {name if name in MODULES else str(node.module) for name in names}
    return {name for name in found if name.split(".")[0] == "veil"}


def part(module: str, position: int) -> str:
    return [*module.split("."), "", "", ""][position]


@pytest.mark.parametrize("module", sorted(MODULES))
def test_imports_point_inward(module: str) -> None:
    layer = part(module, 1)
    if layer not in ALLOWED:
        return  # app, legacy and __main__ put everything together.
    for target in imports(MODULES[module], at_start=False):
        other = part(target, 1)
        same_addon = layer == other == "addons" and part(module, 2) == part(target, 2)
        assert target == "veil" or other in ALLOWED[layer] or same_addon, f"{module} must not import {target}"


def test_there_are_no_import_cycles() -> None:
    graph = {module: imports(path, at_start=True) - {"veil"} for module, path in MODULES.items()}
    done: set[str] = set()

    def visit(module: str, trail: tuple[str, ...]) -> None:
        assert module not in trail, " -> ".join((*trail, module))
        if module not in done:
            for target in graph.get(module, set()):
                visit(target, (*trail, module))
            done.add(module)

    for module in graph:
        visit(module, ())


def test_veil_itself_never_loads_an_image_library() -> None:
    """Pictures are only opened in separate processes. This also saves memory."""
    code = "import sys, veil.app; print([name for name in ('PIL', 'pillow_heif', 'pypdfium2', 'mutagen') if name in sys.modules])"
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
        cwd=SOURCE.parent,
    )
    assert result.stdout.strip() == "[]"
    assert pictures.MAX_ANSWER == picture_worker.MAX_ANSWER  # Written twice for this reason.


def test_a_start_loads_only_what_every_start_needs() -> None:
    """These take several MB of memory, so they wait until somebody needs them."""
    code = "import sys, veil.app, veil.__main__; print(*sys.modules)"
    environment = {**os.environ, "PYTHONPATH": str(SOURCE.parent)}
    result = subprocess.run(
        [sys.executable, "-c", code], env=environment, capture_output=True, text=True, check=True
    )
    assert not {"cryptography", "PIL", "pillow_heif", "pypdfium2", "jeepney", "mutagen"} & set(
        result.stdout.split()
    )


# A file with more than 500 lines needs a reason. Those of the engine of extensions belong to other projects.
LONG = {
    "app.py": "the one place where all parts are put together, in the order in which they need each other",
    "core/notifications/center.py": "one lock and one thread for everything that is said, planned and chosen",
    "core/community/library.py": "one place decides what happens to an addon of other people, from the package to its end",
    "core/contract.py": "everything that an addon can call or answer is found in one place",
    "core/binary_catalog.py": "one list of programs and models, with the address and the checksum of each file",
    "core/binaries.py": "finding, loading, trying out and going back work on the same folders",
    "household.py": "one lock for all spaces that open, rest and close",
    "addons/calendar/book.py": "events and their repetitions are read and written with the same rules",
    "addons/calendar/sync.py": "one run of comparing with a server, step after step",
    "web/static/kit/viewer.js": "every input of the viewer changes the same picture, the same controls and the same focus",
    "addons/docs/ui/model.js": "pure functions that change a document and use each other",
}


def test_long_files_have_a_reason() -> None:
    long = {
        path.relative_to(SOURCE).as_posix()
        for path in SOURCE.rglob("*")
        if path.suffix in {".py", ".js", ".css"} and path.name != "parse5.js" and len(path.read_text("utf-8").splitlines()) > 500
    }  # fmt: skip
    assert long == set(LONG)
