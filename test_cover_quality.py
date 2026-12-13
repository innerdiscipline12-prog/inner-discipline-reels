import os
import tempfile
import unittest

import numpy as np
from types import SimpleNamespace

from PIL import Image, ImageDraw

from cover_quality import (
    apply_cover_brand_lockup,
    apply_repeated_choices_theme,
    assert_repeated_choices_theme,
    assert_cover_exposure,
    cover_exposure_metrics,
    cover_quality_score,
    cover_words,
    select_cover,
    synchronize_title_with_cover,
)


class CoverQualityTests(unittest.TestCase):
    def test_rejects_more_than_three_words(self):
        self.assertEqual(cover_quality_score("YOU KNOW THIS ALREADY", "discipline"), -100.0)

    def test_rejects_call_to_action_copy(self):
        self.assertEqual(cover_quality_score("FOLLOW NOW", "discipline"), -100.0)

    def test_prefers_relevant_high_impact_phrase(self):
        selected, score = select_cover(
            "YOU KNOW THIS ALREADY",
            ["STOP DRIFTING", "OWN YOUR MORNING", "SAME OLD PATTERN"],
            "discipline drift habits weakness",
        )
        self.assertEqual(selected, "STOP DRIFTING")
        self.assertGreaterEqual(score, 2.5)

    def test_limits_selected_copy_to_two_or_three_words(self):
        selected, _ = select_cover(
            "LONG COVER PHRASE HERE",
            ["WEAKNESS COMPOUNDS", "THE BILL ARRIVES"],
            "weakness compounds over time cost bill consequence",
        )
        self.assertIn(len(cover_words(selected)), (2, 3))

    def test_repeated_choices_theme_keeps_cover_script_and_title_aligned(self):
        script = SimpleNamespace()
        apply_repeated_choices_theme(script)
        self.assertEqual(script.cover, "SAME CHOICES")
        self.assertEqual(script.title, "SAME CHOICES | INNER DISCIPLINE")
        self.assertIn("same result", " ".join(script.lines).lower())
        self.assertIn("same choice", " ".join(script.lines).lower())
        self.assertEqual(script.mood, "dangerous")

    def test_repeated_choices_theme_asserts_complete_script_package(self):
        script = SimpleNamespace()
        apply_repeated_choices_theme(script)
        self.assertTrue(assert_repeated_choices_theme(script))

    def test_repeated_choices_theme_rejects_unrelated_script_category_and_task(self):
        script = SimpleNamespace()
        apply_repeated_choices_theme(script)
        script.category = "consequence"
        script.lines = ["EXCUSES HAVE INTEREST.", "The bill always arrives."]
        with self.assertRaisesRegex(ValueError, "REPEATED_CHOICES PACKAGE REJECTED"):
            assert_repeated_choices_theme(script)

    def test_final_title_tracks_selected_cover_and_preserves_brand_suffix(self):
        script = SimpleNamespace(
            cover="THE STANDARD SLIPPED",
            title="REGRET STARTS HERE | INNER DISCIPLINE",
        )
        title = synchronize_title_with_cover(script)
        self.assertEqual(title, "THE STANDARD SLIPPED | INNER DISCIPLINE")
        self.assertEqual(script.title, title)

    def test_rejects_excessively_dark_cover(self):
        image = Image.new("RGB", (1080, 1920), (0, 0, 0))
        with self.assertRaisesRegex(ValueError, "COVER EXPOSURE REJECTED"):
            assert_cover_exposure(image)

    def test_accepts_cover_with_readable_exposure(self):
        image = Image.new("RGB", (1080, 1920), (18, 18, 18))
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 500, 1079, 1200), fill=(230, 230, 230))
        metrics = assert_cover_exposure(image)
        self.assertGreaterEqual(metrics["mean_luma"], 18.0)
        self.assertGreaterEqual(metrics["p90_luma"], 45.0)

    def test_avoids_recent_phrase_when_alternative_exists(self):
        selected, _ = select_cover(
            "STOP DRIFTING",
            ["STOP DRIFTING", "WEAKNESS COMPOUNDS"],
            "drifting weakness discipline",
            recent=["STOP DRIFTING"],
        )
        self.assertEqual(selected, "WEAKNESS COMPOUNDS")


    def test_cover_brand_lockup_keeps_mark_and_adds_legible_wordmark(self):
        with tempfile.TemporaryDirectory() as tmp:
            logo_path = os.path.join(tmp, "logo.png")
            logo = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
            ImageDraw.Draw(logo).ellipse((12, 12, 116, 116), fill=(255, 255, 255, 255))
            logo.save(logo_path)

            cover = Image.new("RGB", (1080, 1920), (12, 12, 12))
            font_path = os.path.join(os.path.dirname(__file__), "Anton-Regular.ttf")
            result = apply_cover_brand_lockup(cover, logo_path, font_path)

            self.assertEqual(result.size, (1080, 1920))
            pixels = np.asarray(result)
            # The wordmark is rendered to the right of the supplied logo mark.
            wordmark_region = pixels[1600:1840, 540:1030]
            bright_pixels = np.count_nonzero(np.all(wordmark_region > 210, axis=2))
            self.assertGreater(bright_pixels, 100)


if __name__ == "__main__":
    unittest.main()
