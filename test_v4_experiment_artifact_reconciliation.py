import json
import tempfile
import unittest
from pathlib import Path

from v4_experiment_artifact_reconciliation import reconcile_creative_brief


class CreativeBriefReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.mp4 = self.root / "sample.mp4"
        self.mp4.write_bytes(b"rendered-media")
        self.script = ["YOU KNOW WHAT THIS IS.", "Repeated weakness becomes regret.", "Pay attention."]
        self.script_path = self.root / "sample_script.txt"
        self.script_path.write_text("\n".join(self.script), encoding="utf-8")
        self.retention_path = self.root / "sample_retention.json"
        self.dimensions = {
            "hook_family": "mirror",
            "creative_angle": "consistency",
            "visual": "bg6.mp4",
            "cta": "Pay attention.",
        }
        self.execution = {
            "experiment_id": "exp-test",
            "quality_gates_passed": True,
            "eligible_for_publication": False,
            "changed_dimensions": ["hook_family"],
            "actual_variant_combination": self.dimensions,
        }
        self.retention = {
            "run_id": "run-test",
            "experiment_id": "exp-test",
            "actual_creative_provenance": {
                "verified_from_actual_script": True,
                "script_lines": self.script,
                "actual_experiment_dimensions": self.dimensions,
            },
            "experiment_execution": self.execution,
        }
        self.retention_path.write_text(json.dumps(self.retention), encoding="utf-8")
        self.brief = {
            "format": "reel",
            "v4_brief": {
                "rendered": False,
                "structure": {
                    "hook": "A different planned hook.",
                    "cta": "A different planned CTA.",
                },
            },
            "publishing_enabled": False,
        }

    def tearDown(self):
        self.temp.cleanup()

    def test_reconciles_rendered_artifact_without_claiming_brief_was_used_verbatim(self):
        from v4_experiment_artifact_reconciliation import reconcile_creative_brief
        result = reconcile_creative_brief(self.brief, self.retention, self.mp4, self.script)
        self.assertTrue(result["rendered"])
        self.assertEqual(result["render_status"], "rendered")
        self.assertEqual(result["actual_v33_script"], self.script)
        self.assertEqual(result["experiment_id"], "exp-test")
        self.assertFalse(result["v4_brief"]["rendered"])
        self.assertEqual(result["v4_brief"]["application_status"], "direction_only_not_verbatim")
        self.assertFalse(result["brief_reconciliation"]["planned_brief_rendered_verbatim"])
        self.assertFalse(result["publishing_enabled"])

    def test_rejects_script_retention_disagreement(self):
        bad = dict(self.retention)
        bad["actual_creative_provenance"] = dict(self.retention["actual_creative_provenance"])
        bad["actual_creative_provenance"]["script_lines"] = ["wrong hook"]
        with self.assertRaisesRegex(ValueError, "does not match the actual V33 script"):
            reconcile_creative_brief(self.brief, bad, self.mp4, self.script)

    def test_rejects_more_than_one_changed_dimension(self):
        bad = dict(self.retention)
        bad["experiment_execution"] = dict(self.execution, changed_dimensions=["hook_family", "cta"])
        with self.assertRaisesRegex(ValueError, "hook_family only"):
            reconcile_creative_brief(self.brief, bad, self.mp4, self.script)

    def test_rejects_missing_mp4(self):
        with self.assertRaisesRegex(ValueError, "missing or empty"):
            reconcile_creative_brief(self.brief, self.retention, self.root / "missing.mp4", self.script)


if __name__ == "__main__":
    unittest.main()
