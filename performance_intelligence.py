"""V4 Performance Intelligence: format-neutral, provenance-aware learning.

This module is deliberately separate from the existing Reel generation and
publishing paths. It does not publish content or modify generator state.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path

FORMATS = {"reel", "photo", "story"}
METRIC_STATES = {"available", "zero", "not_available", "not_supported", "not_yet_collected"}
DEFAULT_MIN_SAMPLE = 5


def metric(value=None, state=None, source=None):
    """Represent a metric without conflating a missing value with numeric zero."""
    if state is None:
        state = "not_yet_collected" if value is None else ("zero" if value == 0 else "available")
    if state not in METRIC_STATES:
        raise ValueError(f"Unsupported metric state: {state}")
    if state in {"available", "zero"} and value is None:
        raise ValueError(f"{state} metrics require a value")
    if state == "zero" and value != 0:
        raise ValueError("zero state requires numeric zero")
    if state in {"not_available", "not_supported", "not_yet_collected"} and value is not None:
        raise ValueError(f"{state} metrics must not carry a value")
    return {"value": value, "state": state, "source": source}


def make_observation(*, content_id, platform, format_name, published_at,
                     tags=None, metrics=None, provenance=None):
    if format_name not in FORMATS:
        raise ValueError(f"Unsupported format: {format_name}")
    normalized = {}
    for name, item in (metrics or {}).items():
        if not isinstance(item, dict) or "state" not in item:
            raise ValueError(f"Metric {name!r} must use the metric() representation")
        normalized[name] = metric(item.get("value"), item["state"], item.get("source"))
    return {
        "content_id": str(content_id),
        "platform": str(platform).lower(),
        "format": format_name,
        "published_at": published_at,
        "tags": dict(tags or {}),
        "metrics": normalized,
        "provenance": dict(provenance or {"kind": "api", "verified": True}),
    }


def load_store(path):
    path = Path(path)
    if not path.exists():
        return {"schema_version": 1, "observations": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("observations"), list):
        raise ValueError("Performance store must contain an observations list")
    return data


def save_store(path, store):
    Path(path).write_text(json.dumps(store, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def upsert_observation(store, observation):
    rows = store.setdefault("observations", [])
    key = (observation["platform"], observation["content_id"])
    for index, existing in enumerate(rows):
        if (existing.get("platform"), existing.get("content_id")) == key:
            rows[index] = observation
            return
    rows.append(observation)


def _numeric(row, name):
    item = row.get("metrics", {}).get(name, {})
    if item.get("state") in {"available", "zero"} and isinstance(item.get("value"), (int, float)):
        return float(item["value"])
    return None


def summarize(store, *, min_sample=DEFAULT_MIN_SAMPLE):
    """Rank tag groups only when there are enough comparable observations.

    Engagement rate is (reactions + comments + shares) / reach, where all
    required metrics must be available. Missing/unsupported metrics are ignored,
    never interpreted as zero.
    """
    groups = defaultdict(list)
    for row in store.get("observations", []):
        groups[(row.get("format"), row.get("tags", {}).get("topic", "untagged"))].append(row)

    summaries = []
    for (format_name, topic), rows in groups.items():
        rates = []
        for row in rows:
            reach = _numeric(row, "reach")
            reactions = _numeric(row, "reactions")
            comments = _numeric(row, "comments")
            shares = _numeric(row, "shares")
            if reach is None or reach <= 0 or None in (reactions, comments, shares):
                continue
            rates.append((reactions + comments + shares) / reach)
        eligible = len(rates) >= min_sample
        summaries.append({
            "format": format_name,
            "topic": topic,
            "sample_size": len(rows),
            "comparable_sample_size": len(rates),
            "mean_engagement_rate": sum(rates) / len(rates) if rates else None,
            "decision": "eligible" if eligible else "insufficient_sample",
        })
    return sorted(summaries, key=lambda item: (
        item["decision"] != "eligible",
        -(item["mean_engagement_rate"] or 0),
        item["format"], item["topic"],
    ))


def build_daily_guidance(store, *, min_sample=DEFAULT_MIN_SAMPLE):
    """Return cautious guidance; this is input to generation, never a publisher."""
    summaries = summarize(store, min_sample=min_sample)
    eligible = [item for item in summaries if item["decision"] == "eligible"]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": "evidence_based" if eligible else "exploration",
        "winners": eligible[:3],
        "guardrails": [
            "Do not treat unavailable or uncollected metrics as zero.",
            "Do not declare a winner below the minimum comparable sample.",
            "Change one primary creative variable per remix.",
            "Keep publishing disabled until the format-specific workflow is approved.",
        ],
        "format_coverage": {name: any(row.get("format") == name for row in store.get("observations", [])) for name in sorted(FORMATS)},
    }


GENERATION_DIMENSIONS = ("topic", "hook_family", "creative_angle", "visual", "cta")


def _engagement_rate(row):
    reach = _numeric(row, "reach")
    reactions = _numeric(row, "reactions")
    comments = _numeric(row, "comments")
    shares = _numeric(row, "shares")
    if reach is None or reach <= 0 or None in (reactions, comments, shares):
        return None
    return (reactions + comments + shares) / reach


def build_generation_profile(store, *, format_name="reel", min_sample=DEFAULT_MIN_SAMPLE):
    """Build conservative per-dimension boosts for one format.

    Comparisons are isolated by platform and format. Only observations with
    complete reach/reaction/comment/share metrics count. The profile is neutral
    until both a platform baseline and a dimension group meet min_sample.
    """
    rows = [
        row for row in store.get("observations", [])
        if row.get("format") == format_name
    ]
    by_platform = defaultdict(list)
    by_dimension = {
        dimension: defaultdict(list) for dimension in GENERATION_DIMENSIONS
    }
    for row in rows:
        rate = _engagement_rate(row)
        if rate is None:
            continue
        platform = str(row.get("platform", "unknown")).lower()
        by_platform[platform].append(rate)
        tags = row.get("tags", {})
        for dimension in GENERATION_DIMENSIONS:
            value = tags.get(dimension)
            if value is not None and str(value).strip():
                by_dimension[dimension][(platform, str(value))].append(rate)

    platform_baselines = {
        platform: sum(values) / len(values)
        for platform, values in by_platform.items()
        if len(values) >= min_sample
    }
    boosts = {dimension: {} for dimension in GENERATION_DIMENSIONS}
    samples = {}
    for dimension, groups in by_dimension.items():
        for (platform, value), values in groups.items():
            baseline = platform_baselines.get(platform)
            if baseline is None or len(values) < min_sample:
                continue
            delta = (sum(values) / len(values)) - baseline
            boosts[dimension][value] = round(max(-0.5, min(0.5, delta * 10.0)), 3)
            samples[f"{dimension}:{value}"] = len(values)

    return {
        "format": format_name,
        "mode": "evidence_based" if any(boosts.values()) else "exploration",
        "boosts": boosts,
        "samples": samples,
        "minimum_sample": min_sample,
    }


def candidate_adjustment(tags, profile):
    """Return a bounded nudge; it can never bypass V33 quality/originality gates."""
    if profile.get("mode") != "evidence_based":
        return 0.0
    boosts = profile.get("boosts", {})
    total = sum(
        float(boosts.get(dimension, {}).get(str(value), 0.0))
        for dimension, value in (tags or {}).items()
        if value is not None
    )
    return round(max(-1.0, min(1.0, total)), 3)
