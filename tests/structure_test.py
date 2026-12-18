"""Bearing redistribution, point selection and invalid inputs without a GPU."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from structure import analyze


def member(role, cells, weight=1, capacity=100):
    return dict(role=role, cells=cells, weight=weight, capacity=capacity)


class BearingTest(unittest.TestCase):
    def test_redundancy(self):
        parts = {str(x): member("column", [(x, 0, 0)], capacity=5) for x in range(3)}
        parts["beam"] = member("beam", [(x, 0, 1) for x in range(3)], 8)
        parts["wall"] = member("wall", [(5, 0, 0)])
        graph = analyze(parts, {}, (1, 0, 0), 0)
        self.assertEqual(graph["beam"]["reason"], "retained")
        self.assertEqual(graph["0"]["load"], 5)
        parts["beam"]["weight"] = 9
        graph = analyze(parts, {}, (1, 0, 0), 0)
        self.assertEqual(graph["0"]["reason"], "overload")
        self.assertEqual(graph["beam"]["wave"], 2)
        self.assertEqual(graph["beam"]["lost"], ["0", "1", "2"])
        self.assertEqual(graph["wall"]["reason"], "retained")
        with self.assertRaisesRegex(ValueError, "misses"):
            analyze(parts, {}, (4, 0, 0), 0)

    def test_foundation(self):
        parts = {"a": member("wall", [(0, 0, 1)])}
        with self.assertRaisesRegex(ValueError, "unstable"):
            analyze(parts, {}, (0, 0, 1), 0)
        self.assertEqual(analyze(parts, {(0, 0): 1}, (0, 0, 1), 0)["a"]["ground"], 1)
        parts["a"]["cells"].append((0, 0, 3))
        parts["b"] = member("beam", [(0, 0, 2)])
        with self.assertRaisesRegex(ValueError, "cyclic"):
            analyze(parts, {}, (0, 0, 1), 0)


if __name__ == "__main__":
    unittest.main()
