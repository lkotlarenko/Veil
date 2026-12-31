# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import json
import os
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from veil.core.errors import Problem
from veil.security.auth import (
    SETUP_CODE_LIFETIME,
    LoginLimiter,
    OwnerPassword,
    SessionStore,
    SetupCode,
    check_new_password,
)

pytestmark = pytest.mark.real_passwords


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.mark.parametrize(
    "password", ["correct horse", "pässwörd", "密码密码密码密码", "🦀🦀🦀🦀🦀🦀🦀🦀", " spaces count "]
)
def test_passwords_work_in_every_language(tmp_path: Path, password: str) -> None:
    OwnerPassword(tmp_path).set(password)
    again = OwnerPassword(tmp_path)
    assert again.verify(password)
    assert again.verify(unicodedata.normalize("NFD", password)), "devices write accents differently"
    assert not again.verify(password + "x")
    assert not again.verify("")
    assert password not in (tmp_path / "auth.json").read_text(encoding="utf-8")


def test_the_hash_is_salted_and_private(tmp_path: Path) -> None:
    owner = OwnerPassword(tmp_path / "data")
    hashes = set()
    for _ in range(2):
        owner.set("the same password")
        hashes.add(json.loads(owner.path.read_text(encoding="utf-8"))["hash"])
    assert len(hashes) == 2
    if os.name == "posix":
        assert owner.path.stat().st_mode & 0o077 == 0
        assert owner.path.parent.stat().st_mode & 0o077 == 0


