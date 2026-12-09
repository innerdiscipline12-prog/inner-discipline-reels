"""Create reviewable V4 assets from existing cinematic source footage.

Extracts distinct stills from the repository's owned background clips. This is
a rendering smoke test only; no publisher is imported or invoked.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2

import v4_creative_intelligence as creative
from format_renderer_v4 import render_all

ROOT = Path(__file__).resolve().parent
STORE_PATH = ROOT / "performance_store_v4.json"
OUTPUT_DIR = ROOT / "outputs" / "v4_smoke"
FONT_PATH = ROOT / "Anton-Regular.ttf"
LOGO_PATH = ROOT / "logo.png"

# Separate source clips give Story frames genuinely different photographic layers.
PHOTO_SOURCE = ROOT / "backgrounds" / "rebuild" / "bg2.mp4"
STORY_SOURCES = [
    ROOT / "backgrounds" / "morning" / "bg1.mp4",
    ROOT / "backgrounds" / "challenge" / "bg2.mp4",
    ROOT / "backgrounds" / "dangerous" / "bg3.mp4",
]
CANDIDATE_SOURCES = [
    ROOT / "backgrounds" / "challenge" / "bg1.mp4",
    ROOT / "backgrounds" / "rebuild" / "bg1.mp4",
    ROOT / "backgrounds" / "dangerous" / "bg1.mp4",
    ROOT / "backgrounds" / "broken" / "bg1.mp4",
    ROOT / "backgrounds" / "morning" / "bg2.mp4",
    ROOT / "backgrounds" / "generic" / "bg.mp4",
]


def extract_still(video_path: Path, output_path: Path, seconds: float):
    if not video_path.is_file():
        raise FileNotFoundError(f"Required cinematic source clip missing: {video_path}")
    capture = cv2.VideoCapture(str(video_path))
    try:
        if not capture.isOpened():
            raise RuntimeError(f"Could not open cinematic source clip: {video_path}")
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        if fps <= 0.0:
            raise RuntimeError(f"Source clip has invalid frame rate: {video_path}")
        target_frame = min(240, max(0, int(fps * seconds)))
        frame = None
        for _ in range(target_frame + 1):
            ok, frame = capture.read()
            if not ok or frame is None:
                raise RuntimeError(f"Could not extract still from: {video_path}")
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        from PIL import Image
        Image.fromarray(rgb).save(output_path, format="PNG", optimize=True)
    finally:
        capture.release()
    return output_path


def main():
    for asset in (FONT_PATH, LOGO_PATH):
        if not asset.is_file():
            raise FileNotFoundError(f"Required brand asset missing: {asset}")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    still_dir = OUTPUT_DIR / "source_stills"
    photo_still = extract_still(PHOTO_SOURCE, still_dir / "photo_source.png", 2.0)
    story_stills = [
        extract_still(source, still_dir / f"story_source_{index}.png", seconds)
        for index, (source, seconds) in enumerate(zip(STORY_SOURCES, (2.0, 2.5, 3.0)), start=1)
    ]
    candidate_stills = [
        extract_still(source, still_dir / f"candidate_{index:02d}.png", 2.0)
        for index, source in enumerate(CANDIDATE_SOURCES, start=1)
    ]
    store = (json.loads(STORE_PATH.read_text(encoding="utf-8"))
             if STORE_PATH.is_file() else {"schema_version": 1, "observations": []})
    bundle = creative.build_creative_briefs(store)
    result = render_all(bundle, OUTPUT_DIR, font_path=FONT_PATH, logo_path=LOGO_PATH,
                        photo_background=photo_still, story_backgrounds=story_stills)
    manifest = {"publishing_enabled": False, "brand_assets": {
                    "font": str(FONT_PATH), "logo": str(LOGO_PATH)},
                "source_clips": {"photo": str(PHOTO_SOURCE),
                                 "stories": [str(p) for p in STORY_SOURCES],
                                 "visual_candidates": [str(p) for p in CANDIDATE_SOURCES]},
                "briefs": bundle["briefs"], "rendered": result,
                "candidate_stills": [str(p) for p in candidate_stills]}
    manifest_path = OUTPUT_DIR / "render_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({"publishing_enabled": False, "photo": result["photo"]["path"],
                      "story_frames": [item["path"] for item in result["story"]],
                      "manifest": str(manifest_path)}, indent=2))


if __name__ == "__main__":
    main()
