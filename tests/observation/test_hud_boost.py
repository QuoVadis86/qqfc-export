import importlib.util
import unittest

from qqfc.observation.hud_boost import BOOST_FIELDS, hud_state, read_hud, read_indicators
from qqfc.observation.vehicle_state import VehicleState


@unittest.skipUnless(importlib.util.find_spec("numpy"), "requires capture dependencies")
class BoostTests(unittest.TestCase):
    def setUp(self):
        import numpy as np

        self.icons = np.full((178, 340, 3), 55, np.uint8)
        self.bar = np.full((94, 460, 3), 55, np.uint8)
        self.first = self.icons[15:91, 130:208]
        self.second = self.icons[15:91, 245:323]
        self.flame = self.icons[82:153, 22:82]
        self.fill = self.bar[67:73, 34:429]

    def read(self):
        return read_indicators(self.icons, self.bar)

    def test_nitro_use_and_relight(self):
        def check(count, lit1, lit2):
            values = self.read()
            self.assertEqual(values["boost.nitro_count"], count)
            self.assertIs(values["boost.slot1_ready"], lit1)
            self.assertIs(values["boost.slot2_ready"], lit2)

        for slot in (self.first, self.second):
            slot[:, ::2] = (0, 200, 255)
        check(2, True, True)
        self.first[:, ::2] = 200
        self.second[:] = 55
        check(1, False, False)
        self.first[:, ::2] = (0, 200, 255)
        check(1, True, False)
        self.first[:] = 55
        check(0, False, False)

    def test_uncertain_slot_does_not_count_as_empty(self):
        self.first[:, ::2] = (0, 200, 255)
        self.second[:] = (0, 200, 255)
        values = self.read()
        self.assertIs(values["boost.slot1_ready"], True)
        self.assertIsNone(values["boost.slot2_ready"])
        self.assertIsNone(values["boost.nitro_count"])

    def test_normal_flame_scenery_and_start_prompt(self):
        self.assertIs(self.read()["boost.mini_ready"], False)
        self.flame[:] = (238, 155, 24)
        self.assertIsNone(self.read()["boost.mini_ready"])
        self.flame[35:41, 28:34] = (246, 220, 170)
        self.assertIs(self.read()["boost.mini_ready"], True)
        self.flame[:] = (10, 132, 255)
        self.assertIsNone(self.read()["boost.mini_ready"])

    def test_fill_ignores_single_flash_and_rejects_noise(self):
        blue = (252, 165, 32)
        self.assertEqual(self.read()["boost.charge_ratio"], 0)
        self.fill[:, :198] = blue
        self.fill[:, 300:303] = blue
        self.assertAlmostEqual(self.read()["boost.charge_ratio"], 0.5, delta=0.002)
        self.fill[:] = blue
        self.assertEqual(self.read()["boost.charge_ratio"], 1)
        self.fill[:, ::2] = 55
        self.assertIsNone(self.read()["boost.charge_ratio"])

    def test_invalid_frame_cannot_report_empty_inventory(self):
        import numpy as np

        for shape in ((720, 1280, 3), (758, 1314, 4)):
            self.assertEqual(
                read_hud(np.zeros(shape, np.uint8)), (None, dict.fromkeys(BOOST_FIELDS))
            )
        with self.assertRaises(ValueError):
            read_indicators(self.icons[:-1], self.bar)

    def test_uncalibrated_estimates_cannot_trigger_skills(self):
        self.flame[:] = (0, 132, 255)
        state = hud_state(
            122.4, self.read(), run_id="practice", seq=1, source_ns=90, received_ns=80, ready_ns=100
        )
        self.assertEqual(state, VehicleState.from_json(state.to_json()))
        self.assertEqual(state.fields["boost.mini_ready"].status, "unknown")
        self.assertEqual(state.fields["boost.nitro_count"].status, "estimated")
        self.assertEqual(state.fields["boost.nitro_count"].value, 0)
        self.assertIsNone(state.usable("boost.nitro_count", max_age_ms=100))
        self.assertNotIn("boost.nitro_active", state.fields)
        self.assertNotIn("input.Q", state.fields)
