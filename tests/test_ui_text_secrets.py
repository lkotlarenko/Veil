# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Encrypting, codes and tokens in Text. Another program checks that the encryption is what it says."""

from __future__ import annotations

import base64
import json
import os
import re
from typing import Any

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM, ChaCha20Poly1305
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from tests.browser import OpenPage, playwright  # type: ignore[attr-defined]
from tests.helpers import Browser
from tests.test_ui_text_tools import API, CLIPBOARD, DESKTOP, SMALL, area, open_tool, press

expect = playwright.expect
PASSWORD = "Größe-of-a-test"  # Only for these tests.
TEXT = "Olá 👩\u200d👧, a secret\nin two lines  "
BEGIN, END = "-----BEGIN VEIL ENCRYPTED TEXT-----", "-----END VEIL ENCRYPTED TEXT-----"


@pytest.fixture
def page(open_page: OpenPage) -> Any:
    page = open_page("#/text", **DESKTOP, **CLIPBOARD)
    expect(area(page)).to_be_visible()
    return page


def call(page: Any, module: str, name: str, *args: Any) -> Any:
    found = page.evaluate(
        "async ([address, name, args]) => { try { return { ok: await (await import(address))[name](...args) }; } catch (error) { return { problem: error.message }; } }",
        [f"/addons/text/{module}.js", name, list(args)],
    )
    return found["problem"] if "problem" in found else found["ok"]


def parts(armor: str) -> tuple[bytes, bytes]:
    lines = armor.split("\n")
    assert lines[0] == BEGIN and lines[-1] == END and max(map(len, lines[1:-1])) <= 64
    data = base64.b64decode("".join(lines[1:-1]), validate=True)
    return data[:37], data[37:]


def key_of(head: bytes, password: str) -> bytes:
    turns = int.from_bytes(head[5:9])
    return PBKDF2HMAC(SHA256(), 32, head[9:25], turns).derive(password.encode())


def armor(head: bytes, sealed: bytes) -> str:
    return f"{BEGIN}\n{base64.b64encode(head + sealed).decode()}\n{END}"


@pytest.mark.parametrize(("cipher", "reference"), [("aes", AESGCM), ("chacha", ChaCha20Poly1305)])
def test_another_program_reads_and_writes_the_same(page: Any, cipher: str, reference: Any) -> None:
    secret = {"kind": "password", "value": PASSWORD}
    first, second = (
        call(page, "cipher", "encrypt", TEXT, {"cipher": cipher, "secret": secret}) for _ in "ab"
    )
    assert first != second  # A new salt and nonce every time.
    head, sealed = parts(first)
    assert head[:3] == b"VT\x01" and int.from_bytes(head[5:9]) == 600_000
    assert reference(key_of(head, PASSWORD)).decrypt(head[25:], sealed, head).decode() == TEXT
    # The other way round, with a key.
    key, head = (
        os.urandom(32),
        b"VT\x01" + bytes([1 if cipher == "aes" else 2, 0]) + bytes(20) + os.urandom(12),
    )
    for size in (1, 15, 16, 17, 63, 64, 65, 1000):
        text = "ab€d"[: size % 4 + 1] * size
        made = armor(head, reference(key).encrypt(head[25:], text.encode(), head))
        for written in (
            base64.b64encode(key).decode(),
            key.hex().upper(),
            base64.urlsafe_b64encode(key).decode(),
        ):
            assert call(page, "cipher", "decrypt", made, {"kind": "key", "value": written}) == text
    own = {"kind": "key", "value": key.hex()}
    head, sealed = parts(call(page, "cipher", "encrypt", TEXT, {"cipher": cipher, "secret": own}))
    assert head[4:25] == bytes(21) and reference(key).decrypt(head[25:], sealed, head).decode() == TEXT
    with pytest.raises(InvalidTag):
        reference(key).decrypt(head[25:], sealed, head[:-1] + bytes([head[-1] ^ 1]))


@pytest.mark.parametrize("cipher", ["aes", "chacha"])
def test_every_change_is_noticed(page: Any, cipher: str) -> None:
    secret = {"kind": "key", "value": "7f" * 32}
    made = call(page, "cipher", "encrypt", "a secret", {"cipher": cipher, "secret": secret})
    head, sealed = parts(made)
    whole = head + sealed
    for at in range(len(whole)):
        changed = whole[:at] + bytes([whole[at] ^ 1]) + whole[at + 1 :]
        said = call(page, "cipher", "decrypt", armor(changed, b""), secret)
        assert said != "a secret" and said.endswith((".", "one for you.")), at
    assert "did not open" in call(page, "cipher", "decrypt", made, {"kind": "key", "value": "7e" * 32})
    assert "with a key" in call(page, "cipher", "decrypt", made, {"kind": "password", "value": "7f" * 32})
    assert "32 bytes" in call(page, "cipher", "decrypt", made, {"kind": "key", "value": "short"})
    assert "end of the encrypted" in call(page, "cipher", "decrypt", made[:-20], secret)
    assert "not encrypted with Veil" in call(page, "cipher", "decrypt", "just words", secret)
    # As it comes out of a mail, or without its first and last line.
    quoted = "Hi!\n\n" + "\n".join(f"> {line}" for line in made.split("\n")) + "\n\nBye"
    assert call(page, "cipher", "decrypt", quoted, secret) == "a secret"
    assert call(page, "cipher", "decrypt", "\n".join(made.split("\n")[1:-1]), secret) == "a secret"


