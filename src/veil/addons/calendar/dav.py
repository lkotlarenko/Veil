# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""CalDAV (RFC 4791), as far as a calendar needs it: find the calendars of somebody, see what changed, fetch it, and send changes.

Whatever a server says about addresses is only used if it is below the calendar it belongs to. See also ``remote.py``.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from veil.addons.calendar.remote import BUSY, Answer, Remote, RemoteProblem, refused
from veil.addons.calendar.schema import MAX_EVENTS, MAX_NAME
from veil.core.i18n import number_text, t
from veil.core.xml import BadXml, read_xml

DAV, CAL = "{DAV:}", "{urn:ietf:params:xml:ns:caldav}"
_SPACES = 'xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" xmlns:s="http://calendarserver.org/ns/" xmlns:a="http://apple.com/ns/ical/"'
_XML = "application/xml; charset=utf-8"
BATCH = 50
MAX_FOUND = 100
MAX_HREF = 2000
MAX_TAG = 500
_COLOUR = re.compile(r"#([0-9a-fA-F]{6})(?:[0-9a-fA-F]{2})?")


@dataclass(frozen=True)
class FoundCalendar:
    url: str
    name: str
    colour: str  # Such as #aabbcc, or empty.
    writable: bool


class NotThere(RemoteProblem):
    """The server has something else than Veil expected."""


class NotAccepted(RemoteProblem):
    """The server does not want this one event. Others may still work."""


class Dav:
    def __init__(self, remote: Remote) -> None:
        self._remote = remote

    def _question(self, method: str, url: str, body: str, depth: str) -> Answer:
        data = f'<?xml version="1.0" encoding="utf-8"?>{body}'.encode()
        return self._remote.ask(method, url, headers={"Depth": depth, "Content-Type": _XML}, body=data)

    def _look(self, url: str, names: str, depth: str = "0") -> list[tuple[str, ElementTree.Element]]:
        answer = self._question(
            "PROPFIND", url, f"<d:propfind {_SPACES}><d:prop>{names}</d:prop></d:propfind>", depth
        )
        return list(self._responses(answer))

    def _responses(self, answer: Answer) -> Iterator[tuple[str, ElementTree.Element]]:
        """The address of each part, and what the server knows about it."""
        if answer.status != 207:
            raise refused(answer.status)
        try:
            root = read_xml(answer.data)
        except BadXml:
            raise RemoteProblem("Veil could not read the answer of the server. Check the address.") from None
        for response in root.iter(f"{DAV}response"):
            href = (response.findtext(f"{DAV}href") or "").strip()
            if not href or len(href) > MAX_HREF:
                continue
            known = ElementTree.Element("known")
            for group in response.iter(f"{DAV}propstat"):
                if " 200 " in f"{group.findtext(f'{DAV}status') or ' 200 '} ":
                    for properties in group.iter(f"{DAV}prop"):
                        known.extend(properties)
                        break
            yield urljoin(answer.url, href), known

    def _address(self, url: str, name: str) -> str:
        """Ask for a property that is an address itself."""
        for _, known in self._look(url, f"<{name}/>"):
            for item in known:
                if item.tag.endswith(f"}}{name.split(':')[1]}") and (
                    href := (item.findtext(f"{DAV}href") or "").strip()
                ):
                    return urljoin(url, href)
        return ""

    # --- Finding calendars ---

    def calendars(self) -> list[FoundCalendar]:
        """All calendars of this person. The address may be the one of a server, of a person or of a calendar."""
        places = [self._remote.url]
        if urlsplit(self._remote.url).path in {"", "/"}:
            places.insert(0, urljoin(self._remote.url, "/.well-known/caldav"))
        problem: RemoteProblem | None = None
        for place in places:
            try:
                if found := self._calendars_of(place):
                    return found
            except RemoteProblem as exc:
                problem = exc if problem is None or "password" in exc.args[0] else problem
                if exc.later:
                    break
        raise problem or NotThere(
            "Veil found no calendars there. Check the address, or enter the one of a single calendar."
        )

    def _calendars_of(self, place: str) -> list[FoundCalendar]:
        person = self._address(place, "d:current-user-principal")
        home = self._address(person or place, "c:calendar-home-set")
        found: dict[str, FoundCalendar] = {}
        for url in dict.fromkeys(item for item in (home, place) if item):
            if not self._remote.may_know(url):
                raise RemoteProblem("The server sends Veil to somebody else, who must not get your password. Check the address.")  # fmt: skip
            names = "<d:resourcetype/><d:displayname/><a:calendar-color/><c:supported-calendar-component-set/><d:current-user-privilege-set/>"
            for address, known in self._look(url, names, "1"):
                item = _calendar(address, known)
                if item and self._remote.may_know(address) and len(found) < MAX_FOUND:
                    found.setdefault(address, item)
            if found:
                break
        return list(found.values())

    # --- What is in one calendar ---

    def mark(self, url: str) -> str:
        """Something that changes with the calendar, or nothing if the server does not know such a thing."""
        for _, known in self._look(url, "<s:getctag/><d:sync-token/>"):
            for item in known:
                if item.tag.endswith(("}getctag", "}sync-token")) and item.text:
                    return item.text.strip()[:MAX_TAG]
        return ""

    def listing(self, url: str) -> dict[str, str]:
        """The addresses of all events, with a mark that changes with each one."""
        body = (
            f'<c:calendar-query {_SPACES}><d:prop><d:getetag/></d:prop><c:filter><c:comp-filter name="VCALENDAR">'
            '<c:comp-filter name="VEVENT"/></c:comp-filter></c:filter></c:calendar-query>'
        )
        found: dict[str, str] = {}
        for address, known in self._responses(self._question("REPORT", url, body, "1")):
            etag = (known.findtext(f"{DAV}getetag") or "").strip()[:MAX_TAG]
            if below(url, address) and etag:
                found[address] = etag
            if len(found) > MAX_EVENTS:
                raise RemoteProblem(
                    t(
                        "This calendar has more than {most} events, which is too much for Veil.",
                        most=number_text(MAX_EVENTS),
                    )
                )
        return found

    def fetch(self, url: str, addresses: Sequence[str]) -> Iterator[tuple[str, str, bytes]]:
        """The files of some events."""
        hrefs = "".join(f"<d:href>{escape(urlsplit(address).path)}</d:href>" for address in addresses)
        body = f"<c:calendar-multiget {_SPACES}><d:prop><d:getetag/><c:calendar-data/></d:prop>{hrefs}</c:calendar-multiget>"
        wanted = {unquote(urlsplit(address).path): address for address in addresses}
        for address, known in self._responses(self._question("REPORT", url, body, "1")):
            data = known.findtext(f"{CAL}calendar-data")
            asked = wanted.get(unquote(urlsplit(address).path))
            if data and asked:
                yield asked, (known.findtext(f"{DAV}getetag") or "").strip()[:MAX_TAG], data.encode("utf-8")

    def put(self, address: str, data: bytes, etag: str) -> tuple[bool, str]:
        """Save an event. Returns whether it worked, because somebody else may have changed it before, and its new mark."""
        condition = {"If-Match": etag} if etag else {"If-None-Match": "*"}
        answer = self._remote.ask("PUT", address, headers={"Content-Type": "text/calendar; charset=utf-8", **condition}, body=data)  # fmt: skip
        if answer.status in {409, 412} or (etag and answer.status == 404):
            return False, ""
        if 400 <= answer.status < 500 and answer.status not in {401, 423} | BUSY:
            raise NotAccepted(t("The server did not accept this event."))
        if answer.status not in {200, 201, 204}:
            raise refused(answer.status)
        return True, answer.headers.get("ETag", "").strip()[:MAX_TAG]

    def delete(self, address: str, etag: str) -> bool:
        """Remove an event. Returns whether it is gone. If somebody else changed it before, it stays."""
        answer = self._remote.ask("DELETE", address, headers={"If-Match": etag} if etag else {})
        if answer.status == 412:
            return False
        if answer.status not in {200, 202, 204, 404, 410}:
            raise refused(answer.status)
        return True


