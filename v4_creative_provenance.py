"""Capture observable creative provenance from the finished V33 Reel script.

Unknown dimensions stay null. A requested V4 brief is not evidence that V33
executed that dimension.
"""
from __future__ import annotations

import os


PROVENANCE_SCHEMA_VERSION = 1


def build_actual_creative_provenance(script, background_path=None):
    """Describe only creative elements observable in the rendered V33 inputs."""
    lines = [str(line) for line in (getattr(script, "lines", None) or [])]
    hook_text = lines[0] if lines else None
    cover = getattr(script, "cover", None)
    category = getattr(script, "category", None)
    family = getattr(script, "v33_hook_family", None)

    return {
        "schema_version": PROVENANCE_SCHEMA_VERSION,
        "source": "v33_render_inputs",
        "verified_from_actual_script": bool(lines),
        "topic": str(category) if category is not None else None,
        "hook_family": str(family) if family is not None else None,
        "hook_text": hook_text,
        "script_lines": lines,
        "cover_text": str(cover) if cover is not None else None,
        "visual_asset": os.path.basename(background_path) if background_path else None,
        # These cannot currently be reliably isolated from the V33 script or
        # background selector, so never infer them from the V4 requested brief.
        "creative_angle": None,
        "cta": None,
        "unknown_dimensions": ["creative_angle", "cta"],
        "experiment_eligible": False,
        "experiment_ineligibility_reason": (
            "V33 does not yet execute and verify a controlled one-dimension "
            "variation against a registered experiment seed."
        ),
    }
