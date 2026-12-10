import unittest

import weekly_review_v4 as weekly
import performance_intelligence as pi


class WeeklyReviewTests(unittest.TestCase):
    def _row(self, index, day, fmt="reel", topic="discipline", watch=0.8):
        metrics = {"average_watch_pct": pi.metric(watch, source="meta_graph_api")}
        if fmt == "photo":
            metrics = {"reach": pi.metric(100), "reactions": pi.metric(15),
                       "comments": pi.metric(3), "shares": pi.metric(2)}
        if fmt == "story":
            metrics = {"completion_rate": pi.metric(watch)}
        return pi.make_observation(
            content_id=f"{fmt}-{index}", platform="facebook", format_name=fmt,
            published_at=day, tags={"topic": topic, "hook_family": "direct",
                                    "creative_angle": "accountability",
                                    "visual": "dark_portrait", "cta": "comment"},
            metrics=metrics,
            provenance={"kind": "meta_graph_api", "verified": True},
        )

    def test_period_windows_are_consecutive_seven_day_ranges(self):
        report = weekly.build_weekly_review({"observations": []}, as_of="2026-12-10")
        self.assertEqual(report["period"], {
            "current_start": "2026-12-04", "current_end": "2026-12-10",
            "previous_start": "2026-11-27", "previous_end": "2026-12-03",
        })

    def test_reel_creative_finding_requires_minimum_sample_and_comparable_baseline(self):
        rows = [self._row(i, "2026-12-05", topic="discipline", watch=0.9) for i in range(5)]
        rows += [self._row(i+5, "2026-12-06", topic="routine", watch=0.5) for i in range(5)]
        report = weekly.build_weekly_review({"observations": rows}, as_of="2026-12-10")
        winner = next(f for f in report["creative_findings"] if f["dimension"] == "topic" and f["value"] == "discipline")
        self.assertGreater(winner["delta"], 0)
        self.assertEqual(winner["sample_size"], 5)
        self.assertEqual(report["mode"], "evidence_based")

    def test_formats_do_not_mix_metric_definitions(self):
        rows = [self._row(i, "2026-12-05", fmt="reel", topic="discipline", watch=.8) for i in range(5)]
        rows += [self._row(i+5, "2026-12-05", fmt="reel", topic="routine", watch=.6) for i in range(5)]
        rows += [self._row(i, "2026-12-05", fmt="photo", topic="discipline") for i in range(5)]
        rows += [self._row(i+5, "2026-12-05", fmt="photo", topic="routine") for i in range(5)]
        report = weekly.build_weekly_review({"observations": rows}, as_of="2026-12-10")
        metrics = {f["metric"] for f in report["creative_findings"]}
        self.assertEqual(metrics, {"average_watch_pct", "engagement_rate"})

    def test_missing_metrics_are_not_zero_and_unverified_provenance_is_counted(self):
        row = pi.make_observation(
            content_id="missing", platform="facebook", format_name="reel",
            published_at="2026-12-05", metrics={"average_watch_pct": pi.metric()},
            provenance={"kind": "manual", "verified": False},
        )
        report = weekly.build_weekly_review({"observations": [row]}, as_of="2026-12-10")
        self.assertEqual(report["current_week"]["reel"]["signal_sample_size"], 0)
        self.assertEqual(report["metric_state_counts"]["not_yet_collected"], 1)
        self.assertEqual(report["provenance_counts"]["unverified"], 1)
        self.assertEqual(report["mode"], "exploration")

    def test_previous_week_is_separate_and_publishing_stays_disabled(self):
        rows = [self._row(i, "2026-12-01", watch=.6) for i in range(5)]
        rows += [self._row(i+5, "2026-12-05", watch=.9) for i in range(5)]
        report = weekly.build_weekly_review({"observations": rows}, as_of="2026-12-10")
        self.assertEqual(report["summary"]["previous_week_items"], 5)
        self.assertEqual(report["summary"]["current_week_items"], 5)
        trend = next(item for item in report["week_over_week"] if item["format"] == "reel")
        self.assertEqual(trend["decision"], "eligible")
        self.assertAlmostEqual(trend["delta"], 0.3)
        self.assertFalse(report["publishing_enabled"])

    def test_measured_experiment_results_are_reported_with_sample_guard(self):
        rows = []
        for i in range(5):
            row = self._row(i, "2026-12-05", watch=0.8)
            row["tags"].update({"experiment_id": "exp_test", "experiment_status": "measured",
                                "experiment_dimension": "visual", "experiment_variant": "dark_portrait"})
            rows.append(row)
        report = weekly.build_weekly_review({"observations": rows}, as_of="2026-12-10")
        finding = next(item for item in report["experiment_findings"] if item["experiment_id"] == "exp_test")
        self.assertEqual(finding["sample_size"], 5)
        self.assertEqual(finding["decision"], "insufficient_sample")
        self.assertEqual(finding["baseline_sample_size"], 0)
        self.assertEqual(finding["format"], "reel")
        self.assertEqual(finding["metric"], "average_watch_pct")


    def test_experiment_variation_is_compared_with_exact_seed_cohort(self):
        seed = {"hook_family": "direct", "creative_angle": "accountability",
                "visual": "dark_portrait", "cta": "comment"}
        rows = []
        for i in range(5):
            tags = dict(seed)
            tags.update({"experiment_id": "exp_visual", "experiment_status": "measured",
                         "experiment_dimension": "visual", "experiment_variant": "cinematic_portrait",
                         "experiment_seed_combination": seed, "visual": "cinematic_portrait"})
            rows.append(pi.make_observation(
                content_id=f"variant-{i}", platform="facebook", format_name="reel",
                published_at="2026-12-05", tags=tags,
                metrics={"average_watch_pct": pi.metric(.85)},
                provenance={"kind": "meta_graph_api", "verified": True},
            ))
        for i in range(5):
            rows.append(pi.make_observation(
                content_id=f"seed-{i}", platform="facebook", format_name="reel",
                published_at="2026-12-05", tags=seed,
                metrics={"average_watch_pct": pi.metric(.65)},
                provenance={"kind": "meta_graph_api", "verified": True},
            ))
        report = weekly.build_weekly_review({"observations": rows}, as_of="2026-12-10")
        finding = next(item for item in report["experiment_findings"]
                       if item["experiment_id"] == "exp_visual")
        self.assertEqual(finding["baseline_sample_size"], 5)
        self.assertAlmostEqual(finding["delta_vs_seed"], .2)
        self.assertEqual(finding["decision"], "variation_outperforms_seed")

    def test_invalid_minimum_sample_rejected(self):
        with self.assertRaises(ValueError):
            weekly.build_weekly_review({"observations": []}, as_of="2026-12-10", min_sample=0)


    def test_sparse_repository_baseline_reports_insufficient_evidence(self):
        import json
        from pathlib import Path

        baseline = json.loads(
            (Path(__file__).resolve().parent / "performance_baseline_v4.json").read_text(encoding="utf-8")
        )
        report = weekly.build_weekly_review(
            baseline, as_of="2026-12-10", min_sample=5
        )
        self.assertEqual(report["mode"], "exploration")
        self.assertEqual(report["creative_findings"], [])
        self.assertTrue(any(
            item["type"] == "collect_more_data"
            for item in report["recommendations"]
        ))
        self.assertEqual(report["summary"]["current_week_items"], 0)


    def test_combination_finding_requires_qualified_cohort_and_peer_baseline(self):
        rows = []
        for i in range(5):
            rows.append(pi.make_observation(
                content_id=f"combo-win-{i}", platform="facebook", format_name="reel",
                published_at="2026-12-05",
                tags={"hook_family": "direct", "creative_angle": "accountability",
                      "visual": "dark_portrait", "cta": "comment"},
                metrics={"average_watch_pct": pi.metric(0.9)},
                provenance={"kind": "meta_graph_api", "verified": True},
            ))
        for i in range(5):
            rows.append(pi.make_observation(
                content_id=f"combo-peer-{i}", platform="facebook", format_name="reel",
                published_at="2026-12-06",
                tags={"hook_family": "question", "creative_angle": "reflection",
                      "visual": "journal", "cta": "save"},
                metrics={"average_watch_pct": pi.metric(0.5)},
                provenance={"kind": "meta_graph_api", "verified": True},
            ))
        report = weekly.build_weekly_review({"observations": rows}, as_of="2026-12-10")
        finding = next(
            item for item in report["combination_findings"]
            if item["combination"]["hook_family"] == "direct"
        )
        self.assertEqual(finding["sample_size"], 5)
        self.assertEqual(finding["baseline_sample_size"], 5)
        self.assertGreater(finding["delta"], 0)
        self.assertEqual(finding["decision"], "reinforce")

    def test_combination_learning_does_not_invent_winners_below_threshold(self):
        rows = []
        for i in range(4):
            rows.append(pi.make_observation(
                content_id=f"small-win-{i}", platform="facebook", format_name="reel",
                published_at="2026-12-05",
                tags={"hook_family": "direct", "creative_angle": "accountability",
                      "visual": "dark_portrait", "cta": "comment"},
                metrics={"average_watch_pct": pi.metric(0.9)},
            ))
        for i in range(5):
            rows.append(pi.make_observation(
                content_id=f"small-peer-{i}", platform="facebook", format_name="reel",
                published_at="2026-12-06",
                tags={"hook_family": "question", "creative_angle": "reflection",
                      "visual": "journal", "cta": "save"},
                metrics={"average_watch_pct": pi.metric(0.5)},
            ))
        report = weekly.build_weekly_review({"observations": rows}, as_of="2026-12-10")
        self.assertEqual(report["combination_findings"], [])


if __name__ == "__main__":
    unittest.main()
