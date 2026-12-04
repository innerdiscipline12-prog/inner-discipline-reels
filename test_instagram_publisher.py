import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import instagram_publisher as publisher
from cover_intro import COVER_THUMB_OFFSET_MS


class InstagramPublisherTests(unittest.TestCase):
    def test_metadata_reads_generator_caption(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "sample.mp4"
            video.touch()
            Path(tmp, "sample_title.txt").write_text("OWN TODAY", encoding="utf-8")
            Path(tmp, "sample_caption.txt").write_text("Keep your word.", encoding="utf-8")
            self.assertEqual(publisher.metadata_for(video)["caption"], "Keep your word.")

    def test_publish_reel_selects_embedded_cover_frame_with_thumb_offset(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "sample.mp4"
            video.write_bytes(b"video-bytes")
            container = {"id": "container-123", "uri": "https://rupload.facebook.com/ig-api-upload/container-123"}
            published = {"id": "media-456"}
            status = {"status_code": "FINISHED", "status": "Finished"}
            cover = Path(tmp) / "sample_cover.png"
            cover.write_bytes(b"cover-bytes")
            verification = {
                "status": "accepted",
                "thumbnail_url": "https://cdn.example/cover.jpg",
                "hash_distance": 0,
                "permalink": "https://www.instagram.com/reel/example/",
            }
            with (
                patch.object(publisher, "_post", side_effect=[container, published]) as post,
                patch.object(publisher, "upload_binary") as upload,
                patch.object(publisher, "_get", return_value=status),
                patch.object(publisher, "verify_published_cover", return_value=verification) as verify,
            ):
                result = publisher.publish_reel(video, "ig-user-1", "secret-token", "Caption", cover)
            self.assertEqual(result["media_id"], "media-456")
            self.assertEqual(result["permalink"], verification["permalink"])
            self.assertEqual(post.call_count, 2)
            payload = post.call_args_list[0].args[1]
            self.assertEqual(payload["media_type"], "REELS")
            self.assertEqual(payload["upload_type"], "resumable")
            self.assertEqual(payload["thumb_offset"], str(COVER_THUMB_OFFSET_MS))
            self.assertNotIn("cover_url", payload)
            self.assertEqual(post.call_args_list[1].args[1]["creation_id"], "container-123")
            upload.assert_called_once_with(container["uri"], video, "secret-token")
            verify.assert_called_once_with("media-456", cover, "secret-token")
            self.assertEqual(result["cover_status"], "accepted")

    def test_load_cover_asset_requires_generated_cover_but_not_hosted_sidecar(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "sample.mp4"
            video.touch()
            cover = Path(tmp) / "sample_cover.png"
            cover.write_bytes(b"cover")
            self.assertEqual(publisher.load_cover_asset(video), cover)

    def test_average_hash_detects_identical_cover(self):
        from io import BytesIO
        from PIL import Image
        image = Image.new("RGB", (100, 200), "black")
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        self.assertEqual(
            publisher._average_hash(buffer.getvalue()),
            publisher._average_hash(buffer.getvalue()),
        )

    def test_register_publication_writes_idempotency_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "reel.mp4"
            video.write_bytes(b"video")
            registry = root / "published_instagram_reels.json"
            with patch.object(publisher, "ROOT", root), patch.object(publisher, "REGISTRY_FILE", registry):
                publisher.register_publication(video, {
                    "media_id": "media-1", "container_id": "container-1",
                    "permalink": "https://www.instagram.com/reel/example/",
                })
                rows = json.loads(registry.read_text(encoding="utf-8"))
            self.assertEqual(rows[0]["media_id"], "media-1")
            self.assertEqual(rows[0]["output_base"], "reel")
            self.assertIn("published_at", rows[0])


if __name__ == "__main__":
    unittest.main()
