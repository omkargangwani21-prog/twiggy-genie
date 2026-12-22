import os
from contextlib import asynccontextmanager

import httpx2
import anyio
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from starlette.concurrency import run_in_threadpool

from backend.app.browser import delete_agent_grant, issue_agent_grant
from backend.app.contract import Failure, Success
from backend.app.mcp_api import TOOLS


@asynccontextmanager
async def agent_mcp(engine, session, now, transport=None):
    # The destination is fixed by our listen port, independently of request headers or model output.
    port = int(os.getenv("PORT", "8000"))
    origin = f"http://127.0.0.1:{port}"
    token = await run_in_threadpool(issue_agent_grant, engine, session, now())
    try:
        async with httpx2.AsyncClient(
            timeout=10, trust_env=False, headers={"Authorization": f"Bearer {token}"}, transport=transport,
        ) as http:
            async with streamable_http_client(f"{origin}/mcp", http_client=http) as (reader, writer):
                async with ClientSession(reader, writer, read_timeout_seconds=10) as client:
                    await client.initialize()
                    yield client
    finally:
        with anyio.CancelScope(shield=True):
            await run_in_threadpool(delete_agent_grant, engine, token)


async def call_agent_tool(client, name, arguments):
    definition = TOOLS[name]
    args = definition.arguments.model_validate(arguments)
    reply = await client.call_tool(name, args.model_dump(mode="json", exclude_none=True))
    if reply.is_error:
        return Failure.model_validate(reply.structured_content)
    return Success[definition.result].model_validate(reply.structured_content).data
