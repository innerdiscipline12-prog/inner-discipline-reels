import json
import tempfile
import unittest
from pathlib import Path

import daily_remix_runner_v4 as runner


class DailyRemixRunnerV4Tests(unittest.TestCase):
    def test_runner_writes_all_three_briefs_and_persistent_history(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = root / "store.json"
            history = root / "state" / "history.json"
            output = root / "artifacts"
            store.write_text(json.dumps({"observations": []}), encoding="utf-8")

            result = runner.run_daily_remix(
                store_path=store,
                history_path=history,
                output_dir=output,
                today="2026-12-09",
            )

            self.assertEqual(set(result["briefs"]), {"reel", "photo", "story"})
            self.assertFalse(result["publishing_enabled"])
            self.assertTrue(Path(result["brief_path"]).is_file())
            self.assertTrue(history.is_file())
            artifact = json.loads(Path(result["brief_path"]).read_text(encoding="utf-8"))
            self.assertEqual(set(artifact["briefs"]), {"reel", "photo", "story"})
            self.assertNotIn("history", artifact)

    def test_same_day_rerun_reuses_saved_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = root / "store.json"
            history = root / "history.json"
            output = root / "artifacts"
            store.write_text(json.dumps({"observations": []}), encoding="utf-8")

            first = runner.run_daily_remix(
                store_path=store, history_path=history, output_dir=output,
                today="2026-12-09",
            )
            second = runner.run_daily_remix(
                store_path=store, history_path=history, output_dir=output,
                today="2026-12-09",
            )
            for format_name in ("reel", "photo", "story"):
                self.assertEqual(
                    first["briefs"][format_name]["daily_selection"]["fingerprint"],
                    second["briefs"][format_name]["daily_selection"]["fingerprint"],
                )
                self.assertTrue(
                    second["briefs"][format_name]["daily_selection"]["reused_for_same_day"]
                )

    def test_runner_registers_experiments_without_claiming_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = root / "store.json"
            history = root / "history.json"
            output = root / "artifacts"
            experiments = root / "experiments.json"
            store.write_text(json.dumps({"observations": []}), encoding="utf-8")
            weekly = root / "weekly.json"
            weekly.write_text(json.dumps({
                "mode": "evidence_based", "minimum_sample": 5,
                "creative_findings": [],
                "combination_findings": [{
                    "format": "photo", "platform": "facebook", "metric": "engagement_rate",
                    "combination": {"hook_family": "direct", "creative_angle": "accountability",
                                    "visual": "dark_portrait", "cta": "comment"},
                    "sample_size": 6, "baseline_sample_size": 7, "delta": 0.2,
                }],
            }), encoding="utf-8")
            result = runner.run_daily_remix(
                store_path=store, history_path=history, output_dir=output,
                weekly_report_path=weekly, experiment_registry_path=experiments,
                today="2026-12-11",
            )
            registry = json.loads(experiments.read_text(encoding="utf-8"))
            self.assertEqual(result["experiments_registered"], 4)
            self.assertEqual(result["experiment_lifecycle"]["by_status"]["planned"], 4)
            self.assertTrue(all(item["status"] == "planned" and item["content_ids"] == []
                                for item in registry["experiments"]))
            self.assertFalse(result["publishing_enabled"])

    def test_invalid_store_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = root / "bad.json"
            store.write_text(json.dumps({"wrong": []}), encoding="utf-8")
            with self.assertRaises(ValueError):
                runner.run_daily_remix(
                    store_path=store,
                    history_path=root / "history.json",
                    output_dir=root / "artifacts",
                    today="2026-12-09",
                )


if __name__ == "__main__":
    unittest.main()
