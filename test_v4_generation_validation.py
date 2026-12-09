import unittest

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


if __name__ == "__main__":
    unittest.main()
