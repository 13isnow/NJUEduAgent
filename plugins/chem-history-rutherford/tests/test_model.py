"""Unit tests for the deterministic model contract."""

from __future__ import annotations

import unittest

from rutherford_plugin.model import build_rutherford_model


class RutherfordModelTests(unittest.TestCase):
    def test_model_contains_one_nucleus_and_requested_electrons(self) -> None:
        model = build_rutherford_model(6)
        self.assertEqual(model["model_id"], "rutherford-nuclear-atom-1911")
        self.assertEqual(len(model["particles"]), 7)
        self.assertEqual(model["particles"][0]["kind"], "positive_nucleus")
        self.assertEqual({p["kind"] for p in model["particles"][1:]}, {"electron"})

    def test_interactions_are_view_only(self) -> None:
        model = build_rutherford_model()
        self.assertEqual(model["interactions"], ["rotate", "zoom", "pan", "select_particle"])

    def test_rejects_out_of_range_electron_count(self) -> None:
        for count in (0, 25):
            with self.subTest(count=count), self.assertRaises(ValueError):
                build_rutherford_model(count)


if __name__ == "__main__":
    unittest.main()
