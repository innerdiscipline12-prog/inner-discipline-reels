"""First-frame decodability checks for source background clips."""
from functools import lru_cache
import os
import subprocess


@lru_cache(maxsize=512)
def _probe_first_frame(path, mtime_ns, size):
    command = [
        "ffmpeg", "-nostdin", "-v", "error", "-i", path,
        "-map", "0:v:0", "-frames:v", "1", "-f", "null", "-"
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    return result.returncode == 0, (result.stderr or "").strip()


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
