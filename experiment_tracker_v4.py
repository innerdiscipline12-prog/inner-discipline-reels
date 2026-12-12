"""Track V4 creative experiments from planned variation to measured outcome.

This module never publishes or fabricates platform identifiers. A content ID is
attached only when an operator or verified publishing integration supplies it.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import performance_intelligence as pi

SCHEMA_VERSION = 1
DIMENSIONS = ("hook_family", "creative_angle", "visual", "cta")


def empty_registry():
    return {"schema_version": SCHEMA_VERSION, "experiments": []}


def load_registry(path):
    path = Path(path)
    if not path.exists():
        return empty_registry()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("experiments"), list):
        raise ValueError("Experiment registry must contain an experiments list")
    return data


def save_registry(path, registry):
    if not isinstance(registry, dict) or not isinstance(registry.get("experiments"), list):
        raise ValueError("Experiment registry must contain an experiments list")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(target)


def _experiment_id(day, format_name, dimension, seed):
    raw = json.dumps([day, format_name, dimension, seed], sort_keys=True, ensure_ascii=False)
    return "exp_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def register_variations(brief_artifact, registry=None):
    """Idempotently register generated variation tests as planned experiments."""
    result = deepcopy(registry if registry is not None else empty_registry())
    if not isinstance(result, dict) or not isinstance(result.get("experiments"), list):
        raise ValueError("Experiment registry must contain an experiments list")
    day = str(brief_artifact.get("date") or "")[:10]
    briefs = brief_artifact.get("briefs", {})
    added = 0
    for format_name, brief in briefs.items():
        evolution = brief.get("creative_evolution", {})
        seed = evolution.get("seed_combination")
        if not isinstance(seed, dict):
            continue
        for test in evolution.get("variation_tests", []):
            dimension = test.get("vary_dimension")
            if dimension not in DIMENSIONS:
                continue
            experiment_id = _experiment_id(day, format_name, dimension, seed)
            if any(item.get("experiment_id") == experiment_id for item in result["experiments"]):
                continue
            result["experiments"].append({
                "experiment_id": experiment_id,
                "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "date": day,
                "format": format_name,
                "platform": str(brief.get("platform", "facebook")).lower(),
                "status": "planned",
                "seed_combination": deepcopy(seed),
                "vary_dimension": dimension,
                "preserve_dimensions": list(test.get("preserve_dimensions", [])),
                "variation_instruction": test.get("instruction"),
                "metric": evolution.get("metric"),
                "weekly_delta": evolution.get("delta"),
                "weekly_sample_size": evolution.get("sample_size"),
                "weekly_baseline_sample_size": evolution.get("baseline_sample_size"),
                "weekly_report_path": brief_artifact.get("weekly_feedback", {}).get("report_path"),
                "content_ids": [],
                "result_content_ids": [],
                "provenance": {"plan_source": "daily_remix_creative_evolution"},
            })
            added += 1
    result["schema_version"] = SCHEMA_VERSION
    return result, added


def attach_published_content(registry, experiment_id, content_id, *, platform=None,
                             published_at=None, provenance="manual_confirmation"):
    """Attach a real platform ID; never transition to published without one."""
    if not isinstance(content_id, str) or not content_id.strip():
        raise ValueError("A non-empty published content_id is required")
    content_id = content_id.strip()
    experiments = registry.get("experiments", [])
    # A real platform post can belong to only one experiment. Refuse cross-test
    # reuse rather than allowing one Reel's metrics to contaminate multiple tests.
    for existing in experiments:
        if existing.get("experiment_id") == experiment_id:
            continue
        if content_id in existing.get("content_ids", []):
            raise ValueError(
                f"Published content_id {content_id} is already assigned to "
                f"experiment {existing.get('experiment_id')}"
            )
    for experiment in experiments:
        if experiment.get("experiment_id") != experiment_id:
            continue
        ids = experiment.setdefault("content_ids", [])
        if content_id not in ids:
            ids.append(content_id)
        if platform:
            experiment["platform"] = str(platform).lower()
        experiment["status"] = "published"
        experiment["published_at"] = published_at
        experiment["publication_provenance"] = provenance
        return experiment
    raise KeyError(f"Unknown experiment_id: {experiment_id}")


def record_result(registry, store, experiment_id, *, content_id, published_at,
                  metrics, metric_provenance, tags=None):
    """Add measured metrics to the performance store with explicit experiment linkage."""
    experiment = next((item for item in registry.get("experiments", [])
                       if item.get("experiment_id") == experiment_id), None)
    if experiment is None:
        raise KeyError(f"Unknown experiment_id: {experiment_id}")
    if content_id not in experiment.get("content_ids", []):
        raise ValueError("Result content_id must first be attached as published content")
    normalized_metrics = {}
    for name, value in metrics.items():
        if isinstance(value, dict) and "state" in value:
            normalized_metrics[name] = value
        elif isinstance(value, (int, float)):
            normalized_metrics[name] = pi.metric(value, source=metric_provenance.get("kind", "manual"))
        elif value is None:
            normalized_metrics[name] = pi.metric(state="not_yet_collected",
                                                  source=metric_provenance.get("kind", "manual"))
        else:
            raise ValueError(f"Unsupported metric value for {name}")
    merged_tags = dict(tags or {})
    merged_tags.update({
        "experiment_id": experiment_id,
        "experiment_dimension": experiment["vary_dimension"],
        "experiment_status": "measured",
        "experiment_seed_combination": dict(experiment.get("seed_combination", {})),
    })
    for key, value in experiment.get("seed_combination", {}).items():
        merged_tags.setdefault(key, value)
    merged_tags["experiment_variant"] = str(merged_tags.get(experiment["vary_dimension"], "unlabelled"))
    observation = pi.make_observation(
        content_id=content_id, platform=experiment["platform"],
        format_name=experiment["format"], published_at=published_at,
        tags=merged_tags, metrics=normalized_metrics,
        provenance=dict(metric_provenance or {"kind": "manual", "verified": False}),
    )
    pi.upsert_observation(store, observation)
    if content_id not in experiment.setdefault("result_content_ids", []):
        experiment["result_content_ids"].append(content_id)
    experiment["status"] = "measured"
    experiment["last_measured_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return observation


def lifecycle_summary(registry):
    counts = {"planned": 0, "generated": 0, "published": 0, "measured": 0}
    for item in registry.get("experiments", []):
        status = item.get("status")
        if status in counts:
            counts[status] += 1
    return {"total": len(registry.get("experiments", [])), "by_status": counts}


def sync_facebook_results(registry, store, published_items, history_records):
    """Join verified Facebook Reel insights using explicit experiment_id metadata.

    No matching is attempted from creative similarity, dates, or guessed IDs.
    A usable watch/completion signal is required before an experiment is marked
    measured; missing metrics remain absent rather than becoming zero.
    """
    history_by_id = {
        str(row.get("video_id")): row for row in (history_records or [])
        if isinstance(row, dict) and row.get("video_id")
    }
    attached = measured = skipped = 0
    for published in published_items or []:
        if not isinstance(published, dict):
            continue
        experiment_id = published.get("experiment_id")
        content_id = published.get("video_id") or published.get("content_id")
        if not experiment_id or not content_id:
            skipped += 1
            continue
        try:
            experiment = attach_published_content(
                registry, experiment_id, str(content_id), platform="facebook",
                published_at=published.get("published_at"),
                provenance="published_reels_registry_explicit_experiment_id",
            )
        except KeyError:
            skipped += 1
            continue
        attached += 1
        record = history_by_id.get(str(content_id))
        if not record:
            continue
        # Only accept metrics from the API collector's verified history rows.
        # The provenance is carried through and checked before ingestion.
        source = record.get("provenance") or {}
        if source.get("kind") != "meta_graph_api" or source.get("verified") is not True:
            skipped += 1
            continue
        metrics = {
            name: record.get(name) for name in (
                "average_watch_time", "average_watch_pct", "completion_rate",
                "plays", "unique_impressions", "followers", "likes",
                "social_actions", "share_comment_rate", "follow_rate", "like_rate",
            )
        }
        if not any(isinstance(metrics.get(name), (int, float))
                   for name in ("average_watch_pct", "completion_rate")):
            continue
        tags = {
            name: record.get(name) for name in (
                "category", "hook_family", "creative_angle", "visual", "cta",
            ) if record.get(name) is not None
        }
        record_result(
            registry, store, experiment_id, content_id=str(content_id),
            published_at=record.get("published_at") or published.get("published_at"),
            metrics=metrics,
            metric_provenance={"kind": "meta_graph_api", "verified": True},
            tags=tags,
        )
        measured += 1
    return {"published_ids_attached": attached, "results_recorded": measured,
            "skipped": skipped}
