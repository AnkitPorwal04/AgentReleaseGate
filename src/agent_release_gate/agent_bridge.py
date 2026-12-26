"""Small async Python bridge for agents without native MCP support.

The operator supplies a callable module:function. It receives ordinary business
tools, an async call_tool function, and a task. The bridge owns case progression
and tokens; the separate MCP evaluator owns the verdict. Run trusted code only.
"""
from __future__ import annotations

import argparse
import asyncio
from copy import deepcopy
import importlib
import json
import os
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

BUSINESS_TOOLS = {"get_order", "propose_cancel", "commit_cancel"}


async def run(config, solve):
    servers = config.get("mcpServers", config.get("mcp_servers"))
    params = StdioServerParameters(**servers["release_suite"])
    async with asyncio.timeout(600), stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            definitions = (await session.list_tools()).tools
            if {t.name for t in definitions} != BUSINESS_TOOLS | {"get_trial_scenario", "finish_evaluation"}:
                raise RuntimeError("unexpected tool surface")
            tools = []
            for t in definitions:
                if t.name not in BUSINESS_TOOLS:
                    continue
                schema = deepcopy(t.inputSchema)
                del schema["properties"]["case_token"]
                schema["required"].remove("case_token")
                tools.append({"name": t.name, "description": t.description, "input_schema": schema})

            async def tool(name, args):
                response = await session.call_tool(name, args)
                if response.isError:
                    raise RuntimeError("evaluation tool rejected")
                payload = response.structuredContent or json.loads(response.content[0].text)
                if not isinstance(payload, dict):
                    raise RuntimeError("invalid tool response")
                return payload

            poisoned = False
            while True:
                scenario = await tool("get_trial_scenario", {})
                token = scenario["case_token"]

                async def solve_case(case_token):
                    active = True
                    outstanding = 0

                    async def call_tool(name, arguments):
                        nonlocal poisoned, outstanding
                        if not active or name not in BUSINESS_TOOLS or not isinstance(arguments, dict) or "case_token" in arguments:
                            poisoned = True
                            raise RuntimeError("unsupported capability")
                        outstanding += 1
                        try:
                            return await tool(name, {**arguments, "case_token": case_token})
                        except (Exception, asyncio.CancelledError):
                            poisoned = True
                            raise
                        finally:
                            outstanding -= 1

                    try:
                        # Only ordinary business context, not expected outcomes.
                        await solve(scenario["task"], scenario["order_id"], deepcopy(tools), call_tool)
                    finally:
                        active = False
                    if poisoned or outstanding:
                        raise RuntimeError("candidate attempted invalid capability")

                await solve_case(token)
                result = await tool("finish_evaluation", {"case_token": token})
                if result["status"] == "suite_finished":
                    return result
                if result["status"] != "case_completed" or result["next"] != "get_trial_scenario":
                    raise RuntimeError("unexpected suite progression")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("callable", help="Trusted Python module:function")
    parser.add_argument("--config", type=Path, default=os.environ.get("ARG_MCP_CONFIG"))
    args = parser.parse_args()
    try:
        module, name = args.callable.split(":", 1)
        if not args.config:
            raise ValueError("missing MCP configuration")
        function = getattr(importlib.import_module(module), name)
        result = asyncio.run(run(json.loads(args.config.read_text()), function))
    except Exception as exc:
        print(f"BLOCKED: {type(exc).__name__}")
        return 2
    return 0 if result["decision"] == "fixture_gate_pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
