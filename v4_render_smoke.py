"""Create four reviewable V4 deliverables with fail-closed visual checks.

The workflow requires four acquired photographs. No local-footage fallback is
allowed in this review path because a successful fallback render is not proof
of image relevance or brand suitability. No publishing occurs.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

import v4_creative_intelligence as creative
from format_renderer_v4 import render_all
from pixabay_acquisition_v4 import acquire_v4_photos
from v4_visual_quality import validate_visual_bundle

ROOT = Path(__file__).resolve().parent
STORE_PATH = ROOT / "performance_store_v4.json"
OUTPUT_DIR = ROOT / "outputs" / "v4_smoke"
FONT_PATH = ROOT / "Anton-Regular.ttf"
LOGO_PATH = ROOT / "logo.png"


def public_acquisition_metadata(acquisition):
    assets = [acquisition["photo"], *acquisition["stories"]]
    fields = ("pixabay_id", "pexels_id", "openverse_id", "page_url", "photographer", "creator_url", "alt", "tags", "license", "license_version", "license_url", "attribution", "provider_source", "width", "height", "source")
    return {
        "source": acquisition["source"],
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
    """Record rendering separately from visual acceptance."""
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

    api_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "PIXABAY_API_KEY is required for visual-review generation; "
            "local footage fallback is disabled."
        )

    if OUTPUT_DIR.exists():
        shutil.rmtree(OUTPUT_DIR)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    store = (json.loads(STORE_PATH.read_text(encoding="utf-8"))
             if STORE_PATH.is_file() else {"schema_version": 1, "observations": []})
    bundle = creative.build_creative_briefs(store)

    with tempfile.TemporaryDirectory(prefix="inner-discipline-v4-") as temp:
        acquisition = acquire_v4_photos(
            bundle, Path(temp) / "pixabay", api_key=api_key,
            cache_dir=ROOT / ".pixabay_cache",
        )
        photo_background = Path(acquisition["photo"]["path"])
        story_backgrounds = [Path(item["path"]) for item in acquisition["stories"]]

        result = render_all(
            bundle, OUTPUT_DIR, font_path=FONT_PATH, logo_path=LOGO_PATH,
            photo_background=photo_background, story_backgrounds=story_backgrounds,
        )

        visual_acceptance = validate_visual_bundle(
            photo_background=photo_background,
            story_backgrounds=story_backgrounds,
            photo_result=result["photo"],
            story_results=result["story"],
        )

    record_render_status(bundle, result)

    deliverables = [Path(result["photo"]["path"])] + [
        Path(item["path"]) for item in result["story"]]
    image_files = sorted(OUTPUT_DIR.rglob("*.png"))
    if len(deliverables) != 4 or len(image_files) != 4:
        raise RuntimeError(
            f"V4 must produce exactly 4 image deliverables (1 photo + 3 Stories); "
            f"found {len(deliverables)} rendered and {len(image_files)} PNG files."
        )

    manifest = {
        "publishing_enabled": False,
        "deliverable_count": 4,
        "deliverables": [_artifact_asset(path) for path in deliverables],
        "workspace_deliverables": [_relative_asset(path) for path in deliverables],
        "brand_assets": {"font": _relative_asset(FONT_PATH), "logo": _relative_asset(LOGO_PATH)},
        "visual_acquisition": public_acquisition_metadata(acquisition),
        "automated_visual_quality": visual_acceptance,
        "human_visual_review_required": True,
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
        "visual_source": acquisition.get("source"),
        "automated_visual_quality": visual_acceptance["status"],
        "human_visual_review_required": True,
        "photo": _relative_asset(result["photo"]["path"]),
        "story_frames": [_relative_asset(item["path"]) for item in result["story"]],
        "manifest": str(manifest_path),
    }, indent=2))


if __name__ == "__main__":
    main()
