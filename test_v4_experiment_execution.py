import unittest

from v4_experiment_execution import (
    build_hook_family_variant,
    validate_seed_match,
)


SEED = {
    "hook_family": "mirror",
    "creative_angle": "private_decisions",
    "visual": "quiet_workspace",
    "cta": "keep_one_promise",
}


def classify(text):
    if text.startswith("Your private"):
        return "mirror"
    if text.startswith("The cost"):
        return "consequence"
    return "unknown"


class V4ExperimentExecutionTests(unittest.TestCase):
    """Regression coverage for strict, one-dimension experiment execution."""
    def _experiment(self):
        return {
            "experiment_id": "exp_hook_test",
            "format": "reel",
            "vary_dimension": "hook_family",
            "variant_value": "consequence",
            "seed_combination": dict(SEED),
        }

    def test_builds_real_hook_only_variant_and_preserves_other_lines(self):
        control = [
            "Your private decisions reveal your standard.",
            "You keep making the same excuse.",
            "That pattern is costing you respect.",
            "Keep one promise today.",
        ]
        result = build_hook_family_variant(
            experiment=self._experiment(),
            seed_combination=SEED,
            actual_combination=SEED,
            script_lines=control,
            candidate_hook="The cost of your excuses is becoming your routine.",
            classify_hook=classify,
        )
        self.assertEqual(result["changed_dimensions"], ["hook_family"])
        self.assertEqual(result["variant_combination"]["hook_family"], "consequence")
        self.assertEqual(result["variant_script_lines"][1:], control[1:])
        self.assertEqual(result["status"], "generated_pending_quality_gates")
        self.assertFalse(result["eligible_for_publication"])

    def test_rejects_missing_actual_dimensions(self):
        incomplete = dict(SEED)
        incomplete["cta"] = None
        with self.assertRaisesRegex(ValueError, "unverified seed dimensions: cta"):
            validate_seed_match(SEED, incomplete)

    def test_rejects_seed_mismatch(self):
        actual = dict(SEED, visual="different_visual")
        with self.assertRaisesRegex(ValueError, "does not match seed"):
            validate_seed_match(SEED, actual)

    def test_rejects_candidate_that_does_not_match_target_family(self):
        with self.assertRaisesRegex(ValueError, "registered target family"):
            build_hook_family_variant(
                experiment=self._experiment(),
                seed_combination=SEED,
                actual_combination=SEED,
                script_lines=["Your private decisions reveal your standard.", "Keep your word."],
                candidate_hook="A completely unclassified hook.",
                classify_hook=classify,
            )

    def test_rejects_wrong_experiment_dimension(self):
        experiment = dict(self._experiment(), vary_dimension="visual")
        with self.assertRaisesRegex(ValueError, "hook_family experiments only"):
            build_hook_family_variant(
                experiment=experiment, seed_combination=SEED,
                actual_combination=SEED,
                script_lines=["Your private decisions reveal your standard."],
                candidate_hook="The cost of your excuses is becoming your routine.",
                classify_hook=classify,
            )

    def test_rejects_registered_seed_drift(self):
        experiment = self._experiment()
        experiment["seed_combination"]["cta"] = "different_cta"
        with self.assertRaisesRegex(ValueError, "Registered experiment seed"):
            build_hook_family_variant(
                experiment=experiment, seed_combination=SEED,
                actual_combination=SEED,
                script_lines=["Your private decisions reveal your standard."],
                candidate_hook="The cost of your excuses is becoming your routine.",
                classify_hook=classify,
            )


if __name__ == "__main__":
    unittest.main()
