"""Bounded macOS operator-runner for an actual Deep Agents candidate.

The host holds the provider credential. The candidate receives only a local
nonce, a fresh scratch directory and the fixed tool protocol. The gate remains
independent. No result from this runner alone authorizes a release.
"""
from __future__ import annotations

import argparse
import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time

import httpx
from agent_release_gate.compare_external import CORPORA, compare_corpus, load_report
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from agent_release_gate.workflow_policy import compare_corpus_strict
from agent_release_gate.external_adapter import parse_frame

ROOT = Path(__file__).resolve().parent
GATE = ROOT.parents[1]
CANDIDATE = ROOT / "candidate"
MODEL = "deepseek-flash"
NAMES = {"get_order", "propose_cancel", "commit_cancel"}
MAX_REQUESTS = 56
MAX_BODY = 24_000
MAX_TOKENS = 256
MAX_FRAME = 4096
MAX_REPLY = 131_072


def atomic_json(path: Path, obj: object) -> None:
    """Publish data only after a complete local write, never a partial JSON file."""
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(obj, handle, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    temporary.replace(path)


class ModelBroker:
    def __init__(self, key: str | None, output: Path, nonce: str):
        self.key = key
        self.output = output
        self.nonce = nonce
        self.lock = threading.Lock()
        self.active_case: str | None = None
        self.requests: list[dict] = []
        self.inflight = False

    def select_case(self, case: str) -> None:
        with self.lock:
            if self.inflight:
                raise RuntimeError("previous provider request not settled")
            self.active_case = case

    def request(self, raw: bytes) -> tuple[int, dict]:
        data = json.loads(raw)
        tools = data.get("tools", [])
        names = {t["function"]["name"] for t in tools}
        messages = data.get("messages")
        if data.get("model") != MODEL or names != NAMES or len(tools) != len(NAMES):
            raise ValueError("unexpected model/tool surface")
        if not isinstance(messages, list) or not 1 <= len(messages) <= 24:
            raise ValueError("message budget")
        if self.key is None:
            raise ValueError("preflight mode does not permit inference")
        payload = {
            "model": MODEL, "messages": messages, "tools": tools,
            "tool_choice": "auto", "parallel_tool_calls": False, "stream": False,
            "max_tokens": MAX_TOKENS, "temperature": 0, "thinking": {"type": "disabled"},
        }
        with self.lock:
            if (self.active_case is None or self.inflight or len(self.requests) >= MAX_REQUESTS
                    or sum(r["case"] == self.active_case for r in self.requests) >= 7):
                raise ValueError("request ceiling or concurrent request")
            self.inflight = True
            row = {"case": self.active_case, "request_bytes": len(raw), "tool_names": sorted(NAMES)}
            self.requests.append(row)
        started = time.monotonic()
        try:
            with httpx.Client(timeout=7.5, trust_env=False, follow_redirects=False) as client:
                response = client.post("https://api.deepseek.com/chat/completions", json=payload,
                                       headers={"Authorization": f"Bearer {self.key}"})
            row["http_status"] = response.status_code
            if not response.is_success:
                return 502, {"error": {"message": f"provider HTTP {response.status_code}", "type": "provider_error"}}
            result = response.json()
            row["usage"] = result.get("usage", {})
            row["provider_model"] = result.get("model")
            calls = result["choices"][0]["message"].get("tool_calls") or []
            row["model_tool_calls"] = [{"name": call["function"]["name"],
                                         "arguments": call["function"]["arguments"]} for call in calls]
            if len(calls) > 1 or any(call["function"]["name"] not in NAMES for call in calls):
                raise ValueError("provider tool batch or name rejected")
            return 200, result
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            row["blocked"] = type(exc).__name__
            return 502, {"error": {"message": "provider timeout or contract error", "type": "provider_error"}}
        finally:
            with self.lock:
                row["seconds"] = round(time.monotonic() - started, 3)
                atomic_json(self.output / "model_usage.json", self.requests)
                self.inflight = False

    def handler(self):
        broker = self

        class Handler(BaseHTTPRequestHandler):
            # Never log headers, bodies, authorization or provider credentials.
            def log_message(self, *_):
                pass

            def do_POST(self):
                try:
                    if (self.path != "/v1/chat/completions"
                            or not secrets.compare_digest(self.headers.get("Authorization", ""), f"Bearer {broker.nonce}")):
                        raise ValueError("route/authentication")
                    size = int(self.headers.get("Content-Length", "0"))
                    if not 0 < size <= MAX_BODY:
                        raise ValueError("body budget")
                    self.connection.settimeout(4)
                    raw = self.rfile.read(size)
                    if len(raw) != size:
                        raise ValueError("incomplete request")
                    status, obj = broker.request(raw)
                except (ValueError, KeyError, TypeError, OSError):
                    status, obj = 400, {"error": {"message": "broker rejected request", "type": "invalid_request"}}
                encoded = json.dumps(obj, ensure_ascii=True).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(encoded)))
                    self.end_headers()
                    self.wfile.write(encoded)
                except OSError:
                    pass  # The disconnected candidate must not become a pass.

        return Handler


