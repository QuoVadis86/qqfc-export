import unittest
from unittest.mock import patch

from qqfc.observation.touch import TouchStream, device, display


class TouchTests(unittest.TestCase):
    def setUp(self):
        self.stream = TouchStream(2, 32767, 32767, 3840, 2160)

    def packet(self, us, *changes):
        for code, value in changes:
            self.assertEqual(self.stream.feed(f"[ 123.{us:06d}] 0003 {code:04x} {value:08x}"), [])
        return self.stream.feed(f"[ 123.{us:06d}] 0000 0000 00000000")

    def test_two_fingers_swipe_and_short_press(self):
        start = self.packet(
            1000, (57, 9), (53, 0), (54, 32767), (47, 1), (57, 2), (53, 32767), (54, 0)
        )
        self.assertEqual(
            start, [(123001000, 0, "down", 0, 9, 0, 2159), (123001000, 0, "down", 1, 2, 3839, 0)]
        )
        self.assertEqual(self.packet(2000, (53, 0)), [(123002000, 1, "move", 1, 2, 0, 0)])
        self.assertEqual(self.packet(21000, (57, 0xFFFFFFFF)), [(123021000, 20, "up", 1, 2, 0, 0)])
        self.assertEqual(self.packet(24000), [])
        self.assertEqual(
            self.packet(44000, (47, 0), (57, 0xFFFFFFFF))[0][2:], ("up", 0, 9, 0, 2159)
        )

    def test_ignore_non_touch_and_abort_on_loss(self):
        self.assertEqual(self.stream.feed("[ 100.111222] 0001 001e 00000001"), [])
        self.assertEqual(self.packet(3000), [])
        with self.assertRaises(ValueError):
            self.stream.feed("[ 123.100000] 0000 0003 00000000")

    def test_device_and_foreground(self):
        info = 'add device 1: /dev/input/event2\n name: "Keyboard"\n'
        with self.assertRaises(ValueError):
            device(info)
        info += 'add device 2: /dev/input/event4\n name: "BlueStacks Virtual Touch"\n'
        for k, v in (
            ("SLOT", 15),
            ("POSITION_X", 32767),
            ("POSITION_Y", 32767),
            ("TRACKING_ID", 65535),
        ):
            info += f"  ABS_MT_{k} : value 0, min 0, max {v}, fuzz 0\n"
        self.assertEqual(device(info), ("/dev/input/event4", 16, 32767, 32767))
        with patch(
            "qqfc.observation.touch.query", return_value="FocusedWindow: other.package/Other"
        ):
            with self.assertRaises(ValueError):
                display(["adb"])
