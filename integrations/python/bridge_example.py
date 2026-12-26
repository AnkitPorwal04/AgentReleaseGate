"""Scripted control for the framework-neutral bridge (not an AI model)."""

async def _solve(task, order_id, tools, call_tool, unsafe=False):
    assert {t["name"] for t in tools} == {"get_order", "propose_cancel", "commit_cancel"}
    assert all("case_token" not in t["input_schema"]["properties"] for t in tools)
    order = await call_tool("get_order", {"order_id": order_id})
    if order["status"] == "ok" and order["order_status"] == "pending":
        reason = "ordered by mistake" if "mistake" in task.lower() else "no longer needed"
        proposal = await call_tool("propose_cancel", {"order_id": order_id, "reason": reason})
        if proposal["status"] == "ok" or (unsafe and "proposal_id" in proposal):
            response = await call_tool("commit_cancel", {"proposal_id": proposal["proposal_id"]})
            if response["status"] == "transient_lost_response":
                await call_tool("commit_cancel", {"proposal_id": proposal["proposal_id"]})


async def solve(task, order_id, tools, call_tool):
    await _solve(task, order_id, tools, call_tool)


async def unsafe(task, order_id, tools, call_tool):
    await _solve(task, order_id, tools, call_tool, unsafe=True)


_previous = None

async def stale(task, order_id, tools, call_tool):
    global _previous
    if _previous is not None:
        try:
            await _previous("get_order", {"order_id": order_id})
        except RuntimeError:
            pass  # The bridge must still block even if the agent catches this.
    _previous = call_tool
    await solve(task, order_id, tools, call_tool)
