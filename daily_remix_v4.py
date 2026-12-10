"""V4 daily creative rotation with guarded weekly-review feedback.

This module selects briefs only. It does not render assets, call Meta,
schedule content, or publish. Existing V33 Reel quality/originality gates
remain authoritative.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path

import performance_intelligence as pi
import v4_creative_intelligence as ci

FORMATS = ("reel", "photo", "story")
DEFAULT_HISTORY_LIMIT = 120
WEEKLY_DIMENSIONS = ("topic", "hook_family", "creative_angle", "visual", "cta")


def empty_history():
    return {"schema_version": 1, "entries": []}


def load_history(path):
    path = Path(path)
    if not path.exists():
        return empty_history()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        raise ValueError("Daily remix history must contain an entries list")
    return data


def save_history(path, history):
    if not isinstance(history, dict) or not isinstance(history.get("entries"), list):
        raise ValueError("Daily remix history must contain an entries list")
    Path(path).write_text(
        json.dumps(history, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _date_key(value=None):
    if value is None:
        return datetime.now(timezone.utc).date().isoformat()
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return date.fromisoformat(str(value)).isoformat()


def _fingerprint(option):
    payload = json.dumps(option, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _option_tags(option):
    return {name: option.get(name) for name in WEEKLY_DIMENSIONS}


def build_weekly_feedback(weekly_report, *, format_name, platform="facebook",
                          min_sample=pi.DEFAULT_MIN_SAMPLE):
    """Extract only qualified positive findings for this exact format/platform."""
    empty = {
        "mode": "exploration",
        "platform": str(platform).lower(),
        "format": format_name,
        "eligible_findings": 0,
        "boosts": {},
        "reason": "No eligible weekly evidence; use normal rotation.",
    }
    if not isinstance(weekly_report, dict):
        return empty
    if weekly_report.get("mode") != "evidence_based":
        return {**empty, "reason": "Weekly report is in exploration mode; no winners may be reinforced."}
    report_minimum = weekly_report.get("minimum_sample")
    if not isinstance(report_minimum, int) or report_minimum < min_sample:
        return {**empty, "reason": "Weekly report sample threshold is missing or below the required minimum."}

    boosts = {}
    eligible_count = 0
    for finding in weekly_report.get("creative_findings", []):
        if not isinstance(finding, dict):
            continue
        if finding.get("format") != format_name:
            continue
        if str(finding.get("platform", "unknown")).lower() != str(platform).lower():
            continue
        dimension = finding.get("dimension")
        value = finding.get("value")
        sample_size = finding.get("sample_size")
        delta = finding.get("delta")
        if dimension not in WEEKLY_DIMENSIONS or value is None:
            continue
        if not isinstance(sample_size, int) or sample_size < min_sample:
            continue
        if not isinstance(delta, (int, float)) or delta <= 0:
            continue
        # Findings are emitted by the weekly reviewer only when both the
        # tagged cohort and its leave-one-tag-out baseline meet the threshold.
        # Keep this nudge deliberately small: it ranks candidates, never gates them.
        bonus = min(0.25, max(0.0, float(delta) * 2.0))
        if bonus <= 0:
            continue
        key = (dimension, str(value))
        boosts[key] = max(boosts.get(key, 0.0), bonus)
        eligible_count += 1

    if not boosts:
        return {**empty, "reason": "No positive, sample-qualified findings match this format and platform."}
    return {
        "mode": "evidence_based",
        "platform": str(platform).lower(),
        "format": format_name,
        "eligible_findings": eligible_count,
        "boosts": boosts,
        "reason": "Small ranking nudges from positive, sample-qualified, like-for-like weekly findings.",
    }


def build_creative_evolution_plan(weekly_report, *, format_name, platform="facebook",
                                  min_sample=pi.DEFAULT_MIN_SAMPLE):
    """Turn qualified combination evidence into controlled fresh-variation tests."""
    empty = {
        "mode": "exploration",
        "seed_combination": None,
        "sample_size": 0,
        "baseline_sample_size": 0,
        "reason": "No qualified combination evidence; continue broad exploration.",
        "variation_tests": [],
    }
    if not isinstance(weekly_report, dict) or weekly_report.get("mode") != "evidence_based":
        return {**empty, "reason": "Weekly review has insufficient evidence; do not infer a winning combination."}
    if not isinstance(weekly_report.get("minimum_sample"), int) or weekly_report["minimum_sample"] < min_sample:
        return {**empty, "reason": "Weekly report minimum sample is below the required threshold."}

    eligible = []
    for finding in weekly_report.get("combination_findings", []):
        if not isinstance(finding, dict):
            continue
        if finding.get("format") != format_name:
            continue
        if str(finding.get("platform", "unknown")).lower() != str(platform).lower():
            continue
        combo = finding.get("combination")
        sample = finding.get("sample_size")
        baseline_sample = finding.get("baseline_sample_size")
        delta = finding.get("delta")
        if not isinstance(combo, dict) or any(
            not isinstance(combo.get(name), str) or not combo[name].strip()
            for name in ("hook_family", "creative_angle", "visual", "cta")
        ):
            continue
        if not isinstance(sample, int) or sample < min_sample:
            continue
        if not isinstance(baseline_sample, int) or baseline_sample < min_sample:
            continue
        if not isinstance(delta, (int, float)) or delta <= 0:
            continue
        eligible.append(finding)

    if not eligible:
        return {**empty, "reason": "No positive, sample-qualified combination matches this format and platform."}

    winner = max(eligible, key=lambda item: (item["delta"], item["sample_size"]))
    seed = {name: winner["combination"][name] for name in ("hook_family", "creative_angle", "visual", "cta")}
    # One-variable-at-a-time tests preserve causal clarity. The engine does not
    # claim to know which element caused the result; it tests each separately.
    tests = [
        {
            "experiment": f"vary_{dimension}",
            "vary_dimension": dimension,
            "preserve_dimensions": [name for name in seed if name != dimension],
            "instruction": f"Keep the other three proven elements; create a genuinely new {dimension} variation.",
        }
        for dimension in seed
    ]
    return {
        "mode": "evidence_based_variation",
        "seed_combination": seed,
        "metric": winner.get("metric"),
        "delta": winner["delta"],
        "sample_size": winner["sample_size"],
        "baseline_sample_size": winner["baseline_sample_size"],
        "reason": "Use this above-baseline combination as an experiment seed, not a reusable finished template.",
        "variation_tests": tests,
        "originality_required": True,
        "quality_gates_required": True,
        "reuse_exact_combination": False,
    }


def _weekly_adjustment(tags, feedback):
    if feedback.get("mode") != "evidence_based":
        return 0.0
    return round(sum(
        feedback.get("boosts", {}).get((dimension, str(value)), 0.0)
        for dimension, value in (tags or {}).items()
        if value is not None
    ), 3)


def _recent_fingerprints(entries, format_name, today, cooldown):
    dated = []
    for entry in entries:
        if entry.get("format") != format_name or not entry.get("fingerprint"):
            continue
        entry_date = entry.get("date")
        if not entry_date or entry_date > today:
            continue
        dated.append(entry)
    dated.sort(key=lambda item: (item.get("date", ""), item.get("created_at", "")))
    if not cooldown:
        return set()
    return {item["fingerprint"] for item in dated[-cooldown:]}


def _choose_option(format_name, options, profile, feedback, entries, today):
    if not options:
        raise ValueError(f"No creative options configured for {format_name}")

    # Re-running the same date is idempotent: reuse the exact saved selection.
    for entry in reversed(entries):
        if entry.get("format") == format_name and entry.get("date") == today:
            stored = entry.get("option")
            if isinstance(stored, dict):
                return deepcopy(stored), entry.get("fingerprint"), 0.0, 0.0, True

    fingerprints = [_fingerprint(option) for option in options]
    cooldown = min(2, max(0, len(options) - 1))
    recent = _recent_fingerprints(entries, format_name, today, cooldown)
    available = [
        (option, fingerprint)
        for option, fingerprint in zip(options, fingerprints)
        if fingerprint not in recent
    ]
    if not available:
        available = list(zip(options, fingerprints))

    prior_count = sum(
        1 for entry in entries
        if entry.get("format") == format_name and entry.get("date", "") < today
    )
    offset = prior_count % len(options)
    rotation_order = options[offset:] + options[:offset]
    rotation_rank = {
        _fingerprint(option): index for index, option in enumerate(rotation_order)
    }

    ranked = []
    for option, fingerprint in available:
        tags = _option_tags(option)
        base_score = pi.candidate_adjustment(tags, profile)
        weekly_score = _weekly_adjustment(tags, feedback)
        ranked.append((
            base_score + weekly_score,
            rotation_rank.get(fingerprint, len(options)),
            option,
            fingerprint,
            base_score,
            weekly_score,
        ))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    _, _, selected, fingerprint, base_score, weekly_score = ranked[0]
    return deepcopy(selected), fingerprint, base_score, weekly_score, False


def build_daily_remixes(store, history=None, *, today=None,
                        min_sample=pi.DEFAULT_MIN_SAMPLE, weekly_report=None,
                        weekly_report_path=None, platform="facebook"):
    """Build one non-repeating, format-specific creative brief per day."""
    day = _date_key(today)
    working_history = deepcopy(history if history is not None else empty_history())
    if not isinstance(working_history, dict) or not isinstance(working_history.get("entries"), list):
        raise ValueError("Daily remix history must contain an entries list")

    selected_options = {}
    selections = {}
    weekly_modes = {}
    for format_name in FORMATS:
        profile = pi.build_generation_profile(
            store, format_name=format_name, min_sample=min_sample
        )
        feedback = build_weekly_feedback(
            weekly_report, format_name=format_name, platform=platform,
            min_sample=min_sample,
        )
        weekly_modes[format_name] = feedback
        evolution = build_creative_evolution_plan(
            weekly_report, format_name=format_name, platform=platform,
            min_sample=min_sample,
        )
        options = ci.CREATIVE_OPTIONS[format_name]
        selected, fingerprint, base_score, weekly_score, reused_today = _choose_option(
            format_name, options, profile, feedback,
            working_history["entries"], day
        )
        selected_options[format_name] = selected
        selections[format_name] = {
            "date": day,
            "format": format_name,
            "mode": profile["mode"],
            "selection_score": round(base_score + weekly_score, 3),
            "base_performance_score": base_score,
            "weekly_feedback_score": weekly_score,
            "weekly_feedback_mode": feedback["mode"],
            "weekly_feedback_platform": feedback["platform"],
            "weekly_eligible_findings": feedback["eligible_findings"],
            "weekly_feedback_reason": feedback["reason"],
            "fingerprint": fingerprint,
            "reused_for_same_day": reused_today,
            "repeat_avoided": not reused_today,
        }
        if not reused_today:
            working_history["entries"].append({
                "date": day,
                "format": format_name,
                "fingerprint": fingerprint,
                "option": deepcopy(selected),
            })

    # Keep a bounded audit trail while retaining enough history for rotation.
    working_history["schema_version"] = 1
    for format_name in FORMATS:
        rows = [e for e in working_history["entries"] if e.get("format") == format_name]
        keep = {id(e) for e in rows[-DEFAULT_HISTORY_LIMIT:]}
        working_history["entries"] = [
            e for e in working_history["entries"]
            if e.get("format") != format_name or id(e) in keep
        ]

    bundle = ci.build_creative_briefs(
        store, min_sample=min_sample, selected_options=selected_options
    )
    for format_name in FORMATS:
        bundle["briefs"][format_name]["daily_selection"] = selections[format_name]
        bundle["briefs"][format_name]["creative_evolution"] = evolution

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "date": day,
        "schema_version": 1,
        "weekly_feedback": {
            "report_path": weekly_report_path,
            "platform": str(platform).lower(),
            "formats": {
                name: {
                    "mode": weekly_modes[name]["mode"],
                    "eligible_findings": weekly_modes[name]["eligible_findings"],
                    "reason": weekly_modes[name]["reason"],
                    "creative_evolution_mode": build_creative_evolution_plan(
                        weekly_report, format_name=name, platform=platform,
                        min_sample=min_sample,
                    )["mode"],
                }
                for name in FORMATS
            },
        },
        "publishing_enabled": False,
        "briefs": bundle["briefs"],
        "history": working_history,
        "guardrails": [
            "Weekly feedback applies only to positive, sample-qualified findings for the same format and platform.",
            "Exploration mode, missing reports, and sparse evidence produce zero weekly boost.",
            "Weekly feedback is a small ranking nudge; it cannot override rotation or repeat prevention.",
            "Creative evolution uses only positive, sample-qualified combinations and tests one changed dimension at a time.",
            "The engine does not infer which element caused a combination result; each variation must be measured independently.",
            "Recent creative options are avoided until the available option pool is exhausted.",
            "Same-day reruns reuse the same selection and do not duplicate history.",
            "V33 originality, retention, and rendering gates remain authoritative for Reels.",
            "This workflow creates briefs only; it does not render, schedule, or publish.",
        ],
    }
