"""Rule-based quality gate for short, high-contrast Reel cover copy.

This is a creative quality proxy, not a prediction of actual click-through rate.
"""
from __future__ import annotations

import re

import numpy as np

_WORD_RE = re.compile(r"[A-Z0-9']+")
_STOP = {
    "A", "AN", "AND", "ARE", "AS", "AT", "BE", "BEEN", "BEING", "BUT",
    "BY", "DO", "DOES", "FOR", "FROM", "GET", "GOT", "HAS", "HAVE",
    "HE", "HER", "HIS", "I", "IF", "IN", "INTO", "IS", "IT", "ITS",
    "JUST", "LIKE", "ME", "MY", "NO", "NOT", "OF", "ON", "OR", "OUR",
    "OUT", "SO", "THAT", "THE", "THEIR", "THEM", "THEN", "THERE",
    "THIS", "TO", "UP", "US", "WAS", "WE", "WHEN", "WHERE", "WHO",
    "WHY", "WILL", "WITH", "YOU", "YOUR",
}
_POWER = {
    "ALONE", "BILL", "BROKEN", "COST", "CONTROL", "COMFORT", "DAMAGE", "CHOICE", "REPEAT", "RESULT", "CHOICES", "REPEATED", "RESULTS",
    "DEAD", "DISCIPLINE", "DRIFT", "EXCUSES", "FAILURE", "FEAR", "FIGHT",
    "HARD", "HIDING", "IDENTITY", "LATER", "LOSE", "LOST", "MANUAL",
    "MIND", "NOISE", "PAIN", "PRESSURE", "PROOF", "QUIT", "REGRET",
    "RESET", "RISE", "RULE", "SILENCE", "STANDARD", "STOP", "STRONG",
    "TIME", "TRUTH", "WEAK", "WEAKNESS", "WIN", "WINS", "WORK",
}
_BANNED = {"CLICK", "FOLLOW", "LIKE", "SHARE", "SUBSCRIBE", "COMMENT"}


def cover_words(phrase: str) -> list[str]:
    return _WORD_RE.findall(str(phrase or "").upper())


def cover_quality_score(phrase: str, context: str = "") -> float:
    words = cover_words(phrase)
    if not 2 <= len(words) <= 3:
        return -100.0
    if any(word in _BANNED for word in words):
        return -100.0

    context_words = set(_WORD_RE.findall(str(context or "").upper())) - _STOP
    semantic_stems = {"CHOICES": "CHOICE", "REPEATED": "REPEAT", "RESULTS": "RESULT"}
    meaningful = {semantic_stems.get(word, word) for word in words} - _STOP
    overlap = len(meaningful & context_words)
    power = len(meaningful & _POWER)
    if not meaningful or (overlap == 0 and power == 0):
        return -100.0

    score = 2.0 * overlap + 2.5 * power
    if len(words) == 2:
        score += 1.0
    if len(words) == 3 and words[0] not in _STOP:
        score += 0.5
    if any(len(word) >= 7 for word in words):
        score += 0.5
    if any(word.isdigit() for word in words):
        score -= 1.5
    return score


def select_cover(original: str, candidates: list[str], context: str = "", recent: list[str] | None = None) -> tuple[str, float]:
    recent_keys = {str(value).strip().upper() for value in (recent or [])}
    pool = []
    seen = set()
    for value in [original, *(candidates or [])]:
        phrase = " ".join(cover_words(value))
        key = phrase.upper()
        if key and key not in seen:
            seen.add(key)
            pool.append(phrase)

    fresh_ranked = []
    all_ranked = []
    for phrase in pool:
        score = cover_quality_score(phrase, context)
        if score > -50:
            all_ranked.append((score, phrase))
            if phrase.upper() not in recent_keys:
                fresh_ranked.append((score, phrase))

    ranked = fresh_ranked or all_ranked
    if not ranked:
        raise ValueError("No cover candidate passed the 2–3 word relevance and impact gate.")

    ranked.sort(key=lambda item: (item[0], -len(item[1])), reverse=True)
    score, phrase = ranked[0]
    if score < 2.5:
        raise ValueError(f"Best cover candidate scored {score:.1f}, below the minimum quality threshold.")
    return phrase, score


MIN_COVER_MEAN_LUMA = 18.0
MIN_COVER_P90_LUMA = 45.0

def apply_repeated_choices_theme(script):
    """Apply the approved Run #831 creative direction as one coherent package."""
    script.category = "mirror"
    script.mood = "dangerous"
    script.cover = "SAME CHOICES"
    script.title = "SAME CHOICES | INNER DISCIPLINE"
    script.lines = [
        "YOU KEEP MAKING THE SAME CHOICE.",
        "The same choice returns.",
        "The same result follows.",
        "Nothing changes until you choose differently.",
    ]
    script.task = "Show one continuous, controlled strength-training repetition."
    script.pacing = "smart_cold"
    return script


