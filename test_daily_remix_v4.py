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


    def _weekly_report(self, findings, *, mode="evidence_based", minimum_sample=5):
        return {
            "mode": mode,
            "minimum_sample": minimum_sample,
            "creative_findings": findings,
        }

    def test_qualified_same_format_and_platform_finding_influences_brief(self):
        import v4_creative_intelligence as ci

        report = self._weekly_report([{
            "format": "photo", "platform": "facebook", "metric": "engagement_rate",
            "dimension": "topic", "value": "patience", "sample_size": 5,
            "delta": 0.2,
        }])
        result = remix.build_daily_remixes(
            {"observations": []}, today="2026-12-10", weekly_report=report,
            platform="facebook",
        )
        self.assertEqual(result["briefs"]["photo"]["topic"], "patience")
        self.assertEqual(result["briefs"]["photo"]["daily_selection"]["weekly_feedback_mode"], "evidence_based")
        self.assertGreater(result["briefs"]["photo"]["daily_selection"]["weekly_feedback_score"], 0)
        self.assertEqual(result["briefs"]["reel"]["daily_selection"]["weekly_feedback_score"], 0)
        self.assertEqual(result["briefs"]["story"]["daily_selection"]["weekly_feedback_score"], 0)

    def test_exploration_report_leaves_default_rotation_unchanged(self):
        default = remix.build_daily_remixes(
            {"observations": []}, today="2026-12-10"
        )
        report = self._weekly_report([{
            "format": "photo", "platform": "facebook", "dimension": "topic",
            "value": "patience", "sample_size": 5, "delta": 0.5,
        }], mode="exploration")
        with_report = remix.build_daily_remixes(
            {"observations": []}, today="2026-12-10", weekly_report=report
        )
        self.assertEqual(
            default["briefs"]["photo"]["daily_selection"]["fingerprint"],
            with_report["briefs"]["photo"]["daily_selection"]["fingerprint"],
        )
        self.assertEqual(with_report["briefs"]["photo"]["daily_selection"]["weekly_feedback_score"], 0)
        self.assertEqual(with_report["briefs"]["photo"]["daily_selection"]["weekly_feedback_mode"], "exploration")

    def test_sample_threshold_and_report_threshold_are_enforced(self):
        weak = self._weekly_report([{
            "format": "photo", "platform": "facebook", "dimension": "topic",
            "value": "patience", "sample_size": 4, "delta": 0.5,
        }])
        too_low_report_threshold = self._weekly_report([{
            "format": "photo", "platform": "facebook", "dimension": "topic",
            "value": "patience", "sample_size": 10, "delta": 0.5,
        }], minimum_sample=4)
        for report in (weak, too_low_report_threshold):
            result = remix.build_daily_remixes(
                {"observations": []}, today="2026-12-10", weekly_report=report
            )
            self.assertEqual(result["briefs"]["photo"]["daily_selection"]["weekly_feedback_score"], 0)

    def test_platform_and_format_evidence_cannot_leak(self):
        report = self._weekly_report([
            {"format": "reel", "platform": "facebook", "dimension": "topic",
             "value": "consistency", "sample_size": 5, "delta": 0.5},
            {"format": "photo", "platform": "instagram", "dimension": "topic",
             "value": "patience", "sample_size": 5, "delta": 0.5},
        ])
        result = remix.build_daily_remixes(
            {"observations": []}, today="2026-12-10", weekly_report=report,
            platform="facebook",
        )
        self.assertGreater(result["briefs"]["reel"]["daily_selection"]["weekly_feedback_score"], 0)
        self.assertEqual(result["briefs"]["photo"]["daily_selection"]["weekly_feedback_score"], 0)
        self.assertEqual(result["briefs"]["story"]["daily_selection"]["weekly_feedback_score"], 0)

    def test_weekly_preference_does_not_override_recent_repeat_prevention(self):
        import v4_creative_intelligence as ci

        preferred = next(option for option in ci.CREATIVE_OPTIONS["photo"] if option["topic"] == "patience")
        history = {
            "schema_version": 1,
            "entries": [{
                "date": "2026-12-09", "format": "photo",
                "fingerprint": remix._fingerprint(preferred), "option": preferred,
            }],
        }
        report = self._weekly_report([{
            "format": "photo", "platform": "facebook", "dimension": "topic",
            "value": "patience", "sample_size": 5, "delta": 0.5,
        }])
        result = remix.build_daily_remixes(
            {"observations": []}, history, today="2026-12-10", weekly_report=report
        )
        self.assertNotEqual(
            result["briefs"]["photo"]["daily_selection"]["fingerprint"],
            remix._fingerprint(preferred),
        )
        self.assertTrue(result["briefs"]["photo"]["daily_selection"]["repeat_avoided"])

    def test_weekly_report_provenance_is_written_to_artifact(self):
        result = remix.build_daily_remixes(
            {"observations": []}, today="2026-12-10",
            weekly_report=self._weekly_report([], mode="exploration"),
            weekly_report_path="outputs/v4_weekly/weekly_review_2026-12-10.json",
        )
        self.assertEqual(
            result["weekly_feedback"]["report_path"],
            "outputs/v4_weekly/weekly_review_2026-12-10.json",
        )
        self.assertFalse(result["publishing_enabled"])


    def test_qualified_combination_creates_one_variable_at_a_time_variation_plan(self):
        combination = {
            "hook_family": "direct_statement",
            "creative_angle": "honest_self_review",
            "visual": "single black-and-red brutalist portrait graphic; strong negative space",
            "cta": "Name one thing you will take responsibility for today.",
        }
        report = self._weekly_report([])
        report["combination_findings"] = [{
            "format": "photo", "platform": "facebook", "metric": "engagement_rate",
            "combination": combination, "sample_size": 6,
            "baseline_sample_size": 7, "delta": 0.12, "decision": "reinforce",
        }]
        result = remix.build_daily_remixes(
            {"observations": []}, today="2026-12-11", weekly_report=report,
        )
        plan = result["briefs"]["photo"]["creative_evolution"]
        self.assertEqual(plan["mode"], "evidence_based_variation")
        self.assertEqual(plan["seed_combination"], combination)
        self.assertEqual(len(plan["variation_tests"]), 4)
        self.assertTrue(all(len(test["preserve_dimensions"]) == 3 for test in plan["variation_tests"]))
        self.assertFalse(plan["reuse_exact_combination"])
        self.assertTrue(plan["originality_required"])
        self.assertTrue(plan["quality_gates_required"])
        self.assertEqual(result["briefs"]["reel"]["creative_evolution"]["mode"], "exploration")

    def test_sparse_or_wrong_platform_combination_does_not_create_variation_plan(self):
        report = self._weekly_report([])
        report["combination_findings"] = [{
            "format": "photo", "platform": "instagram", "metric": "engagement_rate",
            "combination": {"hook_family": "direct", "creative_angle": "accountability",
                            "visual": "dark", "cta": "comment"},
            "sample_size": 10, "baseline_sample_size": 10, "delta": 0.5,
        }]
        result = remix.build_daily_remixes(
            {"observations": []}, today="2026-12-11", weekly_report=report,
            platform="facebook",
        )
        plan = result["briefs"]["photo"]["creative_evolution"]
        self.assertEqual(plan["mode"], "exploration")
        self.assertIsNone(plan["seed_combination"])


if __name__ == "__main__":
    unittest.main()
