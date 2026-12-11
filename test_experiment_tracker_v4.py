import tempfile
import unittest
from pathlib import Path

import experiment_tracker_v4 as tracker
import performance_intelligence as pi


class ExperimentTrackerTests(unittest.TestCase):
    def _brief(self):
        return {
            "date": "2026-12-11",
            "weekly_feedback": {"report_path": "outputs/v4_weekly/review.json"},
            "briefs": {"reel": {"creative_evolution": {
                "mode": "evidence_based_variation",
                "seed_combination": {"hook_family": "direct", "creative_angle": "accountability",
                                     "visual": "dark_portrait", "cta": "comment"},
                "metric": "average_watch_pct", "delta": 0.2, "sample_size": 6,
                "baseline_sample_size": 7,
                "variation_tests": [
                    {"vary_dimension": dimension, "preserve_dimensions": ["hook_family"],
                     "instruction": "Create a fresh variation."}
                    for dimension in tracker.DIMENSIONS
                ],
            }}},
        }

    def test_register_is_idempotent_and_records_provenance(self):
        registry, added = tracker.register_variations(self._brief())
        self.assertEqual(added, 4)
        again, added_again = tracker.register_variations(self._brief(), registry)
        self.assertEqual(added_again, 0)
        self.assertEqual(len(again["experiments"]), 4)
        self.assertTrue(all(item["status"] == "planned" for item in again["experiments"]))
        self.assertEqual(again["experiments"][0]["weekly_report_path"], "outputs/v4_weekly/review.json")

    def test_cannot_mark_published_without_real_content_id(self):
        registry, _ = tracker.register_variations(self._brief())
        item = registry["experiments"][0]
        with self.assertRaises(ValueError):
            tracker.attach_published_content(registry, item["experiment_id"], "")
        self.assertEqual(item["status"], "planned")

    def test_results_require_published_id_and_flow_into_performance_store(self):
        registry, _ = tracker.register_variations(self._brief())
        item = registry["experiments"][0]
        store = {"observations": []}
        with self.assertRaises(ValueError):
            tracker.record_result(registry, store, item["experiment_id"],
                                  content_id="post-1", published_at="2026-12-12",
                                  metrics={"average_watch_pct": 0.8},
                                  metric_provenance={"kind": "manual", "verified": False})
        tracker.attach_published_content(registry, item["experiment_id"], "post-1",
                                         platform="facebook", published_at="2026-12-12")
        observation = tracker.record_result(
            registry, store, item["experiment_id"], content_id="post-1",
            published_at="2026-12-12", metrics={"average_watch_pct": 0.8},
            metric_provenance={"kind": "manual", "verified": False},
        )
        self.assertEqual(item["status"], "measured")
        self.assertEqual(observation["tags"]["experiment_id"], item["experiment_id"])
        self.assertEqual(observation["provenance"]["verified"], False)
        self.assertEqual(len(store["observations"]), 1)

    def test_updating_existing_content_is_idempotent(self):
        registry, _ = tracker.register_variations(self._brief())
        item = registry["experiments"][0]
        tracker.attach_published_content(registry, item["experiment_id"], "post-1")
        store = {"observations": []}
        for value in (0.7, 0.8):
            tracker.record_result(registry, store, item["experiment_id"],
                                  content_id="post-1", published_at="2026-12-12",
                                  metrics={"average_watch_pct": value},
                                  metric_provenance={"kind": "manual", "verified": False})
        self.assertEqual(len(store["observations"]), 1)
        self.assertEqual(store["observations"][0]["metrics"]["average_watch_pct"]["value"], 0.8)


    def test_facebook_sync_requires_explicit_experiment_link_and_verified_metrics(self):
        registry, _ = tracker.register_variations(self._brief())
        item = next(row for row in registry["experiments"] if row["vary_dimension"] == "visual")
        store = {"observations": []}
        published = [{"video_id": "fb-post-1", "experiment_id": item["experiment_id"],
                      "published_at": "2026-12-12"}]
        history = [{
            "video_id": "fb-post-1", "published_at": "2026-12-12",
            "average_watch_pct": 0.82, "completion_rate": 0.7,
            "category": "discipline", "hook_family": "direct",
            "creative_angle": "accountability", "visual": "cinematic_portrait",
            "cta": "comment", "provenance": {"kind": "meta_graph_api", "verified": True},
        }]
        result = tracker.sync_facebook_results(registry, store, published, history)
        self.assertEqual(result["published_ids_attached"], 1)
        self.assertEqual(result["results_recorded"], 1)
        observation = store["observations"][0]
        self.assertTrue(observation["provenance"]["verified"])
        self.assertEqual(observation["tags"]["experiment_id"], item["experiment_id"])
        self.assertEqual(observation["tags"]["experiment_variant"], "cinematic_portrait")

    def test_facebook_sync_does_not_guess_unlinked_or_unverified_posts(self):
        registry, _ = tracker.register_variations(self._brief())
        store = {"observations": []}
        history = [{"video_id": "fb-post-2", "average_watch_pct": 0.9,
                    "provenance": {"kind": "manual", "verified": False}}]
        result = tracker.sync_facebook_results(
            registry, store,
            [{"video_id": "fb-post-2", "published_at": "2026-12-12"}], history,
        )
        self.assertEqual(result["published_ids_attached"], 0)
        self.assertEqual(result["results_recorded"], 0)
        self.assertEqual(store["observations"], [])

    def test_one_published_content_id_cannot_be_assigned_to_two_experiments(self):
        registry, _ = tracker.register_variations(self._brief())
        first, second = registry["experiments"][:2]
        tracker.attach_published_content(registry, first["experiment_id"], "fb-reel-1")
        with self.assertRaisesRegex(ValueError, "already assigned"):
            tracker.attach_published_content(registry, second["experiment_id"], "fb-reel-1")
        self.assertIn("fb-reel-1", first["content_ids"])
        self.assertEqual(second["content_ids"], [])
        self.assertEqual(second["status"], "planned")

    def test_registry_round_trip_and_summary(self):
        registry, _ = tracker.register_variations(self._brief())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "experiments.json"
            tracker.save_registry(path, registry)
            loaded = tracker.load_registry(path)
        self.assertEqual(loaded, registry)
        self.assertEqual(tracker.lifecycle_summary(loaded)["by_status"]["planned"], 4)


if __name__ == "__main__":
    unittest.main()
