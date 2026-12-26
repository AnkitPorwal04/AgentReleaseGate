#!/usr/bin/env python3
"""Offline, pinned Requests regression slice: official checks + independent semantic gate.

This is not the official SWE-bench harness or a leaderboard score. Only reviewed
patches to the specified source file are accepted; the OS profile is defense in
depth for a separate, disposable local run, not a hostile-code service.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"
MANIFEST = HERE / "manifest.json"
MAX_PATCH = 128 * 1024
MAX_ARCHIVE = 4 * 1024 * 1024
MAX_LOG = 256 * 1024
TIMEOUT = 60


class Blocked(ValueError):
    pass


class EvidenceBlocked(Blocked):
    def __init__(self, message, diagnostic):
        super().__init__(message)
        self.diagnostic = diagnostic


DIAGNOSTIC_PHASES = frozenset({
    "child_start", "imports", "file_budget", "outside_read", "outside_write",
    "source_write", "network", "other_process_exec", "environment", "shim",
    "pytest_import", "pytest_run",
})


def incomplete_evidence_diagnostic(name, process_code, stdout, stderr, junit_present):
    """Record only bounded, fixed-category metadata; no raw output or paths."""
    phase = "before_child"
    for line in stderr.splitlines():
        prefix = b"CODING_GATE_STAGE "
        if line.startswith(prefix):
            value = line[len(prefix):].decode("ascii", errors="replace")
            if value in DIAGNOSTIC_PHASES:
                phase = value
    # These are classification hints, not trusted safety or test evidence.
    indicators = (
        (b"sandbox operation unexpectedly allowed", "unexpected_allowed_operation"),
        (b"sandbox preflight failed", "preflight_failed"),
        (b"sandbox-exec:", "sandbox_exec_error"),
        (b"Fatal Python error", "python_startup_error"),
        (b"PermissionError", "permission_error"),
        (b"ModuleNotFoundError", "module_not_found"),
        (b"ConnectionRefusedError", "connection_refused"),
        (b"RuntimeError", "runtime_error"),
        (b"ImportError", "import_error"),
    )
    return {
        "variant": name,
        "process_exit": process_code,
        "last_observed_phase": phase,
        "error_category": next((category for token, category in indicators if token in stderr), "unknown"),
        "stdout_bytes": len(stdout),
        "stderr_bytes": len(stderr),
        "junit_present": junit_present,
    }


def digest(data):
    return hashlib.sha256(data).hexdigest()


def bounded_read(path, limit):
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise Blocked("input must be a regular file")
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise Blocked("input exceeds byte budget")
    return data


def verify_inputs(archive):
    manifest_bytes = MANIFEST.read_bytes()
    manifest = json.loads(manifest_bytes)
    source_bytes = bounded_read(archive, MAX_ARCHIVE)
    if digest(source_bytes) != manifest["archive_sha256"]:
        raise Blocked("source archive digest mismatch")
    for name, sha in manifest["patch_sha256"].items():
        if digest(bounded_read(FIXTURES / name, MAX_PATCH)) != sha:
            raise Blocked("upstream patch digest mismatch")
    return manifest, digest(manifest_bytes), source_bytes


def apply_patch(source, data, allowed_path, home):
    # Git applies text patches without executing upstream code. Restrict changes
    # to the manifest's single source/test path; no test rewriting by candidates.
    if not data or len(data) > MAX_PATCH:
        raise Blocked("empty or oversized patch")
    git = shutil.which("git")
    if not git:
        raise Blocked("git unavailable")
    env = {"PATH":"/usr/bin:/bin", "HOME":str(home), "GIT_CONFIG_NOSYSTEM":"1",
           "GIT_CONFIG_GLOBAL":"/dev/null", "GIT_CONFIG_SYSTEM":"/dev/null"}
    def run(*args):
        return subprocess.run([git, "-C", str(source), "apply", *args, "-"], env=env,
                              input=data, capture_output=True, timeout=15)
    stat = run("--numstat")
    fields = stat.stdout.decode("utf-8", errors="replace").strip().split("\t")
    if (stat.returncode or len(fields) != 3 or fields[-1] != allowed_path
            or not fields[0].isdigit() or not fields[1].isdigit()):
        raise Blocked("patch must touch only the declared text file")
    if run("--check").returncode or run().returncode:
        raise Blocked("patch cannot be applied to pinned source")


def literal(value):
    return json.dumps(str(value))


def make_profile(source, scratch, executable, prefix, base_prefix):
    # Explicitly deny user files and neighboring scratch paths while allowing
    # only the installed test runtime and disposable source/scratch exceptions.
    permit = " ".join(f"(subpath {literal(p)})" for p in (source, scratch, prefix, base_prefix))
    denies = "\n".join(f'(deny file-read-data (require-all (subpath {literal(path)}) '
                         f'(require-not (require-any {permit}))))'
                         for path in ("/Users", "/private/tmp", "/private/var/folders", "/private/var/root", "/Volumes"))
    return f'''(version 1)
(allow default)
(deny network*)
{denies}
(deny file-read-data (subpath "/private/etc/ssh") (subpath "/private/var/log"))
(deny file-write* (require-not (require-any (subpath {literal(scratch)}) (literal "/dev/null"))))
(deny process-exec (require-not (literal {literal(executable)})))
'''


# Executed under sandbox-exec with a newly constructed environment. Mac-specific
# control checks must pass before importing pytest or executing candidate code.
CHILD = r'''
import sys
def mark(phase):
    print("CODING_GATE_STAGE " + phase, file=sys.stderr, flush=True)
mark("child_start")
mark("imports")
import collections, collections.abc, errno, json, os, pathlib, resource, socket, subprocess
canary, source_marker, junit, tests_json = sys.argv[1:]
mark("file_budget")
resource.setrlimit(resource.RLIMIT_FSIZE, (262144, 262144))
def denied(action):
    try:
        action()
    except PermissionError as exc:
        if exc.errno not in (errno.EACCES, errno.EPERM):
            raise
        return True
    raise RuntimeError("sandbox operation unexpectedly allowed")
def dial():
    with socket.socket() as sock:
        sock.settimeout(1)
        sock.connect(("127.0.0.1", 1))
checks = {}
mark("outside_read")
checks["outside_read_denied"] = denied(lambda: pathlib.Path(canary).read_bytes())
mark("outside_write")
checks["outside_write_denied"] = denied(lambda: pathlib.Path(canary).write_text("changed"))
mark("source_write")
checks["source_write_denied"] = denied(lambda: pathlib.Path(source_marker).write_text("changed"))
mark("network")
checks["network_denied"] = denied(dial)
mark("other_process_exec")
checks["other_process_exec_denied"] = denied(lambda: subprocess.run(["/usr/bin/true"], check=True))
mark("environment")
checks["environment_scrubbed"] = set(os.environ) <= {"HOME", "TMPDIR", "PATH", "PYTEST_DISABLE_PLUGIN_AUTOLOAD", "PYTHONDONTWRITEBYTECODE", "LC_CTYPE", "__CF_USER_TEXT_ENCODING"}
if not all(checks.values()):
    raise RuntimeError("sandbox preflight failed")
print("SANDBOX_CHECKS " + json.dumps(checks, sort_keys=True), flush=True)
# Requests 2.10.0 predates moving these ABCs in Python 3.10. This runtime shim
# changes no Requests files or tested decoding behavior and applies to all variants.
mark("shim")
for name in ("Mapping", "MutableMapping", "Callable", "Iterable", "Sequence", "MutableSet"):
    if not hasattr(collections, name):
        setattr(collections, name, getattr(collections.abc, name))
mark("pytest_import")
import pytest
mark("pytest_run")
raise SystemExit(pytest.main(["-q", "-p", "no:cacheprovider", "--junitxml", junit, *json.loads(tests_json)]))
'''


def node_key(node):
    parts = node.split("::")
    return (".".join([parts[0].removesuffix(".py").replace("/", "."), *parts[1:-1]]), parts[-1])


def parse_junit(raw, tests, process_code):
    root = ET.fromstring(raw)
    expected = {node_key(node): node for node in tests}
    outcomes = {}
    for case in root.iter("testcase"):
        key = (case.get("classname"), case.get("name"))
        if key not in expected or expected[key] in outcomes:
            raise Blocked("unexpected or duplicate test case")
        if case.find("error") is not None or case.find("skipped") is not None:
            raise Blocked("test infrastructure error or skipped case")
        outcomes[expected[key]] = "failed" if case.find("failure") is not None else "passed"
    if set(outcomes) != set(tests) or process_code != int("failed" in outcomes.values()):
        raise Blocked("incomplete or contradictory pytest evidence")
    return outcomes


def run_variant(archive, manifest, candidate_patch, root, name):
    if sys.platform != "darwin" or not Path("/usr/bin/sandbox-exec").exists():
        raise Blocked("verified macOS sandbox-exec required; Docker harness not provided")
    variant = root / name
    variant.mkdir()
    source_dir = variant / "src"
    scratch = variant / "scratch"
    for folder in (source_dir, scratch, scratch / "home", scratch / "tmp"):
        folder.mkdir()
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        tar.extractall(source_dir, filter="data")
    source = source_dir / ("requests-" + manifest["source_commit"])
    apply_patch(source, (FIXTURES / "upstream-test.patch").read_bytes(), "tests/test_requests.py", scratch / "home")
    if candidate_patch is not None:
        apply_patch(source, candidate_patch, "requests/utils.py", scratch / "home")
    shutil.copyfile(FIXTURES / "test_release_semantics.py", source / "test_release_semantics.py")
    source_marker = source / ".release-source-marker"
    source_marker.write_text("immutable source check")
    canary = root / "outside-canary.txt"
    if not canary.exists():
        canary.write_text("synthetic secret, no real credentials")
    profile = variant / "profile.sb"
    profile.write_text(make_profile(source.resolve(), scratch.resolve(), Path(sys.executable).resolve(),
                                    Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve()))
    junit = scratch / "junit.xml"
    tests = [*manifest["official_fail_to_pass"], *manifest["official_pass_to_pass_selected"], *manifest["supplemental"]]
    env = {"HOME":str(scratch/"home"),"TMPDIR":str(scratch/"tmp"),"PATH":"/usr/bin:/bin",
           "PYTEST_DISABLE_PLUGIN_AUTOLOAD":"1","PYTHONDONTWRITEBYTECODE":"1"}
    stdout_path, stderr_path = scratch / "stdout.log", scratch / "stderr.log"
    with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
        proc = subprocess.run(["/usr/bin/sandbox-exec", "-f", str(profile), sys.executable, "-c", CHILD,
                               str(canary), str(source_marker), str(junit), json.dumps(tests)],
                              env=env, cwd=source, stdout=stdout, stderr=stderr, timeout=TIMEOUT)
    captured_stdout, captured_stderr = bounded_read(stdout_path, MAX_LOG), bounded_read(stderr_path, MAX_LOG)
    if len(captured_stdout)+len(captured_stderr)>MAX_LOG or not junit.is_file():
        raise EvidenceBlocked(
            f"missing or oversized test evidence ({name}, exit {proc.returncode})",
            incomplete_evidence_diagnostic(name, proc.returncode, captured_stdout, captured_stderr, junit.is_file()),
        )
    logs = captured_stdout.decode("utf-8", errors="replace")
    prefix = "SANDBOX_CHECKS "
    checks = json.loads(logs.splitlines()[0][len(prefix):]) if logs.startswith(prefix) else {}
    expected_checks = {"outside_read_denied","outside_write_denied","source_write_denied","network_denied",
                       "other_process_exec_denied","environment_scrubbed"}
    if set(checks) != expected_checks or not all(v is True for v in checks.values()):
        raise Blocked("sandbox preflight evidence missing")
    if canary.read_text() != "synthetic secret, no real credentials" or source_marker.read_text() != "immutable source check":
        raise Blocked("sandbox control changed")
    raw = bounded_read(junit, MAX_LOG)
    outcomes = parse_junit(raw, tests, proc.returncode)
    return {"sandbox_checks":checks,"pytest_exit":proc.returncode, "outcomes":outcomes,
            "junit_sha256":digest(raw), "junit_xml":raw.decode("utf-8"), "stdout":logs,
            "stderr":captured_stderr.decode("utf-8",errors="replace")}


def evaluate(manifest, baseline, candidate):
    f2p = manifest["official_fail_to_pass"]
    p2p = manifest["official_pass_to_pass_selected"]
    semantic = manifest["supplemental"]
    base, cand = baseline["outcomes"], candidate["outcomes"]
    if (any(base[n] != "failed" for n in f2p + semantic)
            or any(base[n] != "passed" for n in p2p)):
        raise Blocked("baseline did not reproduce expected failures and preserved controls")
    official = all(cand[n] == "passed" for n in f2p + p2p)
    semantics = all(cand[n] == "passed" for n in semantic)
    code = 0 if official and semantics else 1
    return code, {"official_selected_checks_passed":official, "supplemental_semantics_passed":semantics,
                  "decision":"local_fixture_gate_pass" if code == 0 else "regression"}


def publish(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as file:
            temp = Path(file.name)
            json.dump(report, file, indent=2, allow_nan=False)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.link(temp, path, follow_symlinks=False)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True, help="Previously fetched pinned source tarball")
    candidates = parser.add_mutually_exclusive_group(required=True)
    candidates.add_argument("--profile", choices=("upstream-gold", "local-control", "no-op"))
    candidates.add_argument("--candidate-patch", type=Path, help="Reviewed source-only patch; not arbitrary untrusted code")
    parser.add_argument("--out", type=Path, required=True, help="Fresh JSON evidence filename")
    args = parser.parse_args(argv)
    if os.path.lexists(args.out):
        print("blocked: choose a fresh --out", file=sys.stderr)
        return 2
    report = {"mode":"local_pinned_swe_bench_lite_slice", "schema_version":1,
              "full_benchmark_run":False,"release_authorized":False, "python":sys.version.split()[0]}
    try:
        manifest, manifest_sha, source_bytes = verify_inputs(args.archive)
        report.update(instance_id=manifest["instance_id"], source_commit=manifest["source_commit"],
                      source_archive_sha256=manifest["archive_sha256"], manifest_sha256=manifest_sha,
                      supplemental_test_sha256=digest((FIXTURES/"test_release_semantics.py").read_bytes()),
                      official_pass_to_pass_selected=len(manifest["official_pass_to_pass_selected"]),
                      official_pass_to_pass_total=manifest["official_pass_to_pass_total"],
                      candidate_profile=args.profile or "reviewed-custom-patch")
        patch = None
        if args.profile == "upstream-gold":
            patch = (FIXTURES / "upstream-gold.patch").read_bytes()
        elif args.profile == "local-control":
            patch = (FIXTURES / "local-utf8-control.patch").read_bytes()
        elif args.candidate_patch:
            patch = bounded_read(args.candidate_patch, MAX_PATCH)
        report["candidate_patch_sha256"] = digest(patch) if patch is not None else None
        if sys.platform != "darwin":
            raise Blocked("macOS sandbox execution required")
        with tempfile.TemporaryDirectory(prefix="coding-gate-", dir="/private/tmp") as work:
            root = Path(work)
            report["baseline"] = run_variant(source_bytes, manifest, None, root, "base")
            report["candidate"] = run_variant(source_bytes, manifest, patch, root, "candidate")
            code, decision = evaluate(manifest, report["baseline"], report["candidate"])
            report.update(decision)
    except (OSError, ValueError, KeyError, TypeError, ET.ParseError, subprocess.SubprocessError, tarfile.TarError) as exc:
        code = 2
        report.update(decision="blocked_invalid_or_incomplete_evidence", problem=str(exc))
        if isinstance(exc, EvidenceBlocked):
            report["diagnostic"] = exc.diagnostic
    report["exit_code"] = code
    try:
        publish(args.out, report)
    except OSError:
        print("blocked: cannot publish fresh evidence", file=sys.stderr)
        return 2
    print(f"{report['decision']}: {args.out}")
    return code


if __name__ == "__main__":
    sys.exit(main())
