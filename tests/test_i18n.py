# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The languages of Veil: texts, numbers, who gets which language, and the check of the catalogs."""

from __future__ import annotations

import ast
import sys
import threading
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import i18n_check
import i18n_tokens
import pytest

from tests.community import Repository, allow, install, manifest
from tests.helpers import PASSWORD, Browser, FakeWeb
from tests.languages import spanish
from veil.app import Application
from veil.core import i18n
from veil.core.errors import Problem
from veil.core.i18n import (
    N,
    choose,
    clean_catalog,
    day_text,
    form,
    in_this_language,
    language,
    languages,
    many,
    number_text,
    speaking,
    spoken,
    t,
    together,
)
from veil.core.system_language import system_language
from veil.desktop.companion import Companion
from veil.desktop.menu import View

WORDS: dict[str, dict[str, Any]] = {
    "home": {"Settings": "Ajustes"},
    "program": {
        "Not found.": "No se encontró.", "Saved to {name}": "Guardado en {name}", "{n} files": {"one": "{n} archivo", "other": "{n} archivos"},
        "Wrong password.": "La contraseña es incorrecta.", "Compressing {what}": "Comprimiendo {what}", "the video": "el vídeo",
    },
}  # fmt: skip


@pytest.fixture
def words(tmp_path: Path) -> Iterator[None]:
    gallery = {"page": {"Folders": "Carpetas"}, "program": {"Gallery": "Galería"}}
    with spanish(tmp_path / "words", WORDS, gallery=gallery):
        yield


def test_a_text_comes_in_the_language_of_whoever_asks(words: None) -> None:
    assert t("Saved to {name}", name="Videos") == "Saved to Videos"
    with speaking("es"):
        assert t("Saved to {name}", name="Videos") == "Guardado en Videos"
        assert t("Nobody translated this") == "Nobody translated this"
        assert str(Problem("Not found.")) == "No se encontró."
        assert t("Gallery") == "Galería"
    with speaking("xx"):
        assert language() == "en"


def test_numbers_choose_their_form(words: None) -> None:
    assert [many(n, "{n} file", "{n} files") for n in (0, 1, 1234)] == ["0 files", "1 file", "1,234 files"]
    with speaking("es"):
        assert [many(n, "{n} file", "{n} files") for n in (1, 2)] == ["1 archivo", "2 archivos"]
    assert [form("pl", n) for n in (1, 2, 5, 22, 1.5)] == ["one", "few", "many", "few", "other"]
    assert [form("ru", n) for n in (1, 3, 11, 21)] == ["one", "few", "many", "one"]


def test_a_marked_text_waits_for_its_reader(words: None) -> None:
    """Constants and jobs are written down in English, long before anybody reads them. Texts can be inside of others."""
    title = N("Compressing {what}", what=N("the video"))
    answer = {"title": title, "items": [N("Not found."), 3, None], "name": "Not found."}
    assert title == "Compressing the video" and spoken(answer) == answer
    with speaking("es"):
        said = spoken(answer)
        # What people wrote stays as it is, even if Veil says the same words somewhere.
        assert said == {"title": "Comprimiendo el vídeo", "items": ["No se encontró.", 3, None], "name": "Not found."}  # fmt: skip


def test_values_never_become_part_of_the_pattern(words: None) -> None:
    with speaking("es"):
        assert t("Saved to {name}", name="{name.__class__} {0}") == "Guardado en {name.__class__} {0}"


def test_another_thread_speaks_the_same_language(words: None) -> None:
    heard: list[str] = []
    with speaking("es"):
        threads = [threading.Thread(target=work) for work in (in_this_language(lambda: heard.append(language())), lambda: heard.append(language()))]  # fmt: skip
        for thread in threads:
            thread.start()
            thread.join()
    assert heard == ["es", "en"]


def test_numbers_and_days_look_like_at_home(words: None) -> None:
    assert (number_text(1234.5), day_text(date(2026, 3, 5), year=True)) == ("1,234.5", "March 5, 2026")
    with speaking("pt-BR"):
        assert number_text(1234.5) == "1.234,5"


def test_a_sentence_that_nobody_marked_is_found() -> None:
    script = """
    toast(t('This is marked.')); toast(t`So is ${this}.`); toast('This one is not.'); many(n, 'One file is here.', '{n} files are here.');
    h('p', {}, sum(x), `. Saved in “${folder} / ${inside}”.`); h('div', { class: 'row small' }); `M1 ${x} 5 6.5 Z`; t(x ? 'a' : 'b');
    amounts(count, '{n} drop');
    """
    found = [text for text, _line in i18n_check.forgotten_texts(script)]
    assert found == ["This one is not.", ". Saved in “{} / {}”.", "{n} drop"]
    program = """
def remove(name):
    'This only explains the program.'
    raise ValueError("This is for programmers only.") if name else Problem("This is translated by itself.")
KEPT = N("This one is marked.")
line(name, wanted="Give the account a name.")
"""
    said = i18n_check.forgotten_sentences(ast.parse(program), {"Problem"})
    assert [text for text, _line in said] == ["Give the account a name."]
    assert i18n_check.forgotten() == []


