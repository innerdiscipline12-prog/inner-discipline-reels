"""Pixabay photo acquisition for V4 photo and Story rendering.

Search results are cached for 24 hours. Selected photos are downloaded locally;
the renderer never hotlinks to Pixabay and no publishing action is performed.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path
from urllib.error import HTTPError, URLError

from PIL import Image

from v4_visual_quality import MAX_ACTION_RED_SHARE, inspect_source_image

API_URL = "https://pixabay.com/api/"
CACHE_TTL_SECONDS = 24 * 60 * 60
MAX_DOWNLOAD_BYTES = 24 * 1024 * 1024

# Metadata screening is a first fail-closed gate, not a substitute for human
# review or an image-content classifier.
REJECT_TAGS = {
    "smoke", "smoking", "cigarette", "cigarettes", "cigar", "cigars",
    "vape", "vaping", "tobacco", "alcohol", "beer", "wine", "liquor",
    "drugs", "drug", "marijuana", "cannabis", "weed", "joint", "hookah",
}


def _tag_tokens(hit):
    import re
    return set(re.findall(r"[a-z]+", str(hit.get("tags", "")).lower()))


def _hit_rejection_reason(hit):
    blocked = sorted(_tag_tokens(hit) & REJECT_TAGS)
    return "blocked visual tags: " + ", ".join(blocked) if blocked else None


def _story_relevance_reason(hit, role, avoid_tags=None, required_tags_any=None,
                            required_action_tags_any=None):
    """Fail closed when Pixabay tags contradict the frame's visual brief."""
    tags = _tag_tokens(hit)
    avoided = sorted(tags & {str(tag).lower() for tag in (avoid_tags or [])})
    if avoided:
        return "visual brief forbids source tags: " + ", ".join(avoided)
    required = {str(tag).lower() for tag in (required_tags_any or [])}
    if required and not tags & required:
        return "source tags do not establish the required subject identity"
    human = {"man", "men", "male", "gentleman", "guy"}
    if role in {"photo", "hook", "reflection"}:
        if not tags & human:
            return f"{role} image lacks a human-centered subject"
    elif role == "action":
        # Story 3 must show a male protagonist performing a concrete lift.
        # Generic gym, portrait, equipment, and unrelated task tags are not enough.
        action_cues = {
            "shoe", "shoes", "sport", "sports", "fitness", "gym", "training",
            "exercise", "workout", "running", "run", "laces", "tying", "tie",
            "work", "working", "task", "goal", "lifting", "lift", "weights",
            "weightlifting", "barbell", "dumbbell", "dumbbells", "squat",
            "squats", "deadlift", "deadlifting", "weightlifter", "pushup",
            "pushups", "push-up", "pullup", "pullups", "pull-up",
        }
        if not tags & human:
            return "Story action image lacks a human male protagonist"
        if not tags & action_cues:
            return "Story action image lacks an action-related source tag"
        concrete_action_cues = {
            "shoe", "shoes", "running", "run", "laces", "tying", "tie",
            "work", "working", "task", "goal", "lifting", "lift", "weights",
            "weightlifting", "barbell", "dumbbell", "dumbbells", "squat",
            "squats", "deadlift", "deadlifting", "weightlifter", "pushup",
            "pushups", "push-up", "pullup", "pullups", "pull-up",
        }
        if not tags & concrete_action_cues:
            return "Story action image lacks a specific visible-action source tag"
        required_action = {str(tag).lower() for tag in (required_action_tags_any or [])}
        if required_action and not tags & required_action:
            return "Story action image lacks a required lifting/action source tag"
    return None


def _select_hit(hits, used_ids, role=None, avoid_tags=None, required_tags_any=None,
                required_action_tags_any=None):
    candidates = []
    for hit in hits:
        if hit.get("id") in used_ids or not hit.get("largeImageURL"):
            continue
        if _hit_rejection_reason(hit):
            continue
        if role:
            reason = _story_relevance_reason(
                hit, role, avoid_tags=avoid_tags, required_tags_any=required_tags_any,
                required_action_tags_any=required_action_tags_any,
            )
            if reason:
                continue
        candidates.append(hit)
    return candidates[0] if candidates else None


