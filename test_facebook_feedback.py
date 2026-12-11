import os
import tempfile
import unittest
import urllib.error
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

    def test_fetch_uses_lifetime_and_all_reel_metrics(self):
        with patch.object(fb, "api_get", return_value={"data": []}) as mocked:
            fb.os.environ["FACEBOOK_PAGE_ACCESS_TOKEN"] = "test"
            fb.fetch_reel("123")
            args = mocked.call_args.args
            kwargs = mocked.call_args.args[1]
            self.assertEqual(args[0], "123/video_insights")
            self.assertEqual(kwargs["period"], "lifetime")
            self.assertIn("post_video_avg_time_watched", kwargs["metric"])
            self.assertNotIn("post_impressions_unique", kwargs["metric"])

    def test_fetch_retries_individual_metrics_when_batch_metric_is_rejected(self):
        fb.os.environ["FACEBOOK_PAGE_ACCESS_TOKEN"] = "test"
        calls = []

        def fake_api_get(path, params):
            calls.append(params["metric"])
            if len(calls) == 1:
                raise fb.MetaAPIError(
                    "The value must be a valid insights metric",
                    status=400,
                    payload={"error": {"message": "The value must be a valid insights metric", "code": 100}},
                )
            metric_name = params["metric"]
            if metric_name == "post_video_followers":
                raise fb.MetaAPIError(
                    "Unsupported metric",
                    status=400,
                    payload={"error": {"message": "Unsupported metric", "code": 100}},
                )
            return {"data": [{"name": metric_name, "value": 7}]}

        with patch.object(fb, "api_get", side_effect=fake_api_get):
            result = fb.fetch_reel("123")

        self.assertEqual(len(calls), len(fb.REEL_METRICS) + 1)
        self.assertEqual(len(result["data"]), len(fb.REEL_METRICS) - 1)
        self.assertIn("post_video_followers", result["_metric_errors"])
        self.assertEqual(result["data"][0]["name"], fb.REEL_METRICS[0])


    def test_watch_percentage_anomaly_is_preserved_but_not_rankable(self):
        row = fb.build_record(
            {"video_id": "anomaly", "predicted_duration": 13.5},
            {"data": [{"name": "post_video_avg_time_watched", "value": 144168}]},
        )
        self.assertEqual(row["average_watch_time"], 144.168)
        self.assertIsNone(row["average_watch_pct"])
        self.assertEqual(row["average_watch_pct_validation"], "exceeds_predicted_duration")

    def test_application_rate_limit_uses_bounded_retries(self):
        import io
        fb.os.environ["FACEBOOK_PAGE_ACCESS_TOKEN"] = "test"
        limited = urllib.error.HTTPError(
            "https://graph.facebook.com/v27.0/123/video_insights",
            400, "Bad Request", {}, None,
        )
        limited.read = lambda: b'{"error":{"message":"Application request limit reached","code":4}}'
        success = io.BytesIO(b'{"data":[{"name":"metric","value":1}]}')
        success.__enter__ = lambda: success
        success.__exit__ = lambda *args: None
        with patch("facebook_feedback.time.sleep") as sleep, \
             patch("facebook_feedback.urllib.request.urlopen", side_effect=[limited, limited, success]) as request:
            result = fb.api_get("123/video_insights", {"metric": "metric"})
        self.assertEqual(result["data"][0]["value"], 1)
        self.assertEqual(request.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_api_get_preserves_meta_http_error_details(self):
        payload = (
            b'{"error":{"message":"Invalid parameter","type":"OAuthException",'
            b'"code":100,"error_subcode":12345}}'
        )
        error = urllib.error.HTTPError(
            "https://graph.facebook.com/v27.0/123/video_insights",
            400,
            "Bad Request",
            {},
            None,
        )
        error.read = lambda: payload
        with patch("facebook_feedback.urllib.request.urlopen", side_effect=error):
            with self.assertRaises(fb.MetaAPIError) as raised:
                fb.api_get("123/video_insights", {"metric": "x", "period": "lifetime"})
        self.assertEqual(raised.exception.status, 400)
        self.assertEqual(raised.exception.code, 100)
        self.assertEqual(raised.exception.subcode, 12345)
        self.assertIn("Invalid parameter", str(raised.exception))

    def test_collect_does_not_write_v4_state_when_opt_in_is_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry_path = os.path.join(tmp, "published.json")
            history_path = os.path.join(tmp, "history.json")
            fb.save_json(registry_path, [{"video_id": "reel-1"}])
            fb.save_json(history_path, [])
            with (
                patch.object(fb, "REGISTRY_FILE", registry_path),
                patch.object(fb, "HISTORY_FILE", history_path),
                patch.dict(fb.os.environ, {
                    fb.TOKEN_ENV: "test",
                    "INNER_DISCIPLINE_V4_FEEDBACK_ENABLED": "false",
                }, clear=False),
                patch.object(fb, "fetch_reel", return_value={"data": []}),
                patch.object(fb.performance_intelligence_v4, "load_store") as load_store,
                patch.object(fb.experiment_tracker_v4, "load_registry") as load_registry,
            ):
                fb.collect()
            load_store.assert_not_called()
            load_registry.assert_not_called()
            self.assertFalse(fb.v4_feedback_enabled())

    def test_collect_preserves_history_when_reel_insight_fails(self):
        registry = [
            {"video_id": "bad", "published_at": "2026-11-20T00:00:00Z"},
            {"video_id": "good", "published_at": "2026-11-19T00:00:00Z"},
        ]
        history = [
            {"video_id": "old", "published_at": "2026-11-18T00:00:00Z"}
        ]
        metrics = {"data": [{"name": "fb_reels_total_plays", "value": 5}]}

        with tempfile.TemporaryDirectory() as tmp:
            registry_path = os.path.join(tmp, "published.json")
            history_path = os.path.join(tmp, "history.json")
            v4_store_path = os.path.join(tmp, "performance_store_v4.json")
            fb.save_json(registry_path, registry)
            fb.save_json(history_path, history)

            def fake_fetch(video_id):
                if video_id == "bad":
                    raise fb.MetaAPIError(
                        "Permission denied", status=400,
                        payload={"error": {"message": "Permission denied", "code": 200}},
                    )
                return metrics

            with patch.object(fb, "REGISTRY_FILE", registry_path),                  patch.object(fb, "HISTORY_FILE", history_path),                  patch.object(fb, "V4_STORE_FILE", v4_store_path),                  patch.dict(fb.os.environ, {
                     fb.TOKEN_ENV: "test",
                     "INNER_DISCIPLINE_V4_FEEDBACK_ENABLED": "true",
                 }, clear=False),                  patch.object(fb, "fetch_reel", side_effect=fake_fetch):
                fb.collect()

            saved = fb.load_json(history_path, [])
            self.assertEqual({row["video_id"] for row in saved}, {"old", "good"})
            v4_store = fb.performance_intelligence_v4.load_store(v4_store_path)
            self.assertEqual({row["content_id"] for row in v4_store["observations"]}, {"old", "good"})
            self.assertTrue(all(row["provenance"]["verified"] for row in v4_store["observations"]))


if __name__ == "__main__":
    unittest.main()