def assert_repeated_choices_theme(script):
    """Fail closed unless every creative field matches the approved theme."""
    expected_lines = [
        "YOU KEEP MAKING THE SAME CHOICE.",
        "The same choice returns.",
        "The same result follows.",
        "Nothing changes until you choose differently.",
    ]
    expected = {
        "category": "mirror",
        "mood": "dangerous",
        "cover": "SAME CHOICES",
        "title": "SAME CHOICES | INNER DISCIPLINE",
        "task": "Show one continuous, controlled strength-training repetition.",
        "pacing": "smart_cold",
    }
    mismatches = [
        f"{field}={getattr(script, field, None)!r} (expected {value!r})"
        for field, value in expected.items()
        if getattr(script, field, None) != value
    ]
    if list(getattr(script, "lines", []) or []) != expected_lines:
        mismatches.append("script lines do not match the approved repeated-choices script")
    if mismatches:
        raise ValueError("REPEATED_CHOICES PACKAGE REJECTED: " + "; ".join(mismatches))
    return True


def synchronize_title_with_cover(script):
    """Keep published title copy aligned with the final, quality-gated cover."""
    cover = " ".join(cover_words(getattr(script, "cover", "")))
    if not cover:
        raise ValueError("Cannot synchronize Reel title: final cover copy is empty.")
    current_title = str(getattr(script, "title", "") or "")
    brand_suffix = (
        current_title.split("|", 1)[1].strip()
        if "|" in current_title
        else "INNER DISCIPLINE"
    ) or "INNER DISCIPLINE"
    script.title = f"{cover} | {brand_suffix}"
    return script.title


def cover_exposure_metrics(image):
    """Measure grayscale exposure of a rendered cover image."""
    pixels = np.asarray(image.convert("L") if hasattr(image, "convert") else image, dtype=np.float32)
    if pixels.ndim != 2 or pixels.size == 0:
        raise ValueError("Cover exposure check requires a non-empty grayscale image.")
    return {
        "mean_luma": float(np.mean(pixels)),
        "p90_luma": float(np.percentile(pixels, 90)),
    }


def assert_cover_exposure(image):
    """Fail generation when a cover is too dark to read reliably."""
    metrics = cover_exposure_metrics(image)
    if (
        metrics["mean_luma"] < MIN_COVER_MEAN_LUMA
        or metrics["p90_luma"] < MIN_COVER_P90_LUMA
    ):
        raise ValueError(
            "COVER EXPOSURE REJECTED: "
            f"mean={metrics['mean_luma']:.1f} (min {MIN_COVER_MEAN_LUMA:.1f}), "
            f"p90={metrics['p90_luma']:.1f} (min {MIN_COVER_P90_LUMA:.1f})."
        )
    return metrics



def apply_cover_brand_lockup(image, logo_path: str, font_path: str):
    """Add the repository's existing mark plus a readable brand wordmark."""
    from PIL import Image, ImageDraw, ImageFont

    base = image.convert("RGBA")
    if not logo_path:
        raise ValueError("Cover branding requires the existing logo asset.")
    with Image.open(logo_path) as source:
        mark = source.convert("RGBA")
    mark.thumbnail((112, 112), Image.LANCZOS)

    font = ImageFont.truetype(font_path, 48)
    label = "INNER DISCIPLINE"
    draw = ImageDraw.Draw(base)
    text_box = draw.textbbox((0, 0), label, font=font, stroke_width=1)
    text_w = text_box[2] - text_box[0]
    text_h = text_box[3] - text_box[1]

    gap = 22
    pad_x = 22
    pad_y = 18
    content_h = max(mark.height, text_h)
    panel_w = pad_x * 2 + mark.width + gap + text_w
    panel_h = pad_y * 2 + content_h
    if panel_w > base.width - 64:
        raise ValueError(
            f"Cover brand lockup is too wide ({panel_w}px) for {base.width}px canvas."
        )

    left = (base.width - panel_w) // 2
    bottom_margin = 84
    top = base.height - bottom_margin - panel_h
    draw.rounded_rectangle(
        (left, top, left + panel_w, top + panel_h),
        radius=18,
        fill=(0, 0, 0, 218),
        outline=(255, 255, 255, 92),
        width=2,
    )

    mark_x = left + pad_x
    mark_y = top + (panel_h - mark.height) // 2
    base.alpha_composite(mark, (mark_x, mark_y))

    text_x = mark_x + mark.width + gap
    text_y = top + (panel_h - text_h) // 2 - text_box[1]
    draw = ImageDraw.Draw(base)
    draw.text(
        (text_x, text_y),
        label,
        font=font,
        fill=(255, 255, 255, 255),
        stroke_width=1,
        stroke_fill=(0, 0, 0, 255),
    )
    underline_y = top + panel_h - 10
    draw.rounded_rectangle(
        (text_x, underline_y, min(left + panel_w - pad_x, text_x + 116), underline_y + 4),
        radius=2,
        fill=(255, 72, 42, 255),
    )
    return base.convert("RGB")
