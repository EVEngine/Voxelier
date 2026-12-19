"""Procedure expansion, fracture conservation and bounded retry policy."""

import itertools
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import effects
import dynamics

cells = list(itertools.product(range(6), range(4), range(7), [1]))
model = dict(size=[6, 4, 7], xyz=bytes(itertools.chain.from_iterable(cells)))
scene = SimpleNamespace(
    models={"hut": {}}, nodes={"old": dict(asset="hut", at=[20, 30, 4], turns=1)}
)


def expand(*items, seed=10):
    return effects.expand(scene, dict(seed=seed, effects=list(items)), lambda *_: model)


class Cases(TestCase):
    def test_split(self):
        specs, assets, removed = expand(
            dict(kind="collapse", id="r", target="old", chunk=4)
        )
        self.assertEqual(removed, ["old"])
        self.assertEqual(len(specs), 4)
        recovered = []
        for spec in specs:
            a, b, h = spec["at"]
            for x, y, z, c in struct.iter_unpack("4B", assets[spec["asset"]]["xyz"]):
                recovered.append((a + x, b + y, h + z, c))
        self.assertCountEqual(
            recovered, [(19 - y, 30 + x, 4 + z, c) for x, y, z, c in cells]
        )

    def test_repeat(self):
        for kind in ("cargo", "logs", "rubble"):
            effect = dict(id="x", kind=kind, asset="hut", count=5, at=[20, 20, 20])
            self.assertEqual(expand(effect), expand(effect))
            self.assertNotEqual(expand(effect), expand(effect, seed=4))
            self.assertRaises(ValueError, expand, effect, effect)
            self.assertRaises(ValueError, expand, dict(effect, count=65))

    def test_retry(self):
        batch = dict(seed=4, attempts=2, effects=[])
        with patch.object(
            dynamics, "solve", side_effect=[dynamics.Unsettled("blocked"), ({}, {}, [])]
        ) as solve:
            report, _, _ = dynamics.simulate(None, None, batch)
            self.assertEqual(solve.call_args.args[2]["seed"], 5)
            self.assertEqual(report["retries"], ["blocked"])
        with patch.object(
            dynamics, "solve", side_effect=ValueError("bad input")
        ) as solve:
            self.assertRaises(ValueError, dynamics.simulate, None, None, batch)
            self.assertEqual(solve.call_count, 1)


if __name__ == "__main__":
    main()
