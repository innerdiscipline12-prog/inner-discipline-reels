"""Unit tests for V35 external visual acquisition."""
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

import external_footage as visual


class ExternalFootageTests(unittest.TestCase):
    def test_http_error_body_is_reported_without_leaking_pixabay_key_or_url(self):
        secret = "pixabay-secret-test-value"
        error_body = b"Invalid API key: pixabay-secret-test-value"
        error = urllib.error.HTTPError(
            "https://pixabay.com/api/videos/?key=pixabay-secret-test-value&q=test",
            403, "Forbidden", {}, None,
        )
        error.read = lambda size=-1: error_body
        with patch.object(visual.urllib.request, "urlopen", side_effect=error):
            with self.assertRaises(RuntimeError) as caught:
                visual._request_json(
                    "https://pixabay.com/api/videos/?key=" + secret,
                    sensitive_values=(secret,),
                )
        message = str(caught.exception)
        self.assertIn("HTTP 403", message)
        self.assertIn("Invalid API key", message)
        self.assertNotIn(secret, message)
        self.assertNotIn("pixabay.com/api/videos", message)

    def test_training_action_metadata_rejects_gym_only_and_accepts_deadlift(self):
        self.assertFalse(visual.has_explicit_training_action("man, male, gym, workout, fitness"))
        self.assertTrue(visual.has_explicit_training_action("man, male, gym, deadlift, barbell"))

    def test_repeated_choices_theme_requests_action_specific_training_footage(self):
        class Script:
            mood = "dangerous"
            cover = "SAME CHOICES"
            lines = ["The same choice returns.", "The same result follows."]
            title = "SAME CHOICES | INNER DISCIPLINE"
            task = "Show one continuous, controlled strength-training repetition."

        with patch.dict(os.environ, {"INNER_DISCIPLINE_CREATIVE_THEME": "repeated_choices"}):
            self.assertEqual(visual.build_search_query(Script()), "man weightlifting gym repetition")

    def test_visual_action_gate_rejects_missing_action_metadata(self):
        ok, reason = visual.verify_visible_training_action(
            "unused.mp4", require_action_tags=True, tags="man, gym, workout"
        )
        self.assertFalse(ok)
        self.assertIn("missing explicit training-action metadata", reason)

    def test_build_search_query_uses_script_context_and_mood(self):
        class Script:
            mood = "broken"
            cover = "SAME PATTERN"
            lines = ["You keep avoiding the truth when you are alone."]
            title = "A hard reset"
            task = ""

        query = visual.build_search_query(Script())
        self.assertTrue(query.startswith("man walking alone"))
        self.assertIn("pattern", query)
        self.assertLessEqual(len(query), 100)

    def test_build_search_query_rotates_away_from_recent_scene_queries(self):
        class Script:
            mood = "dangerous"
            cover = "KEEP GOING"
            lines = ["Train when nobody is watching."]
            title = ""
            task = ""

        history = {"items": [{"query": "gym workout training"}]}
        query = visual.build_search_query(Script(), history)
        self.assertTrue(query.startswith("man boxing training"))

    def test_pixabay_relevance_accepts_male_mood_matched_footage(self):
        candidate = {"tags": "man, male, boxing, training, dark, silhouette"}
        self.assertGreaterEqual(
            visual._pixabay_visual_relevance_score(candidate, "dangerous"),
            visual.PIXABAY_MIN_RELEVANCE_SCORE,
        )

    def test_pixabay_relevance_rejects_missing_male_or_mood_context(self):
        female_gym = {"tags": "woman, fitness, gym, workout"}
        generic_man = {"tags": "man, portrait, person"}
        unrelated_man = {"tags": "man, dance, party, celebration"}
        self.assertEqual(visual._pixabay_visual_relevance_score(female_gym, "dangerous"), -1)
        self.assertEqual(visual._pixabay_visual_relevance_score(generic_man, "dangerous"), -1)
        self.assertEqual(visual._pixabay_visual_relevance_score(unrelated_man, "dangerous"), -1)

    def test_candidate_ranking_avoids_recent_creators_when_alternatives_exist(self):
        def candidate(clip_id, creator, score_height):
            return {
                "provider": "pixabay", "id": clip_id, "creator": creator,
                "width": 1080, "height": score_height, "duration": 18,
            }

        recent = [{"creator": "blackmarketmusic"}]
        candidates = [
            candidate("same-creator", "BlackMarketMusic", 1920),
            candidate("new-creator-a", "creator_a", 1800),
            candidate("new-creator-b", "creator_b", 1700),
        ]
        ranked = visual._rank_diverse_candidates(candidates, recent)
        self.assertNotEqual(ranked[0]["creator"].casefold(), "blackmarketmusic")
        self.assertEqual({item["id"] for item in ranked[:2]}, {"new-creator-a", "new-creator-b"})

    def test_candidate_ranking_rotates_within_strong_quality_pool(self):
        candidates = [
            {"provider": "pixabay", "id": str(i), "creator": "creator_" + str(i),
             "width": 1080, "height": 1900 - i * 10, "duration": 18}
            for i in range(4)
        ]
        first = visual._rank_diverse_candidates(candidates, [])
        second = visual._rank_diverse_candidates(candidates, [{"id": "old"}])
        self.assertNotEqual(first[0]["id"], second[0]["id"])

    def test_pixabay_response_normalises_best_portrait_rendition(self):
        item = {
            "id": 123,
            "pageURL": "https://pixabay.com/videos/example-123/",
            "user": "creator",
            "tags": "man, male, gym, workout, training",
            "duration": 18,
            "videos": {
                "large": {"url": "https://cdn.example/landscape.mp4", "width": 1920, "height": 1080},
                "medium": {"url": "https://cdn.example/portrait.mp4", "width": 1080, "height": 1920},
            },
        }
        result = visual._normalise_pixabay(item)
        self.assertEqual(result["download_url"], "https://cdn.example/portrait.mp4")
        self.assertEqual(result["provider"], "pixabay")
        self.assertIn("man", result["tags"])

    def test_pixabay_uses_broader_fallback_when_primary_has_no_hits(self):
        item = {
            "id": 456,
            "pageURL": "https://pixabay.com/videos/example-456/",
            "user": "creator",
            "duration": 14,
            "videos": {
                "medium": {
                    "url": "https://cdn.example/fallback.mp4",
                    "width": 1280,
                    "height": 720,
                }
            },
        }
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(
                visual, "_request_json",
                side_effect=[{"hits": []}, {"hits": [item]}],
            ) as request:
                candidates, cache, cached = visual._pixabay_search(
                    "gym workout", "test-key", Path(temp) / "cache.json",
                    fallback_query="fitness",
                )
            self.assertEqual(request.call_count, 2)
            self.assertEqual(candidates[0]["id"], "456")
            self.assertEqual(candidates[0]["provider"], "pixabay")
            self.assertIn("pixabay:gym workout", cache)
            self.assertIn("pixabay:fitness", cache)

    def test_pixabay_prefers_usable_landscape_over_too_small_portrait_rendition(self):
        item = {
            "id": 789,
            "pageURL": "https://pixabay.com/videos/example-789/",
            "user": "creator",
            "duration": 18,
            "videos": {
                "large": {
                    "url": "https://cdn.example/landscape.mp4",
                    "width": 1920,
                    "height": 1080,
                },
                "medium": {
                    "url": "https://cdn.example/undersized-portrait.mp4",
                    "width": 480,
                    "height": 854,
                },
            },
        }
        result = visual._normalise_pixabay(item)
        self.assertEqual(result["download_url"], "https://cdn.example/landscape.mp4")
        self.assertGreaterEqual(visual._candidate_score(result), 0)

    def test_recent_asset_is_not_selected_twice(self):
        class Script:
            mood = "broken"
            cover = "ALONE"
            lines = ["A man alone faces the truth."]
            title = ""
            task = ""

        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            history = {
                "recent_ids": ["pixabay:123"],
                "recent_hashes": [],
                "items": [],
            }
            (temp / "history.json").write_text(json.dumps(history), encoding="utf-8")
            fake_result = {
                "provider": "pixabay",
                "id": "123",
                "download_url": "https://cdn.example/clip.mp4",
                "source_url": "https://pixabay.com/videos/example/",
                "creator": "creator",
                "creator_url": "",
                "width": 1080,
                "height": 1920,
                "duration": 18,
                "license": "Pixabay Content License",
            }
            with patch.dict(os.environ, {"PIXABAY_API_KEY": "test-key", "PEXELS_API_KEY": ""}):
                with patch.object(visual, "_pixabay_search", return_value=([fake_result], {}, False)):
                    selected = visual.acquire_external_footage(
                        Script(), temp, temp / "cache.json", temp / "history.json"
                    )
            self.assertIsNone(selected)

    def test_no_key_uses_local_fallback_without_network(self):
        class Script:
            mood = "broken"
            cover = ""
            lines = []
            title = ""
            task = ""

        with tempfile.TemporaryDirectory() as temp:
            with patch.dict(os.environ, {"PIXABAY_API_KEY": "", "PEXELS_API_KEY": ""}):
                with patch.object(visual, "_request_json", side_effect=AssertionError("network called")):
                    result = visual.acquire_external_footage(
                        Script(), temp, Path(temp) / "cache.json", Path(temp) / "history.json"
                    )
            self.assertIsNone(result)

    def test_download_rejects_non_mp4_and_cleans_partial_file(self):
        class FakeResponse:
            headers = {"Content-Type": "video/mp4"}
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self, size=-1):
                if not hasattr(self, "done"):
                    self.done = True
                    return b"not-an-mp4" * 20000
                return b""

        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "bad.mp4"
            with patch.object(visual.urllib.request, "urlopen", return_value=FakeResponse()):
                with self.assertRaisesRegex(ValueError, "MP4 container signature"):
                    visual._download_video(
                        {"download_url": "https://cdn.example/bad.mp4"}, dest
                    )
            self.assertFalse(dest.exists())
            self.assertFalse(Path(str(dest) + ".part").exists())


    def test_download_rejects_mp4_that_ffmpeg_cannot_decode(self):
        class FakeResponse:
            headers = {"Content-Type": "video/mp4"}
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self, size=-1):
                if not hasattr(self, "done"):
                    self.done = True
                    return bytes.fromhex("000000186674797069736f6d") + (b"x" * 120000)
                return b""

        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "undecodable.mp4"
            with patch.object(visual.urllib.request, "urlopen", return_value=FakeResponse()):
                with patch.object(
                    visual, "validate_video_first_frame",
                    return_value=(False, "invalid data found"),
                ):
                    with self.assertRaisesRegex(ValueError, "failed FFmpeg first-frame decode"):
                        visual._download_video(
                            {"download_url": "https://cdn.example/undecodable.mp4"}, dest
                        )
            self.assertFalse(dest.exists())
            self.assertFalse(Path(str(dest) + ".part").exists())


if __name__ == "__main__":
    unittest.main()
