import json
import os
import tempfile
import unittest
from unittest.mock import patch

import facebook_feedback as fb


class FeedbackTests(unittest.TestCase):
    def test_retention_curve_and_record(self):
        metrics = {
            "data": [
                {"name": "fb_reels_total_plays", "values": [{"value": 1000}]},
                {"name": "post_video_avg_time_watched", "values": [{"value": 5500}]},
                {"name": "post_video_retention_graph", "values": [{"value": [100, 80, 60, 40]}]},
                {"name": "post_video_followers", "values": [{"value": 20}]},
                {"name": "post_video_likes_by_reaction_type", "values": [{"value": {"like": 100, "love": 10}}]},
                {"name": "post_video_social_actions", "values": [{"value": {"comments": 15, "shares": 25}}]},
            ]
        }
        item = {
            "video_id": "123",
            "category": "dangerous",
            "hook_family": "mirror",
            "predicted_duration": 12.0,
        }
        row = fb.build_record(item, metrics)
        self.assertEqual(row["plays"], 1000)
        self.assertAlmostEqual(row["average_watch_time"], 5.5)
        self.assertAlmostEqual(row["average_watch_pct"], 5.5 / 12.0)
        self.assertEqual(row["completion_rate"], 40.0)
        self.assertEqual(row["likes"], 110.0)
        self.assertEqual(row["social_actions"], 40.0)
        self.assertAlmostEqual(row["follow_rate"], 0.02)

    def test_fetch_uses_only_verified_metrics_and_lifetime(self):
        with patch.dict(fb.os.environ, {fb.TOKEN_ENV: "test"}, clear=False):
            with patch.object(fb, "api_get", return_value={"data": []}) as mocked:
                fb.fetch_reel("123", ["fb_reels_total_plays"])
        path, params = mocked.call_args.args
        self.assertEqual(path, "123/video_insights")
        self.assertEqual(params["period"], "lifetime")
        self.assertEqual(params["metric"], "fb_reels_total_plays")
        # The token must be passed to Meta for authentication. The collector
        # must not print it; this unit test only verifies the request payload.
        self.assertEqual(params["access_token"], "test")

    def test_discovery_probes_metrics_individually_and_keeps_supported(self):
        registry = [{"video_id": "old"}, {"video_id": "latest"}]

        def fake_api(path, params):
            metric = params["metric"]
            if metric == "post_video_followers":
                raise fb.MetaAPIError(
                    "Invalid metric", status=400,
                    payload={"error": {"message": "Invalid metric", "code": 100}},
                )
            return {"data": [{"name": metric, "value": 1}]}

        with patch.dict(fb.os.environ, {fb.TOKEN_ENV: "test"}, clear=False):
            with patch.object(fb, "api_get", side_effect=fake_api) as mocked:
                result = fb.discover_supported_metrics(registry)

        self.assertEqual(result["probe_video_id"], "latest")
        self.assertIn("fb_reels_total_plays", result["supported_metrics"])
        self.assertNotIn("post_video_followers", result["supported_metrics"])
        self.assertEqual(len(mocked.call_args_list), len(fb.REEL_METRICS))

    def test_discovery_skips_reel_with_nonexistent_object_edge(self):
        registry = [{"video_id": "good"}, {"video_id": "bad"}]

        def fake_api(path, params):
            if path.startswith("good/"):
                return {"data": []}
            raise fb.MetaAPIError(
                "Object does not exist", status=400,
                payload={"error": {"message": "Object does not exist", "code": 100, "error_subcode": 33}},
            )

        with patch.dict(fb.os.environ, {fb.TOKEN_ENV: "test"}, clear=False):
            with patch.object(fb, "api_get", side_effect=fake_api):
                result = fb.discover_supported_metrics(registry)

        self.assertEqual(result["probe_video_id"], "good")
        self.assertEqual(result["supported_metrics"], fb.REEL_METRICS)

    def test_api_get_preserves_meta_http_error_details(self):
        import urllib.error

        payload = (
            b'{"error":{"message":"Invalid parameter","type":"OAuthException",'
            b'"code":100,"error_subcode":12345}}'
        )
        error = urllib.error.HTTPError(
            "https://graph.facebook.com/v27.0/123/video_insights",
            400, "Bad Request", {}, None,
        )
        error.read = lambda: payload
        with patch("facebook_feedback.urllib.request.urlopen", side_effect=error):
            with self.assertRaises(fb.MetaAPIError) as raised:
                fb.api_get("123/video_insights", {"metric": "x", "period": "lifetime"})
        self.assertEqual(raised.exception.status, 400)
        self.assertEqual(raised.exception.code, 100)
        self.assertEqual(raised.exception.subcode, 12345)
        self.assertIn("Invalid parameter", str(raised.exception))

    def test_collect_preserves_old_history_and_fails_when_every_reel_fails(self):
        registry = [
            {"video_id": "one", "published_at": "2026-11-20T00:00:00Z"},
            {"video_id": "two", "published_at": "2026-11-19T00:00:00Z"},
        ]
        history = [{"video_id": "old", "published_at": "2026-11-18T00:00:00Z"}]

        with tempfile.TemporaryDirectory() as tmp:
            registry_path = os.path.join(tmp, "published.json")
            history_path = os.path.join(tmp, "history.json")
            fb.save_json(registry_path, registry)
            fb.save_json(history_path, history)

            def fake_discovery(rows):
                return {"probe_video_id": "two", "supported_metrics": ["fb_reels_total_plays"], "rejected_metrics": []}

            with patch.object(fb, "REGISTRY_FILE", registry_path), \
                 patch.object(fb, "HISTORY_FILE", history_path), \
                 patch.dict(fb.os.environ, {fb.TOKEN_ENV: "test"}, clear=False), \
                 patch.object(fb, "discover_supported_metrics", side_effect=fake_discovery), \
                 patch.object(fb, "fetch_reel", side_effect=fb.MetaAPIError("API failure", status=400)):
                with self.assertRaisesRegex(RuntimeError, "zero published Reels"):
                    fb.collect()

            saved = fb.load_json(history_path, [])
            self.assertEqual(saved, history)

    def test_collect_saves_partial_success_and_keeps_prior_history(self):
        registry = [
            {"video_id": "good", "published_at": "2026-11-20T00:00:00Z", "predicted_duration": 10},
            {"video_id": "bad", "published_at": "2026-11-19T00:00:00Z"},
        ]
        history = [{"video_id": "old", "published_at": "2026-11-18T00:00:00Z"}]
        metrics = {"data": [{"name": "fb_reels_total_plays", "value": 25}]}

        with tempfile.TemporaryDirectory() as tmp:
            registry_path = os.path.join(tmp, "published.json")
            history_path = os.path.join(tmp, "history.json")
            fb.save_json(registry_path, registry)
            fb.save_json(history_path, history)

            def fake_fetch(video_id, supported):
                if video_id == "bad":
                    raise fb.MetaAPIError("Unavailable", status=400)
                return metrics

            with patch.object(fb, "REGISTRY_FILE", registry_path), \
                 patch.object(fb, "HISTORY_FILE", history_path), \
                 patch.dict(fb.os.environ, {fb.TOKEN_ENV: "test"}, clear=False), \
                 patch.object(fb, "discover_supported_metrics", return_value={
                     "probe_video_id": "good",
                     "supported_metrics": ["fb_reels_total_plays"],
                     "rejected_metrics": [],
                 }), \
                 patch.object(fb, "fetch_reel", side_effect=fake_fetch):
                fb.collect()

            saved = fb.load_json(history_path, [])
            self.assertEqual({row["video_id"] for row in saved}, {"old", "good"})
            good = next(row for row in saved if row["video_id"] == "good")
            self.assertEqual(good["plays"], 25)


if __name__ == "__main__":
    unittest.main()
