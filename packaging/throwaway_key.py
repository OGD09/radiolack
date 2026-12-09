#!/usr/bin/env python3
"""Make the throwaway key that CI signs its test APT repository with.

    python3 packaging/throwaway_key.py KEYRING

makes, in the GnuPG home that GNUPGHOME names, a key of the owner's kind
without a passphrase, an Ed25519 primary key that only certifies and an
Ed25519 signing subkey, both for a day, writes its public keyring to
KEYRING and prints its fingerprint.

Ubuntu 24.04's GnuPG (gpg 2.4.4 with libgcrypt 1.10.3, the runners')
writes about one key in 128 whose user ID self-signature keeps a leading
zero byte in an MPI, which RFC 9580, section 3.2, does not allow. gpgv
accepts such a key, but Sequoia's sqv, which Debian 13's apt verifies
with, refuses it: "primary key: No binding signature". Such a key is
deleted and another made, ATTEMPTS times at most. Needs Python and gpg.
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

NAME = "Radiolack test repository"
ATTEMPTS = 5
SIGNATURE = 2                   # packet tag
EMBEDDED_SIGNATURE = 32         # signature subpacket type
NO_PASSPHRASE = ("--pinentry-mode", "loopback", "--passphrase", "")
CREATED = re.compile(r"^\[GNUPG:\] KEY_CREATED [BP] ([0-9A-F]{40}|[0-9A-F]{64})$", re.MULTILINE)


def _packets(data: bytes):
    """Each OpenPGP packet of the data, as its tag and body. Raises
    ValueError on a truncated packet or a partial body length, which keys
    never use."""
    i = 0
    while i < len(data):
        header = data[i]
        i += 1
        if not header & 0x80:
            raise ValueError(f"not an OpenPGP packet at byte {i - 1}")
        if header & 0x40:           # new format
            tag = header & 0x3F
            first = data[i] if i < len(data) else 0
            if first < 192:
                length, i = first, i + 1
            elif first < 224:
                length, i = ((first - 192) << 8) + data[i + 1] + 192, i + 2
            elif first == 255:
                length, i = int.from_bytes(data[i + 1:i + 5], "big"), i + 5
            else:
                raise ValueError("partial body length")
        else:                       # old format
            tag = (header >> 2) & 0x0F
            if header & 3 == 3:
                raise ValueError("indeterminate length")
            size = (1, 2, 4)[header & 3]
            length, i = int.from_bytes(data[i:i + size], "big"), i + size
        if i + length > len(data):
            raise ValueError("truncated packet")
        yield tag, data[i:i + length]
        i += length


def _subpackets(area: bytes):
    """Each signature subpacket of a hashed or unhashed area, as its type,
    criticality bit cleared, and body."""
    i = 0
    while i < len(area):
        first = area[i]
        if first < 192:
            length, i = first, i + 1
        elif first < 255:
            length, i = ((first - 192) << 8) + area[i + 1] + 192, i + 2
        else:
            length, i = int.from_bytes(area[i + 1:i + 5], "big"), i + 5
        if length == 0 or i + length > len(area):
            raise ValueError("truncated subpacket")
        yield area[i] & 0x7F, area[i + 1:i + length]
        i += length


def _signature_faults(body: bytes) -> list[str]:
    """What is wrong with a version 4 signature's MPIs, and those of the
    signatures it embeds, such as a subkey's back-signature."""
    if len(body) < 6 or body[0] != 4:
        raise ValueError(f"signature of version {body[0] if body else None}, not 4")
    kind = body[1]
    faults = []
    i = 4
    for _ in range(2):              # hashed, then unhashed area
        size = int.from_bytes(body[i:i + 2], "big")
        area = body[i + 2:i + 2 + size]
        if len(area) != size:
            raise ValueError("truncated signature")
        for subtype, subbody in _subpackets(area):
            if subtype == EMBEDDED_SIGNATURE:
                faults += [f"embedded in 0x{kind:02x}: {fault}" for fault in _signature_faults(subbody)]
        i += 2 + size
    i += 2                          # the digest's first two bytes
    number = 0
    while i < len(body):
        number += 1
        bits = int.from_bytes(body[i:i + 2], "big")
        value = body[i + 2:i + 2 + (bits + 7) // 8]
        if len(value) != (bits + 7) // 8:
            raise ValueError("truncated MPI")
        if value and value[0].bit_length() != (bits - 1) % 8 + 1:
            faults.append(f"signature 0x{kind:02x}, MPI {number}: {bits} bits, first byte 0x{value[0]:02x}")
        i += 2 + len(value)
    return faults


def malformed_mpis(data: bytes) -> list[str]:
    """The signatures' MPIs of the OpenPGP data whose bit count does not
    start at their most significant set bit, as RFC 9580, section 3.2,
    requires and Sequoia checks: an empty list when there is none.
    Raises ValueError on data that it cannot read."""
    faults = []
    for tag, body in _packets(data):
        if tag == SIGNATURE:
            faults += _signature_faults(body)
    return faults


def _gpg(*arguments: str) -> str:
    result = subprocess.run(["gpg", "--batch", *arguments], capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(f"gpg {arguments[0]} failed ({result.returncode}): {result.stderr.strip()}")
    return result.stdout


def make_key(attempts: int = ATTEMPTS, check=malformed_mpis) -> tuple[str, bytes]:
    """A new key that Sequoia reads, as its fingerprint and public keyring;
    each key it refuses deleted. Raises RuntimeError when gpg fails or
    every attempt made such a key."""
    faults = []
    for _ in range(attempts):
        status = _gpg("--status-fd", "1", "--quiet", *NO_PASSPHRASE,
                      "--quick-generate-key", NAME, "ed25519", "cert", "1d")
        created = CREATED.search(status)
        if created is None:
            raise RuntimeError("gpg did not say which key it made")
        key = created.group(1)
        _gpg("--quiet", *NO_PASSPHRASE, "--quick-add-key", key, "ed25519", "sign", "1d")
        result = subprocess.run(["gpg", "--batch", "--export", key], capture_output=True, timeout=60)
        if result.returncode != 0 or not result.stdout:
            raise RuntimeError(f"gpg could not export {key}: {result.stderr.decode(errors='replace').strip()}")
        faults = check(result.stdout)
        if not faults:
            return key, result.stdout
        print(f"{key}: {'; '.join(faults)}, which Sequoia refuses: making another key", file=sys.stderr)
        _gpg("--yes", "--delete-secret-and-public-key", key)
    raise RuntimeError(f"every key of {attempts} had a malformed MPI; the last: {'; '.join(faults)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make the throwaway key that signs CI's test APT repository.")
    parser.add_argument("keyring", type=Path, help="the file to write the key's public keyring to")
    arguments = parser.parse_args(argv)
    try:
        key, keyring = make_key()
        arguments.keyring.write_bytes(keyring)
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"throwaway_key: {error}", file=sys.stderr)
        return 1
    print(key)
    return 0


if __name__ == "__main__":
    sys.exit(main())
