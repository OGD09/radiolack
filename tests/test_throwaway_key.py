"""Tests for the throwaway key that CI signs its test APT repository with
(packaging/throwaway_key.py): the MPIs it finds malformed, on packets
written here, and the keys it makes with gpg, in a GnuPG home of their own,
skipped where gpg is missing."""

import importlib.util
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("throwaway_key", ROOT / "packaging" / "throwaway_key.py")
throwaway_key = importlib.util.module_from_spec(spec)
spec.loader.exec_module(throwaway_key)

MINIMAL = (0x7D << 248) | 1                 # 255 bits
LEADING_ZERO = b"\x00" + bytes(range(1, 32))


def mpi(value: int) -> bytes:
    """An MPI written as RFC 9580 asks."""
    return value.bit_length().to_bytes(2, "big") + value.to_bytes((value.bit_length() + 7) // 8, "big")


def padded(raw: bytes) -> bytes:
    """An MPI that keeps its leading zero bytes, as Ubuntu 24.04's GnuPG
    writes one key's self-signature in about 128."""
    return (len(raw) * 8).to_bytes(2, "big") + raw


def subpacket(kind: int, body: bytes) -> bytes:
    return bytes([len(body) + 1, kind]) + body


def signature(kind: int, mpis: bytes, unhashed: bytes = b"") -> bytes:
    """A version 4 EdDSA signature's body: a creation time hashed, the
    unhashed subpackets given, a digest prefix and the MPIs."""
    hashed = subpacket(2, b"\x67\x00\x00\x00")
    return (bytes([4, kind, 22, 10]) + len(hashed).to_bytes(2, "big") + hashed
            + len(unhashed).to_bytes(2, "big") + unhashed + b"\xab\xcd" + mpis)


def old_packet(tag: int, body: bytes) -> bytes:
    return bytes([0x80 | tag << 2 | 1]) + len(body).to_bytes(2, "big") + body


def new_packet(tag: int, body: bytes) -> bytes:
    """A packet in the new format, its length in one or two bytes."""
    if len(body) < 192:
        return bytes([0xC0 | tag, len(body)]) + body
    length = len(body) - 192
    return bytes([0xC0 | tag, (length >> 8) + 192, length & 0xFF]) + body


USER_ID = old_packet(13, b"Radiolack test repository")


class MalformedMpisTest(unittest.TestCase):
    def test_minimal_mpis_pass(self):
        data = USER_ID + old_packet(2, signature(0x13, mpi(MINIMAL) + mpi(1 << 255)))
        self.assertEqual(throwaway_key.malformed_mpis(data), [])

    def test_a_leading_zero_byte_is_found(self):
        data = USER_ID + old_packet(2, signature(0x13, mpi(MINIMAL) + padded(LEADING_ZERO)))
        self.assertEqual(throwaway_key.malformed_mpis(data),
                         ["signature 0x13, MPI 2: 256 bits, first byte 0x00"])

    def test_a_bit_count_above_the_first_byte_is_found(self):
        # 255 bits announced, but the first byte's highest bit is bit 5.
        data = old_packet(2, signature(0x18, (255).to_bytes(2, "big") + b"\x20" + bytes(31)))
        self.assertEqual(throwaway_key.malformed_mpis(data),
                         ["signature 0x18, MPI 1: 255 bits, first byte 0x20"])

    def test_an_embedded_signature_is_checked(self):
        backsig = signature(0x19, padded(LEADING_ZERO) + mpi(MINIMAL))
        binding = signature(0x18, mpi(MINIMAL) + mpi(MINIMAL), unhashed=subpacket(32, backsig))
        expected = ["embedded in 0x18: signature 0x19, MPI 1: 256 bits, first byte 0x00"]
        self.assertEqual(throwaway_key.malformed_mpis(new_packet(2, binding)), expected)
        # A notation makes the packet's length take two bytes.
        longer = signature(0x18, mpi(MINIMAL) + mpi(MINIMAL),
                           unhashed=subpacket(20, bytes(60)) + subpacket(32, backsig))
        self.assertGreater(len(longer), 192)
        self.assertEqual(throwaway_key.malformed_mpis(new_packet(2, longer)), expected)

    def test_the_owners_key_passes(self):
        keyring = (ROOT / "packaging" / "radiolack-archive-keyring.gpg").read_bytes()
        self.assertEqual(throwaway_key.malformed_mpis(keyring), [])

    def test_unreadable_data_is_refused(self):
        good = old_packet(2, signature(0x13, mpi(MINIMAL) + mpi(MINIMAL)))
        cases = {
            "armour": b"-----BEGIN PGP SIGNATURE-----",
            "truncated packet": good[:-1],
            "truncated MPI": old_packet(2, signature(0x13, mpi(MINIMAL) + (256).to_bytes(2, "big") + bytes(10))),
            "version 3": old_packet(2, b"\x03" + signature(0x13, mpi(MINIMAL))[1:]),
            "partial length": bytes([0xC2, 0xE1]) + bytes(2),
        }
        for name, data in cases.items():
            with self.subTest(name), self.assertRaises(ValueError):
                throwaway_key.malformed_mpis(data)


@unittest.skipUnless(shutil.which("gpg") and shutil.which("gpgconf"), "needs gpg")
class MakeKeyTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        home = self.folder / "gnupg"
        home.mkdir(mode=0o700)
        environment = mock.patch.dict(os.environ, {"GNUPGHOME": str(home)})
        environment.start()
        self.addCleanup(environment.stop)
        self.addCleanup(subprocess.run, ["gpgconf", "--kill", "all"], capture_output=True, timeout=60)

    def secret_keys(self):
        """The fingerprints of the home's primary secret keys."""
        listing = subprocess.run(["gpg", "--batch", "--with-colons", "--list-secret-keys"],
                                 capture_output=True, text=True, timeout=60).stdout
        records = [line.split(":") for line in listing.splitlines()]
        return [records[i + 1][9] for i, record in enumerate(records)
                if record[0] == "sec" and i + 1 < len(records) and records[i + 1][0] == "fpr"]

    def test_writes_the_keyring_and_prints_the_fingerprint(self):
        keyring = self.folder / "keyring.gpg"
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(throwaway_key.main([str(keyring)]), 0)
        key = output.getvalue().strip()
        self.assertRegex(key, r"^[0-9A-F]{40}$")
        self.assertEqual(throwaway_key.malformed_mpis(keyring.read_bytes()), [])
        listing = subprocess.run(["gpg", "--batch", "--with-colons", "--show-keys", str(keyring)],
                                 capture_output=True, text=True, timeout=60, check=True).stdout
        records = [line.split(":") for line in listing.splitlines()]
        self.assertEqual([(r[0], r[3], r[11]) for r in records if r[0] in ("pub", "sub")],
                         [("pub", "22", "cSC"), ("sub", "22", "s")])
        self.assertTrue(all(r[6] for r in records if r[0] in ("pub", "sub")), "every key expires")
        self.assertEqual(self.secret_keys(), [key])

    def test_a_refused_key_is_deleted_and_another_made(self):
        verdicts = iter([["signature 0x13, MPI 2: 256 bits, first byte 0x00"], []])
        errors = io.StringIO()
        with redirect_stderr(errors):
            key, keyring = throwaway_key.make_key(check=lambda data: next(verdicts))
        self.assertIn("making another key", errors.getvalue())
        self.assertEqual(self.secret_keys(), [key], "the refused key is gone")
        self.assertIn(bytes.fromhex(key)[-8:], keyring)

    def test_gives_up_after_its_attempts(self):
        errors = io.StringIO()
        with redirect_stderr(errors), self.assertRaisesRegex(RuntimeError, "every key of 2"):
            throwaway_key.make_key(attempts=2, check=lambda data: ["a fault"])
        self.assertEqual(self.secret_keys(), [])


if __name__ == "__main__":
    unittest.main()
