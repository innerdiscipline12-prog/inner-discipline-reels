"""Resolve a generator Actions run without relying on its dynamic display name."""


def resolve_generator_run(runs, workflow_id, supplied, branch="main"):
    value = str(supplied).strip()
    if not value.isdigit():
        raise ValueError(
            "Enter the numeric generator run number (for example 764) or its internal GitHub run ID."
        )

    matches = [
        run for run in runs
        if str(run.get("workflow_id")) == str(workflow_id)
        and run.get("head_branch") == branch
        and (
            str(run.get("run_number")) == value
            or str(run.get("id")) == value
        )
    ]
    if len(matches) != 1:
        raise ValueError(
            f"Could not uniquely find generator run matching {value!r} "
            f"for workflow ID {workflow_id} on {branch}."
        )

    run = matches[0]
    if run.get("conclusion") != "success":
        raise ValueError(
            f"Generator run {run.get('run_number')} is not successful: "
            f"{run.get('conclusion')!r}"
        )
    if run.get("event") not in ("schedule", "workflow_dispatch"):
        raise ValueError(f"Unsupported generator event: {run.get('event')!r}")
    return run
