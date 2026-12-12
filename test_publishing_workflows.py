from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parent


class PublishingWorkflowContractTests(unittest.TestCase):
    def test_manual_generator_publish_is_explicit_opt_in(self):
        workflow = (ROOT / ".github/workflows/run.yml").read_text(encoding="utf-8")
        self.assertIn("publish_after_generation:", workflow)
        self.assertIn("default: false", workflow)
        self.assertIn("' [publish]' || ''", workflow)

    def test_production_push_generation_requires_explicit_marker(self):
        workflow = (ROOT / ".github/workflows/run.yml").read_text(encoding="utf-8")
        self.assertEqual(workflow.count("contains(github.event.head_commit.message, '[run-generator]')"), 4)
        self.assertIn("github.event_name == 'schedule'", workflow)
        self.assertIn("github.event_name == 'workflow_dispatch'", workflow)

    def test_v4_visual_acquisition_never_exposes_pixabay_secret_to_pull_requests(self):
        workflow = (ROOT / ".github/workflows/v4-performance-intelligence.yml").read_text(encoding="utf-8")
        self.assertIn("if: github.event_name == 'push'", workflow)
        self.assertIn("PIXABAY_API_KEY: ${{ secrets.PIXABAY_API_KEY }}", workflow)

    def test_automatic_publisher_accepts_schedule_or_explicit_manual_opt_in(self):
        workflow = (ROOT / ".github/workflows/facebook-publish.yml").read_text(encoding="utf-8")
        self.assertIn("github.event.workflow_run.event == 'schedule'", workflow)
        self.assertIn("github.event.workflow_run.event == 'workflow_dispatch'", workflow)
        self.assertIn("contains(github.event.workflow_run.display_title, '[publish]')", workflow)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", workflow)
        self.assertIn("github.event.workflow_run.head_branch == 'main'", workflow)
        self.assertIn('GENERATOR_EVENT: ${{ github.event.workflow_run.event }}', workflow)

    def test_manual_recovery_targets_both_platforms_with_explicit_confirmation(self):
        workflow = (ROOT / ".github/workflows/facebook-manual-publish.yml").read_text(encoding="utf-8")
        self.assertIn("confirm_publish:", workflow)
        self.assertIn("default: false", workflow)
        self.assertIn("if: inputs.confirm_publish == true", workflow)
        self.assertIn("name: Publish Reel to Facebook", workflow)
        self.assertIn("name: Publish Reel to Instagram", workflow)
        self.assertIn("id: publish_facebook", workflow)
        self.assertIn("id: publish_instagram", workflow)
        self.assertIn("published_reels.json", workflow)
        self.assertIn("published_instagram_reels.json", workflow)
        self.assertIn("steps.publish_facebook.outcome != 'success'", workflow)
        self.assertIn("steps.publish_instagram.outcome != 'success'", workflow)


if __name__ == "__main__":
    unittest.main()
