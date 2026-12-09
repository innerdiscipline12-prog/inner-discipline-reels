import tempfile
import unittest
from pathlib import Path

import performance_intelligence as pi


class PerformanceIntelligenceTests(unittest.TestCase):
    def test_missing_zero_and_unsupported_are_distinct(self):
        self.assertEqual(pi.metric(0)["state"], "zero")
        self.assertEqual(pi.metric()["state"], "not_yet_collected")
        self.assertEqual(pi.metric(state="not_supported")["state"], "not_supported")

    def test_invalid_metric_states_rejected(self):
        with self.assertRaises(ValueError):
            pi.metric(2, state="not_available")
        with self.assertRaises(ValueError):
            pi.metric(None, state="available")

    def test_seeded_winner_does_not_qualify_without_reach_and_sample(self):
        import json
        seed = json.loads(Path("performance_baseline_v4.json").read_text())
        result = pi.summarize(seed)
        self.assertEqual(result[0]["decision"], "insufficient_sample")
        guidance = pi.build_daily_guidance(seed)
        self.assertEqual(guidance["mode"], "exploration")
        self.assertEqual(guidance["winners"], [])

    def test_only_comparable_sample_can_qualify(self):
        store = {"observations": []}
        for index in range(5):
            store["observations"].append(pi.make_observation(
                content_id=str(index), platform="facebook", format_name="photo",
                published_at="2026-12-01",
                tags={"topic": "accountability"},
                metrics={
                    "reach": pi.metric(100),
                    "reactions": pi.metric(10),
                    "comments": pi.metric(2),
                    "shares": pi.metric(3),
                },
            ))
        result = pi.summarize(store)
        self.assertEqual(result[0]["decision"], "eligible")
        self.assertAlmostEqual(result[0]["mean_engagement_rate"], 0.15)

    def test_upsert_is_idempotent_and_store_round_trips(self):
        store = {"schema_version": 1, "observations": []}
        row = pi.make_observation(content_id="x", platform="facebook",
            format_name="story", published_at="2026-12-01")
        pi.upsert_observation(store, row)
        pi.upsert_observation(store, row)
        self.assertEqual(len(store["observations"]), 1)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "store.json"
            pi.save_store(path, store)
            self.assertEqual(pi.load_store(path), store)

    def test_unsupported_format_rejected(self):
        with self.assertRaises(ValueError):
            pi.make_observation(content_id="x", platform="facebook",
                format_name="text", published_at="2026-12-01")


if __name__ == "__main__":
    unittest.main()