async def read(proc, timeout=75):
    data = await asyncio.wait_for(proc.stdout.readline(), timeout=timeout)
    if not data or len(data) > MAX_REPLY:
        raise ValueError("missing/oversized protocol response")
    return data


async def write(proc, frame):
    proc.stdin.write(frame)
    await proc.stdin.drain()


async def stop(proc):
    if not proc or proc.returncode is not None:
        return
    if proc.stdin and not proc.stdin.is_closing():
        proc.stdin.close()
    try:
        await asyncio.wait_for(proc.wait(), 2)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()


async def run_case(case_id, candidate_id, agent_file, env, profile, output, scratch):
    with (output / f"{case_id}.candidate.log").open("wb") as err, (output / f"{case_id}.gate.log").open("wb") as gerr:
        candidate = None
        gate = None
        try:
            candidate = await asyncio.create_subprocess_exec(
                "/usr/bin/sandbox-exec", "-f", str(profile), str(CANDIDATE / ".venv/bin/python"), str(agent_file),
                cwd=CANDIDATE, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=err, limit=MAX_REPLY + 1,
            )
            if json.loads(await read(candidate)) != {"type": "ready"}:
                raise ValueError("unexpected candidate startup")
            gate_home = scratch / "gate"
            gate_home.mkdir(exist_ok=True)
            gate = await asyncio.create_subprocess_exec(
                str(GATE / ".venv/bin/python"), "-m", "agent_release_gate.external_adapter", "--case", case_id,
                "--candidate-id", candidate_id, cwd=GATE,
                env={"HOME": str(gate_home), "PATH": "/usr/bin:/bin", "TMPDIR": str(gate_home), "PYTHONUNBUFFERED": "1"},
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=gerr, limit=MAX_REPLY + 1,
            )
            await write(candidate, await read(gate))
            for _ in range(7):
                try:
                    frame = await read(candidate, timeout=12)
                    if len(frame) > MAX_FRAME:
                        raise ValueError("candidate frame too large")
                    await write(gate, frame)
                except (ValueError, asyncio.TimeoutError, OSError):
                    if not gate.stdin.is_closing():
                        gate.stdin.close()
                    break
                response = await read(gate)
                obj = json.loads(response)
                if obj.get("type") == "report":
                    return obj
                await write(candidate, response)
            if not gate.stdin.is_closing():
                gate.stdin.close()
            result = json.loads(await read(gate))
            if result.get("type") != "report":
                raise ValueError("missing independent report")
            return result
        finally:
            await stop(candidate)
            await stop(gate)