@pytest.mark.parametrize(
    ("wishes", "found"),
    [("", "en"), ("es-MX,en;q=0.5", "es"), ("de, pt;q=0.8, en;q=0.9", "en"), ("PT-br", "pt-BR"), ("pt", "pt-BR"),
     ("fr,;q=x,es;q=nonsense", "en"), ("," * 100_000, "en")],
)  # fmt: skip
def test_the_browser_says_what_it_would_like(words: None, wishes: str, found: str) -> None:
    assert choose(wishes) == found


def test_english_needs_no_words(caplog: pytest.LogCaptureFixture) -> None:
    """The code has the English texts, so there is no file, and nothing is wrong about that."""
    assert i18n.program_words("en") == {} and not caplog.records


def test_a_damaged_catalog_leaves_the_rest() -> None:
    assert clean_catalog({"page": {"a": "b", "c": 3, "d": {"one": 1}, "e": {"other": "f"}}, "x": []}) == {"page": {"a": "b", "e": {"other": "f"}}}  # fmt: skip
    with pytest.raises(ValueError, match="object"):
        clean_catalog([])


# --- Over the network ---


def test_answers_follow_the_browser_until_somebody_chooses(words: None, browser: Browser) -> None:
    def problem(**headers: str) -> str:
        return str(browser.get("/api/no-such-thing", **headers).json["error"])

    assert problem() == "Not found."
    assert problem(accept_language="es-AR,es;q=0.9") == "No se encontró."
    browser.cookie = f"{browser.cookie}; veil_language=es"
    assert problem(accept_language="en") == "No se encontró."
    assert 'lang="es"' in browser.get("/").body.decode()
    assert 'lang="en"' in Browser(browser.port).get("/").body.decode()


def test_the_words_of_a_page_come_as_a_script(words: None, browser: Browser) -> None:
    """Also before anybody logged in, because the page for that needs them."""
    guest = Browser(browser.port)
    reply = guest.get("/words/es/home.js")
    assert reply.status == 200 and reply.body.decode() == 'export default {"Settings":"Ajustes"};\n'
    assert "javascript" in str(reply.headers["Content-Type"])
    assert b"Carpetas" in guest.get("/words/es/gallery.js").body
    for wrong in ("es/program.js", "xx/home.js", "es/..%2f..%2fhome.js", "es/../home.js", "es/home.json", "es/", "en/home.js"):  # fmt: skip
        assert guest.get(f"/words/{wrong}").status == 404, wrong


def test_everybody_chooses_an_own_language(words: None, veil: Application, browser: Browser) -> None:
    session = browser.get("/api/session").json
    assert session["language"] == "auto" and session["languages"] == dict(languages())
    assert browser.post("/api/language", {"language": "es"}).status == 200
    assert browser.get("/api/session").json["language"] == "es"
    assert browser.get("/api/addons").json["language"] == "es"
    assert browser.post("/api/language", {"language": "xx"}).status == 400
    assert browser.get("/api/session").json["language"] == "es"
    assert Browser(browser.port).post("/api/language", {"language": "es"}).status == 401


def test_the_login_answers_in_the_language_of_the_page(words: None, browser: Browser) -> None:
    guest = Browser(browser.port)
    guest.cookie = "veil_language=es"
    reply = guest.login("wrong" + PASSWORD)
    assert reply.status == 401 and reply.json["error"] == "La contraseña es incorrecta."


# --- Addons by other people ---


def test_an_addon_by_others_brings_its_own_words(words: None, veil: Application, browser: Browser, web: FakeWeb) -> None:  # fmt: skip
    allow(veil)
    catalog = (
        '{"page": {"Settings": "Opciones"}, "program": {"Says hello.": "Dice hola.", "Not found.": "MALO"}}'
    )
    Repository(web).offer(manifest(), {"locales/es.json": catalog})
    addon = install(veil)
    browser.cookie = f"{browser.cookie}; veil_language=es"
    (said,) = [item for item in browser.get("/api/addons").json["addons"] if item["id"] == addon]
    assert said["description"] == "Dice hola." and said["name"] == "Hello"
    frame = f"/guests/{said['frame']['token']}/veil/words"
    assert b"Opciones" in browser.get(f"{frame}/es/addon.js").body
    assert b"Ajustes" in browser.get(f"{frame}/es/home.js").body
    # It cannot put words into the mouth of Veil.
    assert b"Opciones" not in browser.get("/words/es/home.js").body
    assert browser.get("/api/no-such-thing").json["error"] == "No se encontró."


