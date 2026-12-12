import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

import v4_visual_quality as quality


class VisualQualityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def _cinematic_image(self, path, size=(900, 1400)):
        image = Image.new("RGB", size, (18, 8, 12))
        draw = ImageDraw.Draw(image)
        for x in range(0, size[0], 20):
            shade = min(150, 18 + int(130 * x / size[0]))
            draw.rectangle((x, 0, x + 19, size[1]), fill=(shade, shade, shade))
        image.save(path)
        return path

    def test_rejects_bright_green_source_background(self):
        path = self.root / "green.png"
        Image.new("RGB", (900, 1400), (40, 190, 55)).save(path)
        result = quality.inspect_source_image(path, label="story")
        self.assertFalse(result["passed"])
        self.assertTrue(any("green" in item for item in result["failures"]))

    def test_rejects_red_dominant_story_three_background(self):
        path = self.root / "red.png"
        Image.new("RGB", (900, 1400), (180, 35, 25)).save(path)
        result = quality.inspect_source_image(path, label="Story 3", max_red_share=quality.MAX_ACTION_RED_SHARE)
        self.assertFalse(result["passed"])
        self.assertTrue(any("red color field" in item for item in result["failures"]))

    def test_accepts_neutral_dark_story_three_background(self):
        path = self._cinematic_image(self.root / "neutral.png")
        result = quality.inspect_source_image(path, label="Story 3", max_red_share=quality.MAX_ACTION_RED_SHARE)
        self.assertTrue(result["passed"], result["failures"])

    def test_rejects_flat_source_background(self):
        path = self.root / "flat.png"
        Image.new("RGB", (900, 1400), (25, 20, 22)).save(path)
        result = quality.inspect_source_image(path, label="photo")
        self.assertFalse(result["passed"])
        self.assertTrue(any("flat" in item for item in result["failures"]))

    def test_accepts_dark_contrasty_source_background(self):
        path = self._cinematic_image(self.root / "dark.png")
        result = quality.inspect_source_image(path, label="photo")
        self.assertTrue(result["passed"], result["failures"])

    def test_rejects_wrong_render_dimensions_and_missing_brand_bounds(self):
        path = self._cinematic_image(self.root / "wrong.png", size=(800, 1200))
        result = quality.inspect_rendered_image(
            path, format_name="story", expected_size=quality.EXPECTED_SIZES["story"],
            render_metadata={"text_bounds": [], "logo_bounds": None},
        )
        self.assertFalse(result["passed"])
        self.assertGreaterEqual(len(result["failures"]), 3)

    def test_bundle_requires_exactly_three_story_frames(self):
        with self.assertRaisesRegex(ValueError, "exactly three"):
            quality.validate_visual_bundle(
                photo_background="missing.png", story_backgrounds=[],
                photo_result={}, story_results=[],
            )


if __name__ == "__main__":
    unittest.main()
