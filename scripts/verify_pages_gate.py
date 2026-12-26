"""Approve packaging a specific main commit only after trusted push CI succeeds.

No deployment permissions are needed. PR, workflow_dispatch, fork and stale-SHA
runs cannot satisfy this check, even if they have matching names.
"""

import argparse
import json
import re
import subprocess
import time

REQUIRED_WORKFLOWS = {
    "ci.yml": "deterministic",
    "agenttwin.yml": "scripted-access",
    "first-run.yml": "onboarding",
    "agentdojo.yml": "workspace",
    "rag-qualification.yml": "rag-qualification",
    "gitea-staging.yml": "staging",
    "quality.yml": "quality",
    "dependency-audit.yml": "dependency-audit",
}
ACTIONS_APP_ID = 15368
SHA_PATTERN = re.compile(r"[0-9a-f]{40}")
REPO_PATTERN = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


class GateBlocked(RuntimeError):
    """Missing, mismatching or unsuccessful evidence must never authorize deploy."""


def api(path):
    try:
        result = subprocess.run(
            ["gh", "api", path],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise GateBlocked("GitHub API evidence unavailable") from exc


def validate_identity(repo, sha):
    if not REPO_PATTERN.fullmatch(repo) or not SHA_PATTERN.fullmatch(sha):
        raise GateBlocked("Invalid target repository or commit")


def require_current_main(repo, sha, fetch=api):
    validate_identity(repo, sha)
    response = fetch(f"repos/{repo}/git/ref/heads/main")
    if (
        response.get("ref") != "refs/heads/main"
        or response.get("object", {}).get("type") != "commit"
        or response.get("object", {}).get("sha") != sha
    ):
        raise GateBlocked("Target is no longer exact main HEAD")


def one_page(response, key):
    values = response.get(key)
    if not isinstance(values, list) or response.get("total_count") != len(values):
        raise GateBlocked("Incomplete or malformed GitHub evidence page")
    return values


def check_workflow(repo, sha, workflow, job_name, fetch=api):
    runs = one_page(
        fetch(
            f"repos/{repo}/actions/workflows/{workflow}/runs"
            f"?head_sha={sha}&event=push&branch=main&per_page=100"
        ),
        "workflow_runs",
    )
    if not runs:
        return False
    for run in runs:
        if (
            run.get("head_sha") != sha
            or run.get("head_branch") != "main"
            or run.get("event") != "push"
            or run.get("head_repository", {}).get("full_name") != repo
            or run.get("path") != f".github/workflows/{workflow}"
            or type(run.get("id")) is not int
            or type(run.get("run_attempt")) is not int
        ):
            raise GateBlocked(f"{workflow}: unexpected workflow evidence")
    latest = max(runs, key=lambda run: run["id"])
    if latest.get("status") != "completed":
        return False
    if latest.get("conclusion") != "success":
        raise GateBlocked(f"{workflow}: latest push workflow did not succeed")
    jobs = one_page(
        fetch(
            f"repos/{repo}/actions/runs/{latest['id']}/jobs?filter=latest&per_page=100"
        ),
        "jobs",
    )
    matching = [job for job in jobs if job.get("name") == job_name]
    if len(matching) != 1:
        raise GateBlocked(f"{workflow}: expected job missing or ambiguous")
    job = matching[0]
    if (
        job.get("head_sha") != sha
        or job.get("run_id") != latest["id"]
        or job.get("run_attempt") != latest["run_attempt"]
        or job.get("status") != "completed"
        or job.get("conclusion") != "success"
    ):
        raise GateBlocked(f"{workflow}: exact successful job evidence missing")
    # The required status must be emitted by GitHub Actions for this exact job,
    # not a forged status under the same name by some other integration.
    check_run_url = job.get("check_run_url", "")
    match = re.fullmatch(
        rf"https://api\.github\.com/repos/{re.escape(repo)}/check-runs/([0-9]+)",
        check_run_url,
    )
    if not match:
        raise GateBlocked(f"{workflow}: missing exact check-run identity")
    check = fetch(f"repos/{repo}/check-runs/{match.group(1)}")
    if (
        check.get("id") != int(match.group(1))
        or check.get("head_sha") != sha
        or check.get("name") != job_name
        or check.get("app", {}).get("id") != ACTIONS_APP_ID
        or check.get("status") != "completed"
        or check.get("conclusion") != "success"
    ):
        raise GateBlocked(f"{workflow}: check-run provenance mismatch")
    return True


def check_all(repo, sha, fetch=api):
    require_current_main(repo, sha, fetch)
    pending = [
        name
        for workflow, name in REQUIRED_WORKFLOWS.items()
        if not check_workflow(repo, sha, workflow, name, fetch)
    ]
    if pending:
        return pending
    require_current_main(repo, sha, fetch)
    return []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--wait-seconds", type=int, default=180)
    args = parser.parse_args()
    if not 0 <= args.wait_seconds <= 300:
        parser.error("--wait-seconds must be between 0 and 300")
    deadline = time.monotonic() + args.wait_seconds
    try:
        while True:
            pending = check_all(args.repository, args.sha)
            if not pending:
                print(
                    f"PASS: exact main commit {args.sha} passed all push CI workflows"
                )
                return 0
            if time.monotonic() >= deadline:
                raise GateBlocked("Missing/incomplete checks: " + ", ".join(pending))
            print("Waiting for main push checks: " + ", ".join(pending), flush=True)
            time.sleep(min(15, max(deadline - time.monotonic(), 0)))
    except (GateBlocked, TypeError, AttributeError, KeyError) as exc:
        print(f"BLOCKED: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