def _metadata_relevance_score(hit, role):
    """Rank metadata-qualified candidates before downloading any image."""
    tags = _tag_tokens(hit)
    male = {"man", "men", "male", "gentleman", "guy"}
    lifting = {
        "lifting", "lift", "weights", "weightlifting", "barbell", "dumbbell",
        "dumbbells", "squat", "squats", "deadlift", "deadlifting", "weightlifter",
    }
    context = {"gym", "fitness", "training", "workout", "athlete", "strength"}
    score = 20 if tags & male else 0
    if role == "action":
        score += 20 if tags & lifting else 0
        score += 4 * len(tags & context)
        score += 3 * len(tags & {"barbell", "dumbbell", "dumbbells", "deadlift", "weightlifting"})
    return score


def _acquire_qualified_photo(hits, used_ids, role, destination, opener, avoid_tags=None,
                             required_tags_any=None, required_action_tags_any=None):
    """Try ranked candidates until one passes metadata and pixel screening."""
    rejected = []
    ranked_hits = [hit for _, hit in sorted(
        enumerate(hits),
        key=lambda item: (-_metadata_relevance_score(item[1], role), item[0]),
    )]
    for hit in ranked_hits:
        if _select_hit(
            [hit], used_ids, role=role, avoid_tags=avoid_tags,
            required_tags_any=required_tags_any,
            required_action_tags_any=required_action_tags_any,
        ) is None:
            reason = _hit_rejection_reason(hit)
            if reason is None and role:
                reason = _story_relevance_reason(
                    hit, role, avoid_tags=avoid_tags,
                    required_tags_any=required_tags_any,
                    required_action_tags_any=required_action_tags_any,
                )
            rejected.append(reason or "metadata screening rejected candidate")
            continue
        try:
            asset = _download(hit, destination, opener)
            visual = inspect_source_image(
                asset["path"], label=f"{role} candidate",
                max_red_share=MAX_ACTION_RED_SHARE if role == "action" else None,
            )
        except (PixabayAcquisitionError, OSError, ValueError) as exc:
            rejected.append(str(exc))
            Path(destination).unlink(missing_ok=True)
            continue
        if not visual["passed"]:
            rejected.append("; ".join(visual["failures"]))
            Path(destination).unlink(missing_ok=True)
            continue
        used_ids.add(hit.get("id"))
        asset["visual_quality"] = visual["metrics"]
        return asset
    detail = "; ".join(rejected[-4:]) if rejected else "no metadata-qualified candidates"
    raise PixabayAcquisitionError(
        f"No visually qualified {role} image found after screening {len(hits)} candidates: {detail}"
    )


class PixabayAcquisitionError(RuntimeError):
    """Raised when Pixabay cannot supply a valid, usable photo."""


