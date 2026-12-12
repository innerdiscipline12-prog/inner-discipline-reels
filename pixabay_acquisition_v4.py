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
PEXELS_API_URL = "https://api.pexels.com/v1/search"
OPENVERSE_API_URL = "https://api.openverse.org/v1/images/"
CACHE_TTL_SECONDS = 24 * 60 * 60
MAX_DOWNLOAD_BYTES = 24 * 1024 * 1024

# Metadata screening is a first fail-closed gate, not a substitute for human
# review or an image-content classifier.
REJECT_TAGS = {
    "smoke", "smoking", "cigarette", "cigarettes", "cigar", "cigars",
    "vape", "vaping", "tobacco", "alcohol", "beer", "wine", "liquor",
    "drugs", "drug", "marijuana", "cannabis", "weed", "joint", "hookah",
}

# Story 3 is a barbell deadlift brief, not generic strength training.
DEADLIFT_ACTION_TAGS = {"deadlift", "deadlifting"}
AFRICAN_IDENTITY_TAGS = {"african", "black"}
REJECT_ACTION_TAGS = {"curl", "curls", "bicep", "biceps", "dumbbell", "dumbbells", "kettlebell"}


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
    # For Story 3, ethnicity labels are not consistently indexed by stock
    # catalogs. Treat identity metadata as discovery hints only; the mandatory
    # human visual review must verify the African male protagonist in the pixels.
    if required and role != "action" and not tags & required:
        return "source tags do not establish the required subject identity"
    human = {"man", "men", "male", "gentleman", "guy"}
    if role in {"photo", "hook", "reflection"}:
        if not tags & human:
            return f"{role} image lacks a human-centered subject"
    elif role == "action":
        # Story 3 requires deadlift-specific source metadata. Generic gym,
        # weightlifting, squat, dumbbell and curl tags are never sufficient.
        conflicting_lift = sorted(tags & REJECT_ACTION_TAGS)
        if conflicting_lift:
            return "Story 3 source tags identify a non-deadlift lift: " + ", ".join(conflicting_lift)
        required_action = {str(tag).lower() for tag in (required_action_tags_any or DEADLIFT_ACTION_TAGS)}
        if not tags & required_action:
            return "Story 3 source tags do not establish a deadlift movement"
        # The remaining checks establish that the source is human-centred.
        # Generic gym, portrait, equipment, and unrelated task tags are not enough.
        if not tags & human:
            return "Story action image lacks a human male protagonist"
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
    context = {"gym", "fitness", "training", "workout", "athlete", "strength"}
    score = 20 if tags & male else 0
    if role == "action":
        score += 100 if tags & DEADLIFT_ACTION_TAGS else 0
        score += 4 * len(tags & context)
        score += 3 if "barbell" in tags else 0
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
            rejected.append(f"{hit.get('id')}: {reason or 'metadata screening rejected candidate'}")
            continue
        try:
            asset = _download(hit, destination, opener)
            visual = inspect_source_image(
                asset["path"], label=f"{role} candidate",
                max_red_share=MAX_ACTION_RED_SHARE if role == "action" else None,
            )
        except (PixabayAcquisitionError, OSError, ValueError) as exc:
            rejected.append(f"{hit.get('id')}: {exc}")
            Path(destination).unlink(missing_ok=True)
            continue
        if not visual["passed"]:
            rejected.append(f"{hit.get('id')}: " + "; ".join(visual["failures"]))
            Path(destination).unlink(missing_ok=True)
            continue
        used_ids.add(hit.get("id"))
        asset["visual_quality"] = visual["metrics"]
        return asset
    detail = "; ".join(rejected if role == "action" else rejected[-4:]) if rejected else "no metadata-qualified candidates"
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
    provider = str(hit.get("provider") or "Pixabay")
    parsed = urllib.parse.urlparse(str(url or ""))
    host = (parsed.hostname or "").lower()
    allowed = (
        provider == "Pixabay" and (host == "pixabay.com" or host.endswith(".pixabay.com"))
    ) or (
        provider == "Pexels" and (host == "pexels.com" or host.endswith(".pexels.com"))
    ) or (
        provider == "Openverse" and host == "api.openverse.org"
    )
    if parsed.scheme != "https" or not allowed:
        raise PixabayAcquisitionError(f"{provider} returned an unexpected image host.")
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "INNER-Discipline-V4/1.0"})
        with opener(request, timeout=35) as response:
            data = response.read(MAX_DOWNLOAD_BYTES + 1)
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise PixabayAcquisitionError(f"Could not download selected {provider} photo: {exc}") from exc
    if not data or len(data) > MAX_DOWNLOAD_BYTES:
        raise PixabayAcquisitionError("Selected Pixabay photo is empty or exceeds the size limit.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    try:
        with Image.open(destination) as image:
            image.verify()
        with Image.open(destination) as image:
            if image.width < 600 or image.height < 900:
                raise PixabayAcquisitionError(f"Selected {provider} image is below minimum dimensions ({image.width}x{image.height}; minimum 600x900).")
            image.convert("RGB").save(destination, format="JPEG", quality=94, optimize=True)
    except (OSError, ValueError) as exc:
        destination.unlink(missing_ok=True)
        raise PixabayAcquisitionError(f"Selected Pixabay file is not a valid image: {exc}") from exc
    return {
        "path": str(destination),
        ({"Pixabay": "pixabay_id", "Pexels": "pexels_id", "Openverse": "openverse_id"}.get(provider, "source_id")): hit.get("id"),
        "page_url": hit.get("pageURL"),
        "photographer": hit.get("user"),
        "alt": hit.get("alt", ""),
        "tags": hit.get("tags", ""),
        "license": hit.get("license"),
        "license_version": hit.get("license_version"),
        "license_url": hit.get("license_url"),
        "attribution": hit.get("attribution"),
        "creator_url": hit.get("creator_url"),
        "provider_source": hit.get("provider_source"),
        "width": hit.get("imageWidth"),
        "height": hit.get("imageHeight"),
        "source": provider,
    }


def _search_openverse(query, opener):
    """Anonymous Openverse search; only commercial-use-compatible results."""
    params = urllib.parse.urlencode({
        "q": query, "license_type": "commercial",
        "filter_dead": "true", "mature": "false", "category": "photograph",
        "size": "large", "aspect_ratio": "tall", "page_size": 20,
    })
    request = urllib.request.Request(
        f"{OPENVERSE_API_URL}?{params}",
        headers={"User-Agent": "INNER-Discipline-V4/1.0 (openverse anonymous API)"},
    )
    try:
        with opener(request, timeout=25) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        raise PixabayAcquisitionError(f"Openverse search failed for '{query}': {exc}") from exc
    results = payload.get("results")
    if not isinstance(results, list):
        raise PixabayAcquisitionError("Openverse response did not contain a results list.")
    normalized = []
    allowed_licenses = {"cc0", "pdm", "by", "by-sa"}
    for item in results:
        license_code = str(item.get("license") or "").lower()
        image_id = item.get("id")
        if not image_id or license_code not in allowed_licenses:
            continue
        image_url = f"https://api.openverse.org/v1/images/{image_id}/thumb/?full_size=true"
        tag_values = item.get("tags") or []
        tag_names = [str(tag.get("name", "")) for tag in tag_values if isinstance(tag, dict)]
        text_tags = " ".join([str(item.get("title") or ""), *tag_names])
        normalized.append({
            "id": f"openverse:{image_id}", "largeImageURL": image_url,
            "pageURL": item.get("foreign_landing_url"), "user": item.get("creator"),
            "creator_url": item.get("creator_url"), "tags": text_tags,
            "alt": item.get("title") or "", "imageWidth": item.get("width"),
            "imageHeight": item.get("height"), "provider": "Openverse",
            "category": item.get("category"),
            "provider_source": item.get("source"), "license": license_code,
            "license_version": item.get("license_version"),
            "license_url": item.get("license_url"),
            "attribution": item.get("attribution"),
        })
    return normalized


def _search_pexels(query, api_key, opener):
    """Search Pexels and normalize results into the strict shared candidate schema."""
    params = urllib.parse.urlencode({
        "query": query, "orientation": "portrait", "size": "large", "per_page": 80,
    })
    request = urllib.request.Request(
        f"{PEXELS_API_URL}?{params}",
        headers={"Authorization": api_key, "User-Agent": "INNER-Discipline-V4/1.0"},
    )
    try:
        with opener(request, timeout=25) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        raise PixabayAcquisitionError(f"Pexels search failed for '{query}': {exc}") from exc
    photos = payload.get("photos")
    if not isinstance(photos, list):
        raise PixabayAcquisitionError("Pexels response did not contain a photos list.")
    normalized = []
    for photo in photos:
        src = photo.get("src") or {}
        image_url = src.get("large2x") or src.get("large") or src.get("original")
        if not image_url:
            continue
        alt = str(photo.get("alt") or "")
        normalized.append({
            "id": f"pexels:{photo.get('id')}",
            "largeImageURL": image_url,
            "pageURL": photo.get("url"),
            "user": photo.get("photographer"),
            "tags": alt,
            "alt": alt,
            "imageWidth": photo.get("width"),
            "imageHeight": photo.get("height"),
            "provider": "Pexels",
        })
    return normalized


def acquire_v4_photos(brief_bundle, output_dir, *, api_key=None, pexels_api_key=None, cache_dir=None, opener=None):
    """Acquire exactly one photo-post image and three distinct Story images.

    Raises rather than silently falling back when a configured key/API fails.
    """
    api_key = api_key or os.environ.get("PIXABAY_API_KEY")
    if not api_key:
        raise PixabayAcquisitionError("PIXABAY_API_KEY is not configured.")
    pexels_api_key = pexels_api_key or os.environ.get("PEXELS_API_KEY")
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
                "African man performing barbell deadlift mid repetition in dark industrial gym",
                "Black male athlete deadlifting barbell, side view, full body, dark neutral gym",
                "man mid-repetition barbell deadlift with hips and knees extended, unbranded",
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
        try:
            story_asset = _acquire_qualified_photo(
                hits, used_ids, role, output_dir / f"pixabay_story_{index:02d}.jpg", opener,
                avoid_tags=frame.get("avoid_visual_tags", []),
                required_tags_any=frame.get("require_visual_tags_any", []),
                required_action_tags_any=(sorted(DEADLIFT_ACTION_TAGS) if role == "action" else None),
            )
        except PixabayAcquisitionError as pixabay_error:
            if role != "action":
                raise
            fallback_errors = [str(pixabay_error)]
            story_asset = None

            # Optional Pexels remains non-blocking; no key is required for Openverse.
            if pexels_api_key:
                pexels_hits = []
                for pexels_query in (
                    "African man performing barbell deadlift",
                    "Black male athlete deadlifting barbell gym",
                    "man deadlifting barbell side view",
                ):
                    try:
                        pexels_hits.extend(_search_pexels(pexels_query, pexels_api_key, opener))
                    except PixabayAcquisitionError as exc:
                        fallback_errors.append(str(exc))
                if pexels_hits:
                    try:
                        story_asset = _acquire_qualified_photo(
                            pexels_hits, used_ids, role,
                            output_dir / f"pexels_story_{index:02d}.jpg", opener,
                            avoid_tags=frame.get("avoid_visual_tags", []),
                            required_tags_any=frame.get("require_visual_tags_any", []),
                            required_action_tags_any=sorted(DEADLIFT_ACTION_TAGS),
                        )
                    except PixabayAcquisitionError as exc:
                        fallback_errors.append(str(exc))

            if story_asset is None:
                openverse_hits = []
                for openverse_query in (
                    "deadlift barbell",
                    "deadlifting barbell gym",
                    "black man deadlift",
                    "African man deadlift",
                    "Black male athlete deadlifting",
                ):
                    try:
                        openverse_hits.extend(_search_openverse(openverse_query, opener))
                    except PixabayAcquisitionError as exc:
                        fallback_errors.append(str(exc))
                if openverse_hits:
                    try:
                        story_asset = _acquire_qualified_photo(
                            openverse_hits, used_ids, role,
                            output_dir / f"openverse_story_{index:02d}.jpg", opener,
                            avoid_tags=frame.get("avoid_visual_tags", []),
                            required_tags_any=frame.get("require_visual_tags_any", []),
                            required_action_tags_any=sorted(DEADLIFT_ACTION_TAGS),
                        )
                    except PixabayAcquisitionError as exc:
                        fallback_errors.append(str(exc))

            if story_asset is None:
                candidate_tag_samples = [
                    f"{hit.get('id')} {hit.get('imageWidth')}x{hit.get('imageHeight')} "
                    f"{str(hit.get('tags', ''))[:180]}" for hit in openverse_hits[:15]
                ]
                raise PixabayAcquisitionError(
                    "No source produced a visually qualified African male deadlift image. "
                    f"Openverse returned {len(openverse_hits)} metadata candidates across broad searches. "
                    f"Openverse candidate metadata samples: {candidate_tag_samples!r}. "
                    + "; ".join(fallback_errors[-5:])
                ) from pixabay_error
        stories.append(story_asset)

    if len(stories) != 3 or len(used_ids) != 4:
        raise PixabayAcquisitionError("V4 acquisition must return four distinct photos.")
    sources = sorted({asset["source"] for asset in [assets["photo"], *stories]})
    return {"photo": assets["photo"], "stories": stories,
            "source": sources[0] if len(sources) == 1 else "Mixed",
            "sources": sources, "image_count": 4}
