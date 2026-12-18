"""Deterministic vertical sweeps and stability on discontinuous voxel columns."""

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from placement import settle


class Gravity(unittest.TestCase):
    def test_floor(self):
        result = settle({(2, 3): 7}, {}, 40)
        self.assertEqual((result["fall"], result["margin"]), (40, 0.5))

    def test_cavity(self):
        # A shelf lies inside the gap. The upper run must hit it first.
        result = settle({(0, 0): 0b10001}, {(0, 0): 1 << 12}, 10)
        self.assertEqual(result["fall"], 1)
        self.assertEqual(settle({(0, 0): 3}, {(0, 0): 1 << 20}, 10)["fall"], 10)

    def test_bridge(self):
        body = {(i, 0): 1 for i in range(5)}
        result = settle(body, {(0, 0): 1, (4, 0): 1}, 8)
        self.assertEqual((result["contacts"], result["fall"]), (2, 7))
        with self.assertRaisesRegex(ValueError, "unstable"):
            settle(body, {(0, 0): 1}, 8)

    def test_mass_and_edge(self):
        with self.assertRaisesRegex(ValueError, "unstable"):
            settle({(0, 0): 1, (1, 0): 1}, {(0, 0): 1}, 10)
        with self.assertRaisesRegex(ValueError, "unstable"):
            settle({(0, 0): 1, (1, 0): 1, (2, 0): 255}, {(0, 0): 1, (1, 0): 1}, 10)

    def test_intersection(self):
        with self.assertRaisesRegex(ValueError, "intersects"):
            settle({(0, 0): 5}, {(0, 0): 1 << 6}, 4)


if __name__ == "__main__":
    unittest.main()
