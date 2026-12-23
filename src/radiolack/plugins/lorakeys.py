"""The keys that the user types for LoRa's plugin (docs/design/plugins.md,
LoRa's keys): so far a Meshtastic channel's, its name and its key.

They are the only secrets of other people's radios that Radiolack holds,
and it never gives one back. ``LoraKeys`` is the engine's list, which this
computer's interfaces alone change (``apply``) and the store saves in a file
of its own, ``lora-keys.json`` (``stored``); what any interface gets of it
is names and kinds (``describe``). ``Keys`` is what the plugin's decoder
gets, in each block (core.py, ``Block.keys``); the radios in a process of
their own get it through their socket pair (``copy``, ``Keys.from_copy``).

Nothing here is logged, no error repeats what was typed, not even an
unknown field's name, and neither class shows a key when printed.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .meshtastic import Channel, channel_key

LIMIT = 50                  # keys at most
NAME_MAX = 32               # characters
MESHTASTIC = "meshtastic"   # a key's kind: a Meshtastic channel's


@dataclass(frozen=True, repr=False)
class Keys:
    """What the decoder reads with: the Meshtastic channels, in the list's
    order."""

    channels: tuple[Channel, ...] = ()

    def __repr__(self) -> str:
        return "Keys(...)"

    @classmethod
    def from_copy(cls, copied: object) -> Keys:
        """The keys of a ``LoraKeys.copy``; those that do not read are left out."""
        return cls(tuple(entry.channel for entry in _entries(copied)))


@dataclass(frozen=True, repr=False)
class _Entry:
    kind: str
    channel: Channel

    def __repr__(self) -> str:
        return "_Entry(...)"

    def stored(self) -> dict[str, str]:
        return {"kind": self.kind, "name": self.channel.name, "key": self.channel.key.hex()}


class LoraKeys:
    """The keys, each under an id that lasts until Radiolack ends."""

    def __init__(self, saved: object = None) -> None:
        self._entries: dict[int, _Entry] = {}
        self._next = 1
        for entry in _entries(saved):
            if len(self._entries) < LIMIT and not self._named(entry.channel.name):
                self._add(entry)

    def __repr__(self) -> str:
        return "LoraKeys(...)"

    def describe(self) -> list[dict[str, Any]]:
        """Each key's id, name and kind, for the interfaces."""
        return [{"id": number, "name": entry.channel.name, "kind": entry.kind}
                for number, entry in self._entries.items()]

    def stored(self) -> list[dict[str, str]]:
        """The keys as they are, for their file alone."""
        return [entry.stored() for entry in self._entries.values()]

    copy = stored       # and for the radios' processes

    def keys(self) -> Keys:
        return Keys(tuple(entry.channel for entry in self._entries.values()))

    def apply(self, command: Mapping[str, object]) -> None:
        """``add`` a key, ``replace`` the one of an id by ``with``, or
        ``remove`` the one of an id. Raises ValueError, changing nothing,
        when refused."""
        if set(command) == {"remove"}:
            del self._entries[self._id(command["remove"])]
        elif set(command) == {"replace", "with"}:
            number = self._id(command["replace"])
            self._entries[number] = self._checked(command["with"], number)
        elif set(command) == {"add"}:
            if len(self._entries) >= LIMIT:
                raise ValueError(f"{LIMIT} keys at most")
            self._add(self._checked(command["add"]))
        else:
            raise ValueError("a key is added, replaced or removed, one at a time")

    def _add(self, entry: _Entry) -> None:
        self._entries[self._next] = entry
        self._next += 1

    def _id(self, number: object) -> int:
        if isinstance(number, bool) or not isinstance(number, int) or number not in self._entries:
            raise ValueError("no such key: it was removed")
        return number

    def _named(self, name: str, but: int | None = None) -> bool:
        return any(entry.channel.name == name for number, entry in self._entries.items() if number != but)

    def _checked(self, given: object, but: int | None = None) -> _Entry:
        if not isinstance(given, dict) or set(given) != {"kind", "name", "key"}:
            raise ValueError("a key gives its kind, its name and the key")
        if given["kind"] != MESHTASTIC:
            raise ValueError("a key of no known kind")
        name, key = given["name"], given["key"]
        if not isinstance(name, str) or not isinstance(key, str):
            raise ValueError("a channel's name and key are texts")
        entry = _Entry(MESHTASTIC, Channel(_name(name), channel_key(key)))
        if self._named(entry.channel.name, but):
            raise ValueError("a key has that name already: replace it, or remove it first")
        return entry


def _name(typed: str) -> str:
    name = typed.strip()
    if not 0 < len(name) <= NAME_MAX or not name.isprintable():
        raise ValueError(f"the channel's name is 1 to {NAME_MAX} characters")
    return name


def _entries(saved: object) -> list[_Entry]:
    """The keys of a saved list or a copy, those that do not read left out."""
    entries = []
    for each in saved if isinstance(saved, list) else ():
        if not isinstance(each, dict) or each.get("kind") != MESHTASTIC:
            continue
        name, key = each.get("name"), each.get("key")
        if not isinstance(name, str) or not isinstance(key, str):
            continue
        try:
            raw = bytes.fromhex(key)
            if len(raw) in (16, 32):
                entries.append(_Entry(MESHTASTIC, Channel(_name(name), raw)))
        except ValueError:
            continue
    return entries
