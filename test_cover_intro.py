import shutil
import subprocess
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from PIL import Image

from cover_intro import COVER_INTRO_SECONDS, COVER_THUMB_OFFSET_MS, embed_cover_intro


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg tools are required")
class CoverIntroIntegrationTests(unittest.TestCase):
    def test_cover_is_first_half_second_and_original_duration_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cover = root / "cover.png"
            video = root / "reel.mp4"
            Image.new("RGB", (1080, 1920), (245, 10, 10)).save(cover)
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=blue:s=1080x1920:r=30:d=1.5",
                "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", str(video),
            ], check=True, capture_output=True)
            before = self._duration(video)
            embed_cover_intro(video, cover)
            after = self._duration(video)
            self.assertAlmostEqual(after, before, delta=0.08)
            self.assertEqual(COVER_THUMB_OFFSET_MS, 250)
            self.assertEqual(COVER_INTRO_SECONDS, 0.5)
            early = self._frame(video, 0.25)
            later = self._frame(video, 0.75)
            self.assertGreater(early.getpixel((540, 960))[0], 180)
            self.assertGreater(later.getpixel((540, 960))[2], 120)

    @staticmethod
    def _duration(video):
        result = subprocess.run([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(video),
        ], check=True, capture_output=True, text=True)
        return float(result.stdout.strip())

    @staticmethod
    def _frame(video, seconds):
        result = subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", str(seconds),
            "-i", str(video), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-",
        ], check=True, capture_output=True)
        return Image.open(BytesIO(result.stdout)).convert("RGB")


if __name__ == "__main__":
    unittest.main()
