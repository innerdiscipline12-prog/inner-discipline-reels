import unittest
from types import SimpleNamespace

from PIL import Image, ImageDraw

from cover_quality import (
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


if __name__ == "__main__":
    unittest.main()
