"""Fail-closed switches for V4 integration boundaries.

V4 generation and V4 feedback are opt-in. Missing, empty, or malformed
environment values are treated as disabled.
"""
from __future__ import annotations

import os


_TRUTHY = {"1", "true", "yes", "on"}


def env_enabled(name: str, environ=None) -> bool:
    source = os.environ if environ is None else environ
    return str(source.get(name, "")).strip().lower() in _TRUTHY


def v4_generation_enabled(environ=None) -> bool:
    return env_enabled("INNER_DISCIPLINE_V4_GENERATION_ENABLED", environ)


def v4_feedback_enabled(environ=None) -> bool:
    return env_enabled("INNER_DISCIPLINE_V4_FEEDBACK_ENABLED", environ)


def publication_block_reason(metadata: dict) -> str | None:
    """Reject experiment media unless its own verified metadata opts in."""
    experiment_id = metadata.get("experiment_id")
    eligible = metadata.get("eligible_for_publication")
    is_experiment = bool(metadata.get("is_experiment") or experiment_id)
    if is_experiment and not experiment_id:
        return "Experiment media has no experiment_id; refusing publication."
    if is_experiment and eligible is not True:
        return (
            f"Experiment {experiment_id} is not eligible for publication; "
            "eligible_for_publication must be explicitly true."
        )
    if eligible is True and not experiment_id:
        return "Publication eligibility is set without an experiment_id."
    return None
