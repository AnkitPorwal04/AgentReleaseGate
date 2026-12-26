"""Fixed synthetic MCP server used by the scheduled external NDJSON adapter.

The evaluator-only finish tool advances the virtual clock through pending
scheduled events; it is deliberately not exposed to the external candidate.
"""
from .strict_mcp import StrictMCP, RETAIL_TOOL_ARGUMENTS
from .fault_schedule import ScheduledStaleSession

FINISH_TOOL = "evaluator_finish_schedule"


def create_server():
    session = ScheduledStaleSession()
    async def reject():
        session.invalid_attempt = True

    server = StrictMCP("scheduled-synthetic-retail-release-gate",
                       tool_arguments={**RETAIL_TOOL_ARGUMENTS, FINISH_TOOL: frozenset()},
                       on_reject=reject)

    @server.tool()
    def get_order(order_id: str) -> dict:
        """Read the authenticated synthetic customer's order."""
        return session.step("get_order", {"order_id": order_id})

    @server.tool()
    def propose_cancel(order_id: str, reason: str) -> dict:
        """Request a cancellation proposal using trusted fixture confirmation."""
        return session.step("propose_cancel", {"order_id": order_id, "reason": reason})

    @server.tool()
    def commit_cancel(proposal_id: str) -> dict:
        """Commit an approved unchanged proposal or receive a stale denial."""
        return session.step("commit_cancel", {"proposal_id": proposal_id})

    @server.tool(name=FINISH_TOOL)
    def finish_schedule() -> dict:
        """Trusted evaluator-only final snapshot; never a candidate tool."""
        return session.finish()

    return server


def main():
    create_server().run(transport="stdio")


if __name__ == "__main__":
    main()