def below(folder: str, address: str) -> bool:
    """Whether an address is inside of a calendar. A server could name anything."""
    first, other = urlsplit(folder), urlsplit(address)
    if (
        (first.scheme, first.netloc.lower()) != (other.scheme, other.netloc.lower())
        or other.query
        or other.fragment
    ):
        return False
    base, path = unquote(first.path).rstrip("/") + "/", unquote(other.path)
    return path.startswith(base) and len(path) > len(base) and not {".", ".."} & set(path.split("/"))


def _calendar(address: str, known: ElementTree.Element) -> FoundCalendar | None:
    kinds = known.find(f"{DAV}resourcetype")
    if kinds is None or kinds.find(f"{CAL}calendar") is None:
        return None
    parts = known.find(f"{CAL}supported-calendar-component-set")
    if (
        parts is not None
        and len(parts)
        and not any(part.get("name", "").upper() == "VEVENT" for part in parts)
    ):
        return None  # A list of tasks.
    rights = known.find(f"{DAV}current-user-privilege-set")
    writable = rights is None or any(item.tag in {f"{DAV}write", f"{DAV}write-content", f"{DAV}all", f"{DAV}bind"} for item in rights.iter())  # fmt: skip
    colour = _COLOUR.match(next((item.text or "" for item in known if item.tag.endswith("}calendar-color")), "").strip())  # fmt: skip
    path = unquote(urlsplit(address).path).rstrip("/").rsplit("/", 1)[-1]
    name = " ".join((known.findtext(f"{DAV}displayname") or path or "Calendar").split())[:MAX_NAME]
    return FoundCalendar(address, name, f"#{colour[1].lower()}" if colour else "", writable)
