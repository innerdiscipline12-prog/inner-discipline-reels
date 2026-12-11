import unittest
from pathlib import Path

import v4_generation_validation as validation


class V4GenerationValidationTests(unittest.TestCase):
    def test_twenty_consecutive_selections_are_novel_and_unique(self):
        result = validation.run_validation()
        self.assertEqual(result["runs"], 20)
        self.assertEqual(result["unique_candidates"], 20)
        self.assertEqual(result["publisher_invoked"], False)
        self.assertEqual(result["rendering_performed"], False)

    def test_validation_checks_real_generator_guardrail_wiring(self):
        result = validation.run_validation()
        self.assertEqual(result["v33_wiring"], "present")
        self.assertEqual(result["exploration_adjustment"], 0.0)

    def test_v4_generation_is_explicitly_opt_in_and_v33_falls_back(self):
        source = (Path(__file__).resolve().parent / "generate.py").read_text(encoding="utf-8")
        self.assertIn("V4_GENERATION_ENABLED = v4_generation_enabled()", source)
        self.assertIn('V4_CREATIVE_BUNDLE = {"briefs": {"reel": {}}}', source)
        self.assertIn("if V4_GENERATION_ENABLED else 0.0", source)
        self.assertIn("if not V4_GENERATION_ENABLED:", source)
        self.assertIn("V4 EXPERIMENT EXECUTION DISABLED: V33 control retained.", source)

    def test_v4_reel_brief_is_connected_without_replacing_v33(self):
        source = (Path(__file__).resolve().parent / "generate.py").read_text(encoding="utf-8")
        self.assertIn("V4_CREATIVE_BUNDLE =", source)
        self.assertIn('V4_REEL_BRIEF = V4_CREATIVE_BUNDLE["briefs"]["reel"]', source)
        self.assertIn("performance_intelligence_v4.candidate_adjustment(", source)
        self.assertIn("reconcile_creative_brief(", source)
        self.assertIn("rendered_retention", source)
        self.assertIn('"actual_v33_script": lines', (Path(__file__).resolve().parent / "v4_experiment_artifact_reconciliation.py").read_text(encoding="utf-8"))
        self.assertIn('"rendered_by": "existing_v33_reel_pipeline"', source)
        self.assertIn('"publishing_enabled": False', source)
        self.assertIn("V33 SCRIPT RETENTION/ORIGINALITY BLOCKED GENERATION", source)
        self.assertIn("V33 SCRIPT QUALITY PREFLIGHT FAILED", source)


if __name__ == "__main__":
    unittest.main()
