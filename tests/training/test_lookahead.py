import math
import unittest

from qqfc.training.lookahead import Road


def encode(angle):
    points = []
    for i, d in enumerate((0, 50, 120)):
        points.append(
            dict(
                PointID=i,
                Children=[i + 1] if i < 2 else [],
                Position=dict(x=12 + d * math.sin(angle), y=0, z=8 + d * math.cos(angle)),
                Direction=dict(x=math.sin(angle), z=math.cos(angle)),
                LocatedCheckPointID=1,
            )
        )
    frame = dict(
        x=12 + math.cos(angle),
        z=8 - math.sin(angle),
        y=0,
        rot_y_deg=math.degrees(angle),
        checkpoint=1,
    )
    return Road(dict(TrackPointDataList=points)), frame


class RoadTests(unittest.TestCase):
    def test_ego_coordinates_and_interpolation(self):
        for angle in (0, math.pi / 2):
            road, frame = encode(angle)
            values, fork, short, match = road.encode(frame)
            self.assertFalse(fork or short)
            self.assertTrue(match)
            for actual, expected in zip(
                values, (1, 0, 1, -1 / 25, 1, -1 / 60, 1, -1 / 120, 1), strict=True
            ):
                self.assertAlmostEqual(actual, expected)

    def test_ambiguous_route_and_end(self):
        road, frame = encode(0)
        road.points[0]["Children"] = [0, 1]
        _, fork, short, _ = road.encode(frame)
        self.assertTrue(fork and short)
        self.assertTrue(road.encode(dict(frame, z=128))[2])
