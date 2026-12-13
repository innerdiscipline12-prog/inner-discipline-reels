"""V35 external stock-footage acquisition with safe local fallback.

Providers are opt-in through GitHub Actions secrets. Search metadata is cached
for 24 hours, one clip maximum is downloaded per generation, and provider IDs
are kept in a recent-use ledger to prevent repetition.
"""
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import cv2
import numpy as np
from pathlib import Path

from background_validation import validate_video_first_frame

CACHE_VERSION = 1
CACHE_TTL_SECONDS = 24 * 60 * 60
MAX_DOWNLOAD_BYTES = 120 * 1024 * 1024
MIN_VIDEO_BYTES = 100 * 1024
REQUEST_TIMEOUT = 25
SEARCH_TIMEOUT = 18
RECENT_LIMIT = 60

MOOD_QUERIES = {
    # Pixabay search works better with short, recognizable stock-footage terms.
    "broken": "man thinking",
    "morning": "morning routine",
    "dangerous": "gym workout",
    "rebuild": "man working",
    "challenge": "writing journal",
}
# Rotate across genuinely different scene concepts. Recent query history is
# persisted in the same usage ledger as selected clips.
MOOD_QUERY_VARIANTS = {
    # Search for visible actions and settings that fit the INNER Discipline world.
    "broken": ("man walking alone", "solitary man at night", "man reflecting dark", "man thinking alone"),
    "morning": ("man running sunrise", "early morning training", "man waking up", "morning workout man"),
    "dangerous": ("man boxing training", "man strength training", "intense gym workout", "man running alone"),
    "rebuild": ("man working alone", "man training alone", "focused man working", "man building workshop"),
    "challenge": ("man writing journal", "man planning notebook", "man working desk alone", "man training hard"),
}
MOOD_FALLBACK_QUERIES = {
    "broken": "man alone",
    "morning": "man running",
    "dangerous": "man training",
    "rebuild": "man working",
    "challenge": "man writing",
}

MOOD_SCENE_TAGS = {
    "broken": {"alone", "solitary", "reflection", "reflecting", "thinking", "walking", "night", "lonely"},
    "morning": {"morning", "sunrise", "waking", "alarm", "running", "training", "workout", "early"},
    "dangerous": {"gym", "boxing", "training", "workout", "running", "weightlifting", "strength", "athlete"},
    "rebuild": {"working", "work", "construction", "building", "workshop", "training", "craft", "focused"},
    "challenge": {"writing", "journal", "notebook", "planning", "studying", "training", "workout", "working"},
}
MALE_TAGS = {"man", "male", "men", "guy", "gentleman"}
BRAND_STYLE_TAGS = {
    "alone", "silhouette", "dark", "night", "cinematic", "moody", "focused",
    "focus", "strength", "effort", "sweat", "discipline", "industrial",
    "reflection", "concentration", "training", "workout", "boxing", "running",
    "journal", "writing", "working", "sunrise",
}
OFF_BRAND_TAGS = {
    "dance", "dancing", "party", "wedding", "celebration", "cartoon",
    "animation", "illustration", "gaming", "cooking", "food", "makeup",
    "fashion", "vacation", "tourism", "nightclub", "concert",
}
PIXABAY_MIN_RELEVANCE_SCORE = 5
TRAINING_ACTION_TAGS = {
    "deadlift", "deadlifting", "squat", "squatting", "weightlifting",
    "weightlifting", "lifting", "benchpress", "bench", "pushup", "pushups",
    "pullup", "pullups", "barbell", "dumbbell", "kettlebell", "snatch",
    "cleanandjerk", "powerlifting", "lunge", "lunges", "burpee", "burpees",
}


def has_explicit_training_action(tags):
    """Require action-level metadata; gym/workout/equipment words alone do not pass."""
    tokens = set(re.findall(r"[a-z]+", str(tags or "").lower()))
    compact = re.sub(r"[^a-z]", "", str(tags or "").lower())
    return bool(tokens & TRAINING_ACTION_TAGS or any(
        action in compact for action in ("benchpress", "cleanandjerk", "powerlifting")
    ))


