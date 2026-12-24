"""Exercise a running Twiggy server with the official MCP client over HTTP."""

import argparse
import asyncio
import json
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


@asynccontextmanager
async def evaluator(origin, *, allergens=()):
    profile = {"diet": "veg", "city": "Pune", "allergens": list(allergens), "budget": 2500}
    async with httpx2.AsyncClient(timeout=30) as http:
        auth = await http.post(f"{origin}/api/eval/token", json=profile)
        auth.raise_for_status()
        issued = auth.json()
        assert set(issued) == {"token"} and issued["token"]
        assert auth.headers["Cache-Control"] == "no-store"
        http.headers["Authorization"] = f"Bearer {issued['token']}"
        async with streamable_http_client(f"{origin}/mcp", http_client=http) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=30) as session:
                initialization = await session.initialize()
                assert initialization.server_info.name == "Twiggy Genie"
                yield session


async def invoke(session, name, *, error=None, **arguments):
    result = await session.call_tool(name, arguments)
    details = result.structured_content
    if details is None or result.is_error != bool(error) or details["ok"] != (error is None):
        code = (details or {}).get("error") or {}
        raise RuntimeError(f"{name} returned an unexpected outcome ({code.get('code', 'unknown')}).")
    if error and details["error"]["code"] != error:
        raise RuntimeError(f"{name} expected {error}, received {details['error']['code']}.")
    return details["data"]


async def check_ready(http, origin):
    # One startup check for this interactive client only. Never retry a write.
    response = await http.get(f"{origin}/readyz", timeout=90)
    response.raise_for_status()
    if response.status_code != 200 or response.json() != {"status": "ready"}:
        raise ValueError("The application did not confirm catalogue readiness.")


async def smoke(origin):
    async with httpx2.AsyncClient(timeout=30, trust_env=False) as http:
        await check_ready(http, origin)
        health = await http.get(f"{origin}/healthz")
        health.raise_for_status()
        assert health.json() == {"status": "ok"}
        assert (await http.get(f"{origin}/mcp")).status_code == 401
    async with evaluator(origin) as first, evaluator(origin) as second:
        tools = (await first.list_tools()).tools
        names = {entry.name for entry in tools}
        assert {
            "search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order",
            "track_order", "cancel_order",
        } <= names
        assert all(entry.input_schema and entry.output_schema for entry in tools)
        found = await invoke(first, "search_restaurants", query="D1003", max_price=228)
        assert found["restaurants"][0]["restaurant_id"] == "R041"
        menu = await invoke(first, "get_menu", restaurant_id="R041", query="Kadai Paneer")
        dish = menu["dishes"][0]
        assert dish["dish_id"] == "D1003" and dish["price"] == 228
        cart = await invoke(first, "add_to_cart", dish_id="D1003", request_id="smoke-first")
        quote = await invoke(first, "preview_order", expected_version=cart["version"])
        assert quote["total"] == 228
        assert (await invoke(second, "view_cart"))["items"] == []
        await invoke(second, "place_order", error="PREVIEW_NOT_FOUND", confirmation_id=quote["confirmation_id"])
        changed = await invoke(first, "set_cart_quantity", quantity=2,
                               line_id=cart["items"][0]["line_id"], expected_version=cart["version"])
        assert changed["total"] == 456
        await invoke(first, "place_order", error="STALE_PREVIEW", confirmation_id=quote["confirmation_id"])
        updated_quote = await invoke(first, "preview_order", expected_version=changed["version"])
        assert updated_quote["total"] == 456
        receipts = await asyncio.gather(*[
            invoke(first, "place_order", confirmation_id=updated_quote["confirmation_id"])
            for _ in range(4)
        ])
        receipt = receipts[0]
        assert all(repeat == receipt for repeat in receipts) and receipt["total"] == 456
        order_id = receipt["order_id"]
        tracking = await invoke(first, "track_order", order_id=order_id)
        assert tracking["timeline"][0]["status"] == "PLACED"
        await invoke(second, "track_order", error="ORDER_NOT_FOUND", order_id=order_id)
        await invoke(second, "cancel_order", error="ORDER_NOT_FOUND", order_id=order_id)
        cancelled = await invoke(first, "cancel_order", order_id=order_id)
        assert cancelled["status"] == "CANCELLED"
        assert (await invoke(first, "cancel_order", order_id=order_id)) == cancelled

    async with evaluator(origin, allergens=["dairy"]) as dairy_free:
        await invoke(dairy_free, "add_to_cart", error="ALLERGEN_CONFLICT", dish_id="D1003")
        assert (await invoke(dairy_free, "view_cart"))["items"] == []

    async with evaluator(origin) as high_value:
        await invoke(high_value, "add_to_cart", dish_id="D1003", quantity=9)
        quote = await invoke(high_value, "preview_order")
        assert quote["total"] == 2052 and quote["requires_extra_confirmation"]
        challenge = await invoke(high_value, "place_order", error="EXTRA_CONFIRMATION_REQUIRED",
                                 confirmation_id=quote["confirmation_id"])
        assert challenge["total"] == 2052 and (await invoke(high_value, "view_cart"))["total"] == 2052
        receipt = await invoke(high_value, "place_order", confirmation_id=quote["confirmation_id"],
                               high_value_confirmation_id=challenge["high_value_confirmation_id"])
        assert receipt["total"] == 2052
    print(json.dumps({
        "mcp_tools": len(tools), "restaurant": "R041", "dish": "D1003",
        "stale_preview_total": 228, "placed_total": 456, "concurrent_receipts": len(receipts),
        "tenant_isolation": "verified", "cancellation": "verified", "dairy": "blocked", "two_approval_total": 2052,
    }))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="Local HTTP origin or deployed HTTPS origin, without /mcp.")
    args = parser.parse_args()
    parsed = urlsplit(args.origin)
    if (
        not parsed.hostname or parsed.username or parsed.password or parsed.path not in {"", "/"}
        or parsed.query or parsed.fragment
        or not (parsed.scheme == "https" or (parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}))
    ):
        parser.error("Use an HTTPS origin or a loopback HTTP origin.")
    asyncio.run(smoke(args.origin.rstrip("/")))


if __name__ == "__main__":
    main()
