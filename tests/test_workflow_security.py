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


# Every permission to write, by file and job. Everything else is read-only.
MAY_WRITE = {
    ("codeql.yml", "analyze"): {"security-events"},
    ("release.yml", "publish"): {"contents", "id-token", "attestations"},
}


def jobs_of(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8").split("\njobs:\n", 1)[1]
    parts = re.split(r"^  ([\w-]+):$", text, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def test_only_listed_jobs_may_write() -> None:
    found = {
        (path.name, job): set(permissions)
        for path in WORKFLOWS
        for job, text in jobs_of(path).items()
        if (permissions := re.findall(r"^\s+([\w-]+): write\b", text, re.MULTILINE))
    }
    assert found == MAY_WRITE


def test_the_job_that_publishes_runs_no_code_of_the_repository() -> None:
    path = next(path for path in WORKFLOWS if path.name == "release.yml")
    publish = jobs_of(path)["publish"]
    assert "actions/checkout@" not in publish
    assert not re.search(r"\b(python|pip|npm|scripts/)", publish)
    assert "if: github.ref_type == 'tag'" in publish


def test_checkout_does_not_keep_credentials(workflow: str) -> None:
    assert workflow.count("actions/checkout@") == workflow.count("persist-credentials: false")


def test_every_job_has_a_timeout(workflow: str) -> None:
    jobs = workflow.split("\njobs:\n", 1)[1]
    assert len(re.findall(r"^  [\w-]+:$", jobs, re.MULTILINE)) == jobs.count("timeout-minutes:")


def test_event_data_is_not_put_into_shell_commands(workflow: str) -> None:
    for command in re.findall(r"run:.*(?:\n {10,}.*)*", workflow):
        assert "${{ github.event" not in command
        assert "${{ github.head_ref" not in command
