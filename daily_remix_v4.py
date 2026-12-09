"""V4 daily creative rotation for Reels, photo posts, and Stories.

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
    return {
        "topic": option.get("topic"),
        "hook_family": option.get("hook_family"),
        "creative_angle": option.get("creative_angle"),
        "visual": option.get("visual"),
        "cta": option.get("cta"),
    }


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


def _choose_option(format_name, options, profile, entries, today):
    if not options:
        raise ValueError(f"No creative options configured for {format_name}")

    # Re-running the same date is idempotent: reuse the exact saved selection.
    for entry in reversed(entries):
        if entry.get("format") == format_name and entry.get("date") == today:
            stored = entry.get("option")
            if isinstance(stored, dict):
                return deepcopy(stored), entry.get("fingerprint"), 0.0, True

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
        score = pi.candidate_adjustment(_option_tags(option), profile)
        ranked.append((
            score,
            rotation_rank.get(fingerprint, len(options)),
            option,
            fingerprint,
        ))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    score, _, selected, fingerprint = ranked[0]
    return deepcopy(selected), fingerprint, score, False


def build_daily_remixes(store, history=None, *, today=None,
                        min_sample=pi.DEFAULT_MIN_SAMPLE):
    """Build one non-repeating, format-specific creative brief per day."""
    day = _date_key(today)
    working_history = deepcopy(history if history is not None else empty_history())
    if not isinstance(working_history, dict) or not isinstance(working_history.get("entries"), list):
        raise ValueError("Daily remix history must contain an entries list")

    selected_options = {}
    selections = {}
    for format_name in FORMATS:
        profile = pi.build_generation_profile(
            store, format_name=format_name, min_sample=min_sample
        )
        options = ci.CREATIVE_OPTIONS[format_name]
        selected, fingerprint, score, reused_today = _choose_option(
            format_name, options, profile, working_history["entries"], day
        )
        selected_options[format_name] = selected
        selections[format_name] = {
            "date": day,
            "format": format_name,
            "mode": profile["mode"],
            "selection_score": score,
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

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "date": day,
        "schema_version": 1,
        "publishing_enabled": False,
        "briefs": bundle["briefs"],
        "history": working_history,
        "guardrails": [
            "Reel, photo, and Story performance evidence stays format-specific.",
            "Insufficient evidence uses neutral exploration rotation.",
            "Recent creative options are avoided until the available option pool is exhausted.",
            "Same-day reruns reuse the same selection and do not duplicate history.",
            "V33 originality, retention, and rendering gates remain authoritative for Reels.",
            "This workflow creates briefs only; it does not render, schedule, or publish.",
        ],
    }
