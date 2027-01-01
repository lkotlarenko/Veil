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


def test_github_can_read_every_line(workflow: str) -> None:
    """In a value without quotes, a colon before a space starts a new entry. GitHub refuses the whole file then."""
    text_below = -1  # How far the key of a text over several lines is indented.
    for line in workflow.splitlines():
        indent = len(line) - len(line.lstrip())
        if not line.strip() or (0 <= text_below < indent):
            continue
        text_below = -1
        found = re.fullmatch(r"(\s*(?:-\s+)?)[\w-]+:(?:\s+(.*))?", line)
        value = re.sub(r"\s+#.*", "", (found and found[2]) or "")
        if found and re.fullmatch(r"[|>][+-]?", value):
            text_below = len(found[1])
        elif value[:1] not in {"'", '"', "[", "{", "#"}:
            assert not re.search(r":(\s|$)", value), line.strip()


def test_actions_are_pinned_to_full_commits(workflow: str) -> None:
    uses = re.findall(r"^\s*(?:-\s+)?uses:\s*(.+)$", workflow, re.MULTILINE)
    assert uses
    for value in uses:
        if value == "./.github/workflows/installers.yml":
            continue  # Our own file, from the same commit.
        assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}\s+# v\d+(\.\d+)*", value), value


def test_no_privileged_or_untrusted_triggers(workflow: str) -> None:
    assert not re.search(r"\b(pull_request_target|workflow_run|issue_comment)\b", workflow)


def test_token_is_read_only_by_default(workflow: str) -> None:
    assert re.search(r"^permissions:\n  contents: read\n(?! )", workflow, re.MULTILINE)
    assert "write-all" not in workflow