@pytest.mark.parametrize("turns", [0, 1000, 2**32 - 1])
def test_a_text_cannot_choose_a_weak_or_an_endless_key(page: Any, turns: int) -> None:
    head = b"VT\x01\x01\x01" + turns.to_bytes(4) + bytes(28)
    said = call(page, "cipher", "decrypt", armor(head, bytes(32)), {"kind": "password", "value": PASSWORD})
    assert "newer Veil" in said


def test_chacha20_and_poly1305_as_in_their_standard(page: Any) -> None:
    """RFC 8439, 2.4.2 and 2.5.2."""
    run = """async address => {
      const { chacha20, poly1305 } = await import(address);
      const hex = bytes => Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
      const from = text => Uint8Array.from(text.match(/../g), pair => parseInt(pair, 16));
      const words = "Ladies and Gentlemen of the class of '99: If I could offer you only one tip for the future, sunscreen would be it.";
      return [hex(chacha20(Uint8Array.from({ length: 32 }, (_, at) => at), from('000000000000004a00000000'), 1, new TextEncoder().encode(words))).slice(0, 64),
        hex(poly1305(from('85d6be7857556d337f4452fe42d506a80103808afb0db2fd4abff6af4149f51b'), new TextEncoder().encode('Cryptographic Forum Research Group')))];
    }"""
    assert page.evaluate(run, "/addons/text/cipher.js") == [
        "6e2e359a2568f98041ba0728dd0d6981e97e7aec1d4360c20a27afccfd9fae0b",
        "a8061dc1305136c6c22b8baf0c0127a9",
    ]


CODES = [
    ("base32", "héllo", base64.b32encode("héllo".encode()).decode()),
    ("base58", "\0\0Hello World!", "112NEpo7TZRRrLZSi2U"),
    ("hex", "Hé\n", "48 c3 a9 0a"),
    ("binary", "Hi", "01001000 01101001"),
    ("morse", "SOS, ÀGUA 7", "... --- ... --..-- / .--.- --. ..- .- / --..."),
]


@pytest.mark.parametrize(("name", "text", "code"), CODES)
def test_codes_go_there_and_back(page: Any, name: str, text: str, code: str) -> None:
    assert call(page, "ops", "apply", text, [{"do": name}]) == {"text": code}
    assert call(page, "ops", "apply", code, [{"do": f"from-{name}"}]) == {"text": text}


def test_codes_with_everything_that_may_come(page: Any) -> None:
    def do(text: str, name: str, **options: Any) -> Any:
        found = call(page, "ops", "apply", text, [{"do": name, "with": options}])
        return found["text"] if isinstance(found, dict) else found

    for size in range(1, 12):
        text = "aé\0ßz~ 9Zñx"[:size]
        encoded = base64.b32encode(text.encode()).decode()
        assert do(text, "base32") == encoded and do(encoded.lower().rstrip("="), "from-base32") == text
        assert do(do(text, "base58"), "from-base58") == text
        for way in ({"key": "ké"},):
            assert do(do(text, "xor", **way), "xor", way="back", **way) == text
    assert do("Hello, World! é", "rot13") == "Uryyb, Jbeyq! é"
    assert do("abc XYZ", "atbash") == "zyx CBA"
    assert (
        do("xyz Abc", "caesar", shift=3) == "abc Def"
        and do("abc Def", "caesar", shift=3, way="back") == "xyz Abc"
    )
    assert do("ATTACK at DAWN", "vigenere", key="Lemon") == "LXFOPV ef RNHR"
    assert do("LXFOPV ef RNHR", "vigenere", key="lemon", way="back") == "ATTACK at DAWN"
    assert do("0x48, 0x69", "from-hex") == "Hi"
    for wrong, name, said in (
        ("48 6", "from-hex", "not complete Hex"), ("xx", "from-hex", "“x” does not belong"), ("ff fe", "from-hex", "not text"), ("0100", "from-binary", "groups of eight"),
        ("O0", "from-base58", "does not belong"), ("ABC", "from-base32", "not complete"), ("1", "from-base32", "does not belong"), ("....... x", "from-morse", "no Morse code"),
        ("漢", "morse", "Morse code has no"), ("a", "vigenere", "as the key"), ("a", "xor", "Enter a key"), ("a" * 20_001, "base58", "short texts"),
    ):  # fmt: skip
        assert said in do(wrong, name), name


