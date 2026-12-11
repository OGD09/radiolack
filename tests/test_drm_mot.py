"""Tests of DRM's slideshow (drm/mot.py) on the test transmitter's MOT
objects and made-up images (tests/drm_modulator.py), written apart from
the decoder from EN 301 234 and TS 101 499."""

import unittest

from radiolack.drm import mot
from radiolack.drm.packets import data_group
from tests import drm_modulator as modulator

IMAGE = modulator.png_image(32, 24)
OTHER = modulator.png_image(32, 24, seed=1)
JPEG = b"\xff\xd8\xff\xe0" + bytes(200)     # its bytes begin as JPEG's; the decoder reads no further
NOW = 1_800_000_000.0


def groups(transport_id, body, name="a.png", subtype=3, segment_size=100, **header):
    return [data_group(group) for group in modulator.mot_object(
        transport_id, modulator.mot_header(len(body), 2, subtype, name, **header), body, segment_size)]


def update(transport_id, name, trigger):
    return data_group(modulator.mot_group(3, transport_id, 0, True,
                                          modulator.mot_header(0, 5, 0, name, trigger=trigger)))


def feed(show, sent, now=NOW):
    return [show.take(group, now) for group in sent]


class HeaderTest(unittest.TestCase):

    def test_the_core_and_the_parameters_read(self):
        found = mot.header(modulator.mot_header(1234, 2, 1, "News/1.jpg", trigger=NOW + 61, expire=NOW + 3600))
        self.assertEqual(found, mot.Header(1234, 2, 1, b"News/1.jpg", NOW + 61, NOW + 3600, False))
        self.assertEqual(mot.header(modulator.mot_header(0, 5, 0, "x", trigger="now")).trigger, mot.NOW)
        # Each length indicator, PLI 00, 01, 10 and 11 with 15 bits.
        extra = bytes([0x0A]) + bytes([0x4A, 7]) + bytes([0x8A]) + bytes(4) + bytes([0xE6, 0x80, 0x90]) + bytes(144)
        self.assertEqual(mot.header(modulator.mot_header(9, 2, 3, "a", extra=extra)).name, b"a")

    def test_what_is_left_out(self):
        good = modulator.mot_header(10, 2, 3, "a")
        self.assertIsNone(mot.header(good[:-1]))                    # its size disagrees
        self.assertIsNone(mot.header(good[:6]))
        cut = modulator.mot_header(10, 2, 3, "a", extra=bytes([0xD0, 5, 1]))
        self.assertIsNone(mot.header(cut))                          # a parameter cut short
        compressed = modulator.mot_header(10, 2, 3, "a", extra=modulator.mot_parameter(0x11, bytes([1])))
        self.assertTrue(mot.header(compressed).transformed)
        bad = modulator.mot_header(10, 2, 3, "a", extra=modulator.mot_parameter(0x05, bytes([0x80, 0, 0x0E, 0])))
        self.assertIsNone(mot.header(bad).trigger)                  # 24 h, which no time reads


