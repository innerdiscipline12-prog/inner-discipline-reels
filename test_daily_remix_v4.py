import unittest

import daily_remix_v4 as remix


class DailyRemixV4Tests(unittest.TestCase):
    def test_three_formats_are_generated_without_publishing(self):
        result = remix.build_daily_remixes({"observations": []}, today="2026-12-09")
        self.assertEqual(set(result["briefs"]), {"reel", "photo", "story"})
        self.assertFalse(result["publishing_enabled"])
        for brief in result["briefs"].values():
            self.assertFalse(brief["rendered"])
            self.assertFalse(brief["published"])
            self.assertIn("daily_selection", brief)

    def test_twenty_days_rotate_without_recent_repeats(self):
        history = remix.empty_history()
        for day in range(1, 21):
            result = remix.build_daily_remixes(
                {"observations": []}, history, today=f"2026-12-{day:02d}"
            )
            history = result["history"]
            for format_name in remix.FORMATS:
                rows = [
                    row for row in history["entries"]
                    if row["format"] == format_name
                    and row["date"] <= f"2026-12-{day:02d}"
                ]
                current = rows[-1]
                previous = rows[-3:-1]
                self.assertNotIn(
                    current["fingerprint"],
                    {row["fingerprint"] for row in previous},
                )

    def test_same_day_rerun_is_idempotent(self):
        first = remix.build_daily_remixes(
            {"observations": []}, today="2026-12-09"
        )
        second = remix.build_daily_remixes(
            {"observations": []}, first["history"], today="2026-12-09"
        )
        self.assertEqual(
            {
                name: first["briefs"][name]["daily_selection"]["fingerprint"]
                for name in remix.FORMATS
            },
            {
                name: second["briefs"][name]["daily_selection"]["fingerprint"]
                for name in remix.FORMATS
            },
        )
        self.assertEqual(len(first["history"]["entries"]), len(second["history"]["entries"]))
        self.assertTrue(all(
            second["briefs"][name]["daily_selection"]["reused_for_same_day"]
            for name in remix.FORMATS
        ))

    def test_rotation_is_independent_per_format(self):
        result = remix.build_daily_remixes(
            {"observations": []}, today="2026-12-09"
        )
        for format_name in remix.FORMATS:
            self.assertEqual(
                result["briefs"][format_name]["daily_selection"]["format"],
                format_name,
            )
        self.assertEqual(len(result["history"]["entries"]), 3)

    def test_history_round_trip(self):
        from pathlib import Path
        import tempfile

        history = remix.build_daily_remixes(
            {"observations": []}, today="2026-12-09"
        )["history"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "daily_remix_history.json"
            remix.save_history(path, history)
            self.assertEqual(remix.load_history(path), history)


if __name__ == "__main__":
    unittest.main()
