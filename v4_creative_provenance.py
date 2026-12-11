"""Capture observable creative provenance from the finished V33 Reel script.

All four experiment dimensions come from actual render inputs. Unknown values
remain null; no V4 brief is used as evidence.
"""
from __future__ import annotations

import os

from originality import concept


PROVENANCE_SCHEMA_VERSION = 2


def build_actual_creative_provenance(script, background_path=None):
    """Describe only creative elements observable in the rendered V33 inputs."""
    lines = [str(line).strip() for line in (getattr(script, "lines", None) or []) if str(line).strip()]
    hook_text = lines[0] if lines else None
    cover = getattr(script, "cover", None)
    category = getattr(script, "category", None)
    family = getattr(script, "v33_hook_family", None)
    visual_asset = os.path.basename(background_path) if background_path else None
    creative_angle = concept(" | ".join(lines)) if lines else None
    cta = lines[-1] if lines else None

    dimensions = {
        "hook_family": str(family) if family is not None else None,
        "creative_angle": str(creative_angle) if creative_angle else None,
        "visual": str(visual_asset) if visual_asset else None,
        "cta": str(cta) if cta else None,
    }
    unknown = [name for name, value in dimensions.items() if not value]

    return {
        "schema_version": PROVENANCE_SCHEMA_VERSION,
        "source": "v33_render_inputs",
        "verified_from_actual_script": bool(lines),
        "topic": str(category) if category is not None else None,
        "hook_family": dimensions["hook_family"],
        "hook_text": hook_text,
        "script_lines": lines,
        "cover_text": str(cover) if cover is not None else None,
        "visual_asset": dimensions["visual"],
        "visual": dimensions["visual"],
        "creative_angle": dimensions["creative_angle"],
        "cta": dimensions["cta"],
        "actual_experiment_dimensions": dimensions,
        "unknown_dimensions": unknown,
        "experiment_eligible": bool(lines) and not unknown,
        "experiment_ineligibility_reason": (
            "Missing actual V33 dimensions: " + ", ".join(unknown)
            if unknown else None
        ),
    }
