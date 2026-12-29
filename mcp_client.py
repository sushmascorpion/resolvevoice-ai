from contextvars import ContextVar
from contextlib import asynccontextmanager
from pathlib import Path
import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


tool_observer = ContextVar("tool_observer", default=None)

server_params = StdioServerParameters(
    command=sys.executable,
    args=[str(Path(__file__).with_name("mcp_server.py"))]
)


@asynccontextmanager
async def tool_session():
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield session


async def execute_tool(
    session: ClientSession,
    tool_name: str,
    arguments: dict
):
    observer = tool_observer.get()
    try:
        result = await _request_tool(session, tool_name, arguments)
    except Exception:
        if observer:
            observer("tool_error", (tool_name, None))
        raise
    if observer:
        observer("tool", (tool_name, result))
    return result


async def _request_tool(session, tool_name, arguments):
    response = await session.call_tool(
        tool_name,
        arguments=arguments
    )

    if response.is_error:
        raise RuntimeError(f"Tool execution failed: {tool_name}")

    if (
        response.structured_content is None
        or "result" not in response.structured_content
    ):
        raise RuntimeError("Unexpected tool response")

    return response.structured_content["result"]


async def main():
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            print("MCP connection initialized")

            result = await session.list_tools()

            for tool in result.tools:
                print(tool.name)
                print(tool.description)
                print(tool.input_schema)
                print("--------------------")

            outage = await execute_tool(
                session,
                "check_vpn_outage",
                {}
            )

            access = await execute_tool(
                session,
                "check_vpn_access",
                {"employee_id": "EMP001"}
            )

            diagnostics = await execute_tool(
                session,
                "get_vpn_client_status",
                {"employee_id": "EMP001"}
            )

            steps = await execute_tool(
                session,
                "get_troubleshooting_steps",
                {"issue_type": "DNS_FAILURE"}
            )

            print("VPN service status:", outage)
            print("VPN access:", access)
            print("VPN diagnostics:", diagnostics)
            print("Troubleshooting steps:", steps)


if __name__ == "__main__":
    asyncio.run(main())