def test_names_are_listed_as_people_say_them() -> None:
    assert [together(names) for names in ([], ["Tea"], ["Tea", "Milk"], ["Tea", "Milk", "Bread"])] == [
        "", "Tea", "Tea and Milk", "Tea, Milk and Bread",
    ]  # fmt: skip
    with speaking("es"):
        assert together(["Tea", "Milk"]) == "Tea y Milk"


def test_units_and_lists_of_files_are_translated_too(veil: Application, browser: Browser) -> None:
    folder = veil.own.folders.files / "notes" / "images"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "one").write_bytes(b"x")
    browser.cookie += "; veil_language=es"
    fetch = next(one for one in browser.get("/api/addons").json["addons"] if one["id"] == "fetch")
    assert "KB por segundo" in {setting["unit"] for setting in fetch["settings"]}
    texts = {item["id"]: item["text"] for item in browser.get("/api/statistics/room").json["items"]}
    assert "Imágenes en Notas" in texts["notes"]


@pytest.mark.parametrize("content", ["[1]", "{", '{"a":' * 5000, "x" * (1024**2 + 1)])
def test_damaged_words_of_an_addon_are_refused(veil: Application, web: FakeWeb, content: str) -> None:
    allow(veil)
    Repository(web).offer(manifest(), {"locales/es.json": content})
    with pytest.raises(AssertionError, match="translations"):
        install(veil)


# --- The check for translators ---


def test_the_check_finds_every_kind_of_text() -> None:
    script = """import { t, many } from './i18n.js';
      t('One'); t`Two ${name(t('Three'))} and ${x}`; many(list.length, '{n} file', '{n} files'); const at = a / b; t("It's /four/");
      const pattern = /t\\('No'\\)/; // t('No')
      object.t('No'); function t() {} t(`Five`); t(variable);"""
    assert [text for text, _, _ in i18n_tokens.script_texts(script)] == ["One", "Two {0} and {1}", "Three", "{n} files", "It's /four/", "Five"]  # fmt: skip


@pytest.mark.parametrize(
    ("text", "translation", "many", "fault"),
    [("Save {name}", "Guardar {nombre}", False, "places"), ("Save {name}", "Guardar", False, "places"),
     ("Save", " Guardar", False, "space"), ("Save", "Guardar todo ahora mismo", False, "longer"),
     ("{n} files", "{n} archivos", True, "forms"), ("{n} files", {"other": "{n} archivos"}, True, "forms"),
     ("Files", {"one": "x", "other": "y"}, False, "one text")],
)  # fmt: skip
def test_the_check_finds_mistakes(text: str, translation: i18n_check.Words, many: bool, fault: str) -> None:
    faults = list(i18n_check._faults(text, translation, "es", many))
    assert any(fault in item for item in faults), faults


def test_the_check_accepts_what_is_right() -> None:
    assert not list(i18n_check._faults("Save {name}", "Guardar {name}", "es", False))
    assert not list(i18n_check._faults("{n} files", {"one": "un archivo", "other": "{n} archivos"}, "es", True))  # fmt: skip


@pytest.mark.skipif(sys.platform in {"win32", "darwin"}, reason="These systems are asked in another way")
@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ({"LANG": "pt_BR.UTF-8"}, "pt-BR"), ({"LANG": "es_MX.UTF-8@x"}, "es"), ({"LANG": "C.UTF-8"}, "en"), ({}, "en"),
        ({"LANG": "xx_XX"}, "en"), ({"LANG": "en_US.UTF-8", "LC_ALL": "es_ES"}, "es"),
        ({"LANG": "de_DE.UTF-8", "LANGUAGE": "nn:pt_BR:en"}, "pt-BR"), ({"LANG": "C", "LANGUAGE": "es"}, "en"),
    ],
)  # fmt: skip
def test_the_language_of_the_computer(
    monkeypatch: pytest.MonkeyPatch, said: dict[str, str], expected: str
) -> None:
    for name in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        monkeypatch.delenv(name, raising=False)
    for name, value in said.items():
        monkeypatch.setenv(name, value)
    system_language.cache_clear()
    assert system_language() == expected
    system_language.cache_clear()


def test_every_system_has_a_language() -> None:
    assert system_language() in i18n.languages()


def test_the_menu_of_the_icon_speaks_like_the_owner(tmp_path: Path) -> None:
    trays: list[View] = []

    class Shown:
        def show(self, view: View) -> None:
            trays.append(view)

        def run(self) -> None: ...

        def stop(self) -> None: ...

    told: list[tuple[str, str]] = []
    words = {"program": {"Open Veil": "Abrir Veil", "Veil has stopped": "Veil se detuvo"}}
    with spanish(tmp_path / "veil", words):
        companion = Companion([], tmp_path, lambda click: Shown(), tell=lambda *text: told.append(text))
        companion._language, companion._state = "es", {}
        companion._draw()
        companion._tell(N("Veil has stopped"), "?")
    assert trays[-1].items[0].label == "Abrir Veil"
    assert told == [("Veil se detuvo", "?")]