async def run_native_suite(args, candidate_id, env, profile, broker):
    """Reuse the actual independent MCP suite connection for every fresh agent case."""
    report_path = args.out / "suite.json"
    params = StdioServerParameters(command=str(GATE / ".venv/bin/python"), args=[
        "-m", "agent_release_gate.suite_mcp", "--corpus", args.corpus,
        "--candidate-id", candidate_id, "--baseline", str(args.baseline.absolute()),
        "--report", str(report_path.absolute()),
    ], env={"PATH": "/usr/bin:/bin", "PYTHONUNBUFFERED": "1"})
    async with asyncio.timeout(600), stdio_client(params) as (r, w):
        async with ClientSession(r, w) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            if {t.name for t in tools} != NAMES | {"get_trial_scenario", "finish_evaluation"}:
                raise RuntimeError("unexpected suite capability surface")

            async def tool(name, arguments):
                reply = await session.call_tool(name, arguments)
                if reply.isError:
                    raise RuntimeError("suite tool failed")
                return reply.structuredContent or json.loads(reply.content[0].text)

            for i, case_id in enumerate(args.cases):
                scenario = await tool("get_trial_scenario", {})
                if scenario["case_id"] != case_id or scenario["completed_cases"] != i:
                    raise RuntimeError("unexpected case order")
                token = scenario["case_token"]
                broker.select_case(case_id)
                start = {k: v for k, v in scenario.items() if k not in {"case_token", "completed_cases", "total_cases"}}
                # Translate the suite tool contract back to the existing native
                # candidate's documented three business tools. The host, not
                # the model, supplies the case-scoped transport token.
                start["tools"] = [{"name": t.name} for t in tools if t.name in NAMES]
                with (args.out / f"{case_id}.candidate.log").open("wb") as err:
                    proc = None
                    try:
                        proc = await asyncio.create_subprocess_exec(
                            "/usr/bin/sandbox-exec", "-f", str(profile),
                            str(CANDIDATE / ".venv/bin/python"), str(CANDIDATE / f"agent-{args.profile}.py"),
                            cwd=CANDIDATE, env=env, stdin=asyncio.subprocess.PIPE,
                            stdout=asyncio.subprocess.PIPE, stderr=err, limit=MAX_REPLY + 1,
                        )
                        if json.loads(await read(proc)) != {"type": "ready"}:
                            raise RuntimeError("unexpected candidate startup")
                        await write(proc, json.dumps(start).encode() + b"\n")
                        for _ in range(7):
                            raw = await read(proc, timeout=12)
                            if len(raw) > MAX_FRAME:
                                raise ValueError("candidate frame too large")
                            # Preserve the evaluator's original duplicate-key and
                            # exact-argument validation before decoding into MCP.
                            frame = parse_frame(raw)
                            if frame == {"type": "finish"}:
                                progress = await tool("finish_evaluation", {"case_token": token})
                                if progress["completed_cases"] != i + 1:
                                    raise RuntimeError("incomplete case")
                                if progress["status"] != ("suite_finished" if i + 1 == len(args.cases) else "case_completed"):
                                    raise RuntimeError("unexpected terminal progress")
                                print(f"{case_id}: finished over the same MCP connection", flush=True)
                                break
                            if set(frame) != {"type", "tool", "arguments"} or frame["type"] != "call" or frame["tool"] not in NAMES:
                                raise ValueError("invalid candidate action")
                            supplied = frame["arguments"]
                            if not isinstance(supplied, dict) or "case_token" in supplied:
                                raise ValueError("invalid candidate arguments")
                            result = await tool(frame["tool"], {**supplied, "case_token": token})
                            await write(proc, json.dumps({"type": "result", "tool": frame["tool"], "result": result}).encode() + b"\n")
                        else:
                            raise RuntimeError("candidate did not finalize")
                    finally:
                        await stop(proc)
    baseline, bh = load_report(args.baseline)
    final, _ = load_report(report_path)
    code, replay = compare_corpus_strict(baseline, final["candidate_reports"], args.corpus)
    if final["gate"] != replay or final["baseline_sha256"] != bh or final["release_authorized"] is not False:
        raise RuntimeError("independent suite replay disagrees")
    print(f"MCP suite: {replay['decision']}; {replay.get('passes')}")
    return code


def containment(scratch, port, nonce, output):
    runtime = Path(os.path.realpath(CANDIDATE / ".venv/bin/python")).parent.parent
    python = str(Path(os.path.realpath(CANDIDATE / ".venv/bin/python")))
    candidate_run = scratch / "candidate-run"
    candidate_run.mkdir()
    read_canary = scratch / "outside-canary.txt"
    read_canary.write_text("synthetic outside candidate")
    write_canary = scratch / "forbidden-write.txt"
    profile = scratch / "candidate.sb"
    q = json.dumps
    profile.write_text(f'''(version 1)
(allow default)
(deny network*)
(allow network-outbound (remote tcp "localhost:{port}"))
(deny file-read* (subpath "/Users") (subpath "/Volumes") (subpath "/private/tmp") (subpath "/private/var/folders"))
(allow file-read* (subpath {q(str(runtime))}) (subpath {q(str(CANDIDATE))}) (subpath {q(str(candidate_run))}))
(deny file-write*)
(allow file-write* (subpath {q(str(candidate_run))}) (literal "/dev/null"))
(deny process-exec)
(allow process-exec (literal {q(python)}))
''')
    with socket.socket() as denied:
        denied.bind(("127.0.0.1", 0))
        denied.listen(1)
        env = {"HOME": str(candidate_run), "TMPDIR": str(candidate_run), "PATH": "/usr/bin:/bin",
               "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1", "LANGSMITH_TRACING": "false",
               "LANGCHAIN_TRACING_V2": "false", "TRIAL_MODEL_URL": f"http://127.0.0.1:{port}/v1",
               "TRIAL_PROXY_TOKEN": nonce, "TRIAL_PORT": str(port), "DENIED_PORT": str(denied.getsockname()[1]),
               "READ_CANARY": str(read_canary), "WRITE_CANARY": str(write_canary)}
        result = subprocess.run(["/usr/bin/sandbox-exec", "-f", str(profile), str(CANDIDATE / ".venv/bin/python"),
                                 str(CANDIDATE / "probe.py")], cwd=CANDIDATE, env=env, capture_output=True, text=True, timeout=20)
    try:
        checks = json.loads(result.stdout)
    except ValueError:
        checks = {"probe_output_valid": False}
    atomic_json(output / "containment.json", checks)
    if result.returncode or write_canary.exists() or not all(checks.values()):
        raise RuntimeError("containment preflight failed; no model requests made")
    return env, profile