def verify_visible_training_action(path, require_action_tags=False, tags=""):
    """Require a visible person and sustained body movement in sampled video frames.

    This is a conservative computer-vision gate, not a claim that a model understands
    exercise form. For stock candidates, action-specific provider tags are an
    additional mandatory signal; the pixels must independently show a moving person.
    """
    if require_action_tags and not has_explicit_training_action(tags):
        return False, "missing explicit training-action metadata"
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        return False, "video could not be opened for visual action verification"
    # HOG person detection is supplied by the pinned opencv-contrib build.
    # Fail closed with a useful diagnostic if an incompatible cv2 module is loaded.
    hog_type = getattr(cv2, "HOGDescriptor", None)
    default_people_detector = getattr(cv2, "HOGDescriptor_getDefaultPeopleDetector", None)
    if hog_type is None or not callable(default_people_detector):
        capture.release()
        return False, (
            "OpenCV person detector API is unavailable; expected "
            "opencv-contrib-python-headless==4.10.0.84"
        )
    try:
        hog = hog_type()
        hog.setSVMDetector(default_people_detector())
    except (AttributeError, cv2.error) as exc:
        capture.release()
        return False, "OpenCV HOG detector initialization failed: " + str(exc)
    fps = capture.get(cv2.CAP_PROP_FPS) or 25.0
    frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration = frame_count / fps if fps > 0 else 0
    if duration < 1.0:
        capture.release()
        return False, "clip too short for action verification"
    samples = [duration * fraction for fraction in (0.15, 0.30, 0.45, 0.60, 0.75, 0.90)]
    detections = []
    gray_frames = []
    for timestamp in samples:
        capture.set(cv2.CAP_PROP_POS_MSEC, timestamp * 1000)
        ok, frame = capture.read()
        if not ok or frame is None:
            continue
        height, width = frame.shape[:2]
        scale = min(1.0, 720.0 / max(height, width))
        if scale < 1.0:
            frame = cv2.resize(frame, (int(width * scale), int(height * scale)))
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        boxes, weights = hog.detectMultiScale(
            frame, winStride=(8, 8), padding=(8, 8), scale=1.05
        )
        if len(boxes):
            best = max(boxes, key=lambda box: box[2] * box[3])
            detections.append((best, gray))
            gray_frames.append(gray)
    capture.release()
    if len(detections) < 4:
        return False, "a clearly visible person was not detected in at least four sampled frames"
    motion_scores = []
    for (box_a, frame_a), (box_b, frame_b) in zip(detections, detections[1:]):
        x, y, w, h = box_a
        x2, y2, w2, h2 = box_b
        xa, ya = max(0, x), max(0, y)
        xb, yb = min(frame_a.shape[1], x + w), min(frame_a.shape[0], y + h)
        if xb <= xa or yb <= ya:
            continue
        flow = cv2.calcOpticalFlowFarneback(
            frame_a[ya:yb, xa:xb], frame_b[ya:yb, xa:xb],
            None, 0.5, 3, 15, 3, 5, 1.2, 0,
        )
        if flow.size:
            magnitude = np.sqrt(flow[..., 0] ** 2 + flow[..., 1] ** 2)
            motion_scores.append(float(np.median(magnitude)))
    if not motion_scores or max(motion_scores) < 0.45:
        return False, "visible person lacks sufficient body-region movement"
    return True, "visible person and sustained movement detected"

STOP_WORDS = {
    "about", "after", "again", "against", "because", "before", "being",
    "between", "could", "does", "doing", "down", "every", "from", "have",
    "into", "just", "keep", "like", "more", "most", "must", "never", "only",
    "over", "same", "should", "that", "their", "them", "then", "there",
    "these", "they", "this", "those", "through", "under", "until", "very",
    "what", "when", "where", "which", "while", "with", "would", "your",
    "you", "the", "and", "for", "are", "was", "were", "not", "but", "can",
    "will", "his", "her", "him", "our", "out", "too", "has", "had", "its",
    "man", "men", "life", "know", "feel", "felt", "same",
}


def build_search_query(script, history=None):
    """Create a concise scene-search phrase, rotating away from recent searches."""
    if os.getenv("INNER_DISCIPLINE_CREATIVE_THEME", "none").strip().lower() == "repeated_choices":
        return "man weightlifting gym repetition"
    mood = str(getattr(script, "mood", "generic") or "generic").lower()
    variants = MOOD_QUERY_VARIANTS.get(
        mood, ("cinematic man discipline", "man training outdoors", "focused man working", "man walking alone")
    )
    recent_queries = [
        str(item.get("query", "")).lower()
        for item in (history or {}).get("items", [])[-10:]
        if isinstance(item, dict)
    ]
    base = next(
        (term for term in variants
         if not any(query == term.lower() or query.startswith(term.lower() + " ") for query in recent_queries)),
        variants[0],
    )
    raw = " ".join([
        str(getattr(script, "cover", "")),
        " ".join(getattr(script, "lines", []) or []),
        str(getattr(script, "title", "")),
        str(getattr(script, "task", "")),
    ]).lower()
    tokens = re.findall(r"[a-z]{4,}", raw)
    useful = []
    for token in tokens:
        if token not in STOP_WORDS and token not in useful:
            useful.append(token)
        if len(useful) == 3:
            break
    # Add at most one script-specific term. Avoid turning a broad visual concept
    # into a long natural-language sentence that is unlikely to match stock tags.
    extra = next((token for token in useful if token not in base.split()), "")
    query = " ".join(part for part in (base, extra) if part).strip()
    return query[:100]


