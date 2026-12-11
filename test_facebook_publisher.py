import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import facebook_publisher as publisher


class PublisherTests(unittest.TestCase):
    def test_metadata_reads_generator_sidecars(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "sample.mp4"
            video.touch()
            Path(tmp, "sample_title.txt").write_text("OWN TODAY", encoding="utf-8")
            Path(tmp, "sample_caption.txt").write_text("Keep your word.", encoding="utf-8")
            Path(tmp, "sample_retention.json").write_text(json.dumps({
                "category": "discipline", "hook_family": "mirror",
                "retention_score": 8.2, "predicted_duration": 12.5,
                "actual_creative_provenance": {
                    "creative_angle": "consistency",
                    "visual": "quiet-workspace.mp4",
                    "cta": "Keep one promise today.",
                },
            }), encoding="utf-8")
            metadata = publisher.metadata_for(video)
            self.assertEqual(metadata["title"], "OWN TODAY")
            self.assertEqual(metadata["description"], "Keep your word.")
            self.assertEqual(metadata["category"], "discipline")
            self.assertEqual(metadata["hook_family"], "mirror")
            self.assertEqual(metadata["retention_score"], 8.2)
            self.assertEqual(metadata["predicted_duration"], 12.5)
            self.assertEqual(metadata["creative_angle"], "consistency")
            self.assertEqual(metadata["visual"], "quiet-workspace.mp4")
            self.assertEqual(metadata["cta"], "Keep one promise today.")


    def test_metadata_preserves_only_explicit_experiment_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "sample.mp4"
            video.touch()
            Path(tmp, "sample_retention.json").write_text(json.dumps({
                "experiment_id": "exp_abcd1234",
            }), encoding="utf-8")
            metadata = publisher.metadata_for(video)
            self.assertEqual(metadata.get("experiment_id"), "exp_abcd1234")

            Path(tmp, "sample_retention.json").write_text(json.dumps({
                "experiment_id": "   ",
            }), encoding="utf-8")
            metadata = publisher.metadata_for(video)
            self.assertNotIn("experiment_id", metadata)

    def test_metadata_reads_nested_experiment_eligibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "experiment.mp4"
            video.touch()
            Path(tmp, "experiment_retention.json").write_text(json.dumps({
                "experiment_execution": {
                    "experiment_id": "exp-local",
                    "eligible_for_publication": False,
                }
            }), encoding="utf-8")
            metadata = publisher.metadata_for(video)
            self.assertEqual(metadata["experiment_id"], "exp-local")
            self.assertIs(metadata["eligible_for_publication"], False)

    def test_publish_reel_rejects_ineligible_experiment_before_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "experiment.mp4"
            video.write_bytes(b"video")
            cover = Path(tmp) / "experiment_cover.png"
            cover.write_bytes(b"cover")
            metadata = {
                "title": "TEST", "description": "test",
                "experiment_id": "exp-local",
                "eligible_for_publication": False,
            }
            with patch.object(publisher, "_request_json") as request_json:
                with self.assertRaisesRegex(
                    publisher.FacebookPublishError, "not eligible for publication"
                ):
                    publisher.publish_reel(video, "page", "token", metadata, cover)
            request_json.assert_not_called()

    def test_publish_reel_rejects_experiment_with_missing_eligibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "experiment.mp4"
            video.write_bytes(b"video")
            cover = Path(tmp) / "experiment_cover.png"
            cover.write_bytes(b"cover")
            with patch.object(publisher, "_request_json") as request_json:
                with self.assertRaisesRegex(
                    publisher.FacebookPublishError, "explicitly true"
                ):
                    publisher.publish_reel(
                        video, "page", "token",
                        {"title": "TEST", "description": "test", "experiment_id": "exp-local"},
                        cover,
                    )
            request_json.assert_not_called()

    def test_find_latest_video_ignores_empty_and_non_mp4(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "empty.mp4").touch()
            (root / "notes.txt").write_text("x", encoding="utf-8")
            good = root / "reel.mp4"
            good.write_bytes(b"video")
            self.assertEqual(publisher.find_latest_video(root), good)

    def test_publish_reel_runs_start_upload_finish(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "sample.mp4"
            video.write_bytes(b"video-bytes")
            metadata = {
                "title": "OWN TODAY",
                "description": "Keep your word.",
                "category": "discipline",
                "hook_family": "mirror",
                "retention_score": 8.0,
                "predicted_duration": 12.0,
            }
            start = {"video_id": "12345", "upload_url": "https://rupload.facebook.com/upload/12345"}
            finish = {"success": True, "video_id": "12345", "post_id": "67890"}
            cover = Path(tmp) / "sample_cover.png"
            cover.write_bytes(b"cover-bytes")
            with (
                patch.object(publisher, "_request_json", side_effect=[start, finish]) as request_json,
                patch.object(publisher, "_upload_binary") as upload,
                patch.object(publisher, "set_facebook_reel_cover", return_value={"status": "accepted", "thumbnail_id": "thumb-1"}) as set_cover,
            ):
                result = publisher.publish_reel(video, "page-1", "secret-token", metadata, cover)
            self.assertEqual(result["video_id"], "12345")
            self.assertEqual(result["post_id"], "67890")
            self.assertEqual(request_json.call_count, 2)
            self.assertEqual(request_json.call_args_list[0].args[1]["upload_phase"], "START")
            self.assertEqual(request_json.call_args_list[1].args[1]["upload_phase"], "FINISH")
            self.assertEqual(request_json.call_args_list[1].args[1]["video_state"], "PUBLISHED")
            upload.assert_called_once_with(start["upload_url"], video, "secret-token")
            set_cover.assert_called_once_with("12345", cover, "secret-token")
            self.assertEqual(result["cover_status"], "accepted")

    def test_cover_jpeg_path_converts_generated_cover(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            cover = Path(tmp) / "cover.png"
            Image.new("RGB", (1080, 1920), "black").save(cover)
            jpeg = publisher.cover_jpeg_path(cover)
            self.assertTrue(jpeg.exists())
            self.assertEqual(jpeg.suffix, ".jpg")
            self.assertGreater(jpeg.stat().st_size, 0)

    def test_set_facebook_reel_cover_requires_newly_uploaded_preferred_thumbnail(self):
        with tempfile.TemporaryDirectory() as tmp:
            cover = Path(tmp) / "cover.jpg"
            cover.write_bytes(b"jpeg")
            with (
                patch.object(publisher, "cover_jpeg_path", return_value=cover),
                patch.object(publisher, "_multipart_post", return_value={"success": True}) as upload,
                patch.object(publisher, "_get_json", side_effect=[
                    {"data": [{"id": "old-thumb", "is_preferred": True}]},
                    {"data": [
                        {"id": "old-thumb", "is_preferred": False},
                        {"id": "new-thumb", "is_preferred": True},
                    ]},
                ]),
            ):
                result = publisher.set_facebook_reel_cover("video-1", cover, "page-token")
            self.assertEqual(result, {"status": "accepted", "thumbnail_id": "new-thumb"})
            upload.assert_called_once()

    def test_set_facebook_reel_cover_rejects_old_preferred_thumbnail(self):
        with tempfile.TemporaryDirectory() as tmp:
            cover = Path(tmp) / "cover.jpg"
            cover.write_bytes(b"jpeg")
            with (
                patch.object(publisher, "cover_jpeg_path", return_value=cover),
                patch.object(publisher, "_multipart_post", return_value={"success": True}),
                patch.object(publisher, "_get_json", side_effect=[
                    {"data": [{"id": "old-thumb", "is_preferred": True}]},
                    {"data": [{"id": "old-thumb", "is_preferred": True}]},
                ]),
            ):
                with self.assertRaisesRegex(
                    publisher.FacebookPublishError,
                    "newly uploaded cover",
                ):
                    publisher.set_facebook_reel_cover("video-1", cover, "page-token")

    def test_register_publication_writes_feedback_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "reel.mp4"
            video.write_bytes(b"video")
            registry = root / "published_reels.json"
            metadata = {
                "category": "discipline", "hook_family": "mirror",
                "retention_score": 8.0, "predicted_duration": 12.0,
                "experiment_id": "exp_abcd1234",
                "creative_angle": "consistency",
                "visual": "quiet-workspace.mp4",
                "cta": "Keep one promise today.",
            }
            with patch.object(publisher, "ROOT", root), patch.object(publisher, "REGISTRY_FILE", registry):
                publisher.register_publication(video, {"video_id": "987", "post_id": "654"}, metadata)
                rows = json.loads(registry.read_text(encoding="utf-8"))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["video_id"], "987")
            self.assertEqual(rows[0]["post_id"], "654")
            self.assertEqual(rows[0]["output_base"], "reel")
            self.assertEqual(rows[0]["hook_family"], "mirror")
            self.assertEqual(rows[0]["experiment_id"], "exp_abcd1234")
            self.assertEqual(rows[0]["creative_angle"], "consistency")
            self.assertEqual(rows[0]["visual"], "quiet-workspace.mp4")
            self.assertEqual(rows[0]["cta"], "Keep one promise today.")
            self.assertIn("published_at", rows[0])


if __name__ == "__main__":
    unittest.main()
