"""Strict handoff between real V33 creative inputs and V4 experiment plans.

This module does not render, publish, or call Meta. It only matches fully
observable V33 dimensions to a planned experiment and records a verified local
generation after the caller confirms all V33 gates and rendering succeeded.
"""
from __future__ import annotations

from copy import deepcopy

from v4_experiment_execution import DIMENSIONS, validate_seed_match


def actual_v33_combination(script_lines, background_path, *, classify_hook, angle_from_script):
    lines = [str(line).strip() for line in (script_lines or []) if str(line).strip()]
    if not lines:
        raise ValueError("Actual V33 script is empty")
    if not background_path:
        raise ValueError("Actual V33 background asset is required")
    combination = {
        "hook_family": str(classify_hook(lines[0]) or "").strip(),
        "creative_angle": str(angle_from_script(" | ".join(lines)) or "").strip(),
        "visual": str(background_path).replace("\\", "/").rsplit("/", 1)[-1].strip(),
        "cta": lines[-1],
    }
    missing = [name for name in DIMENSIONS if not combination.get(name)]
    if missing:
        raise ValueError("Actual V33 dimensions are incomplete: " + ", ".join(missing))
    return combination


def find_matching_planned_experiment(registry, actual_combination, *, platform="facebook"):
    """Select one planned Reel experiment only when all four actual seed values match."""
    if not isinstance(registry, dict) or not isinstance(registry.get("experiments"), list):
        return None
    for experiment in registry["experiments"]:
        if not isinstance(experiment, dict):
            continue
        if experiment.get("status") != "planned":
            continue
        if experiment.get("format") != "reel":
            continue
        if str(experiment.get("platform", "facebook")).lower() != str(platform).lower():
            continue
        if experiment.get("vary_dimension") != "hook_family":
            continue
        try:
            seed = validate_seed_match(experiment.get("seed_combination"), actual_combination)
        except ValueError:
            continue
        if experiment.get("seed_combination") != seed:
            continue
        return deepcopy(experiment)
    return None


def candidate_hooks_for_family(retention_bank, target_family, *, classify_hook,
                               reject_hook, current_hook, similarity_fn,
                               similarity_threshold=0.42):
    """Collect distinct bank hooks in the requested family, excluding weak/near-identical hooks."""
    candidates = []
    seen = set()
    for category in (retention_bank or {}).values():
        for script in category.get("scripts", []) if isinstance(category, dict) else []:
            if not isinstance(script, (list, tuple)) or not script:
                continue
            hook = str(script[0]).strip()
            key = hook.casefold()
            if not hook or key in seen:
                continue
            seen.add(key)
            if str(classify_hook(hook)) != str(target_family):
                continue
            if str(classify_hook(hook)) == str(classify_hook(current_hook)):
                continue
            if reject_hook(hook):
                continue
            if similarity_fn(hook, current_hook) >= similarity_threshold:
                continue
            candidates.append(hook)
    return candidates


def record_generated_experiment(registry, experiment_id, execution, *,
                                run_id, local_asset_name, generated_at):
    """Record a locally rendered, gate-passed variant; never mark it published."""
    result = deepcopy(registry)
    experiment = next(
        (item for item in result.get("experiments", [])
         if item.get("experiment_id") == experiment_id),
        None,
    )
    if experiment is None:
        raise KeyError("Experiment disappeared before generation could be recorded")
    if experiment.get("status") != "planned":
        raise ValueError("Only a planned experiment can be marked generated")
    if not isinstance(execution, dict) or execution.get("quality_gates_passed") is not True:
        raise ValueError("Verified V33 quality-gate evidence is required")
    if execution.get("experiment_id") != experiment_id:
        raise ValueError("Execution evidence belongs to a different experiment")
    experiment.update({
        "status": "generated",
        "variant_value": execution["variant_combination"]["hook_family"],
        "generated_at": generated_at,
        "generated_run_id": run_id,
        "local_asset_name": local_asset_name,
        "generation_provenance": deepcopy(execution),
    })
    return result