def _read_cache(cache_file: Path):
    try:
        payload = json.loads(cache_file.read_text(encoding="utf-8"))
        if time.time() - float(payload["cached_at"]) <= CACHE_TTL_SECONDS:
            return payload["hits"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def _search(query, orientation, api_key, cache_dir, opener):
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_key = hashlib.sha256(f"{query}|{orientation}|photo".encode()).hexdigest()
    cache_file = cache_dir / f"{cache_key}.json"
    cached = _read_cache(cache_file)
    if cached is not None:
        return cached

    params = urllib.parse.urlencode({
        "key": api_key, "q": query, "image_type": "photo",
        "orientation": orientation, "safesearch": "true",
        "min_width": 600, "min_height": 900,
        "per_page": 40, "order": "popular",
    })
    request = urllib.request.Request(
        f"{API_URL}?{params}", headers={"User-Agent": "INNER-Discipline-V4/1.0"}
    )
    try:
        with opener(request, timeout=25) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        raise PixabayAcquisitionError(f"Pixabay search failed for '{query}': {exc}") from exc
    hits = payload.get("hits")
    if not isinstance(hits, list) or not hits:
        raise PixabayAcquisitionError(f"Pixabay returned no photos for '{query}'.")
    cache_file.write_text(json.dumps({"cached_at": time.time(), "hits": hits}),
                          encoding="utf-8")
    return hits


def _download(hit, destination, opener):
    url = hit.get("largeImageURL") or hit.get("webformatURL")
    parsed = urllib.parse.urlparse(str(url or ""))
    if parsed.scheme != "https" or not (parsed.hostname or "").endswith("pixabay.com"):
        raise PixabayAcquisitionError("Pixabay returned an unexpected image host.")
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "INNER-Discipline-V4/1.0"})
        with opener(request, timeout=35) as response:
            data = response.read(MAX_DOWNLOAD_BYTES + 1)
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise PixabayAcquisitionError(f"Could not download selected Pixabay photo: {exc}") from exc
    if not data or len(data) > MAX_DOWNLOAD_BYTES:
        raise PixabayAcquisitionError("Selected Pixabay photo is empty or exceeds the size limit.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    try:
        with Image.open(destination) as image:
            image.verify()
        with Image.open(destination) as image:
            if image.width < 600 or image.height < 900:
                raise PixabayAcquisitionError("Selected Pixabay photo is below minimum dimensions.")
            image.convert("RGB").save(destination, format="JPEG", quality=94, optimize=True)
    except (OSError, ValueError) as exc:
        destination.unlink(missing_ok=True)
        raise PixabayAcquisitionError(f"Selected Pixabay file is not a valid image: {exc}") from exc
    return {
        "path": str(destination),
        "pixabay_id": hit.get("id"),
        "page_url": hit.get("pageURL"),
        "photographer": hit.get("user"),
        "tags": hit.get("tags", ""),
        "width": hit.get("imageWidth"),
        "height": hit.get("imageHeight"),
        "source": "Pixabay",
    }


def acquire_v4_photos(brief_bundle, output_dir, *, api_key=None, cache_dir=None, opener=None):
    """Acquire exactly one photo-post image and three distinct Story images.

    Raises rather than silently falling back when a configured key/API fails.
    """
    api_key = api_key or os.environ.get("PIXABAY_API_KEY")
    if not api_key:
        raise PixabayAcquisitionError("PIXABAY_API_KEY is not configured.")
    opener = opener or urllib.request.urlopen
    output_dir = Path(output_dir)
    cache_dir = Path(cache_dir or output_dir.parent / ".pixabay_cache")
    briefs = brief_bundle["briefs"]
    photo_query = str(briefs["photo"].get("visual_search_query", "")).strip()
    frames = briefs["story"]["structure"]["frames"]
    if not photo_query or len(frames) != 3:
        raise PixabayAcquisitionError("Creative briefs must provide a photo query and exactly three Story frames.")

    assets = {}
    used_ids = set()
    photo_hits = _search(photo_query, "vertical", api_key, cache_dir, opener)
    assets["photo"] = _acquire_qualified_photo(
        photo_hits, used_ids, "photo", output_dir / "pixabay_photo.jpg", opener
    )

    stories = []
    for index, frame in enumerate(frames, start=1):
        query = str(frame.get("visual_search_query", "")).strip()
        if not query:
            raise PixabayAcquisitionError(f"Story frame {index} has no visual search query.")
        role = str(frame.get("role", "")).strip().lower()
        if role == "action":
            # Pixabay's broad natural-language search often returns portraits or
            # equipment. Search action-first variants, then deduplicate and rank
            # the combined metadata pool before downloading any image.
            search_queries = [
                "man mid repetition deadlifting barbell in dark industrial gym, male athlete",
                "Black man performing barbell squat in charcoal concrete gym, plain black clothing",
                "male weightlifter lifting barbell, unbranded black shirt, dark neutral gym",
                "man mid lift barbell in low key gym lighting, no logos, no red wall",
                query,
            ]
        else:
            search_queries = [query]

        hits = []
        seen_ids = set()
        search_failures = []
        for search_query in search_queries:
            try:
                query_hits = _search(search_query, "vertical", api_key, cache_dir, opener)
            except PixabayAcquisitionError as exc:
                search_failures.append(str(exc))
                continue
            for hit in query_hits:
                hit_id = hit.get("id")
                if hit_id not in seen_ids:
                    seen_ids.add(hit_id)
                    hits.append(hit)
        if not hits:
            detail = "; ".join(search_failures[-3:]) or "no candidates returned"
            raise PixabayAcquisitionError(
                f"Pixabay returned no candidates for Story frame {index}: {detail}"
            )
        stories.append(_acquire_qualified_photo(
            hits, used_ids, role, output_dir / f"pixabay_story_{index:02d}.jpg", opener,
            avoid_tags=frame.get("avoid_visual_tags", []),
            required_tags_any=frame.get("require_visual_tags_any", []),
            required_action_tags_any=(
                [
                    "lifting", "lift", "weights", "weightlifting", "barbell",
                    "dumbbell", "dumbbells", "squat", "squats", "deadlift",
                    "deadlifting", "weightlifter",
                ] if role == "action" else None
            ),
        ))

    if len(stories) != 3 or len(used_ids) != 4:
        raise PixabayAcquisitionError("V4 acquisition must return four distinct Pixabay photos.")
    return {"photo": assets["photo"], "stories": stories, "source": "Pixabay",
            "image_count": 4}
