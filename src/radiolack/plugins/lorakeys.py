"""The keys that the user types for LoRa's plugin (docs/design/plugins.md,
LoRa's keys): a Meshtastic channel's, its name and its key; a LoRaWAN
device's session keys, with the name that the user gives it and its address;
or a LoRaWAN device's AppKey, with its name and its DevEUI, and the session
of its latest join once the plugin heard it (``learn``), kept beside it.

They are the only secrets of other people's radios that Radiolack holds,
and it never gives one back. ``LoraKeys`` is the engine's list, which this
computer's interfaces alone change (``apply``) and the store saves in a file
of its own, ``lora-keys.json`` (``stored``); what any interface gets of it
is names and kinds (``describe``). ``Keys`` is what the plugin's decoder
gets, in each block (core.py, ``Block.keys``); the radios in a process of
their own get it through their socket pair (``copy``, ``Keys.from_copy``).
An entry of the file that is no key to this version, of a kind that a later
one adds or changed by hand, is counted (``left_out``) and goes back to the
file as it came: nothing else could give its key back.

Nothing here is logged, no error repeats what was typed, not even an
unknown field's name, and no class shows a key when printed.
"""

from __future__ import annotations

import dataclasses
import json
import string
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .lorawan import Device, Joiner, address_text
from .meshtastic import Channel, channel_key

LIMIT = 50                  # keys at most
NAME_MAX = 32               # characters
MESHTASTIC = "meshtastic"           # a key's kind: a Meshtastic channel's
LORAWAN_SESSION = "lorawan_session"  # a LoRaWAN device's session keys
LORAWAN_JOIN = "lorawan_join"        # a LoRaWAN device's AppKey

Held = Channel | Device | Joiner


@dataclass(frozen=True, repr=False)
class Keys:
    """What the decoder reads with, in the list's order: the Meshtastic
    channels, the LoRaWAN devices whose session keys were typed and those
    that join under their AppKey."""

    channels: tuple[Channel, ...] = ()
    devices: tuple[Device, ...] = ()
    joiners: tuple[Joiner, ...] = ()

    def __repr__(self) -> str:
        return "Keys(...)"

    @classmethod
    def of(cls, held: list[Held]) -> Keys:
        return cls(tuple(each for each in held if isinstance(each, Channel)),
                   tuple(each for each in held if isinstance(each, Device)),
                   tuple(each for each in held if isinstance(each, Joiner)))

    @classmethod
    def from_copy(cls, copied: object) -> Keys:
        """The keys of a ``LoraKeys.copy``; those that do not read are left out."""
        return cls.of([held for _, held in _entries(copied)])


class LoraKeys:
    """The keys, each under an id that lasts until Radiolack ends."""

    def __init__(self, saved: object = None) -> None:
        self._held: dict[int, tuple[str, Held]] = {}       # each one's kind and itself
        self._next = 1
        self._unread: list[Any] = []        # the saved entries left out, for their file alone
        self.left_out = 0
        for entry in saved if isinstance(saved, list) else () if saved is None else (saved,):
            try:
                read = _read(entry, saved=True)
            except ValueError:
                read = None
            if read is not None and read in self._held.values():
                continue        # the same key twice, which removing it must remove
            if read is None or len(self._held) >= LIMIT or self._named(read[1].name):
                self.left_out += 1
                if _writable(entry):
                    self._unread.append(entry)
            else:
                self._add(*read)

    def __repr__(self) -> str:
        return "LoraKeys(...)"

    def describe(self) -> list[dict[str, Any]]:
        """Each key's id, name and kind, for the interfaces."""
        return [{"id": number, "name": held.name, "kind": kind} for number, (kind, held) in self._held.items()]

    def stored(self) -> list[Any]:
        """The keys as they are, for their file alone, then the entries that
        it had and that are left out."""
        return [*self.copy(), *self._unread]

    def copy(self) -> list[dict[str, str]]:
        """The keys as they are, for the radios' processes."""
        return [{"kind": kind, **_KINDS[kind].stored(held)} for kind, held in self._held.values()]

    def keys(self) -> Keys:
        return Keys.of([held for _, held in self._held.values()])

    def apply(self, command: Mapping[str, object]) -> None:
        """``add`` a key, ``replace`` the one of an id by ``with``, or
        ``remove`` the one of an id. Raises ValueError, changing nothing,
        when refused."""
        if set(command) == {"remove"}:
            del self._held[self._id(command["remove"])]
        elif set(command) == {"replace", "with"}:
            number = self._id(command["replace"])
            self._held[number] = self._checked(command["with"], number)
        elif set(command) == {"add"}:
            if len(self._held) >= LIMIT:
                raise ValueError(f"{LIMIT} keys at most")
            self._add(*self._checked(command["add"]))
        else:
            raise ValueError("a key is added, replaced or removed, one at a time")

    def learn(self, joined: Joiner) -> bool:
        """Keep the session of a device's latest join, where its AppKey is
        still among the keys; whether anything changed."""
        changed = False
        for number, (kind, held) in self._held.items():
            if (isinstance(held, Joiner) and (held.dev_eui, held.app_key) == (joined.dev_eui, joined.app_key)
                    and joined.session is not None):
                session = dataclasses.replace(joined.session, name=held.name)
                if session != held.session:
                    self._held[number] = kind, dataclasses.replace(held, session=session)
                    changed = True
        return changed

    def _add(self, kind: str, held: Held) -> None:
        self._held[self._next] = kind, held
        self._next += 1

    def _id(self, number: object) -> int:
        if isinstance(number, bool) or not isinstance(number, int) or number not in self._held:
            raise ValueError("no such key: it was removed")
        return number

    def _named(self, name: str, but: int | None = None) -> bool:
        return any(held.name == name for number, (_, held) in self._held.items() if number != but)

    def _checked(self, given: object, but: int | None = None) -> tuple[str, Held]:
        kind, held = _read(given)
        if self._named(held.name, but):
            raise ValueError("a key has that name already: replace it, or remove it first")
        return kind, held


