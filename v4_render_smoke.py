"""Create deterministic V4 photo and Story PNGs for visual review in CI.

This smoke render uses generated creative briefs and never invokes publishing.
"""
from __future__ import annotations

import json
from pathlib import Path

import v4_creative_intelligence as creative
from format_renderer_v4 import render_all

ROOT = Path(__file__).resolve().parent
STORE_PATH = ROOT / "performance_store_v4.json"
OUTPUT_DIR = ROOT / "outputs" / "v4_smoke"


def main():
    store = (
        json.loads(STORE_PATH.read_text(encoding="utf-8"))
        if STORE_PATH.is_file()
        else {"schema_version": 1, "observations": []}
    )
    bundle = creative.build_creative_briefs(store)
    result = render_all(bundle, OUTPUT_DIR)
    manifest = {
        "publishing_enabled": False,
        "briefs": bundle["briefs"],
        "rendered": result,
    }
    manifest_path = OUTPUT_DIR / "render_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({
        "publishing_enabled": False,
        "photo": result["photo"]["path"],
        "story_frames": [item["path"] for item in result["story"]],
        "manifest": str(manifest_path),
    }, indent=2))


if __name__ == "__main__":
    main()