def test_without_a_password_nobody_gets_in(tmp_path: Path) -> None:
    assert not OwnerPassword(tmp_path).verify("")
    (tmp_path / "auth.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="damaged"):
        OwnerPassword(tmp_path)


def test_new_passwords_need_eight_characters() -> None:
    check_new_password("mi gato!")
    for password in ("1234567", "x" * 5000):
        with pytest.raises(ValueError):
            check_new_password(password)


def test_setup_code_works_once_and_expires() -> None:
    clock, codes = Clock(), list[str]()
    setup = SetupCode(codes.append, clock)
    assert not setup.redeem("")
    setup.ensure()
    setup.ensure()
    assert len(codes) == 1
    assert not setup.redeem("AAAAA-AAAAA")
    assert setup.redeem(codes[0].lower().replace("-", " "))
    assert not setup.redeem(codes[0])
    setup.ensure()
    clock.now += SETUP_CODE_LIFETIME + 1
    assert not setup.redeem(codes[1])
    setup.ensure()
    assert len(set(codes)) == 3


def test_one_address_is_slowed_down_but_never_locked_out() -> None:
    clock = Clock()
    limiter = LoginLimiter(clock)
    allowed = 0
    for _ in range(3600):
        clock.now += 1
        allowed += limiter.begin("192.168.1.50") == 0
    assert allowed < 25, "an hour of guessing must give only a few guesses"
    clock.now += max(limiter.MAX_ADDRESS_DELAY, limiter.MAX_PERSON_DELAY)
    assert limiter.begin("192.168.1.50") == 0


def test_refused_attempts_do_not_make_the_wait_longer() -> None:
    clock = Clock()
    limiter = LoginLimiter(clock)
    while (wait := limiter.begin("192.168.1.50")) == 0:
        pass
    for _ in range(100):
        assert limiter.begin("192.168.1.50") == wait


def test_many_addresses_share_one_limit_that_spares_the_owner() -> None:
    limiter = LoginLimiter(Clock())
    limiter.succeed("192.168.1.10")
    allowed = sum(limiter.begin(f"192.168.{n // 250}.{n % 250 + 1}") == 0 for n in range(500, 3000))
    assert allowed <= limiter.FREE_IN_TOTAL
    assert limiter.begin("192.168.1.10") == 0, "a device that logged in before"
    assert limiter.begin("127.0.0.1") == 0, "this computer"
    assert len(limiter._failures) <= limiter.MAX_ADDRESSES


def test_one_ipv6_network_counts_as_one_address() -> None:
    limiter = LoginLimiter(Clock())
    allowed = sum(limiter.begin(f"2606:4700:1:2::{n:x}") == 0 for n in range(1, 100))
    assert allowed == limiter.FREE_PER_ADDRESS


def test_parallel_guesses_do_not_slip_through() -> None:
    limiter = LoginLimiter(Clock())
    with ThreadPoolExecutor(32) as pool:
        results = list(pool.map(lambda _n: limiter.begin("10.0.0.9"), range(400)))
    assert results.count(0) == limiter.FREE_PER_ADDRESS


def new_store(clock: Clock) -> SessionStore[list[str]]:
    return SessionStore(list, clock)


def test_sessions_end_when_unused_or_old() -> None:
    clock = Clock()
    store = new_store(clock)
    token, _session = store.create("a", "b")
    clock.now += store.IDLE_LIMIT + 1
    assert store.use(token) == (None, "")
    token, _session = store.create("a", "b")
    for _ in range(int(store.AGE_LIMIT / 3600) + 1):
        clock.now += 3600
        token = store.use(token)[1] or token
    assert store.use(token) == (None, "")
    assert store.all("") == []


def test_the_number_of_sessions_is_limited() -> None:
    clock = Clock()
    store = new_store(clock)
    tokens = []
    for _ in range(store.MAX_SESSIONS + 1):
        clock.now += 1
        tokens.append(store.create("a", "b")[0])
    assert store.use(tokens[0])[0] is None, "the longest unused session makes room"
    assert store.use(tokens[1])[0] is not None
    assert len(store.all("")) == store.MAX_SESSIONS


def test_cookies_rotate_without_logging_anybody_out() -> None:
    clock = Clock()
    store = new_store(clock)
    first, session = store.create("a", "b")
    clock.now += store.ROTATE_AFTER + 1
    found, second = store.use(first)
    assert found is session
    assert second not in {"", first}
    assert store.use(first) == (session, ""), "a parallel request gets no further cookie"
    clock.now += store.GRACE + 1
    third = store.use(first)[1]
    assert third not in {"", second}, "the answer with the new cookie was lost"
    assert store.use(third) == (session, "")
    assert store.use(first)[0] is session, "requests that were on their way"
    clock.now += store.GRACE + 1
    assert store.use(first) == (None, "")
    assert store.use(third)[0] is session


def test_many_strangers_need_only_a_little_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(LoginLimiter, "MAX_ADDRESSES", 3)
    limiter = LoginLimiter(Clock())
    for number in range(10):
        limiter.begin(f"192.168.7.{number}")
    assert len(limiter._failures) == 3


def test_a_huge_password_costs_no_work(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    owner = OwnerPassword(tmp_path)
    owner.set("a good password")
    monkeypatch.setattr("veil.security.auth._hash", lambda *values: pytest.fail("It was hashed."))
    assert not owner.verify("x" * 100_000)


def test_guesses_count_for_each_person() -> None:
    """Whoever logs in with the own password in between does not get more guesses for somebody else."""
    limiter = LoginLimiter(Clock())
    while not limiter.begin("192.168.1.5", "anna"):
        assert limiter.begin("192.168.1.5", "ben") == 0
        limiter.succeed("192.168.1.5", "ben")
    assert limiter.begin("192.168.1.5", "anna") > 0
    assert limiter.begin("192.168.1.5", "ben") == 0, "guessing one password does not lock out someone else"


def test_nobody_pushes_out_the_sessions_of_somebody_else() -> None:
    sessions = new_store(Clock())
    first, _ = sessions.create("a", "", "ben")
    for _ in range(sessions.MAX_SESSIONS + 5):
        sessions.create("a", "", "anna")
    assert len(sessions.all("anna")) == sessions.MAX_SESSIONS
    assert sessions.use(first)[0] is not None


def test_a_person_is_protected_against_guesses_from_many_addresses() -> None:
    """With a new address for each guess, only the limit for the person is left."""
    clock = Clock()
    limiter = LoginLimiter(clock)
    limiter.FREE_IN_TOTAL = 10**9
    limiter.succeed("192.168.1.10", "anna")
    allowed = 0
    for second in range(24 * 3600):
        clock.now += 1
        allowed += limiter.begin(f"10.{second >> 16}.{second >> 8 & 255}.{second & 255}", "anna") == 0
    assert allowed < 120, "a day of guessing must give only a few guesses"
    assert limiter.begin("192.168.1.10", "anna") == 0, "her own device never waits for the guesses of others"
    assert limiter.begin("127.0.0.1", "anna") == 0, "this computer"
    assert limiter.begin("10.9.9.9", "ben") == 0, "other people"
    wait = limiter.begin("10.9.9.10", "anna")
    assert 0 < wait <= limiter.MAX_PERSON_DELAY
    clock.now += wait
    assert limiter.begin("10.9.9.10", "anna") == 0, "waiting always works"


def test_guesses_for_many_people_share_one_limit() -> None:
    """Nobody gets more tries by asking for another person and from another address each time."""
    limiter = LoginLimiter(Clock())
    allowed = sum(limiter.begin(f"10.0.{n // 250}.{n % 250}", f"person {n}") == 0 for n in range(1000))
    assert allowed == limiter.FREE_IN_TOTAL
    assert 0 < limiter.begin("10.9.9.9", "anna") <= limiter.MAX_SHARED_DELAY


def test_a_right_password_does_not_forget_the_guesses_of_others() -> None:
    limiter = LoginLimiter(Clock())
    for n in range(1, limiter.FREE_PER_PERSON):
        assert limiter.begin(f"10.0.0.{n}", "anna") == 0
    assert limiter.begin("192.168.1.10", "anna") == 0, "her new phone"
    limiter.succeed("192.168.1.10", "anna")
    allowed = sum(limiter.begin(f"10.0.1.{n}", "anna") == 0 for n in range(50))
    assert allowed == 1, "logging in does not open the door for the guesses of someone else"


def test_knowing_one_password_does_not_open_the_way_to_others() -> None:
    limiter = LoginLimiter(Clock())
    limiter.succeed("192.168.1.10", "ben")
    allowed = sum(limiter.begin(f"10.0.{n // 250}.{n % 250}", "anna") == 0 for n in range(1000))
    assert allowed <= limiter.FREE_PER_PERSON
    assert limiter.begin("192.168.1.10", "anna") > 0


@pytest.mark.parametrize(
    "password",
    ["12345678", "87654321", "aaaaaaaa", "abcabcabc", "Password1!", "P4ssw0rd!!", "qwertyuiop", "Contraseña2024", "minhasenha123",
     "Elly1234!", "euteamo123", "11112222", "corinthians", "20240131"],
)  # fmt: skip
def test_easy_passwords_are_refused(password: str) -> None:
    with pytest.raises(Problem, match="easy to guess"):
        check_new_password(password, ["Elly"])


@pytest.mark.parametrize(
    "password", ["correct horse battery", "tangerina voa alto", "mi gato come lunas", "Xk7#pq2Lw", "夏の夜空を見上げる猫"]
)  # fmt: skip
def test_good_passwords_are_accepted(password: str) -> None:
    check_new_password(password, ["Elly"])
