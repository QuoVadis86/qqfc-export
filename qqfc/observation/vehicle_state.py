"""Source-independent, partial vehicle observations. See docs/observation/vehicle-state.md."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from types import MappingProxyType
from typing import Mapping

SCHEMA = "qqfc.vehicle_state.v1"
HOST_KEYS = ("A", "D", "S", "SPACE", "E", "Q")
SOURCES = {
    "live": {"vision", "telemetry", "input"},
    "simulation": {"simulation", "vision", "input"},
    "offline": {"replay", "vision", "telemetry", "input", "simulation"},
}

# u = game distance unit. Each vector component has its own validity.
FIELDS = {
    **{f"pose.{a}_u": "number" for a in "xyz"},
    **{f"motion.v{a}_u_s": "number" for a in "xyz"},
    "pose.yaw_deg": "bearing",
    "motion.course_deg": "bearing",
    "motion.slip_deg": "angle",
    "motion.yaw_rate_deg_s": "number",
    "motion.speed_u_s": "nonnegative",
    "motion.hud_kmh": "nonnegative",
    "motion.lateral_u_s": "number",
    "motion.accel_u_s2": "number",
    "track.lap": "count",
    "track.checkpoint": "count",
    "track.point_id": "count",
    "track.curve_id": "count",
    "track.progress_pct": "percent",
    "track.offset_right_u": "number",
    "track.heading_error_deg": "angle",
    "track.bend_distance_u": "nonnegative",
    "track.fork": "bool",
    "track.bend": ("left", "right", "straight"),
    "track.phase": ("approach", "entry", "apex", "exit", "straight"),
    "track.lateral": ("left", "center", "right"),
    "car.drifting": "bool",
    "car.drift_phase": ("none", "normal", "sideways", "sliding"),
    "car.airborne": "bool",
    "car.wall_collision": "bool",
    "car.car_collision": "bool",
    "car.reset_count": "count",
    "boost.charge_ratio": "ratio",
    "boost.nitro_count": "count",
    "boost.slot1_ready": "bool",
    "boost.slot2_ready": "bool",
    "boost.nitro_active": "bool",
    "boost.nitro_remaining_ms": "nonnegative",
    "boost.mini_ready": "bool",
    "boost.mini_active": "bool",
    "boost.mini_remaining_ms": "nonnegative",
    "skill.marker_id": "count",
    "race.phase": ("countdown", "racing", "paused", "finished", "outside"),
    "race.focused": "bool",
    "race.localized": "bool",
    **{f"input.{key}": "bool" for key in HOST_KEYS},
    **{f"input.{key}_held_ms": "nonnegative" for key in HOST_KEYS},
    **{
        f"button.{key}": "bool"
        for key in (
            "left",
            "right",
            "drift",
            "side_drift",
            "brake",
            "mini",
            "prop1",
            "prop2",
            "reset",
        )
    },
}


def _uint(value):
    return type(value) is int and value >= 0


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _valid(kind, value):
    if isinstance(kind, tuple):
        return value in kind
    if kind == "bool":
        return type(value) is bool
    if kind == "count":
        return _uint(value)
    if type(value) not in (int, float) or (type(value) is float and not math.isfinite(value)):
        return False
    return {
        "number": True,
        "nonnegative": value >= 0,
        "ratio": 0 <= value <= 1,
        "percent": 0 <= value <= 100,
        "bearing": 0 <= value < 360,
        "angle": -180 <= value < 180,
    }[kind]


@dataclass(frozen=True)
class Stamp:
    """One source update. Only observed/received/ready share the snapshot clock."""

    kind: str
    seq: int
    observed_ns: int | None = None
    received_ns: int | None = None
    ready_ns: int | None = None
    source_clock: str | None = None
    source_ns: int | None = None

    def __post_init__(self):
        if not _uint(self.seq) or not _text(self.kind):
            raise ValueError("Invalid stream or sequence")
        if (self.source_clock is None) != (self.source_ns is None):
            raise ValueError("Source timestamp needs a clock")
        if self.source_ns is not None and (
            not _uint(self.source_ns) or not _text(self.source_clock)
        ):
            raise ValueError("Invalid source clock")
        if (self.received_ns is None) != (self.ready_ns is None):
            raise ValueError("Supply both receive and ready times")
        times = [v for v in (self.observed_ns, self.received_ns, self.ready_ns) if v is not None]
        if not all(map(_uint, times)) or times != sorted(times):
            raise ValueError("Invalid observation timeline")


@dataclass(frozen=True)
class Reading:
    value: bool | int | float | str | None
    source: str
    status: str = "observed"
    confidence: float | None = None

    def __post_init__(self):
        if not _text(self.source) or self.status not in (
            "observed",
            "estimated",
            "unknown",
            "invalid",
        ):
            raise ValueError("Invalid source or status")
        missing = self.status in ("unknown", "invalid")
        if missing != (self.value is None) or (missing and self.confidence is not None):
            raise ValueError("Only unknown/invalid readings have null values and no confidence")
        if self.confidence is not None and not _valid("ratio", self.confidence):
            raise ValueError("Confidence must be in [0,1]")


@dataclass(frozen=True)
class VehicleState:
    run_id: str
    mode: str
    seq: int
    as_of_ns: int
    sources: Mapping[str, Stamp]
    fields: Mapping[str, Reading]
    map_id: int | None = None
    vehicle_id: int | None = None
    config_id: str | None = None

    def __post_init__(self):
        if not _text(self.run_id) or not _text(self.mode) or self.mode not in SOURCES:
            raise ValueError("Invalid run or mode")
        if not _uint(self.seq) or not _uint(self.as_of_ns):
            raise ValueError("Invalid snapshot sequence or time")
        if any(v is not None and not _uint(v) for v in (self.map_id, self.vehicle_id)):
            raise ValueError("Invalid map or vehicle ID")
        if self.config_id is not None and not _text(self.config_id):
            raise ValueError("Invalid config ID")
        for attr in ("sources", "fields"):
            table = getattr(self, attr)
            if not isinstance(table, Mapping):
                raise ValueError(f"Expected object for {attr}")
            object.__setattr__(self, attr, MappingProxyType(dict(table)))
        for name, stamp in self.sources.items():
            if (
                not _text(name)
                or not isinstance(stamp, Stamp)
                or stamp.kind not in SOURCES[self.mode]
            ):
                raise ValueError(f"Invalid source in {self.mode}: {name}")
            if self.mode == "live" and stamp.ready_ns is None:
                raise ValueError("Live sources require host receive and ready times")
            for t in (stamp.ready_ns, stamp.observed_ns):
                if t is not None and t > self.as_of_ns:
                    raise ValueError(f"Future source: {name}")
        for key, reading in self.fields.items():
            if (
                key not in FIELDS
                or not isinstance(reading, Reading)
                or reading.source not in self.sources
            ):
                raise ValueError(f"Unknown field or source: {key}")
            if key.startswith("input.") != (self.sources[reading.source].kind == "input"):
                raise ValueError("Host keys and game observations must be separate")
            if reading.value is not None and not _valid(FIELDS[key], reading.value):
                raise ValueError(f"Invalid value for {key}")
        for key in HOST_KEYS:
            held = self.fields.get(f"input.{key}_held_ms")
            if held is not None and held.value is not None:
                pressed = self.fields.get(f"input.{key}")
                if not pressed or pressed.value is not True or pressed.source != held.source:
                    raise ValueError(f"Hold time requires a matching pressed key: {key}")

    def age_ms(self, key: str, *, now_ns: int | None = None) -> float | None:
        """Age at decision time, defaulting to snapshot time."""
        now = self.as_of_ns if now_ns is None else now_ns
        if not _uint(now) or now < self.as_of_ns:
            raise ValueError("Decision predates snapshot")
        reading = self.fields.get(key)
        if reading is None:
            return None
        t = self.sources[reading.source].observed_ns
        return None if t is None else (now - t) / 1_000_000

    def usable(
        self,
        key: str,
        *,
        max_age_ms: float,
        min_confidence: float | None = None,
        now_ns: int | None = None,
    ):
        """Return a current value or None. False and 0 are meaningful readings."""
        if key not in FIELDS:
            raise KeyError(key)
        if not _valid("nonnegative", max_age_ms) or (
            min_confidence is not None and not _valid("ratio", min_confidence)
        ):
            raise ValueError("Invalid freshness or confidence limit")
        age = self.age_ms(key, now_ns=now_ns)
        if age is None or age > max_age_ms:
            return None
        r = self.fields[key]
        if min_confidence is not None and (r.confidence is None or r.confidence < min_confidence):
            return None
        return r.value

    def check_after(self, previous: VehicleState) -> None:
        """Reject mixed races, time reversal and refreshed timestamps on repeated samples."""
        for attr in ("mode", "run_id", "map_id", "vehicle_id", "config_id"):
            if getattr(self, attr) != getattr(previous, attr):
                raise ValueError(f"Different session: {attr}")
        if self.seq <= previous.seq or self.as_of_ns < previous.as_of_ns:
            raise ValueError("Out-of-order snapshot")
        for name in self.sources.keys() & previous.sources.keys():
            old, new = previous.sources[name], self.sources[name]
            if old.kind != new.kind or new.seq < old.seq or (old.seq == new.seq and old != new):
                raise ValueError(f"Invalid update: {name}")
            if old.seq == new.seq:
                for key, r in self.fields.items():
                    prior = previous.fields.get(key)
                    if r.source == name and prior and prior.source == name and prior != r:
                        raise ValueError(f"Changed reading without a new sample: {key}")
            if (
                old.observed_ns is not None
                and new.observed_ns is not None
                and new.observed_ns < old.observed_ns
            ):
                raise ValueError(f"Observation time reversed: {name}")

    def to_dict(self) -> dict:
        return dict(
            schema=SCHEMA,
            run_id=self.run_id,
            mode=self.mode,
            seq=self.seq,
            as_of_ns=self.as_of_ns,
            map_id=self.map_id,
            vehicle_id=self.vehicle_id,
            config_id=self.config_id,
            sources={k: asdict(v) for k, v in self.sources.items()},
            fields={k: asdict(v) for k, v in self.fields.items()},
        )

    @classmethod
    def from_dict(cls, doc: dict) -> VehicleState:
        if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
            raise ValueError("Unsupported vehicle state schema")
        data = doc.copy()
        del data["schema"]
        try:
            for key, record in (("sources", Stamp), ("fields", Reading)):
                if not isinstance(data[key], dict):
                    raise ValueError(f"Expected object for {key}")
                data[key] = {k: record(**v) for k, v in data[key].items()}
            return cls(**data)
        except (KeyError, TypeError) as exc:
            raise ValueError("Malformed vehicle state") from exc

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, allow_nan=False)

    @classmethod
    def from_json(cls, payload: str) -> VehicleState:
        return cls.from_dict(json.loads(payload))
