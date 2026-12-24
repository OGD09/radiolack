"""Tests for FT8's and FT4's QSO, greyed (radiolack/plugins/ft8send.py;
docs/design/plugins.md, FT8 and WSPR's transmission, greyed, and FT4's
pull request 9c): the
encoder's messages read back by ft8_message.py, its codewords and tones
against the tests' modulator's (tests/ft8_modulator.py), its audio read
back by the plugin's own decoder; the QSO on the tests' clock; the
function's defaults ship empty, and its request is refused by
``transmit.request``. Fictitious call signs under the Q prefix, a digit
after it, and locators at sea. Nothing here reaches a device nor
``transmit.Key``."""

import ast
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from radiolack import bandplan, demod, transmit, voice
from radiolack.plugins import ft4, ft8, ft8_ldpc, ft8_message, ft8plugin, ft8send
from tests import ft8_modulator as modulator

STATION = transmit.Station("Q9ST", ("20 m", "6 m"), 0.0, locator="AN15")
PLAN = bandplan.load_plan("europe")
DIAL_HZ = 14_074_000
EVEN_T0 = 1_797_160_200.0       # a slot of UTC that begins on an even multiple of 15 s
ODD_T0 = EVEN_T0 + ft8.SLOT_S
FT4_ODD_T0 = EVEN_T0 + ft4.SLOT_S  # FT4's slot after the even one, 7.5 s later


def read(bits: list[int]) -> ft8_message.Message:
    message = ft8_message.unpack(bits, ft8_message.Hashes())
    assert message is not None
    return message


def heard(text: str) -> ft8_message.Message:
    """A message as the plugin's decoder would give it."""
    to, de, *extra = text.split()
    return read(ft8send.pack(to, de, *extra))


def decode(sound: np.ndarray, snr_db: float, seed: int = 0) -> list[ft8.Decode]:
    """``sound`` at ``snr_db`` in 2,500 Hz in a slot's audio, as the
    plugin's decoder takes it."""
    rng = np.random.default_rng(seed)
    audio = rng.normal(0.0, 1.0, ft8.audio_samples())
    start = round(ft8.SEARCH_S * ft8.RATE_HZ)
    audio[start:start + len(sound)] += modulator.amplitude(snr_db) * sound
    return ft8.Decoder().decode(audio.astype(np.float32))


def decode_ft4(sound: np.ndarray, snr_db: float, seed: int = 0) -> list[ft8.Decode]:
    """``sound`` at ``snr_db`` in 2,500 Hz in an FT4 slot's audio, as the
    plugin's FT4 decoder takes it."""
    rng = np.random.default_rng(seed)
    audio = rng.normal(0.0, 1.0, ft4.audio_samples())
    start = round(ft4.SEARCH_S * ft8.RATE_HZ)
    audio[start:start + len(sound)] += modulator.amplitude(snr_db) * sound
    return ft4.Decoder().decode(audio.astype(np.float32))