class SlideshowTest(unittest.TestCase):

    def test_an_image_triggered_now_shows_once_whole(self):
        show = mot.Slideshow()
        changed = feed(show, groups(1, IMAGE, trigger="now"))
        self.assertEqual(changed, [False] * (len(changed) - 1) + [True])
        self.assertEqual((show.shown.kind, show.shown.data, show.count), ("png", IMAGE, 1))
        # Repeated as it was, it changes nothing.
        self.assertEqual(feed(show, groups(1, IMAGE, trigger="now")), [False] * len(changed))
        self.assertEqual(feed(show, groups(2, IMAGE, trigger="now")), [False] * len(changed))
        self.assertEqual(show.count, 1)
        feed(show, groups(3, OTHER, name="b.png", trigger="now"))
        self.assertEqual((show.shown.data, show.count), (OTHER, 2))

    def test_the_body_before_its_header_and_segments_out_of_order(self):
        show = mot.Slideshow()
        sent = groups(1, IMAGE, trigger="now", segment_size=60)
        feed(show, sent[:0:-1] + sent[:1])
        self.assertEqual(show.shown.data, IMAGE)

    def test_a_trigger_time_to_come_a_past_one_and_a_header_update(self):
        show = mot.Slideshow()
        feed(show, groups(1, IMAGE, trigger=NOW + 30))
        self.assertIsNone(show.shown)
        self.assertFalse(show.tick(NOW + 29))
        self.assertTrue(show.tick(NOW + 30))
        self.assertEqual(show.shown.data, IMAGE)
        # A time already past holds the image without showing it.
        feed(show, groups(2, OTHER, name="b.png", trigger=NOW - 60), NOW + 40)
        self.assertEqual(show.shown.data, IMAGE)
        # Without a time either, until a header update for it triggers it.
        feed(show, groups(3, JPEG, name="c.jpg", subtype=1), NOW + 50)
        self.assertEqual(show.shown.data, IMAGE)
        self.assertFalse(show.take(update(9, "other.jpg", "now"), NOW + 51))
        self.assertTrue(show.take(update(10, "c.jpg", "now"), NOW + 52))
        # Repeated under its TransportId, it shows nothing again (EN 301 234, 7.1.2).
        self.assertFalse(show.take(update(10, "c.jpg", "now"), NOW + 53))
        self.assertEqual((show.shown.kind, show.count), ("jpeg", 2))

    def test_an_image_goes_at_its_expire_time(self):
        show = mot.Slideshow()
        feed(show, groups(1, IMAGE, trigger="now", expire=NOW + 10))
        self.assertIsNotNone(show.shown)
        self.assertTrue(show.tick(NOW + 10))
        self.assertIsNone(show.shown)

    def test_what_the_slideshow_leaves_out(self):
        for name, sent in {
            "no image": [data_group(group) for group in modulator.mot_object(1, modulator.mot_header(
                len(IMAGE), 0, 0, "a", trigger="now"), IMAGE)],
            "compressed": [data_group(group) for group in modulator.mot_object(1, modulator.mot_header(
                len(IMAGE), 2, 3, "a", trigger="now", extra=modulator.mot_parameter(0x11, bytes([1]))), IMAGE)],
            "a body cut short": groups(1, IMAGE, trigger="now")[:-1],
            "a size that disagrees": [data_group(group) for group in modulator.mot_object(
                1, modulator.mot_header(len(IMAGE) + 1, 2, 3, "a", trigger="now"), IMAGE)],
            "too large": groups(1, b"\x89PNG\r\n\x1a\n" + bytes(mot.MAX_IMAGE), trigger="now", segment_size=8000),
        }.items():
            with self.subTest(name):
                show = mot.Slideshow()
                feed(show, sent)
                self.assertIsNone(show.shown)

    def test_an_image_s_kind_is_its_bytes_and_other_formats_are_refused(self):
        show = mot.Slideshow()
        feed(show, groups(1, JPEG, subtype=3, trigger="now"))      # declared PNG, its bytes JPEG's
        self.assertEqual((show.shown.kind, show.refused), ("jpeg", False))
        for name, body in {"GIF": b"GIF89a" + bytes(30), "SVG": b"<svg xmlns='http://www.w3.org/2000/svg'/>"}.items():
            with self.subTest(name):
                feed(show, groups(2 if name == "GIF" else 3, body, name=name, subtype=1, trigger="now"))
                self.assertTrue(show.refused)
                self.assertEqual(show.shown.kind, "jpeg")           # the slide shown stays
        feed(show, groups(4, IMAGE, name="b.png", trigger="now"))
        self.assertEqual((show.shown.kind, show.refused), ("png", False))

    def test_an_object_that_stops_coming_is_let_go(self):
        show = mot.Slideshow()
        sent = groups(1, IMAGE, trigger="now", segment_size=60)
        feed(show, sent[:-1])
        show.tick(NOW + mot.STALE_S + 1)
        feed(show, sent[-1:], NOW + mot.STALE_S + 2)
        self.assertIsNone(show.shown)
        feed(show, sent, NOW + mot.STALE_S + 3)                     # sent again, whole
        self.assertEqual(show.shown.data, IMAGE)

    def test_a_new_object_leaves_the_one_under_way_out(self):
        show = mot.Slideshow()
        first = groups(1, IMAGE, trigger="now", segment_size=60)
        feed(show, first[:2])
        feed(show, groups(2, OTHER, name="b.png", trigger="now"))
        feed(show, first[2:])
        self.assertEqual((show.shown.data, show.count), (OTHER, 1))

    def test_other_data_groups_are_left_out(self):
        show = mot.Slideshow()
        self.assertFalse(show.take(data_group(modulator.msc_data_group(b"text")), NOW))
        directory = data_group(modulator.mot_group(6, 1, 0, True, bytes(20)))
        self.assertFalse(show.take(directory, NOW))
        self.assertIsNone(show.shown)


if __name__ == "__main__":
    unittest.main()
