"""Facebook Reels performance feedback collector for INNER Discipline.

The collector verifies Meta insight metrics against a real Page Reel before
using them across the published Reel registry. Unsupported metrics are
isolated instead of invalidating the entire request. A run with published
Reels but zero newly collected records exits non-zero and preserves history.
"""

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

GRAPH_API_VERSION = os.getenv("META_GRAPH_API_VERSION", "v27.0")
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_API_VERSION}"
TOKEN_ENV = "FACEBOOK_PAGE_ACCESS_TOKEN"
REGISTRY_FILE = os.getenv("PUBLISHED_REELS_FILE", "published_reels.json")
HISTORY_FILE = os.getenv("PERFORMANCE_HISTORY_FILE", "performance_history_v33.json")

# Candidate metrics are probed individually. Only metrics accepted by Meta on
# a real Page Reel are used in the subsequent combined collection request.
REEL_METRICS = [
    "blue_reels_play_count",
    "fb_reels_replay_count",
    "fb_reels_total_plays",
    "post_impressions_unique",
    "post_video_avg_time_watched",
    "post_video_followers",
    "post_video_likes_by_reaction_type",
    "post_video_retention_graph",
    "post_video_social_actions",
    "post_video_view_time",
]


class MetaAPIError(RuntimeError):
    """Graph API failure with the HTTP status and structured Meta error."""

    def __init__(self, message, *, status=None, payload=None):
        super().__init__(message)
        self.status = status
        self.payload = payload if isinstance(payload, dict) else None

    @property
    def code(self):
        error = self.payload.get("error", {}) if self.payload else {}
        return error.get("code")

    @property
    def subcode(self):
        error = self.payload.get("error", {}) if self.payload else {}
        return error.get("error_subcode")

    def as_dict(self):
        return {
            "type": "meta_api_error",
            "status": self.status,
            "code": self.code,
            "subcode": self.subcode,
            "message": str(self),
            "payload": self.payload,
        }


def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as handle:
        value = json.load(handle)
    return value if isinstance(value, type(default)) else default


def save_json(path, value):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)


def _decode_http_error(exc):
    try:
        raw = exc.read().decode("utf-8", errors="replace")
        payload = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        payload = None

    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
        error = payload["error"]
        message = error.get("message") or "Meta Graph API request failed."
        return payload, message
    return payload, "Meta Graph API request failed with HTTP status " + str(exc.code)


def api_get(path, params):
    query = urllib.parse.urlencode(params)
    url = f"{GRAPH_BASE}/{path.lstrip('/')}?{query}"
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "inner-discipline-retention-engine/35"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as exc:
        payload, message = _decode_http_error(exc)
        raise MetaAPIError(message, status=exc.code, payload=payload) from exc

    if isinstance(payload, dict) and payload.get("error"):
        raise MetaAPIError(
            payload["error"].get("message") or "Meta Graph API returned an error.",
            payload=payload,
        )
    return payload


def extract_metric(data, name):
    for item in data.get("data", []):
        if item.get("name") != name:
            continue
        if "value" in item:
            return item["value"]
        values = item.get("values") or []
        if values:
            return values[-1].get("value")
    return None


def flatten_reaction_likes(value):
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, dict):
        return float(sum(v for v in value.values() if isinstance(v, (int, float))))
    return None


def flatten_social_actions(value):
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, dict):
        return float(sum(v for v in value.values() if isinstance(v, (int, float))))
    return None


def retention_curve(value):
    if not isinstance(value, list):
        return None
    curve = []
    for item in value:
        raw = item.get("value") if isinstance(item, dict) else item
        try:
            curve.append(float(raw))
        except (TypeError, ValueError):
            continue
    return curve or None


def build_record(item, metrics):
    avg_ms = extract_metric(metrics, "post_video_avg_time_watched")
    view_time_ms = extract_metric(metrics, "post_video_view_time")
    plays = extract_metric(metrics, "fb_reels_total_plays")
    starts = extract_metric(metrics, "blue_reels_play_count")
    replays = extract_metric(metrics, "fb_reels_replay_count")
    impressions = extract_metric(metrics, "post_impressions_unique")
    followers = extract_metric(metrics, "post_video_followers")
    likes = flatten_reaction_likes(
        extract_metric(metrics, "post_video_likes_by_reaction_type")
    )
    social = flatten_social_actions(
        extract_metric(metrics, "post_video_social_actions")
    )
    curve = retention_curve(extract_metric(metrics, "post_video_retention_graph"))

    duration = item.get("predicted_duration")
    try:
        duration = float(duration)
    except (TypeError, ValueError):
        duration = None

    try:
        avg_watch = float(avg_ms) / 1000.0 if avg_ms is not None else None
    except (TypeError, ValueError):
        avg_watch = None

    completion_rate = curve[-1] if curve else None
    avg_watch_pct = None
    if avg_watch is not None and duration and duration > 0:
        avg_watch_pct = avg_watch / duration

    def rate(numerator, denominator):
        try:
            if numerator is not None and denominator and float(denominator) > 0:
                return float(numerator) / float(denominator)
        except (TypeError, ValueError):
            pass
        return None

    return {
        "video_id": str(item["video_id"]),
        "output_base": item.get("output_base", ""),
        "published_at": item.get("published_at"),
        "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "category": item.get("category", "general"),
        "hook_family": item.get("hook_family", "general"),
        "retention_score": item.get("retention_score"),
        "predicted_duration": duration,
        "plays": plays,
        "starts": starts,
        "replays": replays,
        "unique_impressions": impressions,
        "average_watch_time": avg_watch,
        "average_watch_pct": avg_watch_pct,
        "completion_rate": completion_rate,
        "retention_curve": curve,
        "view_time_seconds": (
            float(view_time_ms) / 1000.0
            if isinstance(view_time_ms, (int, float))
            else None
        ),
        "followers": followers,
        "likes": likes,
        "social_actions": social,
        "share_comment_rate": rate(social, plays),
        "follow_rate": rate(followers, plays),
        "like_rate": rate(likes, plays),
    }


