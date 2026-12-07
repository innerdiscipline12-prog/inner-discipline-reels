"""Regression tests for resolving generator runs by workflow identity."""
import unittest

from publisher_run_resolver import resolve_generator_run


class ResolveGeneratorRunTests(unittest.TestCase):
    def setUp(self):
        self.runs = [
            {
                "id": 47861690390,
                "run_number": 764,
                "workflow_id": 231737270,
                "name": "INNER Discipline scheduled build (workflow_dispatch)",
                "head_branch": "main",
                "event": "workflow_dispatch",
                "conclusion": "success",
            },
            {
                "id": 47864995660,
                "run_number": 765,
                "workflow_id": 231737270,
                "name": "INNER Discipline scheduled build (push)",
                "head_branch": "main",
                "event": "push",
                "conclusion": "success",
            },
            {
                "id": 47865674915,
                "run_number": 3,
                "workflow_id": 444371643,
                "name": "INNER Discipline Facebook Manual Publisher",
                "head_branch": "main",
                "event": "workflow_dispatch",
                "conclusion": "failure",
            },
        ]

    def test_resolves_generator_run_number_despite_dynamic_name(self):
        run = resolve_generator_run(self.runs, 231737270, "764")
        self.assertEqual(run["id"], 47861690390)

    def test_resolves_internal_run_id(self):
        run = resolve_generator_run(self.runs, 231737270, "47861690390")
        self.assertEqual(run["run_number"], 764)

    def test_ignores_other_workflows_and_failed_runs(self):
        with self.assertRaisesRegex(ValueError, "Could not uniquely find"):
            resolve_generator_run(self.runs, 231737270, "3")

    def test_rejects_unsupported_generator_event(self):
        with self.assertRaisesRegex(ValueError, "Unsupported generator event"):
            resolve_generator_run(self.runs, 231737270, "765")

    def test_rejects_ambiguous_matches(self):
        duplicate = dict(self.runs[0], id=999, run_number=764)
        with self.assertRaisesRegex(ValueError, "Could not uniquely find"):
            resolve_generator_run(self.runs + [duplicate], 231737270, "764")


if __name__ == "__main__":
    unittest.main()
