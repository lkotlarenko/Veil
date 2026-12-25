# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The text of scanned pages: read by a task, kept with its page, and given to other addons."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from tests.helpers import Browser, finish, wait_for
from tests.test_recognition import ENGLISH, PORTUGUESE, Bench, bench, pretend, sheet  # noqa: F401 - fixtures
from tests.test_scan import RECIPE, Desk, desk, photo  # noqa: F401 - fixtures
from tests.tools import needs_tesseract, use_tools
from veil.addons.scan import texts
from veil.addons.scan.store import MIGRATION
from veil.addons.scan.texts import TEXTS
from veil.core.database import Database
from veil.core.jobs import CANCELLED, FAILED, SUCCEEDED, Job

ENGLISH_ONLY = ["tesseract-eng"]
# Says what it was asked for, so that every page has another text.
ECHO = """lines = [[2, 0, [0, 9, 90, 9], [[0, 0, 40, 10, 95, "casa"], [50, 0, 60, 10, 95, "="], [70, 0, 90, 10, 95, str(task["width"])]]]]
    tell(json.dumps({"lines": lines}).encode())"""


def add_pages(desk: Desk, *widths: int) -> tuple[int, list[int]]:  # noqa: F811
    document = desk.document("Words: *list*")
    for width in widths:
        assert desk.send(f"photo?document={document}", photo((width, 200))).status == 200
    return document, [page["id"] for page in desk.get(f"document?id={document}").json["pages"]]


def recognise(desk: Desk, document: int, **data: Any) -> Job:  # noqa: F811
    reply = desk.post("recognise", id=document, **{"languages": ENGLISH_ONLY, **data})
    assert reply.status == 200, reply.json
    job_id = reply.json["job"]["id"]
    wait_for(lambda: (job := desk.veil.jobs.get(job_id)) and job.finished, 90)
    return finish(desk.veil.jobs, job_id)


def states(desk: Desk, document: int) -> list[str]:  # noqa: F811
    return [page["text"] for page in desk.get(f"document?id={document}").json["pages"]]


def result(desk: Desk, page: int, version: int) -> int:  # noqa: F811
    return int(desk.send(f"result?page={page}&version={version}&recipe={json.dumps(RECIPE).replace(' ', '')}", photo((280, 200))).status)  # fmt: skip


def test_text_is_kept_until_its_page_changes(desk: Desk, pretend: Any) -> None:  # noqa: F811
    pretend(ECHO)
    document, pages = add_pages(desk, 300, 310, 320)
    assert desk.get(f"text?id={document}").json == {"ok": True, "pages": [], "next": None}
    job = recognise(desk, document, pages=[pages[2], pages[0]])
    assert (job.state, job.result) == (SUCCEEDED, {"done": 2, "empty": 0, "failed": 0, "document": document})
    assert states(desk, document) == ["ready", "", "ready"]
    found = desk.get(f"text?id={document}").json
    assert [(page["number"], page["text"], page["old"]) for page in found["pages"]] == [(1, "casa = 300", False), (3, "casa = 320", False)]  # fmt: skip
    words = desk.get(f"words?page={pages[0]}").json
    assert (words["width"], words["height"], words["lines"][0][3][0]) == (
        300,
        200,
        [0, 0, 40, 10, 95, "casa"],
    )
    assert desk.get(f"words?page={pages[1]}").status == 404
    assert desk.get("languages").json["chosen"] == ENGLISH_ONLY  # Remembered for the next time.

    assert result(desk, pages[0], 0) == 200
    assert states(desk, document) == ["old", "", "ready"]
    assert desk.get(f"text?id={document}").json["pages"][0]["old"] is True
    assert desk.get(f"words?page={pages[0]}").status == 404  # Its words stand somewhere else now.
    recognise(desk, document)
    assert states(desk, document) == ["ready"] * 3
    assert desk.get(f"text?id={document}").json["pages"][0]["text"] == "casa = 280"


def test_text_goes_with_its_page_and_its_document(desk: Desk, pretend: Any) -> None:  # noqa: F811
    pretend(ECHO)
    document, pages = add_pages(desk, 300, 310, 320)
    recognise(desk, document)
    count = "SELECT COUNT(*) AS n FROM scan_texts"
    desk.post("remove-page", id=pages[1])
    assert desk.addon.context.database.read(count)[0]["n"] == 2
    desk.post("remove", ids=[document])
    assert desk.addon.context.database.read(count)[0]["n"] == 0


def test_a_page_that_goes_or_breaks_does_not_stop_the_others(desk: Desk, pretend: Any) -> None:  # noqa: F811
    pretend(ECHO)
    document, pages = add_pages(desk, 300, 310, 320)
    (desk.addon.context.storage / "pages" / str(pages[0]) / "photo.jpg").write_bytes(b"broken")
    (desk.addon.context.storage / "pages" / str(pages[1]) / "photo.jpg").unlink()
    job = recognise(desk, document)
    assert (job.state, job.result["failed"], job.result["done"]) == (SUCCEEDED, 1, 1)
    assert states(desk, document) == ["", "", "ready"]
    job = recognise(desk, document, pages=[pages[0]])
    assert (job.state, job.error) == (FAILED, "The text of these pages could not be read.")


