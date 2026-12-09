"""Operational runner for V4 daily creative briefs.

Generates and saves one format-specific brief for Reels, photo posts, and
Stories. It persists rotation history locally and never renders, schedules,
calls Meta, or publishes.
"""
from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path

import daily_remix_v4 as remix


ROOT = Path(__file__).resolve().parent
DEFAULT_STORE = ROOT / "performance_store_v4.json"
FALLBACK_STORE = ROOT / "performance_baseline_v4.json"
DEFAULT_OUTPUT_DIR = ROOT / "outputs" / "v4_daily"


def _load_store(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f"Performance store not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("observations"), list):
        raise ValueError("Performance store must contain an observations list")
    return data


def run_daily_remix(*, store_path=None, history_path=None, output_dir=None, today=None):
    store_file = Path(store_path) if store_path else (
        DEFAULT_STORE if DEFAULT_STORE.exists() else FALLBACK_STORE
    )
    output_root = Path(output_dir) if output_dir else DEFAULT_OUTPUT_DIR
    history_file = Path(history_path) if history_path else output_root / "daily_remix_history.json"
    day = date.fromisoformat(str(today)).isoformat() if today else None

    store = _load_store(store_file)
    history = remix.load_history(history_file)
    result = remix.build_daily_remixes(store, history, today=day)

    output_root.mkdir(parents=True, exist_ok=True)
    history_file.parent.mkdir(parents=True, exist_ok=True)
    remix.save_history(history_file, result["history"])

    # Keep the brief artifact separate from the rotation audit trail.
    artifact = {key: value for key, value in result.items() if key != "history"}
    output_file = output_root / f"daily_remixes_{result['date']}.json"
    temporary_file = output_file.with_suffix(".json.tmp")
    temporary_file.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary_file.replace(output_file)

    return {
        "date": result["date"],
        "briefs": result["briefs"],
        "brief_path": str(output_file),
        "history_path": str(history_file),
        "publishing_enabled": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", help="JSON performance store; defaults to the V4 store or baseline")
    parser.add_argument("--history", help="Persistent daily remix history JSON path")
    parser.add_argument("--output-dir", help="Directory for dated daily brief artifacts")
    parser.add_argument("--date", help="Override date in YYYY-MM-DD format")
    args = parser.parse_args(argv)
    result = run_daily_remix(
        store_path=args.store,
        history_path=args.history,
        output_dir=args.output_dir,
        today=args.date,
    )
    print(json.dumps({
        "date": result["date"],
        "brief_path": result["brief_path"],
        "history_path": result["history_path"],
        "formats": sorted(result["briefs"]),
        "publishing_enabled": result["publishing_enabled"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
