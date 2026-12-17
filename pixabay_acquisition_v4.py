"""Pixabay photo acquisition for V4 photo and Story rendering.

Search results are cached for 24 hours. Selected photos are downloaded locally;
the renderer never hotlinks to Pixabay and no publishing action is performed.
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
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
WIKIMEDIA_API_URL = "https://commons.wikimedia.org/w/api.php"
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
            if "429" in str(exc) or "too many requests" in str(exc).lower():
                raise PixabayAcquisitionError(
                    f"{role} provider rate-limited image downloads; stopping candidate requests safely: {exc}"
                ) from exc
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
    """Raised when a licensed image provider cannot supply a valid photo."""


def _open_with_rate_limit_retry(opener, request, timeout, retries=1):
    """Respect provider Retry-After responses without issuing request bursts."""
    for attempt in range(retries + 1):
        try:
            return opener(request, timeout=timeout)
        except HTTPError as exc:
            if exc.code != 429 or attempt >= retries:
                raise
            retry_after = None
            if exc.headers:
                retry_after = exc.headers.get("Retry-After")
            try:
                delay = max(1.0, float(retry_after))
            except (TypeError, ValueError):
                delay = float(2 ** (attempt + 1))
            time.sleep(delay)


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
        with _open_with_rate_limit_retry(opener, request, timeout=25) as response:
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
    ) or (
        provider == "Wikimedia Commons" and host == "upload.wikimedia.org"
    )
    if parsed.scheme != "https" or not allowed:
        raise PixabayAcquisitionError(f"{provider} returned an unexpected image host.")
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "INNER-Discipline-V4/1.0"})
        with _open_with_rate_limit_retry(opener, request, timeout=35) as response:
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
        ({"Pixabay": "pixabay_id", "Pexels": "pexels_id", "Openverse": "openverse_id", "Wikimedia Commons": "wikimedia_id"}.get(provider, "source_id")): hit.get("id"),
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


def _openverse_access_token(client_id, client_secret, opener):
    """Exchange Openverse OAuth client credentials for a short-lived bearer token."""
    if not client_id or not client_secret:
        raise PixabayAcquisitionError(
            "Openverse authentication requires both OPENVERSE_CLIENT_ID and "
            "OPENVERSE_CLIENT_SECRET GitHub secrets."
        )
    body = urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
    }).encode("ascii")
    request = urllib.request.Request(
        "https://api.openverse.org/v1/auth_tokens/token/",
        data=body,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "INNER-Discipline-V4/1.0",
        },
        method="POST",
    )
    try:
        with opener(request, timeout=25) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        raise PixabayAcquisitionError(
            f"Openverse OAuth token request failed: {exc}"
        ) from exc
    token = str(payload.get("access_token") or "").strip()
    if not token:
        raise PixabayAcquisitionError(
            "Openverse OAuth response did not contain an access_token."
        )
    return token


def _search_openverse(query, opener, access_token=None):
    """Search Openverse; use OAuth when configured and retain strict license filters."""
    # Keep licensing and safety filters strict, but avoid API-side size/aspect
    # filters: they can eliminate otherwise usable portraits before our own
    # dimension and visual-quality checks get a chance to inspect them.
    params = urllib.parse.urlencode({
        "q": query, "license_type": "commercial",
        "filter_dead": "true", "mature": "false", "category": "photograph",
        "page_size": 40,
    })
    headers = {"User-Agent": "INNER-Discipline-V4/1.0"}
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    request = urllib.request.Request(
        f"{OPENVERSE_API_URL}?{params}", headers=headers,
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
    if not normalized:
        license_counts = {}
        for item in results:
            code = str(item.get("license") or "missing").lower()
            license_counts[code] = license_counts.get(code, 0) + 1
        raise PixabayAcquisitionError(
            f"Openverse query '{query}' returned {len(results)} results but none "
            f"passed the commercial-license allowlist {sorted(allowed_licenses)}; "
            f"license counts={license_counts!r}."
        )
    return normalized


def _search_wikimedia(query, opener, cache_dir=None):
    """Anonymous Wikimedia Commons search with commercial reuse attribution."""
    cache_file = None
    if cache_dir is not None:
        cache_dir = Path(cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_key = hashlib.sha256(f"wikimedia|{query}".encode()).hexdigest()
        cache_file = cache_dir / f"wikimedia_{cache_key}.json"
        cached = _read_cache(cache_file)
        if cached is not None:
            return cached

    params = urllib.parse.urlencode({
        "action": "query", "format": "json", "formatversion": 2,
        "generator": "search", "gsrsearch": query, "gsrnamespace": 6,
        "gsrlimit": 40, "prop": "imageinfo|categories",
        "iiprop": "url|size|extmetadata", "iiurlwidth": 1600,
        "cllimit": 30,
    })
    request = urllib.request.Request(
        f"{WIKIMEDIA_API_URL}?{params}",
        headers={"User-Agent": "INNER-Discipline-V4/1.0 (https://github.com/innerdiscipline12-prog/inner-discipline-reels; licensed image discovery)"},
    )
    try:
        with _open_with_rate_limit_retry(opener, request, timeout=25) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        raise PixabayAcquisitionError(
            f"Wikimedia Commons search failed for '{query}': {exc}"
        ) from exc

    pages = (payload.get("query") or {}).get("pages") or []
    if isinstance(pages, dict):
        pages = list(pages.values())
    normalized = []
    for page in pages:
        imageinfo = (page.get("imageinfo") or [])
        if not imageinfo:
            continue
        info = imageinfo[0]
        metadata = info.get("extmetadata") or {}

        def field(name):
            value = metadata.get(name) or {}
            return html.unescape(re.sub(r"<[^>]+>", " ", str(value.get("value", "")))).strip()

        license_name = field("LicenseShortName")
        license_lower = license_name.lower()
        # Cropping/resizing is part of the renderer, so exclude NoDerivatives
        # and NonCommercial works. Only CC0, public-domain, CC BY and CC BY-SA
        # images can enter the candidate pool.
        if any(token in license_lower for token in ("noncommercial", "non-commercial", "by-nc", "by-nd", "no derivative")):
            continue
        if not (
            "cc0" in license_lower
            or "public domain" in license_lower
            or re.search(r"cc\s*by(?:-sa)?\b", license_lower)
        ):
            continue

        title = str(page.get("title") or "")
        category_names = [
            str(item.get("title", "")).replace("Category:", "")
            for item in (page.get("categories") or [])
        ]
        description = field("ImageDescription")
        artist = field("Artist")
        credit = field("Credit")
        tags = " ".join([title, *category_names, description])
        license_url = field("LicenseUrl") or field("License")
        attribution = field("Attribution") or credit or (
            f"{artist} — {license_name}" if artist else license_name
        )
        normalized.append({
            "id": f"wikimedia:{page.get('pageid')}",
            "largeImageURL": info.get("thumburl") or info.get("url"),
            "pageURL": info.get("descriptionurl"),
            "user": artist,
            "creator_url": None,
            "tags": tags,
            "alt": description or title,
            "imageWidth": info.get("width"),
            "imageHeight": info.get("height"),
            "provider": "Wikimedia Commons",
            "provider_source": "Wikimedia Commons",
            "license": license_name,
            "license_version": "",
            "license_url": license_url,
            "attribution": attribution,
        })
    if cache_file is not None:
        cache_file.write_text(
            json.dumps({"cached_at": time.time(), "hits": normalized}),
            encoding="utf-8",
        )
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
    """Acquire one photo-post image and three distinct Story images.

    Pixabay is preferred when configured. Openverse is the keyless fallback for
    every role, not just the action frame. Every provider goes through the same
    metadata, licensing, download, pixel-quality and uniqueness gates.
    """
    api_key = api_key or os.environ.get("PIXABAY_API_KEY")
    pexels_api_key = pexels_api_key or os.environ.get("PEXELS_API_KEY")
    opener = opener or urllib.request.urlopen
    output_dir = Path(output_dir)
    cache_dir = Path(cache_dir or output_dir.parent / ".pixabay_cache")
    briefs = brief_bundle["briefs"]
    photo_query = str(briefs["photo"].get("visual_search_query", "")).strip()
    frames = briefs["story"]["structure"]["frames"]
    if not photo_query or len(frames) != 3:
        raise PixabayAcquisitionError("Creative briefs must provide a photo query and exactly three Story frames.")

    used_ids = set()

    openverse_token_state = {"loaded": False, "value": None}

    def collect_openverse(queries):
        hits = []
        seen = set()
        failures = []
        for search_query in queries:
            try:
                if not openverse_token_state["loaded"]:
                    client_id = os.environ.get("OPENVERSE_CLIENT_ID", "").strip()
                    client_secret = os.environ.get("OPENVERSE_CLIENT_SECRET", "").strip()
                    if bool(client_id) != bool(client_secret):
                        raise PixabayAcquisitionError(
                            "Configure both OPENVERSE_CLIENT_ID and OPENVERSE_CLIENT_SECRET "
                            "GitHub secrets, or remove both to use anonymous access."
                        )
                    if client_id and client_secret:
                        openverse_token_state["value"] = _openverse_access_token(
                            client_id, client_secret, opener
                        )
                    openverse_token_state["loaded"] = True
                found = _search_openverse(
                    search_query, opener,
                    access_token=openverse_token_state["value"],
                )
            except PixabayAcquisitionError as exc:
                failures.append(str(exc))
                if "401" in str(exc) or "429" in str(exc):
                    break
                continue
            for hit in found:
                hit_id = hit.get("id")
                if hit_id not in seen:
                    seen.add(hit_id)
                    hits.append(hit)
        return hits, failures

    def acquire_role(query, role, destination, *, avoid_tags=None,
                     required_tags_any=None, required_action_tags_any=None):
        errors = []
        pixabay_queries = [query]
        if role == "action":
            # Pixabay tokenizes multiword queries narrowly. Start with the
            # action term so genuinely tagged deadlift photographs are discoverable;
            # metadata and image-quality gates below remain unchanged.
            pixabay_queries = [
                "deadlift",
                "barbell deadlift",
                "deadlifting",
                "man deadlifting",
                query,
            ]

        if api_key:
            pixabay_hits = []
            seen = set()
            for search_query in pixabay_queries:
                try:
                    found = _search(search_query, "vertical", api_key, cache_dir, opener)
                except PixabayAcquisitionError as exc:
                    errors.append(str(exc))
                    continue
                for hit in found:
                    hit_id = hit.get("id")
                    if hit_id not in seen:
                        seen.add(hit_id)
                        pixabay_hits.append(hit)
            try:
                return _acquire_qualified_photo(
                    pixabay_hits, used_ids, role, destination, opener,
                    avoid_tags=avoid_tags, required_tags_any=required_tags_any,
                    required_action_tags_any=required_action_tags_any,
                )
            except PixabayAcquisitionError as exc:
                errors.append(str(exc))

        # Keep the existing optional Pexels path for the most demanding action
        # frame, but never require its API key.
        if role == "action" and pexels_api_key:
            pexels_hits = []
            for search_query in (
                "African man performing barbell deadlift",
                "Black male athlete deadlifting barbell gym",
                "man deadlifting barbell side view",
            ):
                try:
                    pexels_hits.extend(_search_pexels(search_query, pexels_api_key, opener))
                except PixabayAcquisitionError as exc:
                    errors.append(str(exc))
            if pexels_hits:
                try:
                    return _acquire_qualified_photo(
                        pexels_hits, used_ids, role, destination, opener,
                        avoid_tags=avoid_tags, required_tags_any=required_tags_any,
                        required_action_tags_any=required_action_tags_any,
                    )
                except PixabayAcquisitionError as exc:
                    errors.append(str(exc))

        if role == "action":
            openverse_queries = [
                "deadlift barbell", "deadlifting barbell gym",
                "black man deadlift", "African man deadlift",
                "Black male athlete deadlifting", query,
            ]
        elif role == "hook":
            openverse_queries = [
                query, "man seated portrait", "male seated portrait",
                "man portrait",
            ]
        elif role == "reflection":
            openverse_queries = [
                query, "man working portrait", "male working portrait",
                "man thinking portrait",
            ]
        else:
            openverse_queries = [
                query, "man portrait", "male portrait", "man working",
            ]

        openverse_hits, openverse_errors = collect_openverse(openverse_queries)
        errors.extend(openverse_errors)
        if openverse_hits:
            try:
                return _acquire_qualified_photo(
                    openverse_hits, used_ids, role, destination, opener,
                    avoid_tags=avoid_tags, required_tags_any=required_tags_any,
                    required_action_tags_any=required_action_tags_any,
                )
            except PixabayAcquisitionError as exc:
                errors.append(str(exc))

        # Wikimedia Commons is the anonymous, no-secret fallback when Openverse
        # is unavailable. Its metadata must establish the same role relevance,
        # and its license metadata must permit commercial adaptation.
        # One broad, role-specific Commons query per asset keeps anonymous
        # API traffic low; metadata screening still rejects unrelated results.
        wikimedia_queries = ["deadlift"] if role == "action" else ["man"]
        wikimedia_hits = []
        for search_query in wikimedia_queries:
            try:
                wikimedia_hits.extend(_search_wikimedia(search_query, opener, cache_dir=cache_dir))
            except PixabayAcquisitionError as exc:
                errors.append(str(exc))
        if wikimedia_hits:
            try:
                return _acquire_qualified_photo(
                    wikimedia_hits, used_ids, role, destination, opener,
                    avoid_tags=avoid_tags, required_tags_any=required_tags_any,
                    required_action_tags_any=required_action_tags_any,
                )
            except PixabayAcquisitionError as exc:
                errors.append(str(exc))

        raise PixabayAcquisitionError(
            f"No visually qualified {role} image found. "
            f"Openverse returned {len(openverse_hits)} candidates. "
            + "; ".join(errors[-6:])
        )

    assets = {
        "photo": acquire_role(
            photo_query, "photo", output_dir / "photo_background.jpg"
        )
    }
    stories = []
    for index, frame in enumerate(frames, start=1):
        query = str(frame.get("visual_search_query", "")).strip()
        if not query:
            raise PixabayAcquisitionError(f"Story frame {index} has no visual search query.")
        role = str(frame.get("role", "")).strip().lower()
        stories.append(acquire_role(
            query, role, output_dir / f"story_{index:02d}_background.jpg",
            avoid_tags=frame.get("avoid_visual_tags", []),
            required_tags_any=frame.get("require_visual_tags_any", []),
            required_action_tags_any=(sorted(DEADLIFT_ACTION_TAGS) if role == "action" else None),
        ))

    if len(stories) != 3 or len(used_ids) != 4:
        raise PixabayAcquisitionError("V4 acquisition must return four distinct photos.")
    sources = sorted({asset["source"] for asset in [assets["photo"], *stories]})
    return {"photo": assets["photo"], "stories": stories,
            "source": sources[0] if len(sources) == 1 else "Mixed",
            "sources": sources, "image_count": 4}

