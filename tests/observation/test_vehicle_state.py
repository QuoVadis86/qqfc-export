import json
import math
import unittest
from dataclasses import replace
from pathlib import Path

from qqfc.observation.vehicle_state import FIELDS, SCHEMA, Reading, Stamp, VehicleState

EXAMPLE = Path(__file__).resolve().parents[2] / "docs/observation/vehicle-state.example.json"


class VehicleStateTests(unittest.TestCase):
    def setUp(self):
        self.state = VehicleState.from_json(EXAMPLE.read_text(encoding="utf8"))

    def test_example_roundtrip_and_separate_effects(self):
        s = self.state
        self.assertEqual(s, VehicleState.from_json(s.to_json()))
        self.assertEqual(json.loads(s.to_json())["schema"], SCHEMA)
        self.assertIs(s.usable("input.SPACE", max_age_ms=1), False)
        self.assertIs(s.usable("car.drifting", max_age_ms=50), True)
        self.assertIsNone(s.usable("car.drift_phase", max_age_ms=50))
        self.assertEqual(s.usable("boost.nitro_count", max_age_ms=20), 0)
        self.assertIs(s.usable("boost.nitro_active", max_age_ms=20), True)
        self.assertIsNone(s.usable("motion.speed_u_s", max_age_ms=20))
        self.assertIsNone(s.usable("button.prop2", max_age_ms=20))

    def test_freshness_is_per_source_at_decision_time(self):
        s = self.state
        self.assertEqual(s.age_ms("track.phase"), 50)
        self.assertEqual(s.age_ms("motion.hud_kmh"), 20)
        self.assertIsNone(s.usable("track.phase", max_age_ms=30))
        self.assertEqual(s.usable("motion.hud_kmh", max_age_ms=30), 285)
        self.assertIsNone(s.usable("motion.hud_kmh", max_age_ms=30, now_ns=s.as_of_ns + 11_000_000))
        self.assertIsNone(s.usable("motion.hud_kmh", max_age_ms=30, min_confidence=0.99))
        self.assertIsNone(s.usable("track.bend", max_age_ms=60, min_confidence=0.1))
        with self.assertRaises(ValueError):
            s.age_ms("motion.hud_kmh", now_ns=s.as_of_ns - 1)

    def test_source_clock_is_not_a_host_timestamp(self):
        sample = Stamp(
            "telemetry", 17, received_ns=10, ready_ns=20, source_clock="device", source_ns=999999
        )
        s = VehicleState(
            "run", "live", 1, 30, {"vehicle": sample}, {"motion.speed_u_s": Reading(42, "vehicle")}
        )
        self.assertIsNone(s.age_ms("motion.speed_u_s"))
        self.assertIsNone(s.usable("motion.speed_u_s", max_age_ms=100))
        with self.assertRaises(ValueError):
            replace(sample, source_clock=None)
        with self.assertRaises(ValueError):
            replace(sample, observed_ns=11)
        with self.assertRaises(ValueError):
            replace(s, as_of_ns=19)

    def test_replay_is_offline_only(self):
        stamp = Stamp("replay", 0, 10)
        state = VehicleState(
            "rep", "offline", 0, 10, {"rep": stamp}, {"car.airborne": Reading(False, "rep")}
        )
        self.assertEqual(state, VehicleState.from_dict(state.to_dict()))
        with self.assertRaises(ValueError):
            replace(
                state, mode="live", sources={"rep": replace(stamp, received_ns=10, ready_ns=10)}
            )
        with self.assertRaises(ValueError):
            replace(state, mode="simulation")
        with self.assertRaises(ValueError):
            replace(state, mode="live", sources={"rep": Stamp("vision", 0, 10)})

    def test_reject_bad_types_domains_and_unknown_fields(self):
        for k, v in [
            ("pose.x_u", math.inf),
            ("pose.yaw_deg", 360),
            ("motion.slip_deg", 180),
            ("boost.charge_ratio", 1.1),
            ("boost.mini_ready", 0),
            ("track.phase", "turn"),
            ("track.lap", True),
            ("motion.speed_u_s", -1),
            ("track.progress_pct", 101),
            ("motion.hud_kmh", math.nan),
            ("boost.nitro_count", 0.5),
            ("typo", 1),
        ]:
            with self.subTest(k=k), self.assertRaises(ValueError):
                replace(self.state, fields={k: Reading(v, "hud")})
        for r in [Reading(1, "missing"), Reading(1, "keyboard")]:
            with self.assertRaises(ValueError):
                replace(self.state, fields={"pose.x_u": r})
        for value, status, confidence in [
            (None, "observed", None),
            (0, "unknown", None),
            (None, "invalid", 0.5),
            (5, "estimated", -1),
        ]:
            with self.assertRaises(ValueError):
                Reading(value, "hud", status, confidence)

    def test_strict_document_and_immutable_copy(self):
        for patch in ({"schema": "wrong"}, {"fields": []}, {"extra": 1}, {"sources": {"a": {}}}):
            with self.assertRaises(ValueError):
                VehicleState.from_dict({**self.state.to_dict(), **patch})
        original = dict(self.state.fields)
        s = replace(self.state, fields=original)
        original.clear()
        self.assertTrue(s.fields)
        with self.assertRaises(TypeError):
            s.fields["car.drifting"] = Reading(False, "road")

    def test_repeated_samples_and_session_boundaries(self):
        s = self.state
        later = replace(s, seq=s.seq + 1, as_of_ns=s.as_of_ns + 10_000_000)
        later.check_after(s)
        self.assertEqual(later.age_ms("motion.hud_kmh"), 30)
        changed = replace(s.sources["hud"], observed_ns=5981000000)
        for patch in (
            {"run_id": "other"},
            {"map_id": 2},
            {"config_id": "new"},
            {"seq": s.seq},
            {"sources": {**s.sources, "hud": changed}},
            {"fields": {**s.fields, "motion.hud_kmh": Reading(112, "hud")}},
        ):
            with self.assertRaises(ValueError):
                replace(later, **patch).check_after(s)

    def test_hold_duration_requires_pressed_key(self):
        self.assertIn("input.Q_held_ms", FIELDS)
        for r in (Reading(False, "keyboard"), Reading(True, "hud")):
            with self.assertRaises(ValueError):
                replace(self.state, fields={**self.state.fields, "input.D": r})
