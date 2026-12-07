"""Tests for MoviePy decoder validation and safe background filtering."""
import os
import tempfile
import unittest
from unittest.mock import patch, Mock

import background_validation as validation


class BackgroundValidationTests(unittest.TestCase):
    def setUp(self):
        validation._probe_first_frame.cache_clear()

    def tearDown(self):
        validation._probe_first_frame.cache_clear()

    def test_keeps_only_clips_with_decodable_first_frames(self):
        with tempfile.TemporaryDirectory() as folder:
            good = os.path.join(folder, "good.mp4")
            bad = os.path.join(folder, "bad.mp4")
            open(good, "wb").close()
            open(bad, "wb").close()

            def fake_run(command, **kwargs):
                result = Mock()
                result.returncode = 0 if command[command.index("-i") + 1] == good else 1
                result.stderr = "" if result.returncode == 0 else "Invalid data found"
                return result

            class FakeClip:
                def __init__(self, path, audio=False):
                    self.path = path
                    self.duration = 10.0
                    self.timestamps = []
                def get_frame(self, timestamp):
                    self.timestamps.append(timestamp)
                    if self.path == bad and timestamp > 0:
                        raise OSError("MoviePy seek/decode failed")
                    return object()
                def close(self):
                    pass

            with patch.object(validation.imageio_ffmpeg, "get_ffmpeg_exe", return_value="moviepy-ffmpeg"):
                with patch.object(validation.subprocess, "run", side_effect=fake_run):
                    with patch.object(validation, "VideoFileClip", side_effect=FakeClip):
                        self.assertEqual(validation.filter_decodable_videos([bad, good]), [good])

    def test_missing_clip_is_rejected_without_invoking_ffmpeg(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = os.path.join(folder, "missing.mp4")
            with patch.object(validation.imageio_ffmpeg, "get_ffmpeg_exe", return_value="moviepy-ffmpeg"):
                with patch.object(validation.subprocess, "run") as run:
                    self.assertEqual(validation.filter_decodable_videos([missing]), [])
                    run.assert_not_called()

    def test_ffmpeg_timeout_is_a_rejection_not_a_crash(self):
        with tempfile.TemporaryDirectory() as folder:
            clip = os.path.join(folder, "slow.mp4")
            open(clip, "wb").close()
            from subprocess import TimeoutExpired
            with patch.object(validation.imageio_ffmpeg, "get_ffmpeg_exe", return_value="moviepy-ffmpeg"):
                with patch.object(validation.subprocess, "run", side_effect=TimeoutExpired("moviepy-ffmpeg", 45)):
                    with patch.object(validation, "VideoFileClip") as moviepy:
                        self.assertEqual(validation.filter_decodable_videos([clip]), [])
                        moviepy.assert_not_called()


if __name__ == "__main__":
    unittest.main()
