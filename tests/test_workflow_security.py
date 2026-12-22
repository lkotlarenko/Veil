# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Static rules for GitHub Actions workflows."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

WORKFLOWS = sorted((Path(__file__).resolve().parents[1] / ".github" / "workflows").glob("*.y*ml"))


def test_workflows_exist() -> None:
    assert WORKFLOWS


@pytest.fixture(params=WORKFLOWS, ids=lambda path: path.name)
def workflow(request: pytest.FixtureRequest) -> str:
    path: Path = request.param
    return path.read_text(encoding="utf-8")


def test_actions_are_pinned_to_full_commits(workflow: str) -> None:
    uses = re.findall(r"^\s*(?:-\s+)?uses:\s*(.+)$", workflow, re.MULTILINE)
    assert uses
    for value in uses:
        assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}\s+# v\d+(\.\d+)*", value), value


def test_no_privileged_or_untrusted_triggers(workflow: str) -> None:
    assert not re.search(r"\b(pull_request_target|workflow_run|issue_comment)\b", workflow)


def test_token_is_read_only_by_default(workflow: str) -> None:
    assert re.search(r"^permissions:\n  contents: read\n(?! )", workflow, re.MULTILINE)
    assert "write-all" not in workflow


def test_only_code_scanning_may_write(workflow: str) -> None:
    assert set(re.findall(r"^\s+([\w-]+): write\s*$", workflow, re.MULTILINE)) <= {"security-events"}


def test_checkout_does_not_keep_credentials(workflow: str) -> None:
    assert workflow.count("actions/checkout@") == workflow.count("persist-credentials: false")


def test_every_job_has_a_timeout(workflow: str) -> None:
    jobs = workflow.split("\njobs:\n", 1)[1]
    assert len(re.findall(r"^  [\w-]+:$", jobs, re.MULTILINE)) == jobs.count("timeout-minutes:")


def test_event_data_is_not_put_into_shell_commands(workflow: str) -> None:
    for command in re.findall(r"run:.*(?:\n {10,}.*)*", workflow):
        assert "${{ github.event" not in command
        assert "${{ github.head_ref" not in command