def _name(typed: str, whose: str) -> str:
    name = typed.strip()
    if not 0 < len(name) <= NAME_MAX or not name.isprintable():
        raise ValueError(f"the {whose}'s name is 1 to {NAME_MAX} characters")
    return name


def _octets(typed: str, count: int, what: str) -> bytes:
    """``count`` octets typed in hexadecimal, the most significant first,
    alone or between spaces, colons or dashes. Raises ValueError, repeating
    nothing."""
    digits = "".join(typed.split()).replace(":", "").replace("-", "")
    if len(digits) != 2 * count or not all(digit in string.hexdigits for digit in digits):
        raise ValueError(f"the {what} is {2 * count} hexadecimal digits")
    return bytes.fromhex(digits)


def _channel(given: Mapping[str, str]) -> Channel:
    return Channel(_name(given["name"], "channel"), channel_key(given["key"]))


def _device(given: Mapping[str, str]) -> Device:
    return Device(_name(given["name"], "device"), int.from_bytes(_octets(given["address"], 4, "device address"), "big"),
                  _octets(given["network_key"], 16, "NwkSKey"), _octets(given["application_key"], 16, "AppSKey"))


def _joiner(given: Mapping[str, str]) -> Joiner:
    joiner = Joiner(_name(given["name"], "device"), int.from_bytes(_octets(given["dev_eui"], 8, "DevEUI"), "big"),
                    _octets(given["app_key"], 16, "AppKey"))
    return dataclasses.replace(joiner, session=_device(given)) if "address" in given else joiner


def _stored_joiner(joiner: Joiner) -> dict[str, str]:
    kept = {} if joiner.session is None else _stored_device(joiner.session)
    return {**kept, "name": joiner.name, "dev_eui": f"{joiner.dev_eui:016X}", "app_key": joiner.app_key.hex()}


def _stored_device(device: Device) -> dict[str, str]:
    return {"name": device.name, "address": address_text(device.address), "network_key": device.network_key.hex(),
            "application_key": device.application_key.hex()}


def joined_copy(joined: Joiner) -> dict[str, str]:
    """A device with its session, for Radiolack's process, from the radio's
    that heard its join."""
    return {"kind": LORAWAN_JOIN, **_stored_joiner(joined)}


def from_joined_copy(copied: object) -> Joiner | None:
    """The device of a ``joined_copy``, None for anything else."""
    return next((held for _, held in _entries([copied]) if isinstance(held, Joiner)), None)


@dataclass(frozen=True)
class _Kind:
    """A kind of key: its fields beside ``kind``, the reader of their texts,
    typed or saved, the writer of those saved, and the fields that come
    besides, all or none, in those saved alone."""

    fields: frozenset[str]
    read: Callable[[Mapping[str, str]], Any]
    stored: Callable[[Any], dict[str, str]]
    kept: frozenset[str] = frozenset()


_KINDS = {
    MESHTASTIC: _Kind(frozenset({"name", "key"}), _channel,
                      lambda channel: {"name": channel.name, "key": channel.key.hex()}),
    LORAWAN_SESSION: _Kind(frozenset({"name", "address", "network_key", "application_key"}), _device,
                           _stored_device),
    LORAWAN_JOIN: _Kind(frozenset({"name", "dev_eui", "app_key"}), _joiner, _stored_joiner,
                        frozenset({"address", "network_key", "application_key"})),
}


def _read(given: object, saved: bool = False) -> tuple[str, Held]:
    """The kind and the key that ``given`` writes, typed, or ``saved``.
    Raises ValueError, repeating nothing of it."""
    kind = given.get("kind") if isinstance(given, dict) else None
    if not isinstance(kind, str) or kind not in _KINDS:
        raise ValueError("a key of no known kind")
    fields = {"kind", *_KINDS[kind].fields}
    if set(given) != fields and not (saved and set(given) == fields | _KINDS[kind].kept):
        raise ValueError("a key gives its kind, its name and its own fields, no other")
    if not all(isinstance(value, str) for value in given.values()):
        raise ValueError("a key's fields are texts")
    return kind, _KINDS[kind].read(given)


def _writable(entry: object) -> bool:
    """Whether the store can write a saved entry again: half a surrogate
    pair, which JSON's escapes may hold, would stop every file's saving."""
    try:
        json.dumps(entry, indent=2, ensure_ascii=False).encode()
    except (ValueError, RecursionError):
        return False
    return True


def _entries(copied: object) -> list[tuple[str, Held]]:
    """The keys of a copy, those that do not read left out."""
    entries = []
    for each in copied if isinstance(copied, list) else ():
        try:
            entries.append(_read(each, saved=True))
        except ValueError:
            continue
    return entries
