"""V4 photo and Story render tests, including real PNG output and safe areas."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image

import format_renderer_v4 as renderer
import v4_creative_intelligence as creative


class FormatRendererV4Tests(unittest.TestCase):
    def setUp(self):
        self.briefs = creative.build_creative_briefs({"schema_version": 1, "observations": []})

    def test_photo_renders_1080_by_1350_with_safe_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "photo.png"
            report = renderer.render_photo(self.briefs["briefs"]["photo"], output)
            self.assertTrue(output.is_file())
            with Image.open(output) as image:
                self.assertEqual(image.size, renderer.PHOTO_SIZE)
            renderer._assert_bounds(
                report["text_bounds"], renderer.PHOTO_SIZE,
                renderer.PHOTO_SAFE_TOP, renderer.PHOTO_SAFE_BOTTOM,
            )

    def test_story_renders_three_1080_by_1920_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            outputs = renderer.render_story(self.briefs["briefs"]["story"], tmp)
            self.assertEqual(len(outputs), 3)
            for item in outputs:
                with Image.open(item["path"]) as image:
                    self.assertEqual(image.size, renderer.STORY_SIZE)
                renderer._assert_bounds(
                    item["text_bounds"], renderer.STORY_SIZE,
                    renderer.STORY_SAFE_TOP, renderer.STORY_SAFE_BOTTOM,
                )

    def test_story_frames_are_distinct(self):
        frames = self.briefs["briefs"]["story"]["structure"]["frames"]
        self.assertEqual(len({item["text"] for item in frames}), 3)

    def test_wrong_format_is_rejected(self):
        with self.assertRaises(ValueError):
            renderer.render_photo(self.briefs["briefs"]["story"], "unused.png")
        with self.assertRaises(ValueError):
            renderer.render_story(self.briefs["briefs"]["photo"], "unused")

    def test_render_bundle_never_enables_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = renderer.render_all(self.briefs, tmp)
            self.assertFalse(result["publishing_enabled"])
            self.assertEqual(len(result["story"]), 3)


if __name__ == "__main__":
    unittest.main()
