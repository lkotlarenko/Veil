# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dependencies point inward: web -> tools -> core and security."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "src" / "veil"
MODULES = {
    ".".join(("veil", *path.relative_to(SOURCE).with_suffix("").parts)).removesuffix(".__init__"): path
    for path in SOURCE.rglob("*.py")
}
ALLOWED = {
    "core": {"core", "security"},
    "security": {"core", "security"},
    "tools": {"core", "security"},  # And its own tool, see below.
    "web": {"core", "security", "web"},
}
# The old page needs particular tools. This file is deleted in milestone 2.
EXCEPTIONS = {("veil.web.compat", "tools")}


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
        same_tool = layer == other == "tools" and part(module, 2) == part(target, 2)
        assert target == "veil" or other in ALLOWED[layer] or same_tool or (module, other) in EXCEPTIONS, (
            f"{module} must not import {target}"
        )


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