def token(head: dict[str, Any], body: dict[str, Any], proof: str = "c2lnbmF0dXJl") -> str:
    def part(data: dict[str, Any]) -> str:
        return (
            base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode())
            .decode()
            .rstrip("=")
        )

    return f"{part(head)}.{part(body)}.{proof}"


def test_a_token_is_only_looked_at(page: Any) -> None:
    sent: list[str] = []
    page.on("request", lambda request: sent.append(request.url + (request.post_data or "")))
    made = token({"alg": "HS256", "typ": "JWT"}, {"sub": "José <b>", "iat": 1700000000, "exp": 1700003600})
    area(page).fill(f"Authorization: Bearer {made}\n")
    open_tool(page, "token")
    panel = page.locator(".tx-panel")
    expect(panel.get_by_role("region", name="Content")).to_contain_text('"sub": "José <b>"')
    expect(panel.get_by_text("HS256", exact=True)).to_be_visible()
    expect(panel.get_by_text("No longer valid since")).to_be_visible()
    area(page).fill(token({"alg": "none"}, {"exp": 4_000_000_000}, ""))
    press(page, "Take it from the text")
    expect(panel.get_by_text("Anyone could have written it")).to_be_visible()
    expect(panel.get_by_text("Valid until")).to_be_visible()
    for wrong, said in (("no token", "There is no token here"), ("eyJhbGci.eyJ.x", "not a complete token"), ("eyJhbGciOiJSU0EifQ.a.b.c.d", "is encrypted")):  # fmt: skip
        area(page).fill(wrong)
        press(page, "Take it from the text")
        expect(panel.get_by_role("status").filter(has_text=said)).to_be_visible()
    assert not [line for line in sent if made[:20] in line]


@pytest.mark.parametrize("size", [DESKTOP, SMALL], ids=["desktop", "phone"])
def test_a_text_is_locked_and_opened_again(
    open_page: OpenPage, browser: Browser, size: dict[str, Any]
) -> None:
    page = open_page("#/text", **size)
    sent: list[str] = []
    page.on("request", lambda request: sent.append(request.url + (request.post_data or "")))
    area(page).fill(TEXT)
    open_tool(page, "encrypt")
    problem = page.locator(".tx-panel").get_by_role("alert")
    press(page, "Encrypt")
    expect(problem).to_have_text("Enter a password.")
    first, second = page.get_by_label("Password", exact=True), page.get_by_label("Repeat the password")
    first.fill("short")
    press(page, "Encrypt")
    expect(problem).to_contain_text("at least 8")
    first.fill(PASSWORD)
    second.fill(PASSWORD + "x")
    press(page, "Encrypt")
    expect(problem).to_contain_text("not the same")
    assert area(page).input_value() == TEXT
    second.fill(PASSWORD)
    press(page, "Encrypt")
    expect(area(page)).to_have_value(re.compile(f"^{BEGIN}"))
    first.fill("another one")
    press(page, "Decrypt")
    expect(problem).to_contain_text("did not open")
    if folder := os.environ.get("SHOTS"):
        page.screenshot(path=f"{folder}/encrypt-{size['viewport']['width']}.png", full_page=True)
    first.fill(PASSWORD)
    press(page, "Decrypt")
    expect(area(page)).to_have_value(TEXT)
    expect(problem).to_have_count(0)
    # With a key that Veil makes.
    press(page, "Key")
    press(page, "Make a new key")
    key = page.get_by_label("Key", exact=True).input_value()
    assert len(base64.b64decode(key)) == 32
    page.get_by_text("For experts").click()
    press(page, "ChaCha20-Poly1305")
    press(page, "Encrypt")
    expect(area(page)).to_have_value(re.compile(f"^{BEGIN}"))
    assert parts(area(page).input_value())[0][3] == 2
    press(page, "Decrypt")
    expect(area(page)).to_have_value(TEXT)
    open_tool(page, "codes")
    open_tool(page, "encrypt")
    expect(page.get_by_label("Key", exact=True)).to_have_value("")  # Nothing stays.
    kept = (
        page.evaluate("JSON.stringify([localStorage, sessionStorage])")
        + browser.get(f"{API}/state").body.decode()
    )
    for value in (PASSWORD, key):
        assert value not in kept and not [line for line in sent if value in line]


def test_codes_on_their_page(page: Any) -> None:
    area(page).fill("Hello")
    open_tool(page, "codes")
    expect(page.get_by_text("Not for secrets.")).to_be_visible()
    press(page, "Morse code")
    expect(area(page)).to_have_value(".... . .-.. .-.. ---")
    press(page, "Decode")
    press(page, "Morse code")
    expect(area(page)).to_have_value("HELLO")
    page.locator("summary", has_text="Caesar").click()
    page.get_by_role("button", name=re.compile("Do it.*Caesar")).click()
    expect(area(page)).to_have_value("KHOOR")
