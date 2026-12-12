"""Tests for the INNER Discipline Cinematic Engine V1."""
import unittest

import numpy as np

import cinematic_engine as cinematic


class CinematicEngineTests(unittest.TestCase):
    def setUp(self):
        y, x = np.mgrid[0:240, 0:135]
        base = 72 + (x / 134.0) * 90 + (y / 239.0) * 24
        texture = ((x * 7 + y * 11) % 17) - 8
        self.good_frame = np.stack([
            np.clip(base + texture + 12, 0, 255),
            np.clip(base + texture, 0, 255),
            np.clip(base + texture - 8, 0, 255),
        ], axis=2).astype(np.uint8)

    def test_readable_contrasty_frames_pass_gate(self):
        result = cinematic.inspect_frames([self.good_frame] * 5)
        self.assertTrue(result["passed"])
        self.assertGreaterEqual(result["score"], cinematic.MIN_CINEMATIC_SCORE)
        self.assertEqual(result["sample_count"], 5)

    def test_near_black_flat_frames_fail_gate(self):
        flat = np.zeros((120, 68, 3), dtype=np.uint8)
        result = cinematic.inspect_frames([flat] * 5)
        self.assertFalse(result["passed"])

    def test_too_few_frames_fail_closed(self):
        result = cinematic.inspect_frames([self.good_frame] * 2)
        self.assertFalse(result["passed"])
        self.assertIn("three readable frames", result["reason"])

    def test_grade_preserves_dimensions_and_uint8_output(self):
        result = cinematic.apply_cinematic_grade(self.good_frame)
        self.assertEqual(result.shape, self.good_frame.shape)
        self.assertEqual(result.dtype, np.uint8)
        self.assertFalse(np.array_equal(result, self.good_frame))

    def test_grade_rejects_non_rgb_input(self):
        with self.assertRaises(ValueError):
            cinematic.apply_cinematic_grade(np.zeros((10, 10), dtype=np.uint8))


if __name__ == "__main__":
    unittest.main()