class EncoderTest(unittest.TestCase):
    def test_the_six_messages_read_back(self):
        fields = ft8send.messages("Q9ST", "AN15", "Q1FT", -7)
        texts = [read(ft8send.pack(*message)).text for message in fields]
        self.assertEqual(texts, ["CQ Q9ST AN15", "Q1FT Q9ST AN15", "Q1FT Q9ST -07", "Q1FT Q9ST R-07",
                                 "Q1FT Q9ST RR73", "Q1FT Q9ST 73"])
        # Before a QSO: THEM and 0 dB stand for what is not known yet.
        self.assertEqual(ft8send.messages("Q9ST", "AN15", None, None)[2], ("THEM", "Q9ST", "+00"))

    def test_call_signs_and_fields_as_the_modulator_packs_them(self):
        for to, de, extra in (("CQ", "Q1FT", "BE14"), ("Q1FT", "Q22WX", "-24"), ("QRZ", "9Q1A", ""),
                              ("DE", "Q1ABC", "R+49"), ("Q1FT", "Q2WX", "RRR"), ("Q1FT", "Q2WX", "RR73")):
            with self.subTest(message=(to, de, extra)):
                self.assertEqual(ft8send.pack(to, de, extra), modulator.standard(to, de, extra))

    def test_what_it_does_not_send(self):
        # Standard call signs alone: no prefix, suffix, hash nor 3X's packing; reports from -30 to +49.
        for call in ("Q9ST/P", "F/Q9ST", "<Q9ST>", "QX0ST", "Q9", "Q9STUV", "q9st", "Q9 ST", ""):
            with self.subTest(call=call), self.assertRaises(ValueError):
                ft8send.pack("CQ", call, "AN15")
        for extra in ("-31", "+50", "AN1", "S015", "R AN15", "RR"):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                ft8send.pack("Q1FT", "Q9ST", extra)

    def test_its_codewords_pass_every_check_and_its_tones_are_the_modulator_s(self):
        for fields in ft8send.messages("Q9ST", "AN15", "Q1FT", 12):
            with self.subTest(fields=fields):
                word = ft8send.codeword(ft8send.pack(*fields))
                self.assertTrue(ft8_ldpc.crc_matches(word))
                self.assertFalse(ft8_ldpc.syndromes(word[None, :]).any())
                self.assertEqual(word.tolist(), modulator.codeword(modulator.standard(*fields)))
                self.assertEqual(list(ft8send.tones(*fields)), modulator.tones(word.tolist()))

    def test_its_audio_read_back_by_the_plugin_s_decoder(self):
        for audio_hz, snr_db in ((ft8send.AUDIO_LOW_HZ, 0.0), (1_234.5, -15.0), (ft8send.AUDIO_HIGH_HZ, -10.0)):
            with self.subTest(audio_hz=audio_hz, snr_db=snr_db):
                sound = ft8send.audio(ft8send.tones("Q1FT", "Q9ST", "R-07"), audio_hz)
                self.assertEqual(len(sound), ft8.SYMBOLS * ft8.SYMBOL_SAMPLES)
                (found,) = decode(sound, snr_db)
                self.assertEqual(found.message.text, "Q1FT Q9ST R-07")
                self.assertAlmostEqual(found.frequency_hz, audio_hz, delta=ft8.BIN_HZ)
                self.assertAlmostEqual(found.snr_db, snr_db, delta=3)

    def test_ft4_s_codewords_and_tones_are_the_modulator_s(self):
        # The 77 bits XORed with FT4's sequence before the CRC, then FT8's code, then FT4's 105 tones.
        for fields in ft8send.messages("Q9ST", "AN15", "Q1FT", -3):
            with self.subTest(fields=fields):
                word = ft8send.codeword(ft8send.pack(*fields), ft8send.FT4)
                self.assertTrue(ft8_ldpc.crc_matches(word))
                self.assertFalse(ft8_ldpc.syndromes(word[None, :]).any())
                self.assertEqual(word.tolist(), modulator.ft4_codeword(modulator.standard(*fields)))
                tones = ft8send.tones(*fields, mode=ft8send.FT4)
                self.assertEqual(list(tones), modulator.ft4_tones(word.tolist()))
                self.assertEqual((len(tones), tones[0], tones[-1]), (ft4.SYMBOLS, 0, 0))    # its ramp symbols
        # FT8's unchanged by the mode's argument.
        self.assertEqual(ft8send.tones("CQ", "Q9ST", "AN15"), ft8send.tones("CQ", "Q9ST", "AN15", mode=ft8send.FT8))

    def test_ft4_s_audio_read_back_by_the_plugin_s_ft4_decoder(self):
        high = ft8send.audio_high_hz(ft8send.FT4)
        self.assertAlmostEqual(high, 3_000.0 - 4 * ft4.TONE_HZ)
        for audio_hz, snr_db in ((ft8send.AUDIO_LOW_HZ, 0.0), (1_234.5, -8.0), (high, -5.0)):
            with self.subTest(audio_hz=audio_hz, snr_db=snr_db):
                sound = ft8send.audio(ft8send.tones("Q1FT", "Q9ST", "R-07", mode=ft8send.FT4), audio_hz, ft8send.FT4)
                self.assertEqual(len(sound), ft4.SYMBOLS * ft4.SYMBOL_SAMPLES)
                (found,) = decode_ft4(sound, snr_db)
                self.assertEqual(found.message.text, "Q1FT Q9ST R-07")
                self.assertAlmostEqual(found.frequency_hz, audio_hz, delta=ft4.TONE_HZ / 2)
                # Not FT8: its decoder finds nothing in it.
                self.assertEqual(decode(sound[:ft8.SYMBOLS * ft8.SYMBOL_SAMPLES], snr_db), [])

    def test_ft4_continuous_in_phase_its_ramp_symbols_ramped(self):
        sound = ft8send.audio(ft8send.tones("CQ", "Q9ST", "AN15", mode=ft8send.FT4), 2_000.0, ft8send.FT4)
        highest = 2 * np.pi * (2_000.0 + 3 * ft4.TONE_HZ) / ft8.RATE_HZ
        self.assertLessEqual(np.max(np.abs(np.diff(sound))), highest)
        self.assertLessEqual(np.max(np.abs(sound)), 1.0)
        self.assertEqual((sound[0], round(abs(sound[-1]), 3)), (0.0, 0.0))
        # Its first symbol rises over its whole length: still below its full amplitude at half of it.
        self.assertLess(np.max(np.abs(sound[:ft4.SYMBOL_SAMPLES // 4])), 0.2)

    def test_continuous_in_phase(self):
        # GFSK: no sample leaps further than the highest tone's step, its ends ramped from and to zero.
        sound = ft8send.audio(ft8send.tones("CQ", "Q9ST", "AN15"), 2_000.0)
        highest = 2 * np.pi * (2_000.0 + 7 * ft8.TONE_HZ) / ft8.RATE_HZ
        self.assertLessEqual(np.max(np.abs(np.diff(sound))), highest)
        self.assertLessEqual(np.max(np.abs(sound)), 1.0)
        self.assertEqual((sound[0], round(abs(sound[-1]), 3)), (0.0, 0.0))

    def test_its_settings_checks(self):
        for kwargs in ({"audio_hz": 150.0}, {"audio_hz": 2_960.0}, {"audio_hz": float("nan")}, {"slot": "first"},
                       {"stop_after_s": 30.0}, {"stop_after_s": 7_200.0}, {"mode": "FT2"},
                       {"mode": "FT4", "audio_hz": 2_930.0}):      # FT4's 83 Hz past 3,000 Hz
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                ft8send.Settings(**kwargs)


class QsoTest(unittest.TestCase):
    """The QSO on the tests' clock: what it would send in each slot."""

    def test_a_cq_answered_and_ended_by_auto_seq(self):
        qso = ft8send.Qso()
        self.assertIsNone(qso.due(EVEN_T0, EVEN_T0))        # nothing before Call CQ
        qso.call_cq(EVEN_T0 - 1)
        self.assertEqual((qso.due(EVEN_T0, EVEN_T0), qso.due(ODD_T0, ODD_T0)), (1, None))
        qso.heard(heard("Q9ST Q1FT BE14"), -11.4, "Q9ST", ODD_T0 + 14)
        self.assertEqual((qso.them, qso.report_db, qso.next), ("Q1FT", -11, 3))
        qso.heard(heard("Q9ST Q1FT R-03"), -9.0, "Q9ST", ODD_T0 + 44)
        self.assertEqual((qso.heard_db, qso.next), (-3, 5))
        qso.heard(heard("Q9ST Q1FT 73"), -9.0, "Q9ST", ODD_T0 + 74)
        self.assertEqual((qso.armed, qso.stopped, qso.due(EVEN_T0 + 90, EVEN_T0 + 90)), (False, ft8send.ENDED, None))

    def test_a_reply_on_a_cq_and_auto_seq_to_its_73(self):
        qso = ft8send.Qso()
        qso.reply(heard("CQ Q1FT BE14"), -17.6, ODD_T0, ODD_T0 + 14)
        # Its sender's call sign alone, and the SNR heard; its slots the other parity's.
        self.assertEqual((qso.them, qso.report_db, qso.slot, qso.next), ("Q1FT", -18, ft8send.EVEN, 2))
        self.assertEqual(ft8send.messages("Q9ST", "AN15", qso.them, qso.report_db)[1], ("Q1FT", "Q9ST", "AN15"))
        self.assertEqual((qso.due(ODD_T0 + 15, ODD_T0 + 15), qso.due(ODD_T0 + 30, ODD_T0 + 30)), (2, None))
        qso.heard(heard("Q9ST Q1FT -05"), -12.0, "Q9ST", ODD_T0 + 44)
        self.assertEqual((qso.heard_db, qso.next), (-5, 4))
        qso.heard(heard("Q9ST Q1FT RR73"), -12.0, "Q9ST", ODD_T0 + 74)
        self.assertEqual(qso.next, 6)
        qso.sent(6)
        self.assertEqual((qso.armed, qso.stopped), (False, ft8send.ENDED))

    def test_a_report_at_once_answers_a_cq(self):
        # The station leaves its locator out: R and the report go next, then 73.
        qso = ft8send.Qso()
        qso.call_cq(EVEN_T0 - 1)
        qso.heard(heard("Q9ST Q1FT -05"), -11.4, "Q9ST", ODD_T0 + 14)
        self.assertEqual((qso.them, qso.report_db, qso.heard_db, qso.next), ("Q1FT", -11, -5, 4))
        qso.heard(heard("Q9ST Q1FT RR73"), -12.0, "Q9ST", ODD_T0 + 44)
        self.assertEqual(qso.next, 6)

    def test_a_73_ends_the_qso_wherever_it_stands(self):
        for answered in ((), ("Q9ST Q1FT -05",), ("Q9ST Q1FT -05", "Q9ST Q1FT RR73")):
            with self.subTest(answered=answered):
                qso = ft8send.Qso()
                qso.reply(heard("CQ Q1FT BE14"), -5.0, ODD_T0, ODD_T0)
                for text in answered:
                    qso.heard(heard(text), -5.0, "Q9ST", ODD_T0 + 30)
                qso.heard(heard("Q9ST Q2WX 73"), -5.0, "Q9ST", ODD_T0 + 45)      # another station's: nothing
                self.assertEqual(qso.next, (2, 4, 6)[len(answered)])
                qso.heard(heard("Q9ST Q1FT 73"), -5.0, "Q9ST", ODD_T0 + 45)
                self.assertEqual((qso.armed, qso.stopped), (False, ft8send.ENDED))

    def test_the_other_messages_go_again_until_their_answer_comes(self):
        replying, calling = ft8send.Qso(), ft8send.Qso()
        replying.reply(heard("CQ Q1FT BE14"), -5.0, ODD_T0, EVEN_T0)
        calling.call_cq(EVEN_T0)
        # Each message, what the other station sends that does not answer it, and its answer.
        for qso, steps in ((replying, ((2, ("RR73", "R-05"), "-05"), (4, ("-06", "R-05"), "RRR"))),
                           (calling, ((1, ("RR73",), "BE14"), (3, ("RR73", "-05", "BE14"), "R-05")))):
            now_s = EVEN_T0
            for number, others, answer in steps:
                with self.subTest(number=number):
                    for _ in range(2):
                        self.assertEqual(qso.due(now_s, now_s), number)
                        qso.sent(number)
                        for extra in others:
                            qso.heard(heard(f"Q9ST Q1FT {extra}"), -5.0, "Q9ST", now_s + 29)
                        now_s += 30
                    qso.heard(heard(f"Q9ST Q1FT {answer}"), -5.0, "Q9ST", now_s - 1)
        self.assertEqual((replying.next, calling.next), (6, 5))

    def test_rr73_goes_once_and_again_only_when_the_report_comes_again(self):
        qso = ft8send.Qso()
        qso.call_cq(EVEN_T0)
        qso.heard(heard("Q9ST Q1FT BE14"), -5.0, "Q9ST", EVEN_T0 + 29)
        qso.heard(heard("Q9ST Q1FT R-01"), -5.0, "Q9ST", EVEN_T0 + 59)
        self.assertEqual(qso.due(EVEN_T0 + 60, EVEN_T0 + 60), 5)
        self.assertEqual(qso.due(EVEN_T0 + 90, EVEN_T0 + 90), 5)        # not sent yet: still due
        qso.sent(5)
        self.assertEqual((qso.due(EVEN_T0 + 120, EVEN_T0 + 120), qso.armed), (None, True))
        # The other station did not hear it: its report again, then RR73 again, once.
        qso.heard(heard("Q9ST Q1FT R-02"), -5.0, "Q9ST", EVEN_T0 + 149)
        self.assertEqual((qso.due(EVEN_T0 + 150, EVEN_T0 + 150), qso.heard_db), (5, -2))
        qso.sent(5)
        self.assertIsNone(qso.due(EVEN_T0 + 180, EVEN_T0 + 180))
        # Silent until Stop after: the QSO ended with its RR73. Call CQ starts another.
        later = EVEN_T0 + ft8send.STOP_AFTER_S + 30
        self.assertIsNone(qso.due(later, later))
        self.assertEqual((qso.armed, qso.stopped), (False, ft8send.ENDED))
        qso.call_cq(later)
        self.assertEqual(qso.due(later + 30, later + 30), 1)

    def test_a_call_cq_or_a_reply_after_rr73_is_due(self):
        for start, number in ((lambda qso: qso.call_cq(EVEN_T0 + 90), 1),
                              (lambda qso: qso.reply(heard("CQ Q2WX BE14"), -5.0, ODD_T0, EVEN_T0 + 90), 2)):
            with self.subTest(number=number):
                qso = ft8send.Qso()
                qso.call_cq(EVEN_T0)
                qso.heard(heard("Q9ST Q1FT BE14"), -5.0, "Q9ST", EVEN_T0 + 29)
                qso.heard(heard("Q9ST Q1FT R-01"), -5.0, "Q9ST", EVEN_T0 + 59)
                qso.sent(5)
                start(qso)
                self.assertEqual(qso.due(EVEN_T0 + 120, EVEN_T0 + 120), number)

    def test_auto_seq_never_arms_it_and_reads_only_its_own_qso(self):
        qso = ft8send.Qso()
        qso.heard(heard("Q9ST Q1FT BE14"), -5.0, "Q9ST", EVEN_T0)     # an answer while it calls nothing
        self.assertEqual((qso.next, qso.armed), (None, False))
        qso.call_cq(EVEN_T0)
        # Another's, a CQ, and what answers no CQ.
        for text in ("Q8XX Q1FT BE14", "Q8XX Q1FT -05", "CQ Q1FT BE14", "Q9ST Q1FT R-05", "Q9ST Q1FT RR73",
                     "Q9ST Q1FT 73"):
            qso.heard(heard(text), -5.0, "Q9ST", EVEN_T0 + 20)
        self.assertEqual((qso.them, qso.next), (None, 1))
        qso.heard(heard("Q9ST Q1FT BE14"), -5.0, "Q9ST", EVEN_T0 + 20)
        qso.heard(heard("Q9ST Q2WX R-01"), -5.0, "Q9ST", EVEN_T0 + 50)   # another station's report
        self.assertEqual((qso.them, qso.next), ("Q1FT", 3))
        off = ft8send.Qso(ft8send.Settings(auto_seq=False))
        off.call_cq(EVEN_T0)
        off.heard(heard("Q9ST Q1FT BE14"), -5.0, "Q9ST", EVEN_T0 + 20)
        self.assertEqual((off.them, off.next), (None, 1))

    def test_halt_and_the_watchdog_stop_it_auto_seq_included(self):
        qso = ft8send.Qso()
        qso.call_cq(EVEN_T0)
        qso.halt()
        self.assertEqual((qso.due(EVEN_T0 + 30, EVEN_T0 + 30), qso.stopped), (None, ft8send.HALTED))
        qso.call_cq(EVEN_T0)
        later = EVEN_T0 + ft8send.STOP_AFTER_S
        self.assertEqual(qso.due(later, later), 1)
        self.assertIsNone(qso.due(later + 30, later + 30))
        self.assertEqual(qso.stopped, ft8send.WATCHDOG)
        qso.heard(heard("Q9ST Q1FT BE14"), -5.0, "Q9ST", later + 44)
        self.assertEqual((qso.armed, qso.next), (False, None))
        # Auto Seq's steps do not hold the watchdog off: it counts from the Reply.
        reply = ft8send.Qso()
        reply.reply(heard("CQ Q1FT BE14"), -5.0, ODD_T0, ODD_T0)
        reply.heard(heard("Q9ST Q1FT -05"), -5.0, "Q9ST", ODD_T0 + ft8send.STOP_AFTER_S - 1)
        self.assertEqual(reply.next, 4)
        reply.heard(heard("Q9ST Q1FT RR73"), -5.0, "Q9ST", ODD_T0 + ft8send.STOP_AFTER_S + 1)
        self.assertEqual((reply.next, reply.stopped), (None, ft8send.WATCHDOG))

    def test_call_cq_in_the_settings_mode_and_a_reply_in_the_cq_s(self):
        # Mode is Call CQ's: FT4's slots of 7.5 s, even and odd by them.
        ft4_cq = ft8send.Qso(ft8send.Settings(mode=ft8send.FT4))
        ft4_cq.call_cq(EVEN_T0)
        self.assertEqual(ft4_cq.mode, ft8send.FT4)
        self.assertEqual([ft4_cq.due(t0, t0) for t0 in (EVEN_T0, FT4_ODD_T0, EVEN_T0 + 15)], [1, None, 1])
        odd = ft8send.Qso(ft8send.Settings(mode=ft8send.FT4, slot=ft8send.ODD))
        odd.call_cq(EVEN_T0)
        self.assertEqual([odd.due(t0, t0) for t0 in (EVEN_T0, FT4_ODD_T0, EVEN_T0 + 22.5)], [None, 1, 1])
        # A Reply on an FT4 CQ answers in FT4, the settings' Mode FT8's; its slots the other parity's of 7.5 s.
        qso = ft8send.Qso()
        qso.reply(heard("CQ Q1FT BE14"), -9.0, FT4_ODD_T0, FT4_ODD_T0 + 7, ft8send.FT4)
        self.assertEqual((qso.mode, qso.slot, qso.next), (ft8send.FT4, ft8send.EVEN, 2))
        self.assertEqual([qso.due(t0, t0) for t0 in (EVEN_T0 + 15, EVEN_T0 + 22.5)], [2, None])
        # Auto Seq moves on the QSO's mode alone: the same answer heard in FT8 leaves it where it was.
        qso.heard(heard("Q9ST Q1FT -05"), -9.0, "Q9ST", EVEN_T0 + 20, ft8send.FT8)
        self.assertEqual(qso.next, 2)
        qso.heard(heard("Q9ST Q1FT -05"), -9.0, "Q9ST", EVEN_T0 + 20, ft8send.FT4)
        self.assertEqual((qso.heard_db, qso.next), (-5, 4))
        # Call CQ again: the settings' mode.
        qso.call_cq(EVEN_T0 + 60)
        self.assertEqual((qso.mode, qso.slot), (ft8send.FT8, ft8send.EVEN))
        with self.assertRaises(ValueError):
            qso.reply(heard("CQ Q1FT BE14"), -9.0, ODD_T0, ODD_T0, "WSPR")

    def test_reply_answers_a_cq_from_a_standard_call_sign_alone(self):
        qso = ft8send.Qso()
        hashes = ft8_message.Hashes()
        # CQ7ABC, one of Portugal's call signs, answered by Q1FT, calls no CQ.
        for message in (heard("Q9ST Q1FT BE14"), heard("CQ7ABC Q1FT BE14"),
                        ft8_message.Message("TNX 73 GL", ft8_message.FREE_TEXT),
                        ft8_message.unpack(modulator.nonstandard("Q1FT/QQ", "Q2WX", cq=True), hashes),
                        ft8_message.Message("CQ <...> BE14", ft8_message.STANDARD, "CQ", "<...>", "BE14", "BE14"),
                        ft8_message.Message("CQ Q1FT ZZ", ft8_message.STANDARD, "CQ", "Q1 FT", "ZZ")):
            with self.subTest(message=message.text), self.assertRaises(ValueError):
                qso.reply(message, -5.0, ODD_T0, ODD_T0)
        self.assertEqual((qso.them, qso.next), (None, None))


class FunctionTest(unittest.TestCase):
    def setUp(self):
        self.qso = ft8send.Qso()
        self.qso.call_cq(EVEN_T0)

    def test_nothing_personal_ships(self):
        self.assertEqual(ft8send.SETTINGS, ft8send.Settings(on=False, mode="FT8", audio_hz=1_500.0, slot="even",
                                                            auto_seq=True, stop_after_s=360.0))
        self.assertEqual((transmit.STATION.call_sign, transmit.STATION.locator), ("", ""))
        declared, _ = ft8plugin.PLUGIN.describe()["transmit"]     # QSO, then the WSPR beacon (test_wspr_send.py)
        self.assertEqual(declared, {
            "id": "qso", "name": "QSO",
            "line": "FT8's or FT4's six standard messages: Call CQ, or Reply on a CQ in the journal, then Auto Seq",
            "settings": [{"label": "Mode", "value": "FT8"},
                         {"label": "Messages", "value": "CQ, answer, report, R and report, RR73, 73"},
                         {"label": "Audio frequency", "value": "1500 Hz"}, {"label": "Slot", "value": "Even"},
                         {"label": "Auto Seq", "value": "On"}, {"label": "Stop after", "value": "6 min"}]})

    def test_a_cq_from_a_standard_call_sign_carries_its_reply(self):
        self.assertTrue(ft8plugin._answerable(ft8plugin.FT8, heard("CQ Q1FT BE14")))
        self.assertTrue(ft8plugin._answerable(ft8plugin.FT4, heard("CQ Q1FT BE14")))
        for mode, message in ((ft8plugin.FT8, heard("Q9ST Q1FT BE14")), (ft8plugin.WSPR, heard("CQ Q1FT BE14")),
                              (ft8plugin.FT8, ft8_message.Message("CQ <...>", ft8_message.STANDARD, "CQ", "<...>"))):
            with self.subTest(message=message.text):
                self.assertFalse(ft8plugin._answerable(mode, message))

    def test_refused_by_the_function_first(self):
        on = ft8send.Settings(on=True)
        outside = "its signal lies outside the licence's bands"
        for station, settings, dial_hz, t0, why in (
                (STATION, ft8send.SETTINGS, DIAL_HZ, EVEN_T0, "the function is off"),
                (transmit.STATION, on, DIAL_HZ, EVEN_T0, "no call sign"),
                (transmit.Station("Q9ST/P", ("20 m",), locator="AN15"), on, DIAL_HZ, EVEN_T0,
                 "the call sign is not a standard one"),
                (transmit.Station("Q9ST", ("20 m",)), on, DIAL_HZ, EVEN_T0, "no locator"),
                (transmit.Station("Q9ST", ("20 m",), locator="an15"), on, DIAL_HZ, EVEN_T0, "the locator is not one"),
                (STATION, on, DIAL_HZ, ODD_T0, "nothing to send in this slot"),
                (STATION, on, 7_074_000, EVEN_T0, outside),
                (STATION, on, 14_348_500, EVEN_T0, outside)):        # its 50 Hz past the band's top
            with self.subTest(why=why, dial_hz=dial_hz):
                self.assertEqual(ft8send.send(1, dial_hz, PLAN, self.qso, t0, t0, station, settings), why)
        later = EVEN_T0 + ft8send.STOP_AFTER_S + 30
        self.assertEqual(ft8send.send(1, DIAL_HZ, PLAN, self.qso, later, later, STATION, on), "stopped by Stop after")
        # FT4's: its 83 Hz past the band's top, 14.350 MHz, where FT8's 50 would fit 10 Hz below it, and an audio
        # frequency that only FT8's fits.
        ft4 = ft8send.Qso()
        ft4.reply(heard("CQ Q1FT BE14"), -9.0, FT4_ODD_T0, FT4_ODD_T0, ft8send.FT4)
        near_top_hz = 14_350_000 - 60 - 1_500
        self.assertTrue(ft8send.licensed(STATION, near_top_hz + 1_500, near_top_hz + 1_500 + ft8send.WIDTH_HZ, PLAN))
        self.assertEqual(ft8send.send(1, near_top_hz, PLAN, ft4, EVEN_T0 + 15, EVEN_T0 + 15, STATION, on), outside)
        high = ft8send.Settings(on=True, audio_hz=2_940.0)
        self.assertEqual(ft8send.send(1, 14_140_000, PLAN, ft4, EVEN_T0 + 15, EVEN_T0 + 15, STATION, high),
                         "the audio frequency is above 2917 Hz in FT4")
        self.assertEqual(transmit._refused, {})

    def test_then_by_the_seam(self):
        sent, entries = [], []
        sender = voice.Voice(sent.append, entries.append, ft8.RATE_HZ * 8)
        with mock.patch.object(ft8send, "audio", wraps=ft8send.audio) as made, \
                self.assertLogs(transmit.log, "WARNING") as logged:
            refusal = ft8send.send(2, DIAL_HZ, PLAN, self.qso, EVEN_T0, EVEN_T0, STATION, ft8send.Settings(on=True),
                                   sender=sender, device="roamer")
        self.assertEqual(refusal, transmit.REFUSED)
        made.assert_called_once()
        self.assertEqual((sent, entries, sender.transmitting, self.qso.next), ([], [], None, 1))
        self.assertEqual([transmit.refused("ft8", 2), transmit.refused("ft8", 1)], [1, 0])
        self.assertEqual(logged.output, ["WARNING:radiolack.transmit:plugin ft8: FT8 and FT4's QSO sent 1 frames to "
                                         "transmit; Radiolack does not transmit"])
        # FT4's message too: its audio made, then refused at the seam.
        ft4 = ft8send.Qso(ft8send.Settings(mode=ft8send.FT4))
        ft4.call_cq(EVEN_T0)
        with mock.patch.object(ft8send, "audio", wraps=ft8send.audio) as made, \
                self.assertLogs(transmit.log, "WARNING") as logged:
            self.assertEqual(ft8send.send(3, 14_140_000, PLAN, ft4, EVEN_T0, EVEN_T0, STATION,
                                          ft8send.Settings(on=True, mode=ft8send.FT4), sender=sender), transmit.REFUSED)
        self.assertEqual(made.call_args.args[2], ft8send.FT4)
        self.assertNotIn("Q9ST", "".join(logged.output))
        self.assertNotIn("AN15", "".join(logged.output))
        self.assertEqual((sent, entries, ft4.next), ([], [], 1))
        # Neither the call sign nor the locator is logged.
        self.assertNotIn("Q9ST", logged.output[0])
        self.assertNotIn("AN15", logged.output[0])

    def test_the_voice_comes_only_past_the_seam(self):
        tree = ast.parse(Path(ft8send.__file__).read_text(encoding="utf-8"))
        (function,) = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "send"]
        self.assertEqual([ast.unparse(statement) for statement in function.body[-5:-3]], [
            "refusal = transmit.request(ID, PLUGIN_ID, radio, sound.tobytes())",
            "if refusal or sender is None:\n    return refusal"])
        calls = [ast.unparse(node.func) for node in ast.walk(function) if isinstance(node, ast.Call)]
        self.assertEqual(calls.count("sender.image"), 1)
        self.assertEqual(calls.index("transmit.request") < calls.index("sender.image"), True)


DEVICE_HZ = 96_000.0
OFFSET_HZ = 10_000.0
START_S = 1_797_160_000.0


class Clock:
    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class ThroughTheModulatorTest(unittest.TestCase):
    """A message through the voice's push to talk, USB modulator and log
    (outputs-and-transmit.md, Part 3), driven on the tests' clock into a
    list, read back through demod's USB and the plugin's decoder; never
    through the seam nor a device."""

    def test_usb_at_the_dial_reads_back_and_logs_ft8_without_identification(self):
        clock, wall, sent, logged = Clock(100.0), Clock(START_S), [], []
        sender = voice.Voice(sent.append, logged.append, DEVICE_HZ, OFFSET_HZ, clock=clock, wall=wall,
                             identification=voice.Identification(automatic="cw"))
        sound = ft8send.LEVEL * ft8send.audio(ft8send.tones("CQ", "Q9ST", "AN15"), 1_500.0)
        where = voice.Planned(DIAL_HZ, "USB", 0, None)
        self.assertIsNone(sender.image("roamer", False, STATION, where, PLAN, sound, function="ft8"))
        while sender.transmitting is not None:
            clock.now += 0.5
            sender.tick()
        samples = np.concatenate([*sent, np.zeros(round(DEVICE_HZ / 2), np.complex64)])
        self.assertLessEqual(np.max(np.abs(samples)), 1.0 + 1e-6)
        settings = demod.DemodSettings(DIAL_HZ, "USB", 2_800.0, squelch_db=-160.0, squelch_auto=False)
        demodulator = demod.Demodulator()
        audio = np.concatenate([demodulator.process(samples[start:start + 9_600], DIAL_HZ - OFFSET_HZ, DEVICE_HZ,
                                                    settings, None, True, None)[1]
                                for start in range(0, len(samples), 9_600)]).astype(np.float64) / 32768
        slot = np.zeros(ft8.audio_samples())
        start = round((ft8.SEARCH_S - 0.2) * ft8.RATE_HZ)
        slot[start:start + len(audio)] = audio[:len(slot) - start]
        (found,) = ft8.Decoder().decode(slot.astype(np.float32))
        self.assertEqual(found.message.text, "CQ Q9ST AN15")
        self.assertAlmostEqual(found.frequency_hz, 1_500.0, delta=ft8.BIN_HZ)
        # A message carries its call sign: no CW identification after it, whatever Identification says.
        (entry,) = logged
        self.assertEqual((entry.function, entry.frequency_hz, entry.mode, entry.ended), ("ft8", DIAL_HZ, "USB", "sent"))
        self.assertAlmostEqual(entry.duration_s, len(sound) / ft8.RATE_HZ, delta=0.5)

    def test_ft4_s_message_through_usb_reads_back_and_logs_ft4(self):
        clock, wall, sent, logged = Clock(100.0), Clock(START_S), [], []
        sender = voice.Voice(sent.append, logged.append, DEVICE_HZ, OFFSET_HZ, clock=clock, wall=wall,
                             identification=voice.Identification(automatic="cw"))
        dial_hz = 14_140_000
        sound = ft8send.LEVEL * ft8send.audio(ft8send.tones("CQ", "Q9ST", "AN15", mode=ft8send.FT4), 1_500.0,
                                              ft8send.FT4)
        where = voice.Planned(dial_hz, "USB", 0, None)
        self.assertIsNone(sender.image("roamer", False, STATION, where, PLAN, sound, function="ft4"))
        while sender.transmitting is not None:
            clock.now += 0.5
            sender.tick()
        samples = np.concatenate([*sent, np.zeros(round(DEVICE_HZ / 2), np.complex64)])
        settings = demod.DemodSettings(dial_hz, "USB", 2_800.0, squelch_db=-160.0, squelch_auto=False)
        demodulator = demod.Demodulator()
        audio = np.concatenate([demodulator.process(samples[start:start + 9_600], dial_hz - OFFSET_HZ, DEVICE_HZ,
                                                    settings, None, True, None)[1]
                                for start in range(0, len(samples), 9_600)]).astype(np.float64) / 32768
        slot = np.zeros(ft4.audio_samples())
        start = round((ft4.SEARCH_S - 0.2) * ft8.RATE_HZ)
        slot[start:start + len(audio)] = audio[:len(slot) - start]
        (found,) = ft4.Decoder().decode(slot.astype(np.float32))
        self.assertEqual(found.message.text, "CQ Q9ST AN15")
        self.assertAlmostEqual(found.frequency_hz, 1_500.0, delta=ft4.TONE_HZ / 2)
        (entry,) = logged
        self.assertEqual((entry.function, entry.frequency_hz, entry.mode, entry.ended), ("ft4", dial_hz, "USB", "sent"))
        self.assertAlmostEqual(entry.duration_s, len(sound) / ft8.RATE_HZ, delta=0.5)


if __name__ == "__main__":
    unittest.main()
