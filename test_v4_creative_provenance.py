import unittest
from types import SimpleNamespace

from v4_creative_provenance import build_actual_creative_provenance


class ActualCreativeProvenanceTests(unittest.TestCase):
    def test_records_observable_v33_script_and_asset(self):
        script = SimpleNamespace(
            lines=["Your choices reveal your standard.", "Keep your promise."],
            category="self_control",
            v33_hook_family="mirror",
            cover="OWN YOUR CHOICES",
        )
        result = build_actual_creative_provenance(
            script, "backgrounds/quiet_workspace.mp4"
        )
        self.assertEqual(result["source"], "v33_render_inputs")
        self.assertTrue(result["verified_from_actual_script"])
        self.assertEqual(result["topic"], "self_control")
        self.assertEqual(result["hook_family"], "mirror")
        self.assertEqual(result["hook_text"], script.lines[0])
        self.assertEqual(result["script_lines"], script.lines)
        self.assertEqual(result["cover_text"], "OWN YOUR CHOICES")
        self.assertEqual(result["visual_asset"], "quiet_workspace.mp4")
        self.assertEqual(result["visual"], "quiet_workspace.mp4")
        self.assertEqual(result["cta"], "Keep your promise.")
        self.assertEqual(result["creative_angle"], "standards")
        self.assertEqual(result["unknown_dimensions"], [])
        self.assertTrue(result["experiment_eligible"])

    def test_angle_and_cta_come_from_actual_script_not_brief(self):
        script = SimpleNamespace(
            lines=["Your attention is being sold.", "Protect your focus."],
            category="attention",
            v33_hook_family="mirror",
        )
        result = build_actual_creative_provenance(script, "phone-away.mp4")
        self.assertEqual(result["creative_angle"], "attention")
        self.assertEqual(result["cta"], "Protect your focus.")
        self.assertEqual(result["actual_experiment_dimensions"]["visual"], "phone-away.mp4")

    def test_unknown_dimensions_are_not_invented(self):
        script = SimpleNamespace(lines=["A real hook."], category="focus")
        result = build_actual_creative_provenance(script)
        self.assertIsNone(result["hook_family"])
        self.assertIsNone(result["visual"])
        self.assertEqual(result["unknown_dimensions"], ["hook_family", "visual"])
        self.assertFalse(result["experiment_eligible"])
        self.assertIn("Missing actual V33 dimensions", result["experiment_ineligibility_reason"])

    def test_empty_script_is_not_marked_verified(self):
        result = build_actual_creative_provenance(SimpleNamespace(lines=[]))
        self.assertFalse(result["verified_from_actual_script"])
        self.assertIsNone(result["hook_text"])
        self.assertEqual(result["script_lines"], [])
        self.assertFalse(result["experiment_eligible"])


if __name__ == "__main__":
    unittest.main()
