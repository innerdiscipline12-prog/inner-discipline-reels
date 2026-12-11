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

    def test_ordered_word_coverage_is_case_and_punctuation_insensitive(self):
        score = acceptance._ordered_token_coverage(
            "YOU KNOW WHAT THIS IS.", "you know, what this is."
        )
        self.assertEqual(score, 1.0)

    def test_missing_transcript_blocks_acceptance(self):
        with tempfile.TemporaryDirectory() as temp:
            retention = self._fixture(Path(temp))
            with patch.object(acceptance, "_probe_media", return_value={
                "container_duration_seconds": 12.4,
                "video_duration_seconds": 12.4,
                "audio_duration_seconds": 12.38,
                "audio_video_delta_seconds": 0.02,
            }):
                with self.assertRaisesRegex(RuntimeError, "no recognized speech"):
                    acceptance.verify_media(retention, transcriber=lambda *_: {"transcript": ""})

    def test_one_point_one_second_estimate_delta_is_diagnostic_not_false_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            retention = self._fixture(Path(temp))
            transcript = "You know what this is. Repeated weakness becomes regret. That is the price. Pay attention."
            with patch.object(acceptance, "_probe_media", return_value={
                "container_duration_seconds": 12.4,
                "video_duration_seconds": 12.4,
                "audio_duration_seconds": 12.38,
                "audio_video_delta_seconds": 0.02,
            }):
                result = acceptance.verify_media(
                    retention,
                    transcriber=lambda *_: {"transcript": transcript, "engine": "test"},
                )
            self.assertEqual(result["status"], "passed")
            self.assertEqual(result["duration_policy"]["predicted_vs_actual_video_delta_seconds"], 1.1)
            self.assertTrue(result["duration_policy"]["predicted_duration_is_not_used_as_a_hard_gate"])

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
