import unittest

from cover_quality import cover_quality_score, cover_words, select_cover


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
