"""INNER Discipline Cinematic Engine V1.

Provides a deterministic source-footage technical quality gate and a restrained
cinematic grade. This is not semantic vision: it measures exposure, contrast,
detail and clipping; human/AI review is still needed for subject and composition.
"""
import numpy as np

MIN_CINEMATIC_SCORE = 45.0
SAMPLE_COUNT = 5


def frame_metrics(frame):
    """Return measurable visual-quality metrics for one RGB frame."""
    image = np.asarray(frame)
    if image.ndim != 3 or image.shape[2] < 3 or image.size == 0:
        raise ValueError("Expected a non-empty RGB video frame.")
    rgb = image[:, :, :3].astype(np.float32)
    luminance = (
        0.2126 * rgb[:, :, 0]
        + 0.7152 * rgb[:, :, 1]
        + 0.0722 * rgb[:, :, 2]
    )
    gray_std = float(np.std(luminance))
    mean_luma = float(np.mean(luminance))
    dark_fraction = float(np.mean(luminance < 8.0))
    bright_fraction = float(np.mean(luminance > 247.0))
    edge_x = np.abs(np.diff(luminance, axis=1))
    edge_y = np.abs(np.diff(luminance, axis=0))
    detail = float(
        (np.mean(edge_x) if edge_x.size else 0.0)
        + (np.mean(edge_y) if edge_y.size else 0.0)
    )
    return {
        "mean_luma": mean_luma,
        "contrast": gray_std,
        "dark_fraction": dark_fraction,
        "bright_fraction": bright_fraction,
        "detail": detail,
    }


def score_frame(metrics):
    """Score technical legibility, not artistic taste, on a 0-100 scale."""
    brightness = metrics["mean_luma"]
    contrast = metrics["contrast"]
    detail = metrics["detail"]
    clipping = metrics["dark_fraction"] + metrics["bright_fraction"]

    exposure_score = 30 if 8.0 <= brightness <= 220.0 else (
        18 if 4.0 <= brightness <= 242.0 else 0
    )
    contrast_score = 25 if contrast >= 14.0 else (
        15 if contrast >= 8.0 else 0
    )
    detail_score = 20 if detail >= 1.2 else (
        10 if detail >= 0.5 else 0
    )
    clipping_score = 25 if clipping <= 0.25 else (
        15 if clipping <= 0.55 else 0
    )
    return float(exposure_score + contrast_score + detail_score + clipping_score)


def inspect_frames(frames, minimum_score=MIN_CINEMATIC_SCORE):
    """Evaluate evenly sampled frames and reject technically unusable footage."""
    samples = [np.asarray(frame) for frame in frames]
    if len(samples) < 3:
        return {
            "passed": False,
            "score": 0.0,
            "sample_count": len(samples),
            "reason": "At least three readable frames are required.",
            "frames": [],
        }

    reports = []
    for frame in samples:
        try:
            metrics = frame_metrics(frame)
            score = score_frame(metrics)
            # A completely crushed, blown-out or flat frame is a hard failure.
            readable = (
                metrics["mean_luma"] > 2.0
                and metrics["mean_luma"] < 253.0
                and metrics["contrast"] >= 2.0
            )
            reports.append({**metrics, "score": score, "readable": readable})
        except (TypeError, ValueError, IndexError) as exc:
            reports.append({"score": 0.0, "readable": False, "reason": str(exc)})

    average = float(np.mean([item["score"] for item in reports]))
    passed = (
        all(item["readable"] for item in reports)
        and average >= float(minimum_score)
    )
    return {
        "passed": passed,
        "score": round(average, 1),
        "sample_count": len(samples),
        "reason": "PASS" if passed else "Source footage failed technical visual-quality checks.",
        "frames": reports,
    }


def apply_cinematic_grade(
    frame,
    contrast=1.18,
    brightness=-12.0,
    saturation=0.90,
    highlight_cap=238.0,
    shadow_lift=-10.0,
):
    """Apply a consistent cool-shadow / warm-highlight film treatment."""
    source = np.asarray(frame).astype(np.float32)
    if source.ndim != 3 or source.shape[2] < 3:
        raise ValueError("Cinematic grade requires an RGB frame.")

    graded = (source - 128.0) * float(contrast) + 128.0
    graded += float(brightness) + float(shadow_lift)
    luma = (
        0.2126 * graded[:, :, 0]
        + 0.7152 * graded[:, :, 1]
        + 0.0722 * graded[:, :, 2]
    )
    gray = np.mean(graded[:, :, :3], axis=2, keepdims=True)
    graded[:, :, :3] = gray + (graded[:, :, :3] - gray) * float(saturation)

    # Subtle split toning: cool shadows and restrained warm highlights.
    shadow_weight = np.clip((128.0 - luma) / 128.0, 0.0, 1.0)[..., None]
    highlight_weight = np.clip((luma - 128.0) / 127.0, 0.0, 1.0)[..., None]
    graded[:, :, 0:1] -= 1.5 * shadow_weight
    graded[:, :, 2:3] += 3.0 * shadow_weight
    graded[:, :, 0:1] += 4.0 * highlight_weight
    graded[:, :, 2:3] -= 2.5 * highlight_weight

    graded = np.minimum(graded, float(highlight_cap))
    return np.clip(graded, 0, 255).astype(np.uint8)
