"""Fail-closed visual quality checks for V4 photo and Story deliverables.

These deterministic checks screen source photographs and rendered files for
obvious visual failures. They complement, but do not replace, human brand review.
"""
from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageStat

EXPECTED_SIZES = {
    "photo": (1080, 1350),
    "story": (1080, 1920),
}
MIN_SOURCE_CONTRAST = 20.0
MIN_RENDER_CONTRAST = 18.0
MAX_SOURCE_LUMA = 185.0
MIN_SOURCE_LUMA = 18.0
MAX_GREEN_SHARE = 0.28
MAX_ACTION_RED_SHARE = 0.16


def _image_metrics(path: Path) -> dict:
    with Image.open(path) as opened:
        width, height = opened.size
        image = opened.convert("RGB")
        # Downsample for deterministic, inexpensive color statistics.
        image.thumbnail((240, 320), Image.Resampling.LANCZOS)
        pixels = list(image.getdata())
        luma = ImageStat.Stat(image.convert("L"))
        green = sum(
            1 for red, green, blue in pixels
            if green >= 65 and green > red * 1.18 and green > blue * 1.18
        )
        red = sum(
            1 for red, green, blue in pixels
            if red >= 65 and red > green * 1.18 and red > blue * 1.18
        )
        return {
            "width": width,
            "height": height,
            "mean_luma": round(float(luma.mean[0]), 2),
            "luma_stddev": round(float(luma.stddev[0]), 2),
            "green_pixel_share": round(green / max(1, len(pixels)), 4),
            "red_pixel_share": round(red / max(1, len(pixels)), 4),
        }


def inspect_source_image(path: str | Path, *, label: str,
                         max_red_share: float | None = None) -> dict:
    source = Path(path)
    if not source.is_file():
        raise ValueError(f"{label}: source image is missing: {source}")
    metrics = _image_metrics(source)
    failures = []
    if metrics["width"] < 600 or metrics["height"] < 900:
        failures.append("source dimensions below 600x900")
    if not MIN_SOURCE_LUMA <= metrics["mean_luma"] <= MAX_SOURCE_LUMA:
        failures.append("source exposure is outside the dark cinematic range")
    if metrics["luma_stddev"] < MIN_SOURCE_CONTRAST:
        failures.append("source image is too flat or low-contrast")
    if metrics["green_pixel_share"] > MAX_GREEN_SHARE:
        failures.append("source contains an excessive bright-green color field")
    if max_red_share is not None and metrics["red_pixel_share"] > max_red_share:
        failures.append("source contains an excessive red color field for the dark-neutral action brief")
    return {"label": label, "path": str(source), "metrics": metrics,
            "passed": not failures, "failures": failures}


def inspect_rendered_image(path: str | Path, *, format_name: str,
                           expected_size: tuple[int, int], render_metadata: dict) -> dict:
    rendered = Path(path)
    if not rendered.is_file():
        raise ValueError(f"{format_name}: rendered image is missing: {rendered}")
    metrics = _image_metrics(rendered)
    failures = []
    if (metrics["width"], metrics["height"]) != expected_size:
        failures.append(
            f"incorrect dimensions: {metrics['width']}x{metrics['height']}, "
            f"expected {expected_size[0]}x{expected_size[1]}"
        )
    if metrics["luma_stddev"] < MIN_RENDER_CONTRAST:
        failures.append("rendered image lacks sufficient visual contrast")
    if not render_metadata.get("text_bounds"):
        failures.append("render metadata contains no headline/text bounds")
    if not render_metadata.get("logo_bounds"):
        failures.append("render metadata contains no logo bounds")
    return {"format": format_name, "path": str(rendered), "metrics": metrics,
            "passed": not failures, "failures": failures}


def validate_visual_bundle(*, photo_background: str | Path,
                           story_backgrounds: list[str | Path],
                           photo_result: dict, story_results: list[dict]) -> dict:
    """Validate all four assets and fail closed if any visual check fails."""
    if len(story_backgrounds) != 3 or len(story_results) != 3:
        raise ValueError("Visual acceptance requires exactly three Story backgrounds and renders.")

    source_checks = [
        inspect_source_image(photo_background, label="photo background"),
        *[
            inspect_source_image(
                path, label=f"Story {index} background",
                max_red_share=MAX_ACTION_RED_SHARE if index == 3 else None,
            )
            for index, path in enumerate(story_backgrounds, start=1)
        ],
    ]
    rendered_checks = [
        inspect_rendered_image(
            photo_result["path"], format_name="photo",
            expected_size=EXPECTED_SIZES["photo"], render_metadata=photo_result,
        ),
        *[
            inspect_rendered_image(
                item["path"], format_name=f"story_{index}",
                expected_size=EXPECTED_SIZES["story"], render_metadata=item,
            )
            for index, item in enumerate(story_results, start=1)
        ],
    ]
    checks = source_checks + rendered_checks
    report = {
        "schema_version": 1,
        "status": "passed" if all(item["passed"] for item in checks) else "failed",
        "accepted_asset_count": sum(item["passed"] for item in rendered_checks),
        "required_asset_count": 4,
        "source_checks": source_checks,
        "rendered_checks": rendered_checks,
        "human_review_required": True,
        "automated_checks_are_not_a_substitute_for_human_brand_review": True,
    }
    if report["status"] != "passed":
        reasons = [
            f'{item.get("label", item.get("format"))}: {reason}'
            for item in checks for reason in item["failures"]
        ]
        raise RuntimeError("V4 visual quality gate failed: " + "; ".join(reasons))
    return report
