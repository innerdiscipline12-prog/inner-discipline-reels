"""Evidence-backed runtime seed planning for one-dimension V33 Reel experiments.

The planner consumes only verified Meta Reel watch observations. It selects a
hook-family hypothesis, then binds it to the exact four dimensions captured
from a freshly generated V33 control. It does not generate, render, collect,
publish, or claim a winning creative combination.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
import statistics

DIMENSIONS = ("hook_family", "creative_angle", "visual", "cta")
VALID_METRIC_STATES = {"available", "zero"}


def _eligible_rows(evidence):
    source = evidence.get("source", {}) if isinstance(evidence, dict) else {}
    if source.get("verified") is not True or source.get("metric_source") != "meta_graph_api":
        return [], 0
    rows = []
    excluded_zero_play = 0
    for item in evidence.get("observations", []):
        if not isinstance(item, (list, tuple)) or len(item) != 6:
            continue
        content_id, published_at, family, watch_pct, state, plays = item
        if not content_id or not published_at or not family:
            continue
        if not isinstance(family, str) or not family.strip():
            continue
        if state not in VALID_METRIC_STATES or not isinstance(watch_pct, (int, float)):
            continue
        if not math.isfinite(float(watch_pct)):
            continue
        if not isinstance(plays, (int, float)) or not math.isfinite(float(plays)):
            continue
        if plays <= 0:
            excluded_zero_play += 1
            continue
        rows.append({
            "content_id": str(content_id),
            "published_at": str(published_at),
            "hook_family": family.strip(),
            "average_watch_pct": float(watch_pct),
            "plays": float(plays),
        })
    return rows, excluded_zero_play


def build_hook_family_hypothesis(evidence, *, min_sample=5):
    """Return a cautious winner-vs-rest hypothesis only with comparable samples.

    Zero-play rows are excluded from the watch-rate comparison; missing or
    unsupported metrics are never converted to zero. Medians reduce sensitivity
    to unusually high replay/watch percentages.
    """
    if min_sample < 2:
        raise ValueError("min_sample must be at least 2")
    rows, excluded_zero_play = _eligible_rows(evidence)
    grouped = {}
    for row in rows:
        grouped.setdefault(row["hook_family"], []).append(row["average_watch_pct"])

    candidates = []
    for family, values in grouped.items():
        comparison = [
            value for other_family, other_values in grouped.items()
            if other_family != family for value in other_values
        ]
        if len(values) < min_sample or len(comparison) < min_sample:
            continue
        family_median = statistics.median(values)
        comparison_median = statistics.median(comparison)
        if family_median <= comparison_median:
            continue
        candidates.append({
            "hypothesis_family": family,
            "comparison": "family_vs_all_other_observed_hook_families",
            "metric": "median_average_watch_pct",
            "family_sample_size": len(values),
            "comparison_sample_size": len(comparison),
            "family_median_average_watch_pct": round(family_median, 6),
            "comparison_median_average_watch_pct": round(comparison_median, 6),
            "median_lift": round(family_median - comparison_median, 6),
        })

    if not candidates:
        return None
    candidates.sort(key=lambda item: (
        -item["median_lift"], -item["family_sample_size"], item["hypothesis_family"]
    ))
    source = evidence.get("source", {})
    return {
        **candidates[0],
        "status": "hypothesis_only_not_a_proven_winner",
        "minimum_sample_per_cohort": min_sample,
        "eligible_observations": len(rows),
        "excluded_zero_play_observations": excluded_zero_play,
        "evidence_source": source.get("metric_source"),
        "source_artifact_run_id": source.get("workflow_run_id"),
        "source_artifact_id": source.get("artifact_id"),
        "sample_window": "all_available_historical_observations",
    }


def plan_runtime_seed(registry, actual_control, evidence, *, run_id,
                      platform="facebook", min_sample=5):
    """Register a hook-family test only after actual V33 control provenance exists."""
    if not isinstance(registry, dict) or not isinstance(registry.get("experiments"), list):
        raise ValueError("Experiment registry must contain an experiments list")
    if not isinstance(actual_control, dict):
        raise ValueError("Actual V33 control dimensions must be a mapping")
    missing = [
        name for name in DIMENSIONS
        if not isinstance(actual_control.get(name), str) or not actual_control[name].strip()
    ]
    if missing:
        return deepcopy(registry), None, "actual_control_missing_dimensions:" + ",".join(missing)
    if not isinstance(run_id, str) or not run_id.strip():
        raise ValueError("A non-empty V33 run_id is required")

    hypothesis = build_hook_family_hypothesis(evidence, min_sample=min_sample)
    if hypothesis is None:
        return deepcopy(registry), None, "insufficient_verified_comparable_reel_evidence"

    seed = {name: actual_control[name].strip() for name in DIMENSIONS}
    target_family = hypothesis["hypothesis_family"]
    if seed["hook_family"] == target_family:
        return deepcopy(registry), None, "control_already_uses_evidence_hypothesis_family"

    source = evidence.get("source", {})
    identity = json.dumps(
        [run_id, str(platform).lower(), seed, source.get("workflow_run_id"),
         source.get("artifact_id"), target_family],
        sort_keys=True, ensure_ascii=False,
    )
    experiment_id = "exp_runtime_" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    result = deepcopy(registry)
    existing = next(
        (item for item in result["experiments"]
         if item.get("experiment_id") == experiment_id),
        None,
    )
    if existing is not None:
        return result, deepcopy(existing), None

    experiment = {
        "experiment_id": experiment_id,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "format": "reel",
        "platform": str(platform).lower(),
        "status": "planned",
        "seed_combination": seed,
        "vary_dimension": "hook_family",
        "variant_value": target_family,
        "preserve_dimensions": ["creative_angle", "visual", "cta"],
        "hypothesis": deepcopy(hypothesis),
        "provenance": {
            "plan_source": "verified_meta_reel_watch_evidence_plus_actual_v33_control",
            "control_source": "v33_render_inputs",
            "evidence_source": source.get("metric_source"),
            "source_artifact_run_id": source.get("workflow_run_id"),
            "source_artifact_id": source.get("artifact_id"),
        },
        "content_ids": [],
        "result_content_ids": [],
    }
    result["experiments"].append(experiment)
    return result, deepcopy(experiment), None
