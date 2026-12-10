"""Create exactly four reviewable V4 deliverables using Pixabay photos when configured.

The review artifact contains one photo post and three Story frames only.
Pixabay photos are downloaded locally into a temporary directory; only the
four rendered branded PNGs and manifest are retained. No publishing occurs.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

import cv2

import v4_creative_intelligence as creative
from format_renderer_v4 import render_all
from pixabay_acquisition_v4 import acquire_v4_photos

ROOT = Path(__file__).resolve().parent
STORE_PATH = ROOT / "performance_store_v4.json"
OUTPUT_DIR = ROOT / "outputs" / "v4_smoke"
FONT_PATH = ROOT / "Anton-Regular.ttf"
LOGO_PATH = ROOT / "logo.png"

PHOTO_SOURCE = ROOT / "backgrounds" / "rebuild" / "bg2.mp4"
STORY_SOURCES = [
    ROOT / "backgrounds" / "morning" / "bg1.mp4",
    ROOT / "backgrounds" / "challenge" / "bg2.mp4",
    ROOT / "backgrounds" / "dangerous" / "bg3.mp4",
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


def public_acquisition_metadata(acquisition):
    if acquisition.get("source") != "Pixabay":
        return acquisition
    assets = [acquisition["photo"], *acquisition["stories"]]
    fields = ("pixabay_id", "page_url", "photographer", "tags", "width", "height", "source")
    return {
        "source": "Pixabay",
        "image_count": len(assets),
        "assets": [{key: item.get(key) for key in fields} for item in assets],
    }


def _relative_asset(path):
    try:
        return str(Path(path).resolve().relative_to(ROOT.resolve()))
    except ValueError:
        return str(path)


def _artifact_asset(path):
    try:
        return str(Path(path).resolve().relative_to(OUTPUT_DIR.resolve()))
    except ValueError:
        return str(path)


def record_render_status(bundle, result):
    """Reflect successful rendered outputs back into their source creative briefs."""
    photo = result["photo"]
    photo_brief = bundle["briefs"]["photo"]
    photo_brief["rendered"] = True
    photo_brief["rendered_assets"] = [{
        "path": _artifact_asset(photo["path"]),
        "workspace_path": _relative_asset(photo["path"]),
        "format": "PNG",
        "width": photo["size"][0],
        "height": photo["size"][1],
        "font": photo["font"],
        "text_bounds": photo["text_bounds"],
        "supporting_bounds": photo.get("supporting_bounds", []),
        "logo_bounds": photo["logo_bounds"],
    }]

    story_brief = bundle["briefs"]["story"]
    story_outputs = result["story"]
    if len(story_outputs) != 3:
        raise RuntimeError("A successful Story render must contain exactly three frames.")
    story_brief["rendered"] = True
    story_brief["rendered_assets"] = [{
        "path": _artifact_asset(item["path"]),
        "workspace_path": _relative_asset(item["path"]),
        "format": "PNG",
        "role": item["role"],
        "width": item["size"][0],
        "height": item["size"][1],
        "font": item["font"],
        "text_bounds": item["text_bounds"],
        "logo_bounds": item["logo_bounds"],
    } for item in story_outputs]
    story_brief["rendered_asset_count"] = len(story_outputs)
    return bundle


def main():
    for asset in (FONT_PATH, LOGO_PATH):
        if not asset.is_file():
            raise FileNotFoundError(f"Required brand asset missing: {asset}")

    if OUTPUT_DIR.exists():
        shutil.rmtree(OUTPUT_DIR)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    store = (json.loads(STORE_PATH.read_text(encoding="utf-8"))
             if STORE_PATH.is_file() else {"schema_version": 1, "observations": []})
    bundle = creative.build_creative_briefs(store)

    with tempfile.TemporaryDirectory(prefix="inner-discipline-v4-") as temp:
        temp_dir = Path(temp)
        api_key = os.environ.get("PIXABAY_API_KEY", "").strip()
        if api_key:
            acquisition = acquire_v4_photos(
                bundle, temp_dir / "pixabay",
                api_key=api_key, cache_dir=ROOT / ".pixabay_cache")
            photo_background = Path(acquisition["photo"]["path"])
            story_backgrounds = [Path(item["path"]) for item in acquisition["stories"]]
            source_metadata = acquisition
        else:
            # Local cinematic footage remains a deterministic offline test fallback.
            photo_background = extract_still(PHOTO_SOURCE, temp_dir / "photo_source.png", 2.0)
            story_backgrounds = [
                extract_still(source, temp_dir / f"story_source_{index}.png", seconds)
                for index, (source, seconds) in enumerate(
                    zip(STORY_SOURCES, (2.0, 2.5, 3.0)), start=1)
            ]
            source_metadata = {
                "source": "local_cinematic_footage",
                "note": "PIXABAY_API_KEY not present; used offline footage fallback."
            }

        result = render_all(
            bundle, OUTPUT_DIR, font_path=FONT_PATH, logo_path=LOGO_PATH,
            photo_background=photo_background, story_backgrounds=story_backgrounds)

    record_render_status(bundle, result)

    deliverables = [Path(result["photo"]["path"])] + [
        Path(item["path"]) for item in result["story"]]
    image_files = sorted(OUTPUT_DIR.rglob("*.png"))
    if len(deliverables) != 4 or len(image_files) != 4:
        raise RuntimeError(
            f"V4 must produce exactly 4 image deliverables (1 photo + 3 Stories); "
            f"found {len(deliverables)} rendered and {len(image_files)} PNG files.")

    manifest = {
        "publishing_enabled": False,
        "deliverable_count": 4,
        "deliverables": [_artifact_asset(path) for path in deliverables],
        "workspace_deliverables": [_relative_asset(path) for path in deliverables],
        "brand_assets": {"font": _relative_asset(FONT_PATH), "logo": _relative_asset(LOGO_PATH)},
        "visual_acquisition": public_acquisition_metadata(source_metadata),
        "briefs": bundle["briefs"],
        "rendered": {
            "photo": {**{key: value for key, value in result["photo"].items() if key != "background"},
                      "path": _artifact_asset(result["photo"]["path"]),
                      "workspace_path": _relative_asset(result["photo"]["path"])},
            "story": [{**{key: value for key, value in item.items() if key != "background"},
                        "path": _artifact_asset(item["path"]),
                        "workspace_path": _relative_asset(item["path"])}
                       for item in result["story"]],
            "publishing_enabled": False,
        },
    }
    manifest_path = OUTPUT_DIR / "render_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({
        "publishing_enabled": False,
        "deliverable_count": 4,
        "visual_source": source_metadata.get("source"),
        "photo": _relative_asset(result["photo"]["path"]),
        "story_frames": [_relative_asset(item["path"]) for item in result["story"]],
        "manifest": str(manifest_path),
    }, indent=2))


if __name__ == "__main__":
    main()
