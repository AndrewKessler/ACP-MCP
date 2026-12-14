
import asyncio
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def main():
    url = "http://127.0.0.1:8765/mcp"

    print("Connecting to ACP MCP server...")

    async with streamable_http_client(url) as (read, write):
        async with ClientSession(read, write) as session:

            await session.initialize()

            print("\nMCP CONNECTION: SUCCESS")

            tools = await session.list_tools()

            print("\nAVAILABLE TOOLS:")
            for tool in tools.tools:
                print(f"- {tool.name}: {tool.description}")

            print("\nCALLING acp_health...")
            health = await session.call_tool(
                "acp_health", {}
            )
            for item in health.content:
                if hasattr(item, "text"):
                    print(item.text)

            print("\nCALLING acp_board_list...")
            board = await session.call_tool(
                "acp_board_list",
                {"limit": 20}
            )

            for item in board.content:
                if hasattr(item, "text"):
                    print(item.text)

            if board.is_error:
                print("BOARD TOOL RETURNED AN ERROR")


if __name__ == "__main__":
    asyncio.run(main())
