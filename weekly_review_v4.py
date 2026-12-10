"""Evidence-led weekly review for V4. Read-only: never publishes or mutates source observations."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import argparse
import json

import performance_intelligence as pi

DIMENSIONS = ("topic", "hook_family", "creative_angle", "visual", "cta")


def _day(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
    except (TypeError, ValueError):
        try:
            return date.fromisoformat(str(value)[:10])
        except (TypeError, ValueError):
            return None


def _signal(row):
    fmt = row.get("format")
    if fmt == "reel":
        for name in ("average_watch_pct", "completion_rate"):
            value = pi._numeric(row, name)
            if value is not None:
                return name, value
        return None, None
    if fmt == "photo":
        value = pi._engagement_rate(row)
        return ("engagement_rate", value) if value is not None else (None, None)
    if fmt == "story":
        for name in ("completion_rate", "reply_rate"):
            value = pi._numeric(row, name)
            if value is not None:
                return name, value
        value = pi._engagement_rate(row)
        return ("engagement_rate", value) if value is not None else (None, None)
    return None, None


def _window_stats(rows, min_sample):
    by_group = defaultdict(list)
    coverage = Counter()
    provenance = Counter()
    for row in rows:
        provenance[f"{row.get('provenance', {}).get('kind', 'unknown')}"] += 1
        provenance["verified" if row.get("provenance", {}).get("verified") else "unverified"] += 1
        for name, item in row.get("metrics", {}).items():
            coverage[item.get("state", "unknown")] += 1
        signal_name, value = _signal(row)
        if value is not None:
            by_group[(row.get("format"), row.get("platform", "unknown"), signal_name)].append(value)

    formats = {}
    for fmt in sorted(pi.FORMATS):
        fmt_rows = [r for r in rows if r.get("format") == fmt]
        platform_reports = []
        platforms = sorted({r.get("platform", "unknown") for r in fmt_rows})
        for platform in platforms:
            signals = []
            for (row_fmt, row_platform, metric_name), values in sorted(by_group.items()):
                if row_fmt != fmt or row_platform != platform:
                    continue
                signals.append({
                    "metric": metric_name,
                    "sample_size": len(values),
                    "mean": sum(values) / len(values),
                    "decision": "eligible" if len(values) >= min_sample else "insufficient_sample",
                })
            platform_reports.append({
                "platform": platform,
                "published_items": sum(1 for r in fmt_rows if r.get("platform", "unknown") == platform),
                "signals": signals,
            })
        formats[fmt] = {
            "published_items": len(fmt_rows),
            "platforms": platform_reports,
            "signal_sample_size": sum(len(v) for (f, _, _), v in by_group.items() if f == fmt),
        }
    return formats, dict(coverage), dict(provenance)


def _dimension_findings(rows, min_sample):
    groups = defaultdict(list)
    dimension_totals = defaultdict(list)
    for row in rows:
        signal, value = _signal(row)
        if value is None:
            continue
        key = (row.get("format"), row.get("platform", "unknown"), signal)
        for dimension in DIMENSIONS:
            tag = row.get("tags", {}).get(dimension)
            if tag is not None and str(tag).strip():
                dimension_totals[(key, dimension)].append((str(tag), value))
                groups[(key, dimension, str(tag))].append(value)

    findings = []
    for (key, dimension, tag), values in groups.items():
        # Compare the tagged cohort against other content on the same
        # platform, format, metric, and dimension (leave-one-tag-out baseline).
        baseline_values = [
            value for other_tag, value in dimension_totals[(key, dimension)]
            if other_tag != tag
        ]
        if len(values) < min_sample or len(baseline_values) < min_sample:
            continue
        baseline = sum(baseline_values) / len(baseline_values)
        mean = sum(values) / len(values)
        findings.append({
            "format": key[0], "platform": key[1], "metric": key[2],
            "dimension": dimension, "value": tag, "sample_size": len(values),
            "mean": round(mean, 5), "baseline_mean": round(baseline, 5),
            "delta": round(mean - baseline, 5),
            "relative_delta": round((mean - baseline) / abs(baseline), 5) if baseline else None,
        })
    return sorted(findings, key=lambda x: (x["format"], x["platform"], x["dimension"], -x["delta"], x["value"]))


COMBINATION_DIMENSIONS = ("hook_family", "creative_angle", "visual", "cta")


def _combination_findings(rows, min_sample):
    """Find repeatable multi-variable patterns against other combinations.

    A pattern is eligible only when both its cohort and the leave-one-combination-
    out peer group meet the threshold within the same format/platform/metric.
    """
    cohorts = defaultdict(list)
    peers = defaultdict(list)
    for row in rows:
        signal, value = _signal(row)
        if value is None:
            continue
        tags = row.get("tags", {})
        combo = {}
        for dimension in COMBINATION_DIMENSIONS:
            tag = tags.get(dimension)
            if tag is None and dimension == "hook_family":
                tag = tags.get("hook")
            if tag is None or not str(tag).strip():
                combo = {}
                break
            combo[dimension] = str(tag).strip()
        if not combo:
            continue
        key = (row.get("format"), row.get("platform", "unknown"), signal)
        fingerprint = tuple(combo[name] for name in COMBINATION_DIMENSIONS)
        cohorts[(key, fingerprint)].append(value)
        peers[key].append((fingerprint, value))

    findings = []
    for (key, fingerprint), values in cohorts.items():
        baseline_values = [
            value for other_fingerprint, value in peers[key]
            if other_fingerprint != fingerprint
        ]
        if len(values) < min_sample or len(baseline_values) < min_sample:
            continue
        mean = sum(values) / len(values)
        baseline = sum(baseline_values) / len(baseline_values)
        combo = dict(zip(COMBINATION_DIMENSIONS, fingerprint))
        findings.append({
            "format": key[0],
            "platform": key[1],
            "metric": key[2],
            "combination": combo,
            "sample_size": len(values),
            "baseline_sample_size": len(baseline_values),
            "mean": round(mean, 5),
            "baseline_mean": round(baseline, 5),
            "delta": round(mean - baseline, 5),
            "relative_delta": round((mean - baseline) / abs(baseline), 5) if baseline else None,
            "decision": "reinforce" if mean > baseline else "test_alternative",
        })
    return sorted(
        findings,
        key=lambda item: (
            item["format"], item["platform"], -item["delta"],
            tuple(item["combination"].values()),
        ),
    )



def _experiment_findings(rows, min_sample):
    """Compare measured variants with their exact seed cohort, without mixing signals."""
    groups = defaultdict(list)
    for row in rows:
        tags = row.get("tags", {})
        experiment_id = tags.get("experiment_id")
        if not experiment_id or tags.get("experiment_status") != "measured":
            continue
        signal, value = _signal(row)
        if value is None:
            continue
        seed = tags.get("experiment_seed_combination", {})
        key = (experiment_id, row.get("format"), row.get("platform", "unknown"), signal,
               tags.get("experiment_dimension"), tags.get("experiment_variant"),
               tuple(sorted(seed.items())))
        groups[key].append(value)
    findings = []
    for key, values in groups.items():
        seed = dict(key[6])
        peers = []
        for row in rows:
            tags = row.get("tags", {})
            if tags.get("experiment_id"):
                continue
            if row.get("format") != key[1] or row.get("platform", "unknown") != key[2]:
                continue
            if any(tags.get(name) != value for name, value in seed.items()):
                continue
            signal, value = _signal(row)
            if signal == key[3] and value is not None:
                peers.append(value)
        baseline_mean = round(sum(peers) / len(peers), 5) if peers else None
        eligible = len(values) >= min_sample and len(peers) >= min_sample
        mean = round(sum(values) / len(values), 5)
        delta = round(mean - baseline_mean, 5) if eligible else None
        findings.append({
            "experiment_id": key[0], "format": key[1], "platform": key[2],
            "metric": key[3], "vary_dimension": key[4], "variant": key[5],
            "sample_size": len(values), "mean": mean,
            "baseline_sample_size": len(peers), "baseline_mean": baseline_mean,
            "delta_vs_seed": delta,
            "decision": ("variation_outperforms_seed" if delta is not None and delta > 0
                         else "variation_below_seed" if delta is not None
                         else "insufficient_sample"),
        })
    return sorted(findings, key=lambda item: (
        item["format"], item["platform"], item["experiment_id"], item["metric"]
    ))


def _week_over_week(current, previous, min_sample):
    comparisons = []
    for fmt in sorted(pi.FORMATS):
        platforms = sorted({r.get("platform", "unknown") for r in current + previous
                            if r.get("format") == fmt})
        for platform in platforms:
            def collect(rows):
                values = defaultdict(list)
                for row in rows:
                    if row.get("format") != fmt or row.get("platform", "unknown") != platform:
                        continue
                    name, value = _signal(row)
                    if value is not None:
                        values[name].append(value)
                return values
            now_values, old_values = collect(current), collect(previous)
            for metric_name in sorted(set(now_values) & set(old_values)):
                now, old = now_values[metric_name], old_values[metric_name]
                eligible = len(now) >= min_sample and len(old) >= min_sample
                now_mean = sum(now) / len(now)
                old_mean = sum(old) / len(old)
                comparisons.append({
                    "format": fmt, "platform": platform, "metric": metric_name,
                    "current_sample": len(now), "previous_sample": len(old),
                    "current_mean": round(now_mean, 5), "previous_mean": round(old_mean, 5),
                    "delta": round(now_mean - old_mean, 5),
                    "relative_delta": round((now_mean - old_mean) / abs(old_mean), 5) if old_mean else None,
                    "decision": "eligible" if eligible else "insufficient_sample",
                })
    return comparisons


def build_weekly_review(store, *, as_of=None, min_sample=pi.DEFAULT_MIN_SAMPLE):
    if min_sample < 1:
        raise ValueError("min_sample must be at least 1")
    end = date.fromisoformat(str(as_of)[:10]) if as_of else datetime.now(timezone.utc).date()
    current_start = end - timedelta(days=6)
    previous_end = current_start - timedelta(days=1)
    previous_start = previous_end - timedelta(days=6)
    observations = store.get("observations", [])
    dated = [(row, _day(row.get("published_at"))) for row in observations]
    current = [row for row, day in dated if day and current_start <= day <= end]
    previous = [row for row, day in dated if day and previous_start <= day <= previous_end]
    current_formats, coverage, provenance = _window_stats(current, min_sample)
    previous_formats, previous_coverage, previous_provenance = _window_stats(previous, min_sample)
    findings = _dimension_findings(current, min_sample)
    combination_findings = _combination_findings(current, min_sample)
    experiment_findings = _experiment_findings(current, min_sample)
    week_over_week = _week_over_week(current, previous, min_sample)
    eligible = [f for f in findings if f["delta"] > 0]
    risks = [f for f in findings if f["delta"] < 0]
    current_metric_rows = sum(1 for row in current if _signal(row)[1] is not None)
    previous_metric_rows = sum(1 for row in previous if _signal(row)[1] is not None)
    formats_with_data = [fmt for fmt, data in current_formats.items() if data["published_items"]]
    enough_data = any(f["sample_size"] >= min_sample for f in findings)
    recommendations = []
    if eligible:
        best = max(eligible, key=lambda f: f["delta"])
        recommendations.append({
            "type": "reinforce",
            "format": best["format"], "dimension": best["dimension"],
            "value": best["value"], "reason": f"Above its comparable baseline on {best['metric']} with n={best['sample_size']}.",
        })
    if risks:
        weakest = min(risks, key=lambda f: f["delta"])
        recommendations.append({
            "type": "test_alternative",
            "format": weakest["format"], "dimension": weakest["dimension"],
            "value": weakest["value"], "reason": f"Below its comparable baseline on {weakest['metric']} with n={weakest['sample_size']}.",
        })
    if not enough_data:
        recommendations.append({
            "type": "collect_more_data",
            "reason": f"No creative dimension has reached the minimum comparable sample of {min_sample}; keep exploring and do not declare winners.",
        })
    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "period": {"current_start": current_start.isoformat(), "current_end": end.isoformat(),
                   "previous_start": previous_start.isoformat(), "previous_end": previous_end.isoformat()},
        "minimum_sample": min_sample,
        "mode": "evidence_based" if enough_data else "exploration",
        "summary": {
            "observations_total": len(observations), "current_week_items": len(current),
            "previous_week_items": len(previous), "current_week_with_comparable_signal": current_metric_rows,
            "previous_week_with_comparable_signal": previous_metric_rows,
            "formats_with_current_data": formats_with_data,
            "undated_or_invalid_dates_excluded": sum(1 for _, day in dated if day is None),
        },
        "current_week": current_formats,
        "previous_week": previous_formats,
        "week_over_week": week_over_week,
        "creative_findings": findings,
        "combination_findings": combination_findings,
        "experiment_findings": experiment_findings,
        "recommendations": recommendations,
        "metric_state_counts": coverage,
        "previous_metric_state_counts": previous_coverage,
        "provenance_counts": provenance,
        "previous_provenance_counts": previous_provenance,
        "guardrails": [
            "Compare only like-for-like format, platform, and metric.",
            "Unavailable, unsupported, and uncollected metrics are never treated as zero.",
            "A reported/manual observation is not represented as API-verified.",
            "Do not declare a creative winner below the minimum comparable sample.",
            "Combination findings require minimum samples for both the pattern and its peer baseline.",
            "Use proven combinations as variation seeds, not copy-and-paste templates.",
            "Measured experiment cohorts are reported separately and require the same minimum sample before becoming eligible.",
            "This review is advisory only; generation quality gates remain authoritative.",
            "Publishing remains disabled.",
        ],
        "publishing_enabled": False,
    }


def run_weekly_review(*, store_path=None, output_path=None, as_of=None, min_sample=pi.DEFAULT_MIN_SAMPLE):
    root = Path(__file__).resolve().parent
    source = Path(store_path) if store_path else (
        root / "performance_store_v4.json" if (root / "performance_store_v4.json").exists()
        else root / "performance_baseline_v4.json"
    )
    store = pi.load_store(source) if source.name != "performance_baseline_v4.json" else json.loads(source.read_text(encoding="utf-8"))
    report = build_weekly_review(store, as_of=as_of, min_sample=min_sample)
    destination = Path(output_path) if output_path else root / "outputs" / "v4_weekly" / f"weekly_review_{report['period']['current_end']}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_suffix(destination.suffix + ".tmp")
    temp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(destination)
    return {"report": report, "report_path": str(destination), "publishing_enabled": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store")
    parser.add_argument("--output")
    parser.add_argument("--as-of", help="Review end date YYYY-MM-DD")
    parser.add_argument("--min-sample", type=int, default=pi.DEFAULT_MIN_SAMPLE)
    args = parser.parse_args(argv)
    result = run_weekly_review(store_path=args.store, output_path=args.output, as_of=args.as_of, min_sample=args.min_sample)
    print(json.dumps({"report_path": result["report_path"], "mode": result["report"]["mode"],
                      "current_week_items": result["report"]["summary"]["current_week_items"],
                      "recommendations": len(result["report"]["recommendations"]),
                      "publishing_enabled": False}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
