import unittest

from v4_integration_policy import (
    env_enabled,
    publication_block_reason,
    v4_feedback_enabled,
    v4_generation_enabled,
)


class V4IntegrationPolicyTests(unittest.TestCase):
    def test_generation_and_feedback_are_disabled_when_unset(self):
        self.assertFalse(v4_generation_enabled({}))
        self.assertFalse(v4_feedback_enabled({}))

    def test_switches_require_explicit_truthy_value(self):
        for value in ("1", "true", "TRUE", "yes", "on"):
            self.assertTrue(env_enabled("FLAG", {"FLAG": value}))
        for value in ("", "false", "0", "enabled", "tru"):
            self.assertFalse(env_enabled("FLAG", {"FLAG": value}))

    def test_experiment_requires_explicit_publication_eligibility(self):
        self.assertIn(
            "explicitly true",
            publication_block_reason({"experiment_id": "exp-1"}),
        )
        self.assertIn(
            "explicitly true",
            publication_block_reason({
                "experiment_id": "exp-1", "eligible_for_publication": False,
            }),
        )
        self.assertIsNone(publication_block_reason({
            "experiment_id": "exp-1", "eligible_for_publication": True,
        }))

    def test_malformed_experiment_without_id_is_rejected(self):
        self.assertIn(
            "no experiment_id",
            publication_block_reason({"is_experiment": True, "eligible_for_publication": False}),
        )

    def test_eligibility_without_experiment_id_is_rejected(self):
        self.assertIn(
            "without an experiment_id",
            publication_block_reason({"eligible_for_publication": True}),
        )

    def test_ordinary_v33_media_remains_publishable(self):
        self.assertIsNone(publication_block_reason({
            "title": "Ordinary V33 Reel",
        }))


if __name__ == "__main__":
    unittest.main()
