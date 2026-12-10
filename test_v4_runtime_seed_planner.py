import json
import unittest
from pathlib import Path

from v4_runtime_seed_planner import (
    build_hook_family_hypothesis,
    plan_runtime_seed,
)


ROOT = Path(__file__).resolve().parent


def evidence(rows, *, verified=True):
    return {
        "source": {
            "verified": verified,
            "metric_source": "meta_graph_api",
            "workflow_run_id": 123,
            "artifact_id": 456,
        },
        "observations": rows,
    }


def row(index, family, value, plays=2, state="available"):
    return [f"reel-{index}", "2026-12-01T00:00:00Z", family, value, state, plays]


CONTROL = {
    "hook_family": "consequence",
    "creative_angle": "private_decisions",
    "visual": "actual-background.mp4",
    "cta": "Keep one promise today.",
}


class RuntimeSeedPlannerTests(unittest.TestCase):
    def test_artifact_evidence_supports_mirror_hypothesis_without_claiming_winner(self):
        path = ROOT / "v4_reel_hook_evidence.json"
        source = json.loads(path.read_text(encoding="utf-8"))
        result = build_hook_family_hypothesis(source)
        self.assertEqual(result["hypothesis_family"], "mirror")
        self.assertEqual(result["family_sample_size"], 16)
        self.assertEqual(result["comparison_sample_size"], 8)
        self.assertEqual(result["excluded_zero_play_observations"], 3)
        self.assertEqual(result["status"], "hypothesis_only_not_a_proven_winner")
        self.assertEqual(result["source_artifact_run_id"], 48600478012)

    def test_requires_verified_meta_reel_data_and_minimum_comparison_sample(self):
        rows = [row(i, "mirror", 0.8) for i in range(5)]
        rows += [row(i + 5, "contrast", 0.2) for i in range(4)]
        self.assertIsNone(build_hook_family_hypothesis(evidence(rows)))
        self.assertIsNone(build_hook_family_hypothesis(evidence(rows, verified=False)))

    def test_excludes_zero_play_rows_instead_of_treating_them_as_watch_evidence(self):
        rows = [row(i, "mirror", 0.9) for i in range(5)]
        rows += [row(i + 5, "contrast", 0.2) for i in range(5)]
        rows += [row(10, "contrast", 0.0, plays=0, state="zero")]
        result = build_hook_family_hypothesis(evidence(rows))
        self.assertEqual(result["family_sample_size"], 5)
        self.assertEqual(result["comparison_sample_size"], 5)
        self.assertEqual(result["excluded_zero_play_observations"], 1)

    def test_plans_exact_actual_control_seed_and_only_hook_family_variation(self):
        rows = [row(i, "mirror", 0.9) for i in range(5)]
        rows += [row(i + 5, "contrast", 0.2) for i in range(5)]
        registry, planned, reason = plan_runtime_seed(
            {"schema_version": 1, "experiments": []},
            CONTROL, evidence(rows), run_id="v33-run-1",
        )
        self.assertIsNone(reason)
        self.assertEqual(planned["status"], "planned")
        self.assertEqual(planned["seed_combination"], CONTROL)
        self.assertEqual(planned["vary_dimension"], "hook_family")
        self.assertEqual(planned["variant_value"], "mirror")
        self.assertEqual(planned["preserve_dimensions"], ["creative_angle", "visual", "cta"])
        self.assertEqual(len(registry["experiments"]), 1)
        self.assertEqual(planned["provenance"]["control_source"], "v33_render_inputs")

    def test_does_not_create_variant_when_control_already_matches_hypothesis(self):
        rows = [row(i, "mirror", 0.9) for i in range(5)]
        rows += [row(i + 5, "contrast", 0.2) for i in range(5)]
        control = dict(CONTROL, hook_family="mirror")
        registry, planned, reason = plan_runtime_seed(
            {"schema_version": 1, "experiments": []},
            control, evidence(rows), run_id="v33-run-2",
        )
        self.assertIsNone(planned)
        self.assertEqual(reason, "control_already_uses_evidence_hypothesis_family")
        self.assertEqual(registry["experiments"], [])

    def test_incomplete_actual_control_cannot_seed_registry(self):
        registry, planned, reason = plan_runtime_seed(
            {"schema_version": 1, "experiments": []},
            dict(CONTROL, visual=""), evidence([]), run_id="v33-run-3",
        )
        self.assertIsNone(planned)
        self.assertIn("actual_control_missing_dimensions:visual", reason)
        self.assertEqual(registry["experiments"], [])

    def test_non_reel_or_non_meta_metrics_are_not_admitted_by_schema(self):
        invalid = evidence([row(i, "mirror", 0.9) for i in range(5)] +
                           [row(i + 5, "contrast", 0.2) for i in range(5)])
        invalid["source"]["metric_source"] = "manual"
        self.assertIsNone(build_hook_family_hypothesis(invalid))


if __name__ == "__main__":
    unittest.main()
