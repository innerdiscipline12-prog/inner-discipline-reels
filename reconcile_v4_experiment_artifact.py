"""Reconcile an existing V33 experiment artifact without regenerating media."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from v4_experiment_artifact_reconciliation import reconcile_artifact_directory


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--verify-media", action="store_true")
    args = parser.parse_args()

    summary = reconcile_artifact_directory(
        args.directory,
        registry_path=args.registry,
    )
    if args.verify_media:
        from v4_media_acceptance import verify_media
        retention = Path(summary["retention"])
        report = verify_media(retention)
        summary["media_acceptance"] = report["status"]
        if report["status"] != "passed":
            raise RuntimeError("Reconciled artifact did not pass media acceptance.")

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
