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


def _hit_rejection_reason(hit):
    import re
    tokens = set(re.findall(r"[a-z]+", str(hit.get("tags", "")).lower()))
    blocked = sorted(tokens & REJECT_TAGS)
    return "blocked visual tags: " + ", ".join(blocked) if blocked else None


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
    photo_hit = next((hit for hit in photo_hits if hit.get("id") not in used_ids
                      and hit.get("largeImageURL") and not _hit_rejection_reason(hit)), None)
    if not photo_hit:
        raise PixabayAcquisitionError(
            "Pixabay returned no safe, usable photo-post image after tag screening.")
    used_ids.add(photo_hit.get("id"))
    assets["photo"] = _download(photo_hit, output_dir / "pixabay_photo.jpg", opener)

    stories = []
    for index, frame in enumerate(frames, start=1):
        query = str(frame.get("visual_search_query", "")).strip()
        if not query:
            raise PixabayAcquisitionError(f"Story frame {index} has no visual search query.")
        hits = _search(query, "vertical", api_key, cache_dir, opener)
        hit = next((item for item in hits if item.get("id") not in used_ids
                    and item.get("largeImageURL") and not _hit_rejection_reason(item)), None)
        if not hit:
            raise PixabayAcquisitionError(
                f"Pixabay returned no safe, distinct image for Story frame {index} after tag screening.")
        used_ids.add(hit.get("id"))
        stories.append(_download(hit, output_dir / f"pixabay_story_{index:02d}.jpg", opener))

    if len(stories) != 3 or len(used_ids) != 4:
        raise PixabayAcquisitionError("V4 acquisition must return four distinct Pixabay photos.")
    return {"photo": assets["photo"], "stories": stories, "source": "Pixabay",
            "image_count": 4}
