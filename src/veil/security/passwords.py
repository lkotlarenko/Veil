# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Refuses the passwords that everybody tries first. Longer ones are better than strange ones, so nothing else is demanded."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

# What people choose most, in the languages of Veil. Numbers and signs around them do not help.
_COMMON = frozenset(
    [
        "password",
        "passwort",
        "passwords",
        "passw",
        "pass",
        "senha",
        "minhasenha",
        "contrasena",
        "contrasenya",
        "clave",
        "micontrasena",
        "admin",
        "administrator",
        "root",
        "user",
        "guest",
        "login",
        "welcome",
        "bemvindo",
        "bemvinda",
        "bienvenido",
        "bienvenida",
        "letmein",
        "iloveyou",
        "teamo",
        "teamomucho",
        "euteamo",
        "loveyou",
        "love",
        "amor",
        "princess",
        "princesa",
        "dragon",
        "monkey",
        "football",
        "futebol",
        "futbol",
        "soccer",
        "baseball",
        "basketball",
        "hockey",
        "superman",
        "batman",
        "pokemon",
        "naruto",
        "starwars",
        "minecraft",
        "fortnite",
        "shadow",
        "master",
        "sunshine",
        "flower",
        "freedom",
        "whatever",
        "trustno",
        "secret",
        "segredo",
        "secreto",
        "summer",
        "verao",
        "verano",
        "winter",
        "spring",
        "autumn",
        "computer",
        "computador",
        "internet",
        "changeme",
        "default",
        "qwerty",
        "qwertyuiop",
        "qwertz",
        "qwertzuiop",
        "azerty",
        "azertyuiop",
        "asdfgh",
        "asdfghjkl",
        "zxcvbn",
        "zxcvbnm",
        "abc",
        "abcd",
        "abcdef",
        "abcdefgh",
        "abcdefghi",
        "michael",
        "jessica",
        "jennifer",
        "charlie",
        "jordan",
        "ashley",
        "daniel",
        "family",
        "familia",
        "brasil",
        "brazil",
        "espana",
        "flamengo",
        "corinthians",
        "palmeiras",
        "barcelona",
        "realmadrid",
        "liverpool",
        "chelsea",
        "arsenal",
        "jesus",
        "jesuscristo",
        "deus",
        "deusefiel",
        "diosesamor",
        "mustang",
        "ferrari",
        "samsung",
        "google",
        "facebook",
        "veil",
        "myveil",
        "hello",
        "ola",
        "hola",
        "test",
        "testing",
        "tester",
        "teste",
        "prueba",
        "qazwsx",
        "qazwsxedc",
        "zaqwsx",
        "onetwothree",
    ]
)
_ROWS = (
    "01234567890", "qwertyuiop", "qwertzuiop", "azertyuiop", "asdfghjkl", "zxcvbnm", "abcdefghijklmnopqrstuvwxyz",
    "1q2w3e4r5t6y7u8i9o0p", "qazwsxedcrfvtgbyhnujmikolp",
)  # fmt: skip
_SWAPPED = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i"})  # fmt: skip
LEAST_KINDS = 4  # Different characters.


def _plain(text: str) -> str:
    """Without accents and capital letters."""
    spread = unicodedata.normalize("NFKD", text.casefold())
    return "".join(letter for letter in spread if not unicodedata.combining(letter))


def _only_letters(text: str) -> str:
    return "".join(letter for letter in text if letter.isalpha())


def is_easy(password: str, names: Iterable[str] = ()) -> bool:
    """Tell whether somebody would guess this soon. ``names`` are those of the person."""
    plain = _plain(password)[:200]
    if len(set(plain)) < LEAST_KINDS or re.fullmatch(r"(.{1,5}?)\1+", plain, re.S):
        return True
    if any(plain in row or plain in row[::-1] for row in _ROWS):
        return True
    # "Password123!" and "P4ssw0rd" are no better than the word itself.
    words = {_only_letters(plain), _only_letters(plain.strip("0123456789!?.*#-_ ").translate(_SWAPPED))}
    known = _COMMON | {_only_letters(_plain(name)) for name in names}
    return any(word in known or (word == "" and len(plain) < 12) for word in words)
