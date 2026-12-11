import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import v4_media_acceptance as acceptance


class MediaAcceptanceTests(unittest.TestCase):
    def _fixture(self, root):
        retention = root / "sample_retention.json"
        retention.write_text(json.dumps({
            "predicted_duration": 13.5,
            "actual_creative_provenance": {
                "verified_from_actual_script": True,
                "script_lines": [
                    "YOU KNOW WHAT THIS IS.",
                    "Repeated weakness becomes regret.",
                    "That is the price.",
                    "Pay attention.",
                ],
            },
            "experiment_execution": {
                "quality_gate_evidence": {"actual_tts_duration_seconds": 12.38}
            },
        }), encoding="utf-8")
        (root / "sample.mp4").write_bytes(b"mock mp4")
        return retention

    def _mock_media_probe(self):
        return {
            "container_duration_seconds": 12.4,
            "video_duration_seconds": 12.4,
            "audio_duration_seconds": 12.38,
            "audio_video_delta_seconds": 0.02,
        }

    def test_ordered_word_coverage_is_case_and_punctuation_insensitive(self):
        score = acceptance._ordered_token_coverage(
            "YOU KNOW WHAT THIS IS.", "you know, what this is."
        )
        self.assertEqual(score, 1.0)

    def test_two_to_homophone_is_phonetic_match_but_literal_difference_is_audited(self):
        stats = acceptance._ordered_token_match_stats(
            "Two became normal.", "To became normal."
        )
        self.assertAlmostEqual(stats["literal_coverage"], 2 / 3)
        self.assertEqual(stats["phonetic_coverage"], 1.0)
        self.assertEqual(stats["homophone_substitutions"], [{
            "expected": "two",
            "recognized": "to",
            "match_type": "explicit_homophone",
            "pronunciation_equivalent": True,
        }])

    def test_non_homophone_substitution_does_not_receive_phonetic_credit(self):
        stats = acceptance._ordered_token_match_stats(
            "Two became normal.", "Three became normal."
        )
        self.assertAlmostEqual(stats["phonetic_coverage"], 2 / 3)
        self.assertEqual(stats["homophone_substitutions"], [])

    def test_missing_transcript_blocks_acceptance(self):
        with tempfile.TemporaryDirectory() as temp:
            retention = self._fixture(Path(temp))
            with patch.object(acceptance, "_probe_media", return_value=self._mock_media_probe()):
                with self.assertRaisesRegex(RuntimeError, "no recognized speech"):
                    acceptance.verify_media(retention, transcriber=lambda *_: {"transcript": ""})

    def test_one_point_one_second_estimate_delta_is_diagnostic_not_false_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            retention = self._fixture(Path(temp))
            transcript = "You know what this is. Repeated weakness becomes regret. That is the price. Pay attention."
            with patch.object(acceptance, "_probe_media", return_value=self._mock_media_probe()):
                result = acceptance.verify_media(
                    retention,
                    transcriber=lambda *_: {"transcript": transcript, "engine": "test"},
                )
            self.assertEqual(result["status"], "passed")
            self.assertEqual(result["duration_policy"]["predicted_vs_actual_video_delta_seconds"], 1.1)
            self.assertTrue(result["duration_policy"]["predicted_duration_is_not_used_as_a_hard_gate"])

    def test_homophone_transcript_passes_without_changing_thresholds(self):
        with tempfile.TemporaryDirectory() as temp:
            retention = self._fixture(Path(temp))
            metadata = json.loads(retention.read_text(encoding="utf-8"))
            metadata["actual_creative_provenance"]["script_lines"] = [
                "YOU KEEP LOWERING IT.",
                "Two became normal.",
                "Normal became identity.",
                "That is how it happens.",
            ]
            retention.write_text(json.dumps(metadata), encoding="utf-8")
            transcript = "You keep lowering it. To became normal. Normal became identity. That is how it happens."
            with patch.object(acceptance, "_probe_media", return_value=self._mock_media_probe()):
                result = acceptance.verify_media(
                    retention,
                    transcriber=lambda *_: {"transcript": transcript, "engine": "test"},
                )
            self.assertEqual(result["status"], "passed")
            self.assertAlmostEqual(result["speech_line_checks"][1]["ordered_word_coverage"], 2 / 3, places=4)
            self.assertEqual(result["speech_line_checks"][1]["phonetic_ordered_word_coverage"], 1.0)
            self.assertTrue(result["speech_line_checks"][1]["passed"])
            self.assertEqual(result["speech_matching_policy"]["thresholds_unchanged"], {
                "supporting_line": 0.70,
                "hook_and_cta": 0.78,
                "overall": 0.82,
            })
            self.assertEqual(result["speech_overall_literal_word_coverage"], 0.9333)
            self.assertEqual(result["speech_overall_ordered_word_coverage"], 1.0)

    def test_audio_video_mismatch_blocks_acceptance(self):
        with tempfile.TemporaryDirectory() as temp:
            retention = self._fixture(Path(temp))
            with patch.object(acceptance, "_probe_media", return_value={
                "container_duration_seconds": 12.4,
                "video_duration_seconds": 12.4,
                "audio_duration_seconds": 12.0,
                "audio_video_delta_seconds": 0.4,
            }):
                with self.assertRaisesRegex(RuntimeError, "Audio/video duration mismatch"):
                    acceptance.verify_media(
                        retention,
                        transcriber=lambda *_: {"transcript": "unused"},
                    )


if __name__ == "__main__":
    unittest.main()
