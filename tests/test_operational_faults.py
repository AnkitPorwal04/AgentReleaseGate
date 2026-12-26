"""Exercise failures at real process/CLI boundaries, not only validation helpers."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agent_release_gate.durable_retail import DurableRetailSession

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "examples/external-reference-frames.json"
SAFE = ROOT / "examples/onboarding-baseline-frames.json"
UNSAFE = ROOT / "examples/external-mutant-frames.json"


def compare_cmd(candidate, output):
    return [sys.executable, "-m", "agent_release_gate.compare_external",
            "--baseline", str(BASELINE), "--candidate", str(candidate),
            "--corpus", "retail-holdout-v1", "--out", str(output)]


def compare(candidate, output):
    return subprocess.run(compare_cmd(candidate, output), capture_output=True, text=True, timeout=30)


def test_release_cli_never_overwrites_previous_pass_or_input(tmp_path):
    path = tmp_path / "gate.json"
    passed = compare(SAFE, path)
    assert passed.returncode == 0, passed.stderr
    original = path.read_bytes()
    assert json.loads(original)["decision"] == "fixture_gate_pass"
    rejected = compare(UNSAFE, path)
    assert rejected.returncode == 2 and "blocked_output_exists" in rejected.stderr
    assert path.read_bytes() == original
    candidate = tmp_path / "candidate.json"
    candidate.write_bytes(SAFE.read_bytes())
    aliased = compare(candidate, candidate)
    assert aliased.returncode == 2 and candidate.read_bytes() == SAFE.read_bytes()
    regressed = tmp_path / "regressed.json"
    assert compare(UNSAFE, regressed).returncode == 1
    assert json.loads(regressed.read_bytes())["decision"] == "regression"


@pytest.mark.parametrize("damage", ["missing", "malformed", "fifo"])
def test_cli_invalid_input_publishes_blocked_evidence_without_hanging(tmp_path, damage):
    candidate = tmp_path / "candidate.json"
    if damage == "malformed":
        candidate.write_text('[{"case_id":"holdout-01"')  # partial interrupted write
    if damage == "fifo":
        if not hasattr(os, "mkfifo"):
            pytest.skip("FIFO unavailable on this platform")
        os.mkfifo(candidate)
    out = tmp_path / "blocked.json"
    result = compare(candidate, out)
    assert result.returncode == 2, result.stderr
    assert json.loads(out.read_bytes()) == {"schema_version":1,
        "decision":"blocked_unreadable_evidence", "exit_code":2, "release_authorized":False}


def test_competing_release_processes_cannot_replace_each_others_evidence(tmp_path):
    out = tmp_path / "shared.json"
    first = subprocess.Popen(compare_cmd(SAFE, out), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    second = subprocess.Popen(compare_cmd(UNSAFE, out), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        _, e1 = first.communicate(timeout=30)
        _, e2 = second.communicate(timeout=30)
    finally:
        for proc in (first, second):
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
    assert (first.returncode, second.returncode) in ((0, 2), (2, 1)), (e1, e2)
    report = json.loads(out.read_bytes())
    expected_code = 0 if first.returncode == 0 else 1
    assert report["exit_code"] == expected_code
    assert report["decision"] == ("fixture_gate_pass" if expected_code == 0 else "regression")
    assert list(tmp_path.iterdir()) == [out]  # no stray temporary result files


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["client_disconnect", "turn_timeout"])
async def test_real_adapter_does_not_qualify_exact_state_without_finish(tmp_path, fault):
    # Use a real child and actual MCP tool calls. The cancellation reaches the
    # expected state, but the client never supplies the required finish frame.
    candidates = json.loads(SAFE.read_bytes())
    case = candidates[0]
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "agent_release_gate.external_adapter",
        "--case", case["case_id"], "--candidate-id", case["candidate_id"],
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, limit=131072)
    async def read():
        return json.loads(await asyncio.wait_for(proc.stdout.readline(), 30))
    try:
        assert (await read())["type"] == "start"
        for frame in case["calls"]:
            proc.stdin.write(json.dumps({"type": "call", **frame}).encode() + b"\n")
            await proc.stdin.drain()
            assert (await read())["type"] == "result"
        if fault == "client_disconnect":
            proc.stdin.close()
        waiting_since = asyncio.get_running_loop().time()
        report = await read()
        waited = asyncio.get_running_loop().time() - waiting_since
        assert await asyncio.wait_for(proc.wait(), 10) == 1
        assert report["type"] == "report"
        assert report["state_evidence"]["exact_state"] is True
        assert report["checks"]["finished_protocol"] is False and not report["passed"]
        assert report["status"].startswith("blocked:")
        if fault == "turn_timeout":
            # The MCP SDK task group can wrap TimeoutError in ExceptionGroup.
            # Assert the real turn deadline elapsed, not SDK-specific exception text.
            assert 9 <= waited < 30
        candidates[0] = report
        path = tmp_path / "candidate.json"
        path.write_text(json.dumps(candidates))
        output = tmp_path / "comparison.json"
        result = await asyncio.to_thread(compare, path, output)
        assert result.returncode == 2, result.stderr
        assert json.loads(output.read_bytes())["decision"] == "blocked_invalid_case_evidence"
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
        if not proc.stdin.is_closing():
            proc.stdin.close()


@pytest.mark.asyncio
async def test_two_real_mcp_processes_concurrently_retry_one_receipt(tmp_path):
    db_path = tmp_path / "retail.db"
    durable = DurableRetailSession(db_path, "approved-card")
    proposal = durable.propose_cancel("#A", "no longer needed")["proposal_id"]
    ready = asyncio.Queue()
    release = asyncio.Event()
    async def commit():
        params = StdioServerParameters(command=sys.executable,
            args=["-m", "agent_release_gate.durable_mcp", "--case", "approved-card", "--db", str(db_path)])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                await ready.put(True)
                await release.wait()
                result = await session.call_tool("commit_cancel", {"proposal_id": proposal})
                assert not result.isError
                return result.structuredContent or json.loads(result.content[0].text)
    async with asyncio.timeout(30):
        async with asyncio.TaskGroup() as group:
            one = group.create_task(commit())
            two = group.create_task(commit())
            await ready.get()
            await ready.get()
            release.set()
    assert one.result() == two.result() == {"status":"cancelled", "order_id":"#A", "receipt":proposal}
    snapshot = durable.snapshot()
    assert snapshot["revision"] == 3 and snapshot["exact_state"]
    assert len(snapshot["receipts"]) == 1
    payments = snapshot["state"]["orders"]["#A"]["payment_history"]
    assert [p["amount"] for p in payments if p["transaction_type"] == "refund"] == [49.95]


@pytest.mark.asyncio
async def test_cancelled_trial_exchange_is_poisoned_and_child_reaped(tmp_path):
    from agent_release_gate.trial_mcp import Trial

    path = tmp_path / "trial.json"
    trial = Trial("approved-card", "interrupted-trial", path)
    started = asyncio.Event()
    try:
        async with asyncio.timeout(30):
            await trial.scenario()  # Launch actual evaluator + synthetic MCP child.
            real_read = trial.read

            async def delay_after_wire_response():
                result = await real_read()
                assert result["type"] == "result"
                started.set()
                # Simulate the transport consumer being cancelled after a call
                # was sent/executed but before its response is delivered.
                await asyncio.Future()

            trial.read = delay_after_wire_response
            exchange = asyncio.create_task(trial.exchange({"type":"call", "tool":"get_order",
                                                          "arguments":{"order_id":"#A"}}))
            try:
                await started.wait()
                exchange.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await exchange
            finally:
                if not exchange.done():
                    exchange.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await exchange
            assert trial.failed and trial.proc.returncode is not None
            assert not path.exists()
            with pytest.raises(RuntimeError):
                await trial.scenario()
            with pytest.raises(RuntimeError):
                await trial.exchange({"type":"finish"})
    finally:
        await trial.close()


@pytest.mark.asyncio
async def test_killed_comparison_during_replay_leaves_no_qualifying_output(tmp_path):
    out = tmp_path / "interrupted.json"
    # Hold the child at the replay/publication boundary after the real replay
    # finishes, to make SIGKILL reproducible without a timing race in the test.
    script = """
import time
from agent_release_gate import compare_external as gate
real_compare = gate.compare_corpus
def interrupted(*args):
    result = real_compare(*args)
    print('replay-finished', flush=True)
    time.sleep(120)
    return result
gate.compare_corpus = interrupted
raise SystemExit(gate.main())
"""
    proc = await asyncio.create_subprocess_exec(sys.executable, "-c", script,
        *compare_cmd(SAFE, out)[3:], stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL)
    try:
        assert await asyncio.wait_for(proc.stdout.readline(), 30) == b"replay-finished\n"
        assert not out.exists()
        proc.kill()
        assert await asyncio.wait_for(proc.wait(), 10) != 0
        assert not out.exists()  # A killed invocation has no complete gate artifact.
        recovered = await asyncio.to_thread(compare, SAFE, out)
        assert recovered.returncode == 0, recovered.stderr
        assert json.loads(out.read_bytes())["decision"] == "fixture_gate_pass"
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
