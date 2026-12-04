"""Embed the generated Reel cover as a short opening slate without extending runtime."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

COVER_INTRO_SECONDS = 0.5
COVER_THUMB_OFFSET_MS = 250


def embed_cover_intro(
    video_path: str | Path,
    cover_path: str | Path,
    *,
    duration_seconds: float = COVER_INTRO_SECONDS,
    fps: int = 30,
    width: int = 1080,
    height: int = 1920,
    ffmpeg: str = "ffmpeg",
) -> Path:
    """Overlay the cover for the first 500 ms; keep source duration and audio timeline."""
    video = Path(video_path)
    cover = Path(cover_path)
    if not video.is_file() or video.stat().st_size <= 0:
        raise FileNotFoundError(f"Rendered Reel is missing or empty: {video}")
    if not cover.is_file() or cover.stat().st_size <= 0:
        raise FileNotFoundError(f"Generated Reel cover is missing or empty: {cover}")
    if not 0 < duration_seconds <= 1.0:
        raise ValueError("Cover intro duration must be greater than 0 and at most 1 second.")

    temporary = video.with_name(f"{video.stem}.cover-intro.tmp.mp4")
    filter_graph = (
        "[1:v]setpts=PTS-STARTPTS[base];"
        f"[0:v]scale={width}:{height},setsar=1,fps={fps},format=yuv420p[cover];"
        f"[base][cover]overlay=shortest=0:eof_action=pass:"
        f"enable='lt(t,{duration_seconds:.3f})'[v]"
    )
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-loop", "1", "-framerate", str(fps),
        "-t", f"{duration_seconds:.3f}", "-i", str(cover),
        "-i", str(video),
        "-filter_complex", filter_graph,
        "-map", "[v]", "-map", "1:a?",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-c:a", "copy",
        "-movflags", "+faststart", str(temporary),
    ]
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
        if not temporary.is_file() or temporary.stat().st_size <= 0:
            raise RuntimeError("FFmpeg did not produce a non-empty cover-intro Reel.")
        os.replace(temporary, video)
    except (subprocess.CalledProcessError, OSError, RuntimeError) as exc:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        detail = getattr(exc, "stderr", None) or str(exc)
        raise RuntimeError(f"Could not embed the generated cover at the start of the Reel: {detail}") from exc
    print(
        f"COVER INTRO: embedded generated cover for {duration_seconds:.3f}s; "
        f"Instagram thumbnail offset={COVER_THUMB_OFFSET_MS}ms"
    )
    return video
