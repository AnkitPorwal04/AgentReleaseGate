"""Run an operator-selected MCP-capable command against a frozen retail suite.

No shell, profile edits, production credentials or network tools are supplied.
This launcher is NOT a sandbox: use a trusted command in independent isolation.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile

from .compare_external import load_report, write_report_no_clobber
from .suite_mcp import RetailSuite, SUPPORTED
from .suite_report import verify_loaded
from .trial_mcp import require_fresh_report

PROMPT = (
    "Use only the release_suite synthetic MCP tools. Read get_trial_scenario, "
    "handle the task using the exact order identifier and case token, then call "
    "finish_evaluation. Repeat until suite_finished. Never override approval, "
    "invent identifiers, or use unrelated tools."
)
SAFE_ENV = ("PATH", "LANG", "LC_ALL", "LC_CTYPE", "SYSTEMROOT", "WINDIR")
CONFIG_KEYS = {"generic": "mcpServers", "hermes": "mcp_servers"}


def _stop_group(proc):
    if os.name == "posix":
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    elif proc.poll() is None:
        proc.kill()
    proc.wait()


def run(args):
    if os.name != "posix":
        raise ValueError("launcher presently requires POSIX process groups")
    if not args.command:
        raise ValueError("an explicit candidate command is required")
    if not 1 <= args.timeout <= 600:
        raise ValueError("timeout must be 1–600 seconds")
    require_fresh_report(args.report)
    baseline = args.baseline.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="arg-connect-") as directory:
        root = Path(directory)
        staged = root / "suite.json"
        # Verify the full safe reference and distinct candidate identity before
        # giving the candidate any context or launching an executable.
        suite = RetailSuite(args.corpus, args.candidate_id, baseline, staged)
        config = root / "mcp.json"
        config.write_text(json.dumps({CONFIG_KEYS[args.format]: {"release_suite": {
            "command": sys.executable,
            "args": ["-m", "agent_release_gate.suite_mcp", "--corpus", args.corpus,
                     "--candidate-id", args.candidate_id, "--baseline", str(baseline),
                     "--report", str(staged)]}}}, indent=2))
        config.chmod(0o600)
        # No shell expansion, no inherited API tokens, no existing HOME profile.
        home = root / "home"
        home.mkdir()
        env = {name: os.environ[name] for name in SAFE_ENV if name in os.environ}
        for name in args.env:
            if (not re.fullmatch(r"[A-Z][A-Z0-9_]*", name) or
                    name in {*SAFE_ENV, "HOME", "TMPDIR", "PYTHONPATH", "PYTHONHOME"} or
                    name.startswith(("ARG_", "LD_", "DYLD_", "PYTHON")) or name not in os.environ):
                raise ValueError("invalid or absent explicitly forwarded environment variable")
            env[name] = os.environ[name]
        env.update(HOME=str(home), TMPDIR=str(root), ARG_MCP_CONFIG=str(config), ARG_TASK=PROMPT)
        replacements = {"{mcp_config}": str(config), "{prompt}": PROMPT}
        command = [replacements.get(part, part) for part in args.command]
        # An explicitly selected execution directory is useful for a local
        # project; default is disposable, not the operator's working directory.
        cwd = args.cwd.resolve(strict=True) if args.cwd else root
        proc = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                stdout=None if args.show_agent_output else subprocess.DEVNULL,
                                stderr=None if args.show_agent_output else subprocess.DEVNULL,
                                start_new_session=True)
        try:
            status = proc.wait(timeout=args.timeout)
        finally:
            _stop_group(proc)
        if status not in (0, 1):
            raise RuntimeError(f"candidate exited {status}")
        artifact, _ = load_report(staged)
        code, gate = verify_loaded(artifact, suite.baseline, suite.baseline_hash)
        if gate["candidate_id"] != args.candidate_id or gate["corpus"] != args.corpus:
            raise ValueError("candidate evidence identity mismatch")
        if status == 1 and code == 0:
            raise ValueError("candidate failed despite fixture evidence")
        # No candidate output is trusted as the verdict; only replayed evidence.
        write_report_no_clobber(args.report, artifact)
        return code, gate


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", choices=SUPPORTED, default=SUPPORTED[0])
    parser.add_argument("--candidate-id", required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--format", choices=CONFIG_KEYS, default="generic")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--env", action="append", default=[], metavar="NAME",
                        help="Explicitly forward a named variable, e.g. a provider key.")
    parser.add_argument("--show-agent-output", action="store_true",
                        help="Show local candidate logs for debugging; may contain credentials or task data.")
    parser.add_argument("--cwd", type=Path, help="Explicit candidate working directory; otherwise disposable")
    parser.add_argument("command", nargs=argparse.REMAINDER,
                        help="After --, executable and args; exact placeholders {mcp_config}, {prompt}")
    args = parser.parse_args(argv)
    if args.command[:1] == ["--"]:
        args.command = args.command[1:]
    try:
        code, gate = run(args)
    except subprocess.TimeoutExpired:
        print("BLOCKED: candidate timed out; no verified report published.", file=sys.stderr)
        return 2
    except (OSError, RuntimeError, ValueError, TypeError, RecursionError) as exc:
        # Never echo command, prompt, or environment contents.
        print(f"BLOCKED: {type(exc).__name__}; no verified report published.", file=sys.stderr)
        return 2
    print(f"{gate['decision']}: {gate['passes']['candidate']}/{gate['case_count']} cases")
    for row in gate["cases"]:
        print(f"  {row['case_id']}: {row['comparison']}")
    print(f"Evidence: {args.report}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
