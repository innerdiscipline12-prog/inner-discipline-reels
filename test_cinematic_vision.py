import base64
import io
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

import numpy as np

from cinematic_vision import (
    HARD_THRESHOLDS,
    _encode_frame_data_url,
    _extract_structured_result,
    _score_review,
    _call_gemini_interactions,
    rank_video_candidates,
)


def good_frame():
    yy, xx = np.indices((96, 96))
    values = 65 + ((xx * 7 + yy * 11) % 115)
    return np.stack([values, values, values], axis=2).astype(np.uint8)


def good_review(candidate_id, relevance=8.0, composition=8.0):
    return {
        "candidate_id": candidate_id,
        "scene_description": "A solitary man training in a dim, industrial gym.",
        "message_relevance": relevance,
        "action_match": 8.0,
        "emotional_fit": 8.0,
        "composition": composition,
        "cinematic_quality": 8.5,
        "brand_fit": 8.0,
        "risk_flags": [],
        "reason": "The visible action and lighting support the narration.",
    }


class CinematicVisionTests(unittest.TestCase):
    def test_selects_highest_scoring_candidate_after_technical_gate(self):
        def sampler(path):
            if path == "crushed.mp4":
                return [{"time_seconds": i, "image": np.zeros((96, 96, 3), dtype=np.uint8)} for i in range(4)]
            return [{"time_seconds": i, "image": good_frame()} for i in range(4)]

        def request(payload, api_key):
            self.assertEqual(api_key, "test-key")
            image_parts = [
                part for part in payload["input"]
                if part["type"] == "image"
            ]
            self.assertEqual(len(image_parts), 8)
            self.assertEqual(payload["model"], "gemini-3.8-flash")
            return {
                "candidates": [
                    good_review("1", relevance=7.0, composition=7.0),
                    good_review("2", relevance=9.5, composition=9.0),
                ]
            }

        result = rank_video_candidates(
            ["crushed.mp4", "scene-a.mp4", "scene-b.mp4"],
            script=type("Script", (), {
                "title": "Stay disciplined",
                "cover": "STAY READY",
                "category": "discipline",
                "mood": "dangerous",
                "task": "",
                "lines": ["Pressure reveals your standards."],
            })(),
            api_key="test-key",
            request_fn=request,
            frame_sampler=sampler,
        )

        self.assertTrue(result["passed"])
        self.assertEqual(result["selected_path"], "scene-b.mp4")
        self.assertEqual(result["candidates"][0]["reason"], "V1 technical gate: Source footage failed technical visual-quality checks.")
        self.assertEqual(result["candidates"][-1]["path"], "scene-b.mp4")

    def test_reviews_five_candidates_in_small_batches_and_ranks_them_together(self):
        calls = []

        def request(payload, api_key):
            image_count = sum(1 for part in payload["input"] if part["type"] == "image")
            calls.append(image_count)
            batch_number = len(calls)
            ids = {
                1: ["1", "2"],
                2: ["3", "4"],
                3: ["5"],
            }[batch_number]
            return {
                "candidates": [
                    good_review(candidate_id, relevance=9.5 if candidate_id == "5" else 7.0)
                    for candidate_id in ids
                ]
            }

        result = rank_video_candidates(
            ["scene-a.mp4", "scene-b.mp4", "scene-c.mp4", "scene-d.mp4", "scene-e.mp4"],
            script=type("Script", (), {"lines": ["Hold your standard under pressure"]})(),
            api_key="test-key",
            request_fn=request,
            frame_sampler=lambda path: [
                {"time_seconds": i, "image": good_frame()} for i in range(4)
            ],
        )

        self.assertEqual(calls, [8, 8, 4])
        self.assertEqual(len(result["candidates"]), 5)
        self.assertTrue(result["passed"])
        self.assertEqual(result["selected_path"], "scene-e.mp4")

    def test_rejects_candidate_below_any_hard_threshold(self):
        scores = {key: 9.0 for key in HARD_THRESHOLDS}
        scores["message_relevance"] = 5.9
        review = {
            "candidate_id": "1",
            **scores,
        }
        _, composite, accepted, failed = _score_review(review)
        self.assertGreater(composite, 6.5)
        self.assertFalse(accepted)
        self.assertEqual(failed, ["message_relevance"])

    def test_rejects_all_candidates_when_visual_fit_is_weak(self):
        def request(payload, api_key):
            return {"candidates": [good_review("1", relevance=4.0)]}

        result = rank_video_candidates(
            ["scene.mp4"],
            script=type("Script", (), {"lines": ["Discipline under pressure"]})(),
            api_key="test-key",
            request_fn=request,
            frame_sampler=lambda path: [
                {"time_seconds": i, "image": good_frame()} for i in range(4)
            ],
        )
        self.assertFalse(result["passed"])
        self.assertIsNone(result["selected_path"])

    def test_missing_api_key_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError, "GEMINI_API_KEY is missing"):
            rank_video_candidates(["scene.mp4"], script=object(), api_key="")

    def test_requires_review_for_every_technically_valid_candidate(self):
        def request(payload, api_key):
            return {"candidates": []}

        with self.assertRaisesRegex(RuntimeError, "did not review every"):
            rank_video_candidates(
                ["scene.mp4"],
                script=type("Script", (), {"lines": ["Discipline"]})(),
                api_key="test-key",
                request_fn=request,
                frame_sampler=lambda path: [
                    {"time_seconds": i, "image": good_frame()} for i in range(4)
                ],
            )


    def test_retries_transient_gemini_503_then_succeeds(self):
        error = urllib.error.HTTPError(
            "https://example.test", 503, "Service Unavailable",
            {"Retry-After": "3"}, io.BytesIO(b'{"error":"busy"}')
        )
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"status":"completed"}'
        with patch("cinematic_vision.urllib.request.urlopen", side_effect=[error, response]) as urlopen:
            with patch("cinematic_vision.time.sleep") as sleep:
                result = _call_gemini_interactions(
                    {"model": "gemini-3.8-flash", "input": [], "store": False},
                    "test-key",
                )
        self.assertEqual(result, {"status": "completed"})
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once_with(3.0)

    def test_encodes_rgb_frame_as_jpeg_data_url(self):
        data_url = _encode_frame_data_url(good_frame())
        prefix, encoded = data_url.split(",", 1)
        self.assertEqual(prefix, "data:image/jpeg;base64")
        self.assertTrue(base64.b64decode(encoded).startswith(b"\xff\xd8"))

    def test_extracts_gemini_interactions_output_text(self):
        response = {
            "steps": [{
                "type": "model_output",
                "content": [{
                    "type": "text",
                    "text": '{"candidates": []}',
                }],
            }]
        }
        self.assertEqual(_extract_structured_result(response), {"candidates": []})

    def test_extracts_gemini_top_level_output_text(self):
        response = {"output_text": '{"candidates": []}'}
        self.assertEqual(_extract_structured_result(response), {"candidates": []})

    def test_rejects_out_of_range_model_scores(self):
        review = {key: 8.0 for key in HARD_THRESHOLDS}
        review["cinematic_quality"] = 11
        with self.assertRaisesRegex(ValueError, "between 0 and 10"):
            _score_review(review)


if __name__ == "__main__":
    unittest.main()
