"""Tests for the V4 render manifest state and asset provenance."""
import unittest

import v4_creative_intelligence as creative
from v4_render_smoke import record_render_status


class RenderManifestTests(unittest.TestCase):
    def test_successful_photo_and_story_renders_update_briefs_with_asset_metadata(self):
        bundle = creative.build_creative_briefs({"schema_version": 1, "observations": []})
        result = {
            "photo": {
                "path": "outputs/v4_smoke/photo_post.png",
                "size": [1080, 1350],
                "font": "Anton",
                "text_bounds": [[100, 200, 900, 400]],
                "supporting_bounds": [],
                "logo_bounds": [450, 900, 630, 1080],
            },
            "story": [
                {
                    "path": f"outputs/v4_smoke/stories/story_{i:02d}_{role}.png",
                    "size": [1080, 1920],
                    "role": role.upper(),
                    "font": "Anton",
                    "text_bounds": [[100, 700, 900, 900]],
                    "logo_bounds": [450, 1320, 630, 1500],
                }
                for i, role in enumerate(("hook", "reflection", "action"), start=1)
            ],
        }
        recorded = record_render_status(bundle, result)
        briefs = recorded["briefs"]

        self.assertTrue(briefs["photo"]["rendered"])
        self.assertEqual(briefs["photo"]["rendered_assets"][0]["path"],
                         "photo_post.png")
        self.assertEqual(briefs["photo"]["rendered_assets"][0]["workspace_path"],
                         "outputs/v4_smoke/photo_post.png")
        self.assertEqual(briefs["photo"]["rendered_assets"][0]["width"], 1080)
        self.assertTrue(briefs["story"]["rendered"])
        self.assertEqual(briefs["story"]["rendered_asset_count"], 3)
        self.assertEqual(
            [asset["role"] for asset in briefs["story"]["rendered_assets"]],
            ["HOOK", "REFLECTION", "ACTION"],
        )
        self.assertTrue(all(asset["path"].startswith("stories/") and asset["path"].endswith(".png")
                            for asset in briefs["story"]["rendered_assets"]))
        self.assertFalse(briefs["reel"]["rendered"])
        self.assertFalse(briefs["photo"]["published"])
        self.assertFalse(briefs["story"]["published"])

    def test_story_manifest_rejects_incomplete_render(self):
        bundle = creative.build_creative_briefs({"schema_version": 1, "observations": []})
        with self.assertRaises(RuntimeError):
            record_render_status(bundle, {
                "photo": {"path": "outputs/v4_smoke/photo_post.png", "size": [1080, 1350],
                          "font": "Anton", "text_bounds": [], "supporting_bounds": [],
                          "logo_bounds": [450, 900, 630, 1080]},
                "story": [],
            })


if __name__ == "__main__":
    unittest.main()
