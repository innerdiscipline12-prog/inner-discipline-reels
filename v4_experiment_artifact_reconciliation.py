"""Reconcile V4 creative-brief metadata with the actual rendered V33 artifact.

The V4 brief can guide a V33 render without replacing V33's spoken script.
This module keeps planned direction separate from verified rendered output.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def reconcile_creative_brief(brief, retention, mp4_path, script_lines, *, rendered_at=None):
    """Return a reconciled brief only when the MP4, script and retention agree."""
    mp4 = Path(mp4_path)
    if not mp4.is_file() or mp4.stat().st_size <= 0:
        raise ValueError(f"Rendered MP4 is missing or empty: {mp4}")

    lines = [str(line).strip() for line in (script_lines or []) if str(line).strip()]
    if not lines:
        raise ValueError("Actual V33 script is empty")

    base = mp4.with_suffix("")
    script_path = Path(str(base) + "_script.txt")
    retention_path = Path(str(base) + "_retention.json")
    if not script_path.is_file():
        raise ValueError(f"Matching V33 script file is missing: {script_path}")
    disk_lines = [line.strip() for line in script_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if disk_lines != lines:
        raise ValueError("In-memory V33 script does not match the saved script artifact")
    if not retention_path.is_file():
        raise ValueError(f"Matching V33 retention JSON is missing: {retention_path}")

    provenance = retention.get("actual_creative_provenance") or {}
    retained_lines = provenance.get("script_lines") or []
    if provenance.get("verified_from_actual_script") is not True or retained_lines != lines:
        raise ValueError("Retention provenance does not match the actual V33 script")
    if not retention.get("run_id"):
        raise ValueError("Retention metadata has no V33 run_id")

    execution = retention.get("experiment_execution")
    experiment_id = retention.get("experiment_id")
    dimensions = provenance.get("actual_experiment_dimensions") or {}
    if execution is not None:
        if not experiment_id or execution.get("experiment_id") != experiment_id:
            raise ValueError("Experiment ID does not agree between retention metadata and execution")
        if execution.get("quality_gates_passed") is not True:
            raise ValueError("Experiment quality gates are not recorded as passed")
        if execution.get("eligible_for_publication") is not False:
            raise ValueError("Local experiment must remain ineligible for publication")
        if execution.get("changed_dimensions") != ["hook_family"]:
            raise ValueError("Controlled experiment must change hook_family only")
        if (execution.get("actual_variant_combination") or {}) != dimensions:
            raise ValueError("Actual rendered dimensions do not match experiment execution")

    result = json.loads(json.dumps(brief))
    planned = result.setdefault("v4_brief", {})
    structure = planned.get("structure") or {}
    actual_hook = lines[0]
    actual_cta = lines[-1]
    planned_hook = structure.get("hook")
    planned_cta = structure.get("cta")

    # Top-level rendered describes the MP4 artifact. The nested V4 brief's
    # rendered flag continues to describe whether its planned script was used
    # verbatim; it must not be flipped merely because V33 rendered successfully.
    result.update({
        "rendered": True,
        "render_status": "rendered",
        "rendered_at": rendered_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rendered_asset": mp4.name,
        "retention_metadata_file": retention_path.name,
        "actual_v33_script": lines,
        "actual_creative_provenance": provenance,
        "actual_experiment_dimensions": dimensions,
        "experiment_id": experiment_id,
        "rendered_by": "existing_v33_reel_pipeline",
        "publishing_enabled": False,
        "brief_reconciliation": {
            "status": "reconciled",
            "application": "creative_direction_only_v33_retained_spoken_script",
            "planned_brief_rendered_verbatim": False,
            "planned_hook": planned_hook,
            "actual_hook": actual_hook,
            "planned_hook_matches_actual": planned_hook == actual_hook,
            "planned_cta": planned_cta,
            "actual_cta": actual_cta,
            "planned_cta_matches_actual": planned_cta == actual_cta,
            "actual_script_source": "matching_script_txt_and_retention_json",
            "retention_run_id": retention.get("run_id"),
            "experiment_id": experiment_id,
            "experiment_dimensions_match": (
                execution is None or (execution.get("actual_variant_combination") or {}) == dimensions
            ),
        },
    })
    planned.setdefault("rendered", False)
    planned["application_status"] = "direction_only_not_verbatim"
    return result


def reconcile_artifact_directory(directory, *, registry_path=None):
    """Reconcile the single V33 Reel artifact in a downloaded Actions artifact."""
    root = Path(directory)
    briefs = list(root.rglob("*_creative_brief.json"))
    if len(briefs) != 1:
        raise ValueError(f"Expected exactly one creative brief, found {len(briefs)}")
    brief_path = briefs[0]
    stem = brief_path.name[:-len("_creative_brief.json")]
    mp4_path = brief_path.with_name(stem + ".mp4")
    script_path = brief_path.with_name(stem + "_script.txt")
    retention_path = brief_path.with_name(stem + "_retention.json")
    for path in (mp4_path, script_path, retention_path):
        if not path.is_file():
            raise ValueError(f"Required matching artifact is missing: {path}")

    brief = json.loads(brief_path.read_text(encoding="utf-8"))
    retention = json.loads(retention_path.read_text(encoding="utf-8"))
    lines = [line.strip() for line in script_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    reconciled = reconcile_creative_brief(brief, retention, mp4_path, lines)
    brief_path.write_text(json.dumps(reconciled, ensure_ascii=False, indent=2), encoding="utf-8")

    execution = retention.get("experiment_execution")
    if registry_path and execution:
        registry = json.loads(Path(registry_path).read_text(encoding="utf-8"))
        match = next((item for item in registry.get("experiments", [])
                      if item.get("experiment_id") == retention.get("experiment_id")), None)
        if not match:
            raise ValueError("Experiment ID is missing from the experiment registry")
        if match.get("status") != "generated":
            raise ValueError("Experiment registry does not record generated status")
        if match.get("generation_provenance") != execution:
            raise ValueError("Experiment registry provenance does not match retention JSON")

    return {
        "status": "reconciled",
        "rendered": True,
        "brief_rendered_verbatim": False,
        "experiment_id": retention.get("experiment_id"),
        "rendered_asset": mp4_path.name,
        "creative_brief": str(brief_path),
        "retention": str(retention_path),
        "publishing_enabled": False,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", required=True)
    parser.add_argument("--registry")
    parser.add_argument("--verify-media", action="store_true")
    args = parser.parse_args()

    summary = reconcile_artifact_directory(args.directory, registry_path=args.registry)
    if args.verify_media:
        from v4_media_acceptance import verify_media
        retention = Path(summary["retention"])
        report = verify_media(retention)
        summary["media_acceptance"] = report["status"]
    print(json.dumps(summary, indent=2))
