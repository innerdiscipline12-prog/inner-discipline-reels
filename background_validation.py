"""First-frame decodability checks for source background clips."""
from functools import lru_cache
import os
import subprocess

import imageio_ffmpeg
from moviepy.editor import VideoFileClip


@lru_cache(maxsize=512)
def _probe_first_frame(path, mtime_ns, size):
    # Use the exact FFmpeg binary MoviePy uses, and scan the whole clip.
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-nostdin", "-v", "error", "-xerror", "-i", path,
        "-map", "0:v:0", "-f", "null", "-"
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    if result.returncode != 0:
        return False, (result.stderr or "FFmpeg decode failed").strip()

    # Match the renderer actual MoviePy reader, not just FFmpeg null output.
    clip = None
    try:
        clip = VideoFileClip(path, audio=False)
        duration = max(0.0, float(clip.duration or 0.0))
        sample_times = [
            min(max(t, 0.0), max(0.0, duration - 0.01))
            for t in [0.08 + (max(0.08, duration - 0.08) - 0.08) * i / 4 for i in range(5)]
        ]
        for timestamp in sample_times:
            clip.get_frame(float(timestamp))
    except Exception as exc:
        return False, "MoviePy cannot decode first frame: {}".format(exc)
    finally:
        if clip is not None:
            clip.close()
    return True, ""


def validate_video_first_frame(path):
    """Return (valid, reason), caching results until the file changes."""
    try:
        stat = os.stat(path)
    except OSError as exc:
        return False, str(exc)
    return _probe_first_frame(os.path.abspath(path), stat.st_mtime_ns, stat.st_size)


def filter_decodable_videos(paths):
    """Keep only clips whose first video frame FFmpeg can decode."""
    valid = []
    for path in sorted(set(paths)):
        ok, reason = validate_video_first_frame(path)
        if ok:
            valid.append(path)
        else:
            print(f"SKIPPING UNREADABLE BACKGROUND: {path}: {reason or 'first-frame decode failed'}")
    return valid