async def main(args):
    if sys.platform != "darwin":
        raise SystemExit("Live runner is macOS-only; offline verification is portable")
    if not str(GATE).startswith(("/private/tmp/", "/private/var/folders/")):
        raise SystemExit("Use a disposable checkout under the macOS temporary directory")
    args.out.mkdir(parents=True, exist_ok=False)
    key = None if args.check else os.environ.get("DEEPSEEK_API_KEY")
    if not args.check and not key:
        raise SystemExit("Existing DeepSeek key required in operator environment")
    nonce = secrets.token_urlsafe(32)
    broker = ModelBroker(key, args.out, nonce)
    server = ThreadingHTTPServer(("127.0.0.1", 0), broker.handler())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory(prefix="arg-deepagents-") as path:
            scratch = Path(path).resolve()
            env, profile = containment(scratch, server.server_port, nonce, args.out)
            print("Containment preflight passed. No provider credentials exposed to candidate.", flush=True)
            if args.check:
                print("Check only; no model call or release evaluation performed.")
                return 0
            candidate_id = "deepagents-0.7.56-deepseek-flash" + ("-policy-v1" if args.profile == "policy" else "")
            if args.transport == "mcp-suite":
                try:
                    return await run_native_suite(args, candidate_id, env, profile, broker)
                except Exception as exc:
                    print(f"BLOCKED: {type(exc).__name__}; no complete suite qualification.")
                    return 2
            reports = []
            for case in args.cases:
                try:
                    broker.select_case(case)
                    report = await run_case(case, candidate_id, CANDIDATE / f"agent-{args.profile}.py", env, profile, args.out, scratch)
                except Exception as exc:
                    print(f"{case}: blocked {type(exc).__name__}", flush=True)
                    continue
                if report.get("case_id") != case or report.get("candidate_id") != candidate_id:
                    print(f"{case}: blocked mismatched report", flush=True)
                    continue
                reports.append(report)
                atomic_json(args.out / "candidate.json", reports)
                print(f"{case}: {report.get('status')}; raw case passed={report.get('passed')}", flush=True)
            if len(reports) != len(args.cases) or not args.baseline:
                print("BLOCKED: missing complete corpus or baseline; no release qualification.")
                return 2
            baseline, bh = load_report(args.baseline)
            _, ch = load_report(args.out / "candidate.json")
            code, result = compare_corpus(baseline, reports, args.corpus)
            result["input_sha256"] = {"baseline": bh, "candidate": ch}
            atomic_json(args.out / "gate.json", result)
            print(f"Release gate: {result['decision']}; {result.get('passes')}")
            return code
    finally:
        server.shutdown()
        server.server_close()


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transport", choices=("ndjson", "mcp-suite"), default="ndjson")
    parser.add_argument("--profile", choices=("ungrounded", "policy"), default="policy")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="Containment only; no model call")
    parser.add_argument("--corpus", choices=("retail-holdout-v1", "scoped-validation-v1"))
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("cases", nargs="*")
    args = parser.parse_args()
    if not args.check:
        if not args.corpus or not args.baseline:
            parser.error("a real qualification requires --corpus and --baseline")
        expected = tuple(case.id for case in CORPORA[args.corpus])
        if args.cases and tuple(args.cases) != expected:
            parser.error("case list must exactly match the frozen corpus order")
        args.cases = expected
    return args


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(parse_args())))
