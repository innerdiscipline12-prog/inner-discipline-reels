"""Facebook Reels performance feedback collector for INNER Discipline.

Reads published_reels.json, fetches lifetime Reel insights from Meta Graph API,
updates performance_history_v33.json in-place, and emits a compact summary.

The collector is deliberately resilient: a single unavailable Reel or metric
must not erase previously learned history or fail the scheduled workflow.
Meta's error payload is preserved in diagnostics so API problems are actionable.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import performance_intelligence as performance_intelligence_v4
import experiment_tracker_v4
from v4_integration_policy import v4_feedback_enabled

GRAPH_API_VERSION = os.getenv("META_GRAPH_API_VERSION", "v27.0")
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_API_VERSION}"
TOKEN_ENV = "FACEBOOK_PAGE_ACCESS_TOKEN"
REGISTRY_FILE = os.getenv("PUBLISHED_REELS_FILE", "published_reels.json")
HISTORY_FILE = os.getenv("PERFORMANCE_HISTORY_FILE", "performance_history_v33.json")
V4_STORE_FILE = os.getenv("PERFORMANCE_STORE_V4_FILE", "performance_store_v4.json")
V4_EXPERIMENTS_FILE = os.getenv("V4_EXPERIMENTS_FILE", "outputs/v4_experiments/experiment_registry.json")

REEL_METRICS = [
    "blue_reels_play_count",
    "fb_reels_replay_count",
    "fb_reels_total_plays",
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
        message = error.get("message") or str(exc)
        return payload, message

    return payload, str(exc)


def api_get(path, params):
    """GET one Graph API resource with bounded backoff for application throttling."""
    query = urllib.parse.urlencode(params)
    url = f"{GRAPH_BASE}/{path.lstrip('/')}?{query}"
    max_attempts = 3

    for attempt in range(max_attempts):
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "inner-discipline-retention-engine/34"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.load(response)
        except urllib.error.HTTPError as exc:
            payload, message = _decode_http_error(exc)
            error = MetaAPIError(message, status=exc.code, payload=payload)
            retryable = exc.code in (429, 500, 502, 503, 504) or error.code == 4
            if retryable and attempt < max_attempts - 1:
                time.sleep(min(2 ** attempt, 8))
                continue
            raise error from exc

        if isinstance(payload, dict) and payload.get("error"):
            error = MetaAPIError(
                payload["error"].get("message") or "Meta Graph API returned an error.",
                payload=payload,
            )
            if error.code == 4 and attempt < max_attempts - 1:
                time.sleep(min(2 ** attempt, 8))
                continue
            raise error
        return payload

    raise RuntimeError("Meta Graph API retry loop exited unexpectedly.")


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
        if isinstance(item, dict):
            raw = item.get("value")
        else:
            raw = item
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
    curve = retention_curve(
        extract_metric(metrics, "post_video_retention_graph")
    )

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
    avg_watch_pct_validation = "unavailable"
    if avg_watch is not None and duration and duration > 0:
        if avg_watch <= duration:
            avg_watch_pct = avg_watch / duration
            avg_watch_pct_validation = "within_predicted_duration"
        else:
            # Keep the raw API watch time for audit, but do not let a value
            # exceeding the predicted Reel duration influence V4 rankings.
            avg_watch_pct_validation = "exceeds_predicted_duration"

    def rate(numerator, denominator):
        try:
            if denominator and float(denominator) > 0:
                return float(numerator) / float(denominator)
        except (TypeError, ValueError):
            pass
        return None

    return {
        "video_id": str(item["video_id"]),
        "output_base": item.get("output_base", ""),
        "published_at": item.get("published_at"),
        "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "provenance": {"kind": "meta_graph_api", "verified": True},
        "category": item.get("category", "general"),
        "hook_family": item.get("hook_family", "general"),
        "creative_angle": item.get("creative_angle"),
        "visual": item.get("visual"),
        "cta": item.get("cta"),
        "retention_score": item.get("retention_score"),
        "predicted_duration": duration,
        "plays": plays,
        "starts": starts,
        "replays": replays,
        "unique_impressions": impressions,
        "average_watch_time": avg_watch,
        "average_watch_pct": avg_watch_pct,
        "average_watch_pct_validation": avg_watch_pct_validation,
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


def fetch_reel(video_id):
    """Fetch Reel insights, isolating invalid metrics instead of losing the whole batch."""
    path = f"{video_id}/video_insights"
    common = {
        "period": "lifetime",
        "access_token": os.environ[TOKEN_ENV],
    }
    try:
        return api_get(path, {"metric": ",".join(REEL_METRICS), **common})
    except MetaAPIError as batch_error:
        # Meta rejects a multi-metric request as a whole if one metric is not
        # accepted for that object/API version. Retry each metric separately
        # so valid measurements are retained and the unsupported metric is
        # explicitly recorded instead of silently discarded.
        message = str(batch_error).lower()
        if batch_error.code != 100 or "valid insights metric" not in message:
            raise

        combined = {"data": []}
        metric_errors = {}
        for metric_name in REEL_METRICS:
            try:
                result = api_get(path, {"metric": metric_name, **common})
                data = result.get("data", []) if isinstance(result, dict) else []
                if isinstance(data, list):
                    combined["data"].extend(data)
            except MetaAPIError as metric_error:
                # Stop immediately when the application is throttled. Continuing
                # the per-metric loop would amplify the request-limit condition.
                if metric_error.code == 4 or metric_error.status == 429:
                    raise
                metric_errors[metric_name] = metric_error.as_dict()

        if not combined["data"]:
            raise MetaAPIError(
                "The combined Reel insights request was rejected and no individual metrics could be collected.",
                status=batch_error.status,
                payload={
                    "error": {
                        "message": "No supported Reel insight metrics were returned.",
                        "code": batch_error.code,
                    },
                    "metric_errors": metric_errors,
                },
            ) from batch_error

        combined["_metric_errors"] = metric_errors
        return combined


def collect():
    token = os.getenv(TOKEN_ENV)
    if not token:
        raise RuntimeError(
            f"{TOKEN_ENV} is not set. Add a Page access token as a GitHub Actions secret."
        )

    registry = load_json(REGISTRY_FILE, [])
    history = load_json(HISTORY_FILE, [])
    if not isinstance(registry, list):
        raise RuntimeError(f"{REGISTRY_FILE} must contain a JSON list.")
    if not isinstance(history, list):
        raise RuntimeError(f"{HISTORY_FILE} must contain a JSON list.")

    by_video = {str(row.get("video_id")): row for row in history if row.get("video_id")}
    collected = 0
    skipped = 0
    failures = []
    metric_warnings = []

    for item in registry:
        video_id = item.get("video_id")
        if not video_id:
            skipped += 1
            continue

        try:
            metrics = fetch_reel(str(video_id))
            if metrics.get("_metric_errors"):
                metric_warnings.append({
                    "video_id": str(video_id),
                    "metric_errors": metrics["_metric_errors"],
                })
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
    save_json(HISTORY_FILE, updated)

    # V4 learning is a separate opt-in side effect. The established V33
    # history collector remains functional, but production runs do not touch
    # V4 stores or experiment state unless explicitly enabled.
    v4_ingested = 0
    v4_observations_total = 0
    experiment_sync = {"status": "disabled"}
    if v4_feedback_enabled():
        v4_store = performance_intelligence_v4.load_store(V4_STORE_FILE)
        v4_ingested = performance_intelligence_v4.ingest_reel_history(updated, v4_store)
        performance_intelligence_v4.save_store(V4_STORE_FILE, v4_store)

        # Join API-verified records only through explicit publication metadata.
        experiment_registry = experiment_tracker_v4.load_registry(V4_EXPERIMENTS_FILE)
        experiment_sync = experiment_tracker_v4.sync_facebook_results(
            experiment_registry, v4_store, registry, updated
        )
        experiment_tracker_v4.save_registry(V4_EXPERIMENTS_FILE, experiment_registry)
        performance_intelligence_v4.save_store(V4_STORE_FILE, v4_store)
        v4_observations_total = len(v4_store.get("observations", []))

    summary = {
        "collected": collected,
        "skipped": skipped,
        "failures": failures,
        "metric_warnings": metric_warnings,
        "history_records": len(updated),
        "v4_observations_ingested": v4_ingested,
        "v4_observations_total": v4_observations_total,
        "v4_feedback_enabled": v4_feedback_enabled(),
        "experiment_sync": experiment_sync,
        "experiment_registry": V4_EXPERIMENTS_FILE,
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    if failures:
        print(
            f"WARNING: {len(failures)} Reel insight request(s) failed; "
            "successful history was preserved and the scheduled feedback run will continue.",
            file=sys.stderr,
        )


if __name__ == "__main__":
    collect()