# Every permission to write, by file and job. Everything else is read-only.
MAY_WRITE = {
    ("codeql.yml", "analyze"): {"security-events"},
    ("pages.yml", "deploy"): {"pages", "id-token"},
    ("release.yml", "publish"): {"contents", "id-token", "attestations"},
    ("release.yml", "website"): {"actions"},
    ("ytdlp-manifest.yml", "publish"): {"contents", "id-token", "attestations"},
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


def test_installers_contain_only_locked_packages() -> None:
    """A package that is built from source could fetch build tools that nobody locked."""
    text = next(path for path in WORKFLOWS if path.name == "installers.yml").read_text("utf-8")
    commands = re.findall(r"pip\"? install (.*)", text)
    locked = "--require-hashes --only-binary :all:"
    assert commands and all(locked in line or '"${packages[@]}"' in line for line in commands)
    assert f"packages=({locked})" in text
    assert text.count("--no-binary") == text.count("--no-binary cryptography --no-build-isolation") == 1


PUBLISHING = ("release.yml", "ytdlp-manifest.yml")


def job(file: str, name: str) -> str:
    return jobs_of(next(path for path in WORKFLOWS if path.name == file))[name]


@pytest.mark.parametrize("file", PUBLISHING)
def test_the_job_that_publishes_runs_no_code_of_the_repository(file: str) -> None:
    publish = job(file, "publish")
    assert "actions/checkout@" not in publish
    assert not re.search(r"\b(python|pip|npm|scripts/)", publish)
    assert re.search(r"needs: \[.*\bverify\]", publish), "only what was checked is published"


def test_the_jobs_that_renew_the_website_run_no_code_of_the_repository() -> None:
    """What is published comes from the tag of a release, which nobody can change."""
    for text in (job("pages.yml", "deploy"), job("release.yml", "website")):
        assert "actions/checkout@" not in text
        assert not re.search(r"\b(python|pip|npm|scripts/)", text)
    assert "ref: refs/tags/${{ steps.look.outputs.tag }}" in job("pages.yml", "build")
    pages = next(path for path in WORKFLOWS if path.name == "pages.yml").read_text("utf-8")
    assert "\non:\n  workflow_dispatch:\n\n" in pages


def test_releases_only_come_from_tags() -> None:
    """A skipped job would skip all jobs after it, so each one names the job before it, which has to be good."""
    before = {"sign": "manifest", "verify": "sign", "publish": "verify", "website": "publish"}
    for name, needed in before.items():
        text = job("release.yml", name)
        assert (
            f"    if: github.ref_type == 'tag' && !cancelled() && needs.{needed}.result == 'success'\n"
            in text
        )
        assert re.search(rf"    needs: \[.*\b{needed}\]\n", text), name


def test_a_release_only_takes_files_of_exactly_its_commit() -> None:
    """They come from a complete run of the same file for the same commit, and never from a branch of somebody else."""
    look = job("release.yml", "find")
    for rule in (
        "head_sha=$GITHUB_SHA&event=workflow_dispatch&status=success",
        ".head_sha == env.GITHUB_SHA",
        ".head_branch == env.BRANCH",
        ".head_repository.full_name == env.GITHUB_REPOSITORY",
        '.path == ".github/workflows/release.yml"',
        "BRANCH: ${{ github.ref_type == 'tag' && 'main' || github.ref_name }}",
    ):
        assert rule in look, rule
    assert "actions/checkout@" not in look and ": write" not in look
    # Every kind of file that is built has to be there.
    made = {
        name.replace("${{ matrix.name }}", computer)
        for text in (job("release.yml", "source"), *jobs_of(next(p for p in WORKFLOWS if p.name == "installers.yml")).values())
        for name in re.findall(r"^          name: (release-.*)$", text, re.MULTILINE)
        for computer in ("arm64", "x64")
    }  # fmt: skip
    assert f'"$files" = "{" ".join(sorted(made))}"' in look and len(made) == 5
    for name in ("source", "installers"):
        assert "    needs: [find]\n    if: needs.find.outputs.run == ''\n" in job("release.yml", name)
    for name in ("manifest", "publish"):
        assert job("release.yml", name).count("run-id: ${{ needs.find.outputs.run || github.run_id }}") == 1


def test_the_finished_archive_is_tested_before_the_tag() -> None:
    text = job("ci.yml", "tests")
    step = text.split("name: Test the finished archive", 1)[1].split("      - name:", 1)[0]
    assert "scripts/release_pack.py" in step and "tests.run rest" in step and "VEIL_TEST_TOOLS" not in step


@pytest.mark.parametrize("file", PUBLISHING)
def test_the_signing_key_only_meets_openssl(file: str) -> None:
    """The job with the key needs an approval, has no rights, and runs no code of anybody else."""
    sign = job(file, "sign")
    assert "    environment: release-signing\n" in sign and "    permissions: {}\n" in sign
    assert "actions/checkout@" not in sign
    assert not re.search(r"\b(python|pip|npm|curl|wget|gh|scripts/)\b", sign)
    actions = set(re.findall(r"uses: ([\w./-]+)@", sign))
    assert actions == {"actions/download-artifact", "actions/upload-artifact"}


def test_secrets_are_only_where_they_are_needed() -> None:
    found = {
        (path.name, name, secret)
        for path in WORKFLOWS
        for name, text in jobs_of(path).items()
        for secret in re.findall(r"secrets\.(\w+)", text)
    }
    used = {
        ("windows", "SIGNPATH_API_TOKEN"),
        ("macos", "APPLE_CERTIFICATE"),
        ("macos", "APPLE_CERTIFICATE_PASSWORD"),
        ("macos", "APPLE_API_KEY"),
    }
    assert found == {
        *((file, "sign", "VEIL_SIGNING_KEY") for file in PUBLISHING),
        *(("installers.yml", name, secret) for name, secret in used),
        # Without being passed on by name, they are empty in a called workflow, without any message.
        *(("release.yml", "installers", secret) for _, secret in used),
    }
    assert not any("secrets: inherit" in path.read_text("utf-8") for path in WORKFLOWS)
    for name in ("windows", "macos"):
        text = job("installers.yml", name)
        assert re.search(
            r"environment: \$\{\{ \(github.ref_type == 'tag' \|\| github.event_name == 'workflow_dispatch'\) && vars\.\w+ && 'installer-signing' \|\| '' \}\}",
            text,
        )


def test_checkout_does_not_keep_credentials(workflow: str) -> None:
    assert workflow.count("actions/checkout@") == workflow.count("persist-credentials: false")


def test_every_job_has_a_timeout(workflow: str) -> None:
    jobs = workflow.split("\njobs:\n", 1)[1]
    # A job that only calls another workflow has the limits of the jobs there.
    called = len(re.findall(r"^    uses: \./", jobs, re.MULTILINE))
    assert len(re.findall(r"^  [\w-]+:$", jobs, re.MULTILINE)) - called == jobs.count("timeout-minutes:")


def test_event_data_is_not_put_into_shell_commands(workflow: str) -> None:
    for command in re.findall(r"run:.*(?:\n {10,}.*)*", workflow):
        assert "${{ github.event" not in command
        assert "${{ github.head_ref" not in command
        assert "${{ inputs." not in command and "${{ needs." not in command


def test_a_job_that_calls_a_workflow_passes_on_the_rights_that_it_needs() -> None:
    """GitHub refuses to start a whole workflow if a called job asks for more than its caller has."""
    wanted = {
        permission
        for text in jobs_of(next(path for path in WORKFLOWS if path.name == "installers.yml")).values()
        for permission in re.findall(r"^      ([\w-]+: read)\b", text, re.MULTILINE)
    }
    granted = set(re.findall(r"^      ([\w-]+: read)\b", job("release.yml", "installers"), re.MULTILINE))
    assert wanted == granted == {"contents: read", "actions: read"}


def test_nothing_from_a_cache_gets_into_a_release() -> None:
    """Every job of the main branch can write into the cache, also one that runs the tests."""
    for name in ("release.yml", "installers.yml", "ytdlp-manifest.yml", "pages.yml"):
        text = next(path for path in WORKFLOWS if path.name == name).read_text("utf-8")
        assert "actions/cache" not in text and not re.search(r"^\s+cache:", text, re.MULTILINE), name


def test_slow_computers_test_the_python_of_the_installers() -> None:
    tested = set(re.findall(r'python: "([\d.]+)"', job("ci.yml", "computers")))
    built = {
        version
        for name in ("linux", "windows", "macos")
        for version in re.findall(r'python-version: "([\d.]+)"', job("installers.yml", name))
    }
    assert len(built) == 1 and tested == built


def test_a_newer_push_stops_an_older_run_but_never_a_release() -> None:
    texts = {path.name: path.read_text("utf-8") for path in WORKFLOWS}
    assert "  group: ci-${{ github.ref }}\n  cancel-in-progress: true\n" in texts["ci.yml"]
    assert "cancel-in-progress: false\n" in texts["release.yml"]
    assert "cancel-in-progress: ${{ github.ref_type == 'branch' }}\n" in texts["installers.yml"]


def test_no_part_of_the_tests_is_left_out() -> None:
    ci = next(path for path in WORKFLOWS if path.name == "ci.yml").read_text("utf-8")
    found: dict[str, set[int]] = {}
    for part, parts in re.findall(r"\b(\d)/(\d)\b", ci):
        found.setdefault(parts, set()).add(int(part))
    assert found and all(have == set(range(1, int(parts) + 1)) for parts, have in found.items())
    needed = re.search(r"needs: \[(.*)\]", job("ci.yml", "passed"))
    assert needed
    names = set(needed[1].split(", "))
    assert names == set(jobs_of(next(path for path in WORKFLOWS if path.name == "ci.yml"))) - {"passed", "dependencies"}  # fmt: skip
    assert job("ci.yml", "passed").count("success") == len(names)