def _request_json(url, headers=None, sensitive_values=()):
    """Fetch provider JSON without allowing credentials or signed URLs into logs."""
    request_headers = {
        "Accept": "application/json",
        "User-Agent": "INNER-Discipline-Visual-Acquisition/35.1",
    }
    request_headers.update(headers or {})
    request = urllib.request.Request(url, headers=request_headers, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=SEARCH_TIMEOUT) as response:
            payload = response.read(8 * 1024 * 1024 + 1)
    except urllib.error.HTTPError as exc:
        # Pixabay documents a plain-text error body. Preserve a short, sanitized
        # description so 403s can be diagnosed without logging the request URL.
        try:
            body = exc.read(2048).decode("utf-8", errors="replace")
        except Exception:
            body = ""
        for secret in sensitive_values:
            if secret:
                body = body.replace(str(secret), "[REDACTED]")
        body = re.sub(r"(?i)(key\s*[=:]\s*)[^&\s]+", r"\1[REDACTED]", body)
        body = re.sub(r"[\x00-\x1f\x7f]", " ", body)
        body = " ".join(body.split())[:400]
        detail = body or "provider returned no error details"
        raise RuntimeError("HTTP {}: {}".format(exc.code, detail)) from None
    if len(payload) > 8 * 1024 * 1024:
        raise ValueError("Provider search response exceeded 8 MB.")
    data = json.loads(payload.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Provider returned an invalid JSON object.")
    return data


def _cached_search(provider, query, cache_path, fetcher):
    path = Path(cache_path)
    cache = {}
    try:
        if path.is_file():
            cache = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(cache, dict):
                cache = {}
    except (OSError, ValueError):
        cache = {}

    key = "{}:{}".format(provider, query.lower())
    entry = cache.get(key, {})
    now = int(time.time())
    if (
        isinstance(entry, dict)
        and entry.get("version") == CACHE_VERSION
        and now - int(entry.get("cached_at", 0)) < CACHE_TTL_SECONDS
        and isinstance(entry.get("results"), list)
    ):
        return entry["results"], cache, True

    results = fetcher()
    cache[key] = {
        "version": CACHE_VERSION,
        "cached_at": now,
        "results": results,
    }
    # Bound cache growth while retaining the newest entries.
    cache = dict(sorted(
        cache.items(),
        key=lambda item: int(item[1].get("cached_at", 0)) if isinstance(item[1], dict) else 0,
        reverse=True,
    )[:40])
    return results, cache, False


def _pexels_search(query, api_key, cache_path):
    params = urllib.parse.urlencode({
        "query": query,
        "orientation": "portrait",
        "size": "large",
        "per_page": 30,
        "page": 1,
    })
    url = "https://api.pexels.com/v1/videos/search?" + params
    data, cache, cached = _cached_search(
        "pexels", query, cache_path,
        lambda: _request_json(url, {"Authorization": api_key}).get("videos", []),
    )
    return [_normalise_pexels(item) for item in data], cache, cached


def _normalise_pexels(item):
    files = item.get("video_files") or []
    usable = [
        f for f in files
        if f.get("link", "").startswith("https://")
        and str(f.get("file_type", "")).lower() in ("video/mp4", "video")
    ]
    if not usable:
        return None
    usable.sort(key=lambda f: (
        0 if int(f.get("height", 0)) > int(f.get("width", 0)) else 1,
        -int(f.get("height", 0)),
        -int(f.get("width", 0)),
    ))
    best = usable[0]
    user = item.get("user") or {}
    return {
        "provider": "pexels",
        "id": str(item.get("id", "")),
        "download_url": best.get("link"),
        "source_url": item.get("url", ""),
        "creator": user.get("name", ""),
        "creator_url": user.get("url", ""),
        "width": int(best.get("width", 0)),
        "height": int(best.get("height", 0)),
        "duration": int(item.get("duration", 0)),
        "license": "Pexels License - verify current terms for each use",
    }


def _pixabay_search(query, api_key, cache_path, fallback_query=None):
    def search(term):
        params = urllib.parse.urlencode({
            "key": api_key,
            "q": term,
            "per_page": 30,
            "safesearch": "true",
            # Keep server-side filtering broad; quality selection happens locally.
            "min_width": 640,
            "min_height": 360,
            "order": "popular",
        })
        url = "https://pixabay.com/api/videos/?" + params
        hits, cache, cached = _cached_search(
            "pixabay", term, cache_path,
            lambda: _request_json(url, sensitive_values=(api_key,)).get("hits", []),
        )
        print("V35 PIXABAY SEARCH:", "query=", term, "cached=", cached, "api_hits=", len(hits))
        return hits, cache, cached

    raw_hits, cache, cached = search(query)
    normalised = [_normalise_pixabay(item) for item in raw_hits]
    usable = sum(1 for item in normalised if item)
    if usable == 0 and fallback_query and fallback_query != query:
        print("V35 PIXABAY: primary query had no usable clips; trying one broader fallback.")
        fallback_hits, fallback_cache, fallback_cached = search(fallback_query)
        # Preserve both requests in the shared 24-hour cache, including an empty
        # primary result, so repeated generations do not re-query Pixabay.
        fallback_cache.update(cache)
        cache = fallback_cache
        fallback_normalised = [_normalise_pixabay(item) for item in fallback_hits]
        fallback_usable = sum(1 for item in fallback_normalised if item)
        if fallback_usable:
            raw_hits, normalised = fallback_hits, fallback_normalised
            cached, usable = fallback_cached, fallback_usable

    print("V35 PIXABAY NORMALIZATION:", "raw_hits=", len(raw_hits), "usable_renditions=", usable)
    return normalised, cache, cached


def _normalise_pixabay(item):
    renditions = item.get("videos") or {}
    choices = []
    for quality in ("large", "medium", "small", "tiny"):
        rendition = renditions.get(quality) or {}
        link = rendition.get("url", "")
        if link.startswith("https://"):
            choices.append((quality, rendition))
    if not choices:
        return None
    choices.sort(key=lambda pair: (
        0 if min(int(pair[1].get("width", 0)), int(pair[1].get("height", 0))) >= 640 else 1,
        0 if int(pair[1].get("height", 0)) > int(pair[1].get("width", 0)) else 1,
        -min(int(pair[1].get("width", 0)), int(pair[1].get("height", 0))),
        -int(pair[1].get("height", 0)),
    ))
    quality, best = choices[0]
    return {
        "provider": "pixabay",
        "id": str(item.get("id", "")),
        "download_url": best.get("url"),
        "source_url": item.get("pageURL", ""),
        "creator": item.get("user", ""),
        "creator_url": "",
        "width": int(best.get("width", 0)),
        "height": int(best.get("height", 0)),
        "duration": int(item.get("duration", 0)),
        "tags": str(item.get("tags", "")),
        "license": "Pixabay Content License - verify current terms for each use",
        "quality": quality,
    }


def _candidate_score(item):
    width = int(item.get("width", 0))
    height = int(item.get("height", 0))
    duration = int(item.get("duration", 0))
    if width < 640 or height < 360 or duration < 4:
        return -1
    ratio = width / max(1, height)
    # Portrait is best for 9:16 Reels; landscape remains usable with a center crop.
    ratio_penalty = abs(ratio - (9 / 16))
    # A 16:9 landscape clip is still usable after a 9:16 crop. The previous
    # 500x ratio penalty made every landscape result score below zero, so the
    # supposedly supported fallback was silently rejecting all landscape clips.
    return (100 if height > width else 0) + min(height, 2160) / 10 - ratio_penalty * 20 + min(duration, 60)


def _pixabay_visual_relevance_score(item, mood):
    """Score Pixabay tag metadata against the brand's male, purposeful visual standard."""
    tags = set(re.findall(r"[a-z]+", str(item.get("tags", "")).lower()))
    if not tags or not (tags & MALE_TAGS):
        return -1
    # Reject unmistakably unrelated stock categories even if a generic word matches.
    if tags & OFF_BRAND_TAGS:
        return -1
    scene_hits = tags & MOOD_SCENE_TAGS.get(str(mood).lower(), set())
    if not scene_hits:
        return -1
    style_hits = tags & BRAND_STYLE_TAGS
    score = min(len(scene_hits), 3) * 3
    score += min(len(style_hits), 3)
    score += 2  # explicit male subject tag
    return score


def _load_history(history_path):
    try:
        data = json.loads(Path(history_path).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {"recent_ids": [], "recent_hashes": [], "items": []}


def _rank_diverse_candidates(candidates, history_items):
    """Prefer unseen creators, then rotate among similarly strong candidates."""
    recent_creators = {
        str(item.get("creator", "")).strip().casefold()
        for item in history_items[-10:]
        if isinstance(item, dict) and str(item.get("creator", "")).strip()
    }
    fresh_creator_candidates = [
        item for item in candidates
        if not str(item.get("creator", "")).strip()
        or str(item.get("creator", "")).strip().casefold() not in recent_creators
    ]
    pool = fresh_creator_candidates or list(candidates)
    pool.sort(key=_candidate_score, reverse=True)
    if not pool:
        return []

    # Keep quality high while avoiding a rigid "always take the top score" rule.
    best_score = _candidate_score(pool[0])
    strong_pool = [
        item for item in pool
        if _candidate_score(item) >= best_score - 25
    ][:8]
    offset = len(history_items) % len(strong_pool)
    rotated = strong_pool[offset:] + strong_pool[:offset]
    selected_ids = {id(item) for item in strong_pool}
    return rotated + [item for item in pool if id(item) not in selected_ids]


def _download_video(candidate, destination):
    url = candidate.get("download_url", "")
    if not url.startswith("https://"):
        raise ValueError("Refusing non-HTTPS stock-video URL.")
    request = urllib.request.Request(url, headers={"User-Agent": "INNER-Discipline-Visual-Acquisition/35.1"})
    temp_path = str(destination) + ".part"
    total = 0
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            content_type = response.headers.get("Content-Type", "").lower()
            if content_type and not (content_type.startswith("video/") or "octet-stream" in content_type):
                raise ValueError("Provider download was not a video response.")
            with open(temp_path, "wb") as output:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_DOWNLOAD_BYTES:
                        raise ValueError("Stock video exceeded the 120 MB safety limit.")
                    output.write(chunk)
        if total < MIN_VIDEO_BYTES:
            raise ValueError("Downloaded stock video is too small to be valid.")
        with open(temp_path, "rb") as source:
            header = source.read(16)
        if b"ftyp" not in header[:12]:
            raise ValueError("Downloaded file does not have an MP4 container signature.")
        os.replace(temp_path, destination)
        decodable, reason = validate_video_first_frame(str(destination))
        if not decodable:
            destination.unlink(missing_ok=True)
            raise ValueError(
                "Downloaded stock video failed FFmpeg first-frame decode: "
                + (reason or "unknown decode error")
            )
        return total
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


def acquire_external_footage(script, temp_dir, cache_path, history_path):
    """Return a validated local MP4 path or None for seamless local fallback."""
    pixabay_key = os.getenv("PIXABAY_API_KEY", "").strip()
    pexels_key = os.getenv("PEXELS_API_KEY", "").strip()
    if not pixabay_key and not pexels_key:
        print("V35 EXTERNAL FOOTAGE: no provider API key configured; using GitHub library.")
        return None

    history = _load_history(history_path)
    query = build_search_query(script, history)
    recent_ids = set(history.get("recent_ids", [])[-RECENT_LIMIT:])
    recent_hashes = set(history.get("recent_hashes", [])[-RECENT_LIMIT:])
    providers = []
    if pixabay_key:
        mood = str(getattr(script, "mood", "generic") or "generic").lower()
        fallback_query = (
            "man strength training gym"
            if os.getenv("INNER_DISCIPLINE_CREATIVE_THEME", "none").strip().lower() == "repeated_choices"
            else MOOD_FALLBACK_QUERIES.get(mood, "motivation")
        )
        providers.append(("pixabay", lambda: _pixabay_search(
            query, pixabay_key, cache_path, fallback_query=fallback_query
        )))
    if pexels_key:
        providers.append(("pexels", lambda: _pexels_search(query, pexels_key, cache_path)))

    for provider, searcher in providers:
        try:
            candidates, cache, cached = searcher()
            Path(cache_path).write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
            normalized = [item for item in candidates if item and item.get("id")]
            valid = [item for item in normalized if _candidate_score(item) >= 0]
            recent_filtered = [
                item for item in valid
                if "{}:{}".format(item["provider"], item["id"]) not in recent_ids
            ]
            print(
                "V35 PROVIDER:", provider,
                "CACHED:", cached,
                "NORMALIZED:", len(normalized),
                "QUALITY_ACCEPTED:", len(valid),
                "AFTER_RECENT_DUPLICATE_FILTER:", len(recent_filtered),
            )
            if provider == "pixabay":
                mood = str(getattr(script, "mood", "generic") or "generic").lower()
                scored = [
                    (_pixabay_visual_relevance_score(item, mood), item)
                    for item in recent_filtered
                ]
                relevant = [
                    item for score, item in scored
                    if score >= PIXABAY_MIN_RELEVANCE_SCORE
                ]
                print(
                    "V35 PIXABAY BRAND FILTER:",
                    "MOOD:", mood,
                    "RELEVANT:", len(relevant),
                    "REJECTED_AS_OFF_BRAND:", len(recent_filtered) - len(relevant),
                )
                recent_filtered = relevant
                if not recent_filtered:
                    print("V35 PIXABAY: no brand-relevant male footage; refusing generic stock and trying next provider.")
                    continue
            if os.getenv("INNER_DISCIPLINE_CREATIVE_THEME", "none").strip().lower() == "repeated_choices":
                action_candidates = [
                    item for item in recent_filtered
                    if has_explicit_training_action(item.get("tags", ""))
                ]
                print("V35 TRAINING ACTION TAG GATE:", "ACCEPTED:", len(action_candidates),
                      "REJECTED:", len(recent_filtered) - len(action_candidates))
                recent_filtered = action_candidates
                if not recent_filtered:
                    print("V35: no candidate names a specific human training action; refusing gym-only footage.")
                    continue
            valid = _rank_diverse_candidates(recent_filtered, history.get("items", []))
            recent_creator_names = [
                str(item.get("creator", "")).strip()
                for item in history.get("items", [])[-10:]
                if isinstance(item, dict) and str(item.get("creator", "")).strip()
            ]
            print(
                "V35 CREATOR DIVERSITY:",
                "RECENT_CREATORS:", len(set(name.casefold() for name in recent_creator_names)),
                "CANDIDATE_ORDER:", [item.get("id") for item in valid[:8]],
            )
            for candidate in valid:
                destination = Path(temp_dir) / ("external_{}_{}.mp4".format(provider, candidate["id"]))
                try:
                    size = _download_video(candidate, destination)
                    if os.getenv("INNER_DISCIPLINE_CREATIVE_THEME", "none").strip().lower() == "repeated_choices":
                        visible, visual_reason = verify_visible_training_action(
                            destination, require_action_tags=True, tags=candidate.get("tags", "")
                        )
                        if not visible:
                            destination.unlink(missing_ok=True)
                            raise ValueError("VISIBLE TRAINING ACTION REJECTED: " + visual_reason)
                    digest = hashlib.sha256(destination.read_bytes()).hexdigest()
                    if digest in recent_hashes:
                        destination.unlink(missing_ok=True)
                        continue
                    record = {
                        "provider": candidate["provider"],
                        "id": candidate["id"],
                        "query": query,
                        "source_url": candidate.get("source_url", ""),
                        "creator": candidate.get("creator", ""),
                        "creator_url": candidate.get("creator_url", ""),
                        "license": candidate.get("license", ""),
                        "width": candidate.get("width", 0),
                        "height": candidate.get("height", 0),
                        "duration": candidate.get("duration", 0),
                        "bytes": size,
                        "sha256": digest,
                        "used_at": int(time.time()),
                    }
                    history.setdefault("recent_ids", []).append(
                        "{}:{}".format(candidate["provider"], candidate["id"])
                    )
                    history["recent_ids"] = history["recent_ids"][-RECENT_LIMIT:]
                    history.setdefault("recent_hashes", []).append(digest)
                    history["recent_hashes"] = history["recent_hashes"][-RECENT_LIMIT:]
                    history.setdefault("items", []).append(record)
                    history["items"] = history["items"][-200:]
                    Path(history_path).write_text(
                        json.dumps(history, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    print(
                        "V35 EXTERNAL FOOTAGE SELECTED:",
                        candidate["provider"], candidate["id"],
                        "{}x{}".format(candidate["width"], candidate["height"]),
                        "bytes=", size,
                    )
                    return str(destination)
                except Exception as exc:
                    print("V35 CANDIDATE REJECTED:", candidate.get("id"), str(exc))
                    continue
        except Exception as exc:
            print("V35 PROVIDER SEARCH FAILED:", provider, str(exc))
            continue

    print("V35 EXTERNAL FOOTAGE: no suitable external clip; using GitHub library.")
    return None