def test_a_page_deleted_meanwhile_keeps_no_text(desk: Desk, pretend: Any, tmp_path: Path) -> None:  # noqa: F811
    go, busy = tmp_path / "go", tmp_path / "busy"
    pretend(f"import os; open({str(busy)!r}, 'w').close()\n    while not os.path.exists({str(go)!r}): time.sleep(0.02)\n    {ECHO}")  # fmt: skip
    document, pages = add_pages(desk, 300, 310)
    job_id = desk.post("recognise", id=document, languages=ENGLISH_ONLY).json["job"]["id"]
    wait_for(busy.exists)
    desk.post("remove-page", id=pages[0])
    assert result(desk, pages[1], 0) == 200
    go.touch()
    wait_for(lambda: (job := desk.veil.jobs.get(job_id)) and job.finished)
    rows = desk.addon.context.database.read("SELECT page FROM scan_texts")
    assert [row["page"] for row in rows] == [pages[1]]


def test_stopping_keeps_what_is_done(desk: Desk, pretend: Any, tmp_path: Path) -> None:  # noqa: F811
    second = tmp_path / "second"
    pretend(f"if task['width'] == 310: open({str(second)!r}, 'w').close(); time.sleep(60)\n    {ECHO}")
    document, _pages = add_pages(desk, 300, 310)
    job_id = desk.post("recognise", id=document, languages=ENGLISH_ONLY).json["job"]["id"]
    wait_for(second.exists)
    desk.veil.jobs.cancel(job_id)
    assert finish(desk.veil.jobs, job_id).state == CANCELLED
    assert states(desk, document) == ["ready", ""]


@pytest.mark.parametrize("data", [
    {"languages": None}, {"languages": []}, {"languages": ["eng"]}, {"languages": ["../../tesseract-eng"]}, {"languages": ["--psm"]}, {"languages": [["tesseract-eng"]]},
    {"pages": []}, {"pages": ["1"]}, {"pages": "1"}, {"pages": [999]}, {"pages": [True]}, {"id": 999},
])  # fmt: skip
def test_a_wrong_wish_starts_nothing(desk: Desk, pretend: Any, data: dict[str, Any]) -> None:  # noqa: F811
    pretend(ECHO)
    document, _pages = add_pages(desk, 300)
    reply = desk.post("recognise", **{"id": document, "languages": ENGLISH_ONLY, **data})
    assert reply.status in (400, 404) and reply.json["error"]
    assert not [job for job in desk.veil.jobs.all() if job.addon == "scan"]
    assert desk.get("languages").json["chosen"] == []


def test_nothing_is_read_without_the_program(desk: Desk) -> None:  # noqa: F811
    document, _pages = add_pages(desk, 300)
    assert desk.get("languages").json["languages"] == []
    assert desk.post("recognise", id=document, languages=ENGLISH_ONLY).status == 400


def test_only_logged_in_people_read(desk: Desk) -> None:  # noqa: F811
    stranger = Browser(desk.browser.port)
    for path in ("languages", "text?id=1", "words?page=1"):
        assert stranger.get(f"/api/addons/scan/{path}").status == 401
    for path in ("recognise", "cards"):
        assert stranger.post(f"/api/addons/scan/{path}", {"id": 1}).status in (401, 403)


