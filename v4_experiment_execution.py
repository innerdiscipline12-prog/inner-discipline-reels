"""Strict one-dimension V4 creative experiment execution primitives.

These helpers only authorize a variant when all four seed dimensions are
observable and exactly match the actual control creative. They never infer
missing dimensions from a brief.
"""
from __future__ import annotations

from copy import deepcopy

DIMENSIONS = ("hook_family", "creative_angle", "visual", "cta")


def validate_seed_match(seed_combination, actual_combination):
    """Return a normalized exact seed only when every dimension is observable."""
    if not isinstance(seed_combination, dict) or not isinstance(actual_combination, dict):
        raise ValueError("Experiment seed and actual creative dimensions must be mappings")
    missing = [
        name for name in DIMENSIONS
        if not isinstance(seed_combination.get(name), str)
        or not seed_combination[name].strip()
        or not isinstance(actual_combination.get(name), str)
        or not actual_combination[name].strip()
    ]
    if missing:
        raise ValueError(
            "Experiment blocked: unverified seed dimensions: " + ", ".join(missing)
        )
    seed = {name: seed_combination[name].strip() for name in DIMENSIONS}
    actual = {name: actual_combination[name].strip() for name in DIMENSIONS}
    mismatches = [name for name in DIMENSIONS if seed[name] != actual[name]]
    if mismatches:
        raise ValueError(
            "Experiment blocked: actual creative does not match seed dimensions: "
            + ", ".join(mismatches)
        )
    return seed


def build_hook_family_variant(*, experiment, seed_combination,
                              actual_combination, script_lines,
                              candidate_hook, classify_hook):
    """Create a genuine hook-family-only variant from a verified control script.

    The caller must still run the normal V33 originality, retention, pacing,
    TTS and render gates before assigning the experiment ID to metadata.
    """
    if not isinstance(experiment, dict) or not experiment.get("experiment_id"):
        raise ValueError("A registered experiment_id is required")
    if experiment.get("format") != "reel":
        raise ValueError("Only Reel experiments can use the V33 hook executor")
    if experiment.get("vary_dimension") != "hook_family":
        raise ValueError("This executor supports hook_family experiments only")

    seed = validate_seed_match(seed_combination, actual_combination)
    registered_seed = experiment.get("seed_combination")
    if registered_seed != seed:
        raise ValueError("Registered experiment seed does not match the verified seed")

    lines = [str(line).strip() for line in (script_lines or [])]
    if not lines or not lines[0]:
        raise ValueError("A non-empty control script is required")
    if not isinstance(candidate_hook, str) or not candidate_hook.strip():
        raise ValueError("A non-empty alternative hook is required")

    target_family = experiment.get("variant_value")
    if not isinstance(target_family, str) or not target_family.strip():
        raise ValueError("Experiment must declare its target variant_value")
    actual_family = str(classify_hook(lines[0]))
    candidate_family = str(classify_hook(candidate_hook.strip()))
    if actual_family != seed["hook_family"]:
        raise ValueError("Control hook family does not match the verified seed")
    if candidate_family != target_family:
        raise ValueError("Candidate hook does not classify as the registered target family")
    if candidate_family == actual_family:
        raise ValueError("Candidate hook does not change the hook-family dimension")

    variant_lines = [candidate_hook.strip(), *lines[1:]]
    if variant_lines[1:] != lines[1:]:
        raise AssertionError("Non-hook script lines changed during variant construction")

    variant_combination = deepcopy(seed)
    variant_combination["hook_family"] = candidate_family
    changed = [name for name in DIMENSIONS if variant_combination[name] != seed[name]]
    if changed != ["hook_family"]:
        raise AssertionError("Controlled variant changed more than one seed dimension")

    return {
        "experiment_id": experiment["experiment_id"],
        "status": "generated_pending_quality_gates",
        "vary_dimension": "hook_family",
        "seed_combination": seed,
        "actual_control_combination": deepcopy(seed),
        "variant_combination": variant_combination,
        "changed_dimensions": changed,
        "control_hook": lines[0],
        "variant_hook": candidate_hook.strip(),
        "control_script_lines": lines,
        "variant_script_lines": variant_lines,
        "preserved_script_lines": lines[1:],
        "quality_gates_passed": False,
        "eligible_for_publication": False,
    }
