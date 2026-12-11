"""V4 brand-locked renderer for INNER Discipline photo posts and Stories.

Uses the repository's exact logo and Anton font plus stills extracted from
existing cinematic source footage. Offline only: it never publishes.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import cv2
from PIL import Image, ImageDraw, ImageFont

from originality import assert_novel

PHOTO_SIZE = (1080, 1350)
STORY_SIZE = (1080, 1920)
BLACK = (8, 8, 10)
RED = (205, 24, 38)
WHITE = (246, 244, 240)
MUTED = (190, 184, 181)
SAFE_X = 86
PHOTO_SAFE_TOP, PHOTO_SAFE_BOTTOM = 110, 1110
STORY_SAFE_TOP, STORY_SAFE_BOTTOM = 260, 1540
STORY_LOGO_Y = 0.735


def _require_brand_assets(font_path, logo_path):
    if not font_path or not Path(font_path).is_file():
        raise FileNotFoundError(f"Required Anton font not found: {font_path}")
    if not logo_path or not Path(logo_path).is_file():
        raise FileNotFoundError(f"Required INNER Discipline logo not found: {logo_path}")
    font = ImageFont.truetype(str(font_path), 40)
    if "Anton" not in " ".join(font.getname()):
        raise ValueError(f"Expected Anton font, got: {font.getname()}")
    with Image.open(logo_path) as logo:
        if logo.format != "PNG":
            raise ValueError("Brand logo must be the original PNG asset.")
        if logo.width < 100 or logo.height < 50:
            raise ValueError("Brand logo dimensions are unexpectedly small.")


def _background(size, source_path, zoom=1.0, focus=(0.5, 0.5)):
    source_path = Path(source_path)
    if not source_path.is_file():
        raise FileNotFoundError(f"Cinematic background still not found: {source_path}")
    with Image.open(source_path) as source:
        source = source.convert("RGB")
        target_ratio = size[0] / size[1]
        source_ratio = source.width / source.height
        if source_ratio > target_ratio:
            new_width = int(source.height * target_ratio)
            left = (source.width - new_width) // 2
            source = source.crop((left, 0, left + new_width, source.height))
        else:
            new_height = int(source.width / target_ratio)
            top = (source.height - new_height) // 2
            source = source.crop((0, top, source.width, top + new_height))
        if zoom > 1.0:
            crop_w = max(1, int(source.width / zoom))
            crop_h = max(1, int(source.height / zoom))
            center_x = int(source.width * min(1.0, max(0.0, focus[0])))
            center_y = int(source.height * min(1.0, max(0.0, focus[1])))
            left = min(max(0, center_x - crop_w // 2), source.width - crop_w)
            top = min(max(0, center_y - crop_h // 2), source.height - crop_h)
            source = source.crop((left, top, left + crop_w, top + crop_h))
        image = source.resize(size, Image.Resampling.LANCZOS)
    # Apply one restrained treatment to every format so the source exposure
    # cannot create radically different atmospheres between Story frames.
    shade = Image.new("RGBA", size, (0, 0, 0, 165))
    image = Image.alpha_composite(image.convert("RGBA"), shade)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 6, size[1]), fill=RED)
    draw.rectangle((6, 0, size[0], 4), fill=(125, 12, 25, 110))
    return image.convert("RGB")


def _wrap(draw, text, font, max_width, stroke=0):
    words = re.sub(r"\\s+", " ", str(text or "").strip()).split()
    lines, current = [], []
    for word in words:
        candidate = " ".join(current + [word])
        if draw.textbbox((0, 0), candidate, font=font, stroke_width=stroke)[2] <= max_width:
            current.append(word)
        else:
            if not current:
                raise ValueError(f"Word is too wide for safe area: {word}")
            lines.append(" ".join(current))
            current = [word]
    if current:
        lines.append(" ".join(current))
    return lines


def _draw_centered(draw, text, font, center_y, max_width, color=WHITE, line_gap=18, stroke=2):
    lines = _wrap(draw, text, font, max_width, stroke=stroke)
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


def _fit_font(draw, text, font_path, max_size, min_size, max_width, max_height, max_lines=4):
    for size in range(max_size, min_size - 1, -4):
        font = ImageFont.truetype(str(font_path), size)
        lines = _wrap(draw, text, font, max_width, stroke=2)
        boxes = [draw.textbbox((0, 0), line, font=font, stroke_width=2) for line in lines]
        height = sum(b[3] - b[1] for b in boxes) + 14 * max(0, len(boxes) - 1)
        if len(lines) <= max_lines and height <= max_height:
            return font
    raise ValueError("Headline cannot fit the approved safe area without clipping.")


def _place_logo(image, logo_path, font_path, y_ratio, max_width=190):
    """Render the original brain/clock mark with the complete brand wordmark."""
    with Image.open(logo_path) as source:
        logo = source.convert("RGBA")
    scale = min(max_width / max(1, logo.width), 1.0)
    logo = logo.resize((int(logo.width * scale), int(logo.height * scale)), Image.Resampling.LANCZOS)
    wordmark_font = ImageFont.truetype(str(font_path), 25 if image.height < 1500 else 28)
    label = "INNER Discipline"
    probe = ImageDraw.Draw(image)
    text_box = probe.textbbox((0, 0), label, font=wordmark_font)
    text_w, text_h = text_box[2] - text_box[0], text_box[3] - text_box[1]
    gap = 8
    total_h = logo.height + gap + text_h
    top = int(image.height * y_ratio - total_h / 2)
    logo_x = (image.width - logo.width) // 2
    image.paste(logo, (logo_x, top), logo)
    text_x = (image.width - text_w) // 2
    text_y = top + logo.height + gap - text_box[1]
    ImageDraw.Draw(image).text((text_x, text_y), label, font=wordmark_font,
                               fill=WHITE, stroke_width=1, stroke_fill=(0, 0, 0))
    return (min(logo_x, text_x), top, max(logo_x + logo.width, text_x + text_w),
            top + total_h)



def _place_story_profile(image, font_path, logo_path):
    """Draw the established account identity in the Story safe header."""
    draw = ImageDraw.Draw(image)
    avatar_size = 76
    avatar_x, avatar_y = 86, 112
    draw.ellipse((avatar_x, avatar_y, avatar_x + avatar_size, avatar_y + avatar_size),
                 fill=(18, 18, 20), outline=WHITE, width=3)
    with Image.open(logo_path) as source:
        mark = source.convert("RGBA")
    mark.thumbnail((avatar_size - 18, avatar_size - 18), Image.Resampling.LANCZOS)
    image.paste(mark, (avatar_x + (avatar_size - mark.width) // 2,
                       avatar_y + (avatar_size - mark.height) // 2), mark)
    name_font = ImageFont.truetype(str(font_path), 34)
    username = "@innerdisciplinefocus"
    name_x, name_y = 184, 132
    draw.text((name_x, name_y), username, font=name_font, fill=WHITE,
              stroke_width=1, stroke_fill=(0, 0, 0))
    name_box = draw.textbbox((name_x, name_y), username, font=name_font,
                             stroke_width=1)
    tick_x = name_box[2] + 14
    tick_y = name_y + 18
    tick_r = 17
    draw.ellipse((tick_x, tick_y, tick_x + tick_r * 2, tick_y + tick_r * 2),
                 fill=(30, 144, 255))
    draw.line((tick_x + 9, tick_y + 18, tick_x + 15, tick_y + 24),
              fill=(255, 255, 255), width=4)
    draw.line((tick_x + 15, tick_y + 24, tick_x + 26, tick_y + 10),
              fill=(255, 255, 255), width=4)
    return (avatar_x, avatar_y, tick_x + tick_r * 2, tick_y + tick_r * 2)

def _assert_bounds(boxes, size, top, bottom, horizontal=SAFE_X):
    width, height = size
    for box in boxes:
        if box[0] < horizontal or box[2] > width - horizontal:
            raise ValueError(f"Text exceeds horizontal safe area: {box}")
        if box[1] < top or box[3] > bottom:
            raise ValueError(f"Text exceeds vertical safe area: {box}")


def _draw_supporting(draw, text, font_path, center_y, max_width, size=30):
    if not text:
        return []
    font = ImageFont.truetype(str(font_path), size)
    lines = _wrap(draw, text, font, max_width)
    if len(lines) > 2:
        lines = lines[:2]
    boxes = []
    line_height = size + 12
    y = int(center_y - len(lines) * line_height / 2)
    for line in lines:
        box = draw.textbbox((0, 0), line, font=font)
        x = (draw._image.size[0] - (box[2] - box[0])) // 2
        draw.text((x, y), line, font=font, fill=MUTED)
        boxes.append((x + box[0], y + box[1], x + box[2], y + box[3]))
        y += line_height
    return boxes


def render_photo(brief, output_path, *, font_path, logo_path, background_path):
    if brief.get("format") != "photo":
        raise ValueError("render_photo requires a photo creative brief")
    _require_brand_assets(font_path, logo_path)
    image = _background(PHOTO_SIZE, background_path, zoom=1.32, focus=(0.28, 0.78))
    draw = ImageDraw.Draw(image)
    title = str(brief["structure"]["image_text"]).upper()
    title_font = _fit_font(draw, title, font_path, 108, 64, PHOTO_SIZE[0] - 2 * SAFE_X, 440)
    title_boxes = _draw_centered(draw, title, title_font, 0.405 * PHOTO_SIZE[1],
                                 PHOTO_SIZE[0] - 2 * SAFE_X, line_gap=14, stroke=3)
    supporting = str(brief["structure"].get("payoff", "")).strip()
    supporting_boxes = _draw_supporting(draw, supporting, font_path, 0.625 * PHOTO_SIZE[1],
                                         PHOTO_SIZE[0] - 2 * SAFE_X, size=27)
    _assert_bounds(title_boxes + supporting_boxes, PHOTO_SIZE, PHOTO_SAFE_TOP, PHOTO_SAFE_BOTTOM)
    logo_box = _place_logo(image, logo_path, font_path, 0.72, max_width=176)
    _assert_bounds([logo_box], PHOTO_SIZE, PHOTO_SAFE_TOP, PHOTO_SAFE_BOTTOM, horizontal=0)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path, format="PNG", optimize=True)
    return {"path": str(output_path), "size": list(PHOTO_SIZE), "text_bounds": title_boxes,
            "supporting_bounds": supporting_boxes,
            "logo_bounds": logo_box, "font": "Anton", "background": str(background_path)}


def render_story(brief, output_dir, *, font_path, logo_path, background_paths):
    if brief.get("format") != "story":
        raise ValueError("render_story requires a Story creative brief")
    _require_brand_assets(font_path, logo_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    frames = brief["structure"]["frames"]
    if len(frames) != 3 or len(background_paths) != 3:
        raise ValueError("V4 Stories require exactly three frames and three distinct backgrounds")
    if len({str(Path(p).resolve()) for p in background_paths}) != 3:
        raise ValueError("Story frames must use three distinct cinematic backgrounds")
    outputs, previous = [], []
    for index, (frame, background_path) in enumerate(zip(frames, background_paths), start=1):
        text = str(frame["text"]).strip()
        assert_novel(text, previous, label="Story frame", threshold=0.42)
        previous.append(text)
        image = _background(STORY_SIZE, background_path, zoom=1.08)
        draw = ImageDraw.Draw(image)
        profile_box = _place_story_profile(image, font_path, logo_path)
        role = str(frame["role"]).upper()
        # Reserve a small glyph/stroke allowance so measured text bounds,
        # not only nominal font width, remain inside the horizontal safe area.
        font = _fit_font(draw, text.upper(), font_path, 94, 58,
                         STORY_SIZE[0] - 2 * (SAFE_X + 8), 460, max_lines=4)
        boxes = _draw_centered(draw, text.upper(), font, STORY_SIZE[1] * 0.48,
                               STORY_SIZE[0] - 2 * (SAFE_X + 12), line_gap=20, stroke=3)
        _assert_bounds(boxes, STORY_SIZE, STORY_SAFE_TOP, STORY_SAFE_BOTTOM)
        logo_box = _place_logo(image, logo_path, font_path, STORY_LOGO_Y, max_width=145)
        path = output_dir / f"story_{index:02d}_{role.lower()}.png"
        image.save(path, format="PNG", optimize=True)
        outputs.append({"path": str(path), "size": list(STORY_SIZE), "role": role,
                        "text_bounds": boxes,
                        "logo_bounds": logo_box, "profile_bounds": profile_box,
                        "username": "@innerdisciplinefocus", "verified_badge": True,
                        "font": "Anton", "background": str(background_path)})
    return outputs


def render_all(brief_bundle, output_dir, *, font_path, logo_path, photo_background, story_backgrounds):
    briefs = brief_bundle["briefs"]
    output_dir = Path(output_dir)
    photo = render_photo(briefs["photo"], output_dir / "photo_post.png",
                         font_path=font_path, logo_path=logo_path,
                         background_path=photo_background)
    stories = render_story(briefs["story"], output_dir / "stories",
                           font_path=font_path, logo_path=logo_path,
                           background_paths=story_backgrounds)
    return {"photo": photo, "story": stories, "publishing_enabled": False}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--briefs", required=True)
    parser.add_argument("--output", default="outputs/v4")
    parser.add_argument("--font", default="Anton-Regular.ttf")
    parser.add_argument("--logo", default="logo.png")
    parser.add_argument("--photo-background", required=True)
    parser.add_argument("--story-backgrounds", nargs=3, required=True)
    args = parser.parse_args()
    bundle = json.loads(Path(args.briefs).read_text(encoding="utf-8"))
    result = render_all(bundle, args.output, font_path=args.font, logo_path=args.logo,
                        photo_background=args.photo_background,
                        story_backgrounds=args.story_backgrounds)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
