# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Files that are encrypted with a passphrase, such as a backup.

After the header come pieces of 64 KB, each encrypted with AES-256-GCM. The key comes from the passphrase and a random
salt through scrypt, so every file has a key of its own. The number of a piece and whether it is the last one are part
of its nonce, and the header belongs to every piece. So nobody can change, move, leave out or cut off anything.
"""

from __future__ import annotations

import hashlib
import io
import os
import secrets
from pathlib import Path
from typing import BinaryIO

from veil.core.errors import Problem
from veil.core.i18n import N, t

MAGIC = b"veil-sealed-1\n"
SALT, PIECE, TAG = 16, 64 * 1024, 16
HEADER = len(MAGIC) + SALT
MAX_PIECES = 2**32 - 1  # That is 256 TB.
MIN_PASSPHRASE, MAX_PASSPHRASE = 10, 1000
# About 0.3 seconds and 128 MB for each try. Files do not choose this themselves, so none can ask for more.
_N, _R, _P, _MEMORY = 2**17, 8, 1, 132 * 1024**2


class WrongPassphrase(Problem):
    code = "passphrase"

    def __init__(self) -> None:
        super().__init__(N("The passphrase does not fit, or the file is damaged."))


def check_passphrase(value: str) -> str:
    if len(value.strip()) < MIN_PASSPHRASE:
        raise Problem(
            t(
                "Choose a passphrase with at least {least} characters. A few words are easy to remember.",
                least=MIN_PASSPHRASE,
            )
        )
    if len(value) > MAX_PASSPHRASE:
        raise Problem("This passphrase is too long.")
    return value


def _key(passphrase: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        passphrase.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, maxmem=_MEMORY + 2**20, dklen=32
    )


def _nonce(number: int, last: bool) -> bytes:
    return bytes(7) + number.to_bytes(4, "big") + bytes([last])


def is_sealed(path: Path) -> bool:
    with path.open("rb") as file:
        return file.read(len(MAGIC)) == MAGIC


class SealedWriter(io.RawIOBase):
    """Encrypts what is written. Without ``close``, the file has no last piece and cannot be opened."""

    def __init__(self, file: BinaryIO, passphrase: str) -> None:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        self._file = file
        self._header = MAGIC + secrets.token_bytes(SALT)
        self._cipher = AESGCM(_key(passphrase, self._header[len(MAGIC) :]))
        self._waiting = bytearray()
        self._number = 0
        file.write(self._header)

    def writable(self) -> bool:
        return True

    def _put(self, data: bytes, last: bool) -> None:
        if self._number > MAX_PIECES:
            raise Problem("The backup is too large.")
        self._file.write(self._cipher.encrypt(_nonce(self._number, last), data, self._header))
        self._number += 1

    def write(self, data: object) -> int:
        view = memoryview(data)  # type: ignore[arg-type]
        self._waiting += view
        while len(self._waiting) > PIECE:  # The last piece is only known at the end.
            self._put(bytes(self._waiting[:PIECE]), False)
            del self._waiting[:PIECE]
        return view.nbytes

    def finish(self) -> None:
        """Write the last piece. Not a part of ``close``, so that a fault never leaves a file that looks complete."""
        self._put(bytes(self._waiting), True)
        self._waiting.clear()


class SealedReader(io.RawIOBase):
    """Reads any part of an encrypted file without ever writing something readable to the disk."""

    def __init__(self, path: Path, passphrase: str) -> None:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        self._file = path.open("rb")
        try:
            self._header = self._file.read(HEADER)
            body = os.fstat(self._file.fileno()).st_size - HEADER
            self._last = (body - 1) // (PIECE + TAG)
            if not self._header.startswith(MAGIC) or body < TAG or self._last > MAX_PIECES:
                raise WrongPassphrase
            self._size = body - (self._last + 1) * TAG
            if self._size < 0:
                raise WrongPassphrase
            self._cipher = AESGCM(_key(passphrase, self._header[len(MAGIC) :]))
            self._place = 0
            self._number, self._piece = -1, b""
            self._load(self._last)  # The passphrase fits and nothing is cut off.
        except BaseException:
            self._file.close()
            raise

    def _load(self, number: int) -> bytes:
        if number != self._number:
            from cryptography.exceptions import InvalidTag

            self._file.seek(HEADER + number * (PIECE + TAG))
            try:
                self._piece = self._cipher.decrypt(
                    _nonce(number, number == self._last), self._file.read(PIECE + TAG), self._header
                )
            except InvalidTag:
                raise WrongPassphrase from None
            self._number = number
        return self._piece

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._place

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        self._place = max(
            0, offset + {io.SEEK_SET: 0, io.SEEK_CUR: self._place, io.SEEK_END: self._size}[whence]
        )
        return self._place

    def read(self, size: int | None = -1) -> bytes:
        left = max(0, self._size - self._place)
        left = left if size is None or size < 0 else min(size, left)
        found = bytearray()
        while left:
            number, start = divmod(self._place, PIECE)
            data = self._load(number)[start : start + left]
            found += data
            self._place += len(data)
            left -= len(data)
        return bytes(found)

    def readinto(self, buffer: object) -> int:
        view = memoryview(buffer).cast("B")  # type: ignore[arg-type]
        data = self.read(len(view))
        view[: len(data)] = data
        return len(data)

    def close(self) -> None:
        self._file.close()
        super().close()
