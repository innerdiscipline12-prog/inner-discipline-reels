"""Fresh, read-only Pixabay metadata diagnostic for the V4 Story action frame.

Does not download images, modify acquisition rules, render, or publish.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

import v4_creative_intelligence as creative
from pixabay_acquisition_v4 import (
    API_URL, CACHE_TTL_SECONDS, _hit_rejection_reason, _story_relevance_reason,
)

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "outputs" / "v4_pixabay_diagnostics" / "story_action_fresh.json"


def main():
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key:
        raise RuntimeError("PIXABAY_API_KEY is required for the fresh metadata diagnostic.")

    store_path = ROOT / "performance_store_v4.json"
    store = (json.loads(store_path.read_text(encoding="utf-8"))
             if store_path.is_file() else {"schema_version": 1, "observations": []})
    bundle = creative.build_creative_briefs(store)
    frames = bundle["briefs"]["story"]["structure"]["frames"]
    if len(frames) != 3:
        raise RuntimeError("Expected exactly three Story frames.")
    frame = frames[2]
    query = str(frame.get("visual_search_query", "")).strip()
    if not query:
        raise RuntimeError("Story action frame has no visual_search_query.")

    # Mirror the acquisition search terms, starting broad enough for Pixabay
    # to return action-tagged candidates. This diagnostic remains read-only.
    queries = ["deadlift", "barbell deadlift", "deadlifting", "man deadlifting", query]
    hits_by_id = {}
    query_counts = {}
    for search_query in queries:
        params = urllib.parse.urlencode({
            "key": key, "q": search_query, "image_type": "photo",
            "orientation": "vertical", "safesearch": "true",
            "min_width": 600, "min_height": 900,
            "per_page": 40, "order": "popular",
        })
        request = urllib.request.Request(
            f"{API_URL}?{params}", headers={"User-Agent": "INNER-Discipline-V4-Diagnostics/1.0"}
        )
        with urllib.request.urlopen(request, timeout=25) as response:
            payload = json.loads(response.read().decode("utf-8"))
        hits = payload.get("hits")
        if not isinstance(hits, list):
            raise RuntimeError("Pixabay response did not contain a hits list.")
        query_counts[search_query] = len(hits)
        for hit in hits:
            hits_by_id.setdefault(hit.get("id"), hit)
    hits = list(hits_by_id.values())

    cache_key = hashlib.sha256(f"{query}|vertical|photo".encode()).hexdigest()
    cache_file = ROOT / ".pixabay_cache" / f"{cache_key}.json"
    cache_info = {"exists": cache_file.is_file(), "fresh": False, "cached_at": None,
                  "age_seconds": None, "candidate_count": 0, "ids": []}
    if cache_file.is_file():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            age = max(0, time.time() - float(cached["cached_at"]))
            cached_hits = cached.get("hits", [])
            cache_info.update({
                "fresh": age <= CACHE_TTL_SECONDS,
                "cached_at": cached.get("cached_at"),
                "age_seconds": round(age, 1),
                "candidate_count": len(cached_hits),
                "ids": [hit.get("id") for hit in cached_hits],
            })
        except (OSError, ValueError, TypeError, KeyError):
            cache_info["parse_error"] = True

    candidates = []
    for rank, hit in enumerate(hits, start=1):
        reason = _hit_rejection_reason(hit)
        if reason is None:
            reason = _story_relevance_reason(
                hit, "action",
                avoid_tags=frame.get("avoid_visual_tags", []),
                required_tags_any=frame.get("require_visual_tags_any", []),
            )
        candidates.append({
            "rank": rank,
            "id": hit.get("id"),
            "tags": hit.get("tags", ""),
            "page_url": hit.get("pageURL"),
            "photographer": hit.get("user"),
            "width": hit.get("imageWidth"),
            "height": hit.get("imageHeight"),
            "large_image_available": bool(hit.get("largeImageURL")),
            "rejection_reason": reason,
            "metadata_qualified": reason is None,
        })

    counts = {}
    for item in candidates:
        reason = item["rejection_reason"] or "metadata_qualified"
        counts[reason] = counts.get(reason, 0) + 1

    OUT.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "diagnostic_only": True,
        "publishing_enabled": False,
        "query": query,
        "query_counts": query_counts,
        "role": frame.get("role"),
        "required_tags_any": frame.get("require_visual_tags_any", []),
        "avoid_visual_tags": frame.get("avoid_visual_tags", []),
        "fresh_api_candidate_count": len(hits),
        "fresh_candidate_rejection_counts": counts,
        "fresh_candidate_ids": [item["id"] for item in candidates],
        "cached_search": cache_info,
        "candidate_details": candidates,
        "limitations": [
            "Fresh search is compared with cache metadata; no images are downloaded or visually inspected.",
            "Pixabay tags are metadata only and do not prove the pictured subject or action.",
        ],
    }
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({
        "diagnostic_report": str(OUT.relative_to(ROOT)),
        "fresh_candidates": len(hits),
        "rejection_counts": counts,
        "cache_exists": cache_info["exists"],
        "cache_candidate_count": cache_info["candidate_count"],
    }, indent=2))


if __name__ == "__main__":
    main()
