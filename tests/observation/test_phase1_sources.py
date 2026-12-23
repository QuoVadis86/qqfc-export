import importlib.util
import unittest

from qqfc.observation import hud_speed, replay_state
from qqfc.observation.vehicle_state import VehicleState


def row(seq, yaw=0):
    return dict(
        player=1,
        after_score=0,
        time_ms=100 * seq,
        seq=seq,
        x=0,
        y=0,
        z=seq,
        vx=0,
        vy=0,
        vz=10,
        rot_y_deg=yaw,
        speed=10,
        key_drift="0",
        state_drifting="1",
        state_n2o="1",
        key_prop1="0",
        dazzle_skill=0,
    )


class ReplayStateTests(unittest.TestCase):
    def test_replay_keeps_inputs_and_effects_independent(self):
        (s,) = replay_state.snapshots([row(1)], "r", 206)
        self.assertEqual(s.mode, "offline")
        self.assertEqual(s, VehicleState.from_json(s.to_json()))
        self.assertIs(s.fields["button.drift"].value, False)
        self.assertIs(s.fields["car.drifting"].value, True)
        self.assertIs(s.fields["boost.nitro_active"].value, True)
        for key in [
            "input.Q",
            "boost.nitro_count",
            "boost.mini_ready",
            "track.point_id",
            "motion.hud_kmh",
            "car.drift_phase",
            "button.prop2",
        ]:
            self.assertNotIn(key, s.fields)

    def test_yaw_wrap_and_no_differences_across_gaps(self):
        a, b, c = replay_state.snapshots([row(1, 359), row(2, 1), row(4, 16)], "s", 206)
        b.check_after(a)
        c.check_after(b)
        self.assertEqual(b.fields["motion.yaw_rate_deg_s"].value, 20)
        self.assertEqual(b.fields["motion.slip_deg"].value, -1)
        self.assertEqual(b.fields["motion.course_deg"].status, "estimated")
        self.assertNotIn("motion.yaw_rate_deg_s", a.fields)
        self.assertNotIn("motion.accel_u_s2", c.fields)

    def test_stationary_and_invalid_flags(self):
        fields = replay_state.project(dict(row(1), speed=0, vz=0))
        self.assertNotIn("motion.course_deg", fields)
        self.assertNotIn("motion.slip_deg", fields)
        with self.assertRaises(ValueError):
            replay_state.project(dict(row(1), key_drift="unknown"))


class HudTests(unittest.TestCase):
    def test_uncalibrated_time_is_not_usable(self):
        for v in (None, 0, 103.8):
            s = hud_speed.speed_state(
                v, run_id="test", seq=1, source_ns=100, received_ns=80, ready_ns=120
            )
            self.assertEqual(s.mode, "live")
            reading = s.fields["motion.hud_kmh"]
            self.assertEqual(reading.status, "estimated" if v is not None else "unknown")
            self.assertEqual(reading.value, v)
            self.assertIsNone(s.usable("motion.hud_kmh", max_age_ms=100))
            self.assertNotIn("motion.speed_u_s", s.fields)

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "requires capture dependencies")
    def test_wrong_layout_and_blank_frames(self):
        import numpy as np

        for shape in [(720, 1280, 3), (758, 1314, 4), (758, 1314, 3)]:
            for level in (0, 255):
                self.assertIsNone(hud_speed.read_speed(np.full(shape, level, np.uint8)))

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "requires capture dependencies")
    def test_synthetic_decimal_and_missing_unit(self):
        import numpy as np

        large, small, cols = hud_speed._profiles()
        canvas = np.zeros((758, 1314, 4), np.uint8)
        roi = canvas[604:656, 492:648, :3]
        for x, d in [(25, 2), (42, 0), (59, 3)]:
            y = np.arange(10, 40)[:, None]
            pixels = large[d].repeat(3, 0).repeat(2, 1)
            roi[y, cols[:, x : x + 16]] = (140 + pixels * 100)[:, :, None]
        roi[20:40, 82:94] = (140 + small[6].repeat(2, 0).repeat(2, 1) * 100)[:, :, None]
        roi[34:38, 77:80] = 255
        self.assertIsNone(hud_speed.read_speed(canvas))
        roi[25:40, 98:146] = 255
        self.assertEqual(hud_speed.read_speed(canvas), 203.6)