def fetch_reel(video_id, metrics=None):
    requested = metrics or REEL_METRICS
    return api_get(
        f"{video_id}/video_insights",
        {
            "metric": ",".join(requested),
            "period": "lifetime",
            "access_token": os.environ[TOKEN_ENV],
        },
    )


def discover_supported_metrics(registry):
    """Probe candidates one at a time, skipping inaccessible IDs until one works."""
    failures = []
    for item in reversed(registry):
        video_id = item.get("video_id")
        if not video_id:
            continue
        accepted = []
        metric_failures = []
        endpoint_usable = False
        for metric in REEL_METRICS:
            try:
                api_get(
                    f"{video_id}/video_insights",
                    {
                        "metric": metric,
                        "period": "lifetime",
                        "access_token": os.environ[TOKEN_ENV],
                    },
                )
                accepted.append(metric)
                endpoint_usable = True
            except MetaAPIError as exc:
                metric_failures.append({
                    "metric": metric,
                    "status": exc.status,
                    "code": exc.code,
                    "subcode": exc.subcode,
                    "message": str(exc),
                })
                # An object/edge error means this Reel cannot be used to test
                # metric validity. Try the next published Reel instead.
                message = str(exc).lower()
                object_edge_missing = (
                    exc.code == 100
                    and (
                        exc.subcode == 33
                        or "video_insights" in message
                        or "unsupported get request" in message
                    )
                )
                if object_edge_missing:
                    break

        if endpoint_usable:
            return {
                "probe_video_id": str(video_id),
                "supported_metrics": accepted,
                "rejected_metrics": metric_failures,
            }
        failures.append({
            "video_id": str(video_id),
            "reason": metric_failures[-1] if metric_failures else "No metrics tested",
        })

    raise RuntimeError(
        "Could not validate any insight metrics against the published Reel registry. "
        "Check that registry IDs are Page Reel IDs and that the Page token has "
        "the required Page access and insights permissions. Probe failures: "
        + json.dumps(failures[-5:], ensure_ascii=False)
    )


def diagnose():
    token = os.getenv(TOKEN_ENV)
    if not token:
        raise RuntimeError(f"{TOKEN_ENV} is not configured.")
    registry = load_json(REGISTRY_FILE, [])
    if not isinstance(registry, list) or not registry:
        raise RuntimeError(f"{REGISTRY_FILE} contains no published Reel records.")
    result = discover_supported_metrics(registry)
    print(json.dumps({"diagnostic": "PASS", **result}, ensure_ascii=False, indent=2))
    if not result["supported_metrics"]:
        raise RuntimeError("Meta accepted none of the candidate insight metrics.")


def collect():
    if not os.getenv(TOKEN_ENV):
        raise RuntimeError(f"{TOKEN_ENV} is not configured.")

    registry = load_json(REGISTRY_FILE, [])
    history = load_json(HISTORY_FILE, [])
    if not isinstance(registry, list):
        raise RuntimeError(f"{REGISTRY_FILE} must contain a JSON list.")
    if not isinstance(history, list):
        raise RuntimeError(f"{HISTORY_FILE} must contain a JSON list.")
    if not registry:
        print("No published Reel records are available; nothing to collect.")
        return

    # Never let one invalid metric invalidate the whole insights request.
    discovery = discover_supported_metrics(registry)
    supported_metrics = discovery["supported_metrics"]
    if not supported_metrics:
        raise RuntimeError("Meta did not accept any candidate insight metrics.")

    by_video = {
        str(row.get("video_id")): row
        for row in history
        if isinstance(row, dict) and row.get("video_id")
    }
    collected = 0
    skipped = 0
    failures = []

    for item in registry:
        video_id = item.get("video_id")
        if not video_id:
            skipped += 1
            continue
        try:
            metrics = fetch_reel(str(video_id), supported_metrics)
            by_video[str(video_id)] = build_record(item, metrics)
            collected += 1
        except Exception as exc:
            failure = {"video_id": str(video_id), "error": str(exc)}
            if isinstance(exc, MetaAPIError):
                failure.update(exc.as_dict())
            failures.append(failure)

    updated = sorted(
        by_video.values(),
        key=lambda row: row.get("published_at") or "",
        reverse=True,
    )
    # Save successful updates and preserve prior records before deciding status.
    save_json(HISTORY_FILE, updated)

    summary = {
        "collected": collected,
        "skipped": skipped,
        "failed": len(failures),
        "supported_metrics": supported_metrics,
        "probe_video_id": discovery["probe_video_id"],
        "failures": failures,
        "history_records": len(updated),
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    if collected == 0:
        raise RuntimeError(
            "Feedback collection failed: zero published Reels returned insights. "
            "Existing history was preserved."
        )
    if failures:
        print(
            f"WARNING: {len(failures)} Reel insight request(s) failed; "
            "successful records and prior history were preserved.",
            file=sys.stderr,
        )


if __name__ == "__main__":
    if "--diagnose" in sys.argv:
        diagnose()
    else:
        collect()
