"""V4 photo and Story rendering tests."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image

import format_renderer_v4 as renderer
import v4_creative_intelligence as creative


class FormatRendererV4Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.briefs = creative.build_creative_briefs({"schema_version": 1, "observations": []})
        self.font = Path("Anton-Regular.ttf")
        self.logo = Path("logo.png")
        self.backgrounds = []
        for index in range(4):
            path = self.root / f"background_{index}.png"
            Image.new("RGB", (800, 1200), (18 + index * 8, 8, 12)).save(path)
            self.backgrounds.append(path)

    def tearDown(self):
        self.tmp.cleanup()

    def _assets(self):
        return {"font_path": self.font, "logo_path": self.logo}

    def test_photo_renders_brand_assets_and_safe_text(self):
        output = self.root / "photo.png"
        report = renderer.render_photo(self.briefs["briefs"]["photo"], output,
                                       **self._assets(), background_path=self.backgrounds[0])
        with Image.open(output) as image:
            self.assertEqual(image.size, renderer.PHOTO_SIZE)
        self.assertEqual(report["font"], "Anton")
        self.assertIsNotNone(report["logo_bounds"])
        self.assertNotIn("header_bounds", report)
        renderer._assert_bounds(report["text_bounds"] + report["supporting_bounds"],
                                renderer.PHOTO_SIZE, renderer.PHOTO_SAFE_TOP,
                                renderer.PHOTO_SAFE_BOTTOM)

    def test_story_renders_three_distinct_branded_frames(self):
        outputs = renderer.render_story(self.briefs["briefs"]["story"], self.root / "stories",
                                         **self._assets(), background_paths=self.backgrounds[1:])
        self.assertEqual(len(outputs), 3)
        self.assertEqual(len({item["background"] for item in outputs}), 3)
        for item in outputs:
            with Image.open(item["path"]) as image:
                self.assertEqual(image.size, renderer.STORY_SIZE)
            self.assertEqual(item["font"], "Anton")
            self.assertIsNotNone(item["logo_bounds"])
            self.assertIsNotNone(item["profile_bounds"])
            self.assertEqual(item["username"], "@innerdisciplinefocus")
            self.assertTrue(item["verified_badge"])
            self.assertNotIn("header_bounds", item)
            self.assertGreater(item["logo_bounds"][3] - item["logo_bounds"][1], 150)
            self.assertLessEqual(item["logo_bounds"][3], renderer.STORY_SAFE_BOTTOM)
            renderer._assert_bounds(item["text_bounds"],
                                    renderer.STORY_SIZE, renderer.STORY_SAFE_TOP,
                                    renderer.STORY_SAFE_BOTTOM)

    def test_missing_brand_assets_fail_closed(self):
        with self.assertRaises(FileNotFoundError):
            renderer.render_photo(self.briefs["briefs"]["photo"], self.root / "bad.png",
                                  font_path="missing.ttf", logo_path=self.logo,
                                  background_path=self.backgrounds[0])
        with self.assertRaises(FileNotFoundError):
            renderer.render_photo(self.briefs["briefs"]["photo"], self.root / "bad.png",
                                  font_path=self.font, logo_path="missing.png",
                                  background_path=self.backgrounds[0])

    def test_wrong_format_and_missing_background_are_rejected(self):
        with self.assertRaises(ValueError):
            renderer.render_photo(self.briefs["briefs"]["story"], self.root / "unused.png",
                                  **self._assets(), background_path=self.backgrounds[0])
        with self.assertRaises(FileNotFoundError):
            renderer.render_photo(self.briefs["briefs"]["photo"], self.root / "unused.png",
                                  **self._assets(), background_path="missing.png")

    def test_render_bundle_never_enables_publishing(self):
        result = renderer.render_all(self.briefs, self.root / "bundle",
                                     **self._assets(), photo_background=self.backgrounds[0],
                                     story_backgrounds=self.backgrounds[1:])
        self.assertFalse(result["publishing_enabled"])
        self.assertEqual(len(result["story"]), 3)


if __name__ == "__main__":
    unittest.main()
