"""V4 static asset renderer for INNER Discipline photo posts and Stories.

Outputs:
- Photo: 1080x1350 (4:5)
- Story: three 1080x1920 (9:16) frames

The renderer is offline-only. It does not call Meta, schedule, or publish.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from originality import assert_novel

PHOTO_SIZE = (1080, 1350)
STORY_SIZE = (1080, 1920)
BLACK = (8, 8, 10)
RED = (205, 24, 38)
WHITE = (246, 244, 240)
MUTED = (164, 160, 158)
SAFE_X = 86
PHOTO_SAFE_TOP = 100
PHOTO_SAFE_BOTTOM = 1120
STORY_SAFE_TOP = 150
STORY_SAFE_BOTTOM = 1660


def _font(font_path, size):
    if font_path and Path(font_path).is_file():
        return ImageFont.truetype(str(font_path), size)
    try:
        return ImageFont.truetype("DejaVuSans-Bold.ttf", size)
    except OSError:
        return ImageFont.load_default()


def _background(size):
    width, height = size
    image = Image.new("RGB", size, BLACK)
    pixels = image.load()
    for y in range(height):
        shade = int(8 + 12 * (y / max(1, height - 1)))
        for x in range(width):
            glow = max(0.0, 1.0 - abs(x - width * 0.78) / (width * 0.78))
            pixels[x, y] = (shade + int(14 * glow), 7, 10)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 13, height), fill=RED)
    draw.line((SAFE_X, int(height * 0.13), width - SAFE_X, int(height * 0.13)), fill=(72, 20, 26), width=2)
    return image


def _wrap(draw, text, font, max_width):
    words = re.sub(r"\\s+", " ", str(text or "").strip()).split()
    lines, current = [], []
    for word in words:
        candidate = " ".join(current + [word])
        if draw.textbbox((0, 0), candidate, font=font)[2] <= max_width:
            current.append(word)
        else:
            if not current:
                raise ValueError(f"Word is too wide for safe area: {word}")
            lines.append(" ".join(current))
            current = [word]
    if current:
        lines.append(" ".join(current))
    return lines


def _draw_centered(draw, text, font, center_y, max_width, color=WHITE, line_gap=18, stroke=3):
    lines = _wrap(draw, text, font, max_width)
    boxes = [draw.textbbox((0, 0), line, font=font, stroke_width=stroke) for line in lines]
    heights = [box[3] - box[1] for box in boxes]
    total_h = sum(heights) + line_gap * max(0, len(lines) - 1)
    y = int(center_y - total_h / 2)
    bounds = []
    for line, box, line_h in zip(lines, boxes, heights):
        width = box[2] - box[0]
        x = (draw._image.size[0] - width) // 2
        draw.text((x, y), line, font=font, fill=color, stroke_width=stroke, stroke_fill=(0, 0, 0))
        bounds.append((x + box[0], y + box[1], x + box[2], y + box[3]))
        y += line_h + line_gap
    return bounds


def _place_logo(image, logo_path, y_ratio, max_width=190):
    if not logo_path or not Path(logo_path).is_file():
        return None
    logo = Image.open(logo_path).convert("RGBA")
    scale = min(max_width / max(1, logo.width), 1.0)
    logo = logo.resize((int(logo.width * scale), int(logo.height * scale)), Image.Resampling.LANCZOS)
    x = (image.width - logo.width) // 2
    y = int(image.height * y_ratio - logo.height / 2)
    image.paste(logo, (x, y), logo)
    return (x, y, x + logo.width, y + logo.height)


def _assert_bounds(boxes, size, top, bottom, horizontal=SAFE_X):
    width, height = size
    for box in boxes:
        if box[0] < horizontal or box[2] > width - horizontal:
            raise ValueError(f"Text exceeds horizontal safe area: {box}")
        if box[1] < top or box[3] > bottom:
            raise ValueError(f"Text exceeds vertical safe area: {box}")


def render_photo(brief, output_path, *, font_path=None, logo_path=None):
    if brief.get("format") != "photo":
        raise ValueError("render_photo requires a photo creative brief")
    size = PHOTO_SIZE
    image = _background(size)
    draw = ImageDraw.Draw(image)
    title = str(brief["structure"]["image_text"]).upper()
    title_font = _font(font_path, 112)
    title_boxes = _draw_centered(
        draw, title, title_font, size[1] * 0.43, size[0] - 2 * SAFE_X,
        color=WHITE, line_gap=12, stroke=4,
    )
    _assert_bounds(title_boxes, size, PHOTO_SAFE_TOP, PHOTO_SAFE_BOTTOM)
    accent_font = _font(font_path, 25)
    draw.text((SAFE_X, 62), "INNER DISCIPLINE  /  STANDARD", font=accent_font, fill=RED)
    logo_box = _place_logo(image, logo_path, 0.755, max_width=170)
    if logo_box:
        _assert_bounds([logo_box], size, PHOTO_SAFE_TOP, PHOTO_SAFE_BOTTOM, horizontal=0)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path, format="PNG", optimize=True)
    return {"path": str(output_path), "size": list(size), "text_bounds": title_boxes, "logo_bounds": logo_box}


def render_story(brief, output_dir, *, font_path=None, logo_path=None):
    if brief.get("format") != "story":
        raise ValueError("render_story requires a Story creative brief")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    frames = brief["structure"]["frames"]
    if len(frames) != 3:
        raise ValueError("V4 Story renderer requires exactly three frames")
    outputs = []
    previous = []
    for index, frame in enumerate(frames, start=1):
        text = str(frame["text"]).strip()
        assert_novel(text, previous, label="Story frame", threshold=0.42)
        previous.append(text)
        image = _background(STORY_SIZE)
        draw = ImageDraw.Draw(image)
        role = str(frame["role"]).upper()
        small = _font(font_path, 28)
        draw.text((SAFE_X, STORY_SAFE_TOP), f"INNER DISCIPLINE  /  {role}", font=small, fill=RED)
        font = _font(font_path, 100 if len(text) < 45 else 82)
        boxes = _draw_centered(
            draw, text.upper(), font, STORY_SIZE[1] * 0.47,
            STORY_SIZE[0] - 2 * SAFE_X, color=WHITE, line_gap=22, stroke=4,
        )
        _assert_bounds(boxes, STORY_SIZE, STORY_SAFE_TOP, STORY_SAFE_BOTTOM)
        logo_box = _place_logo(image, logo_path, 0.84, max_width=135)
        if logo_box:
            _assert_bounds([logo_box], STORY_SIZE, STORY_SAFE_TOP, STORY_SAFE_BOTTOM, horizontal=0)
        path = output_dir / f"story_{index:02d}_{role.lower()}.png"
        image.save(path, format="PNG", optimize=True)
        outputs.append({"path": str(path), "size": list(STORY_SIZE), "role": role, "text_bounds": boxes})
    return outputs


def render_all(brief_bundle, output_dir, *, font_path=None, logo_path=None):
    briefs = brief_bundle["briefs"]
    output_dir = Path(output_dir)
    photo = render_photo(
        briefs["photo"], output_dir / "photo_post.png",
        font_path=font_path, logo_path=logo_path,
    )
    stories = render_story(
        briefs["story"], output_dir / "stories",
        font_path=font_path, logo_path=logo_path,
    )
    return {"photo": photo, "story": stories, "publishing_enabled": False}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--briefs", required=True, help="JSON file created by V4 creative intelligence")
    parser.add_argument("--output", default="outputs/v4")
    parser.add_argument("--font", default="Anton-Regular.ttf")
    parser.add_argument("--logo", default="logo.png")
    args = parser.parse_args()
    bundle = json.loads(Path(args.briefs).read_text(encoding="utf-8"))
    result = render_all(bundle, args.output, font_path=args.font, logo_path=args.logo)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
