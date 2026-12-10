import unittest

from v4_v33_experiment_integration import (
    actual_v33_combination,
    candidate_hooks_for_family,
    find_matching_planned_experiment,
    record_generated_experiment,
)


SEED = {
    "hook_family": "mirror",
    "creative_angle": "consistency",
    "visual": "quiet-workspace.mp4",
    "cta": "Keep one promise today.",
}


def classify(text):
    value = str(text).lower()
    if value.startswith(("you ", "your ")):
        return "mirror"
    if "cost" in value or "price" in value:
        return "consequence"
    return "general"


class V33V4ExperimentIntegrationTests(unittest.TestCase):
    def test_actual_dimensions_use_spoken_script_and_real_asset(self):
        actual = actual_v33_combination(
            ["Your habits are shaping your future.", "Small choices become routines.",
             "Keep one promise today."],
            "/tmp/backgrounds/quiet-workspace.mp4",
            classify_hook=classify,
            angle_from_script=lambda text: "consistency",
        )
        self.assertEqual(actual, SEED)

    def test_seed_match_requires_all_four_exact_actual_dimensions(self):
        registry = {"experiments": [{
            "experiment_id": "exp-1", "status": "planned", "format": "reel",
            "platform": "facebook", "vary_dimension": "hook_family",
            "seed_combination": dict(SEED),
        }]}
        self.assertEqual(
            find_matching_planned_experiment(registry, SEED)["experiment_id"], "exp-1"
        )
        changed = dict(SEED, visual="other.mp4")
        self.assertIsNone(find_matching_planned_experiment(registry, changed))

    def test_only_non_swipe_risk_distinct_target_family_hooks_are_returned(self):
        bank = {
            "a": {"scripts": [
                ["The cost of your excuses is becoming your routine.", "middle", "end"],
                ["Your private choices reveal your standard.", "middle", "end"],
                ["The price of delay keeps rising.", "middle", "end"],
            ]}
        }
        hooks = candidate_hooks_for_family(
            bank, "consequence", classify_hook=classify,
            reject_hook=lambda hook: False, current_hook="Your private decisions matter.",
            similarity_fn=lambda left, right: 0.0,
        )
        self.assertEqual(hooks, [
            "The cost of your excuses is becoming your routine.",
            "The price of delay keeps rising.",
        ])

    def test_generated_record_requires_passed_gates_and_planned_state(self):
        registry = {"experiments": [{
            "experiment_id": "exp-1", "status": "planned", "seed_combination": dict(SEED)
        }]}
        execution = {
            "experiment_id": "exp-1", "quality_gates_passed": True,
            "variant_combination": dict(SEED, hook_family="consequence"),
        }
        updated = record_generated_experiment(
            registry, "exp-1", execution, run_id="run-1",
            local_asset_name="reel.mp4", generated_at="2026-12-10T10:00:00",
        )
        self.assertEqual(updated["experiments"][0]["status"], "generated")
        self.assertEqual(registry["experiments"][0]["status"], "planned")

    def test_rejects_unverified_execution(self):
        registry = {"experiments": [{"experiment_id": "exp-1", "status": "planned"}]}
        with self.assertRaisesRegex(ValueError, "quality-gate evidence"):
            record_generated_experiment(
                registry, "exp-1", {"experiment_id": "exp-1"},
                run_id="run-1", local_asset_name="reel.mp4",
                generated_at="2026-12-10T10:00:00",
            )


if __name__ == "__main__":
    unittest.main()