def test_limits(desk: Desk, pretend: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    pretend(ECHO)
    document, _pages = add_pages(desk, 300, 310, 320)
    recognise(desk, document)
    monkeypatch.setattr(texts, "MAX_ANSWER", 25)
    first = desk.get(f"text?id={document}").json
    assert ([page["number"] for page in first["pages"]], first["next"]) == ([1, 2], 2)
    second = desk.get(f"text?id={document}&from=2").json
    assert ([page["number"] for page in second["pages"]], second["next"]) == ([3], None)
    monkeypatch.setattr(texts, "MAX_ANSWER", 1)  # A page that is larger than an answer still arrives.
    assert len(desk.get(f"text?id={document}").json["pages"]) == 1
    monkeypatch.setattr(texts, "MAX_TOTAL", 10)
    job = recognise(desk, document)
    assert job.state == FAILED and "no room for more text" in job.error
    monkeypatch.setattr(texts, "MAX_CARDS", 2)
    assert desk.post("cards", id=document, to="cards", pairs=False).status == 400


def test_text_becomes_cards(desk: Desk, pretend: Any) -> None:  # noqa: F811
    evil = '[["![x](https://evil.example/a.png)", "="], ["<b>", "*a*"]]'
    pretend(f"""lines = [[1, 0, [0, 9, 90, 9], [[n * 20, 0, n * 20 + 10, 10, 95, word] for n, word in enumerate(words)]]
                              for words in ({evil}[0] + {evil}[1], ["casa", "=", "house"], ["no", "answer", "="], ["plain"])]
    tell(json.dumps({{"lines": lines}}).encode())""")  # fmt: skip
    document, pages = add_pages(desk, 300)
    assert desk.post("cards", id=document, to="cards", pairs=False).json["error"] == "There is no text yet."
    recognise(desk, document)
    keepers = desk.get("languages").json["keepers"]
    assert [keeper["id"] for keeper in keepers] == ["cards"]
    assert desk.post("cards", id=document, to="cards", pairs=True).json["added"] == 2
    assert desk.post("cards", id=document, to="cards", pairs=True).json["same"] == 2
    assert desk.post("cards", id=document, to="cards", pairs=False).json["added"] == 1
    assert desk.post("cards", id=document, to="unknown", pairs=False).status == 400
    made = desk.addon.texts.cards(document, pairs=True)
    assert [(card.front, card.back) for card in made][1] == ("casa", "house")
    assert "![" not in made[0].front and "\\!\\[x\\]\\(https\\:" in made[0].front
    assert made[0].back == "\\<b\\> \\*a\\*"
    assert made[0].key.startswith(f"page{pages[0]}.")


def test_a_backup_brings_the_text_only_with_its_page(desk: Desk, pretend: Any) -> None:  # noqa: F811
    pretend(ECHO)
    document, pages = add_pages(desk, 300, 310)
    recognise(desk, document)
    (own,) = desk.addon.own_files
    assert "scan_texts" in own.tables
    database, storage = desk.addon.context.database, desk.addon.context.storage
    (storage / "pages" / str(pages[0])).rename(storage / "away")
    type(desk.addon).restored(database, storage)
    assert [row["page"] for row in database.read("SELECT page FROM scan_texts")] == [pages[1]]


def test_documents_of_the_version_before_get_the_new_tables(tmp_path: Path) -> None:
    database = Database(tmp_path / "veil.db")
    database.migrate({"tool/scan": (MIGRATION,)})
    database.write("INSERT INTO scan_documents (name, created, changed) VALUES ('Old', 1, 1)")
    database.write("INSERT INTO scan_pages (document, place, version, recipe, size, created) VALUES (1, 1, 2, '', 9, 1)")  # fmt: skip
    database.migrate({"tool/scan": (MIGRATION, TEXTS)})
    assert database.read("SELECT name FROM scan_documents")[0]["name"] == "Old"
    assert database.read("SELECT COUNT(*) AS n FROM scan_texts")[0]["n"] == 0
    database.close()


@needs_tesseract
def test_two_languages_from_the_photo_to_the_text(desk: Desk, tmp_path: Path) -> None:  # noqa: F811
    use_tools(desk.veil)
    document = desk.document("Carta")
    for name, lines in (("a.jpg", PORTUGUESE), ("b.jpg", ENGLISH)):
        assert desk.send(f"photo?document={document}", sheet(tmp_path / name, lines).read_bytes()).status == 200  # fmt: skip
    job = recognise(desk, document, languages=["tesseract-por", "tesseract-eng"])
    assert job.state == SUCCEEDED
    found = [page["text"].replace("\n\n", "\n") for page in desk.get(f"text?id={document}").json["pages"]]
    assert found == ["\n".join(PORTUGUESE), "\n".join(ENGLISH)]


def test_a_text_is_found_from_everywhere(desk: Desk, pretend: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    pretend("""lines = [[2, 0, [0, 9, 90, 9], [[0, 0, 40, 10, 95, "Rechnung"], [50, 0, 60, 10, 95, "vom"]]],
        [0, 0, [0, 29, 90, 29], [[0, 20, 40, 30, 95, "Bäckerei"], [50, 20, 60, 30, 95, "100%"], [70, 20, 90, 30, 95, str(task["width"])]]]]
    tell(json.dumps({"lines": lines}).encode())""")
    document, pages = add_pages(desk, 300, 310)
    job = recognise(desk, document)
    assert job.state == SUCCEEDED, job.error
    monkeypatch.setattr("veil.core.finding.PATIENCE", 60.0)  # Some computers of GitHub are very slow.

    def find(text: str) -> list[tuple[str, str]]:
        reply = desk.browser.get(f"/api/search?text={quote(text)}").json
        assert reply["complete"], "every tool has to answer"
        groups = reply["groups"]
        return [
            (item["path"], item["text"])
            for group in groups
            if group["addon"] == "scan"
            for item in group["items"]
        ]

    assert find("backerei 310") == [(f"document/{document}/{pages[1]}", "Page 2: Bäckerei 100% 310")]
    assert len(find("RECHNUNG")) == 2 and find("100%") and not find("%x") and not find("rechnung nothing")
    desk.post("remove-page", id=pages[1])
    assert find("310") == []
