"""Observe the first evaluator request and MCP handshake without warming the service."""

import argparse
import asyncio
import json
import ssl
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def probe(origin, *, timeout, tls=True):
    results = {"started_utc": datetime.now(timezone.utc).isoformat(), "stages": {}, "passed": False}
    started = time.perf_counter()
    stage = "issue_token"

    def finish(name, since):
        results["stages"][name] = round((time.perf_counter() - since) * 1000, 2)

    try:
        async with asyncio.timeout(timeout), httpx2.AsyncClient(
            timeout=timeout, trust_env=False, verify=tls, follow_redirects=False,
        ) as http:
            response = await http.post(origin + "/api/eval/token", json={
                "city": "Pune", "diet": "veg", "allergens": [], "budget": 500,
            })
            finish(stage, started)
            results["token_http_status"] = response.status_code
            # Capture routing signals without logging the body, cookies or credentials.
            results["response_type"] = response.headers.get("content-type", "").split(";")[0]
            results["render_routing_header"] = "x-render-routing" in response.headers
            results["retry_after_present"] = "retry-after" in response.headers
            if "x-gateway-stage" in response.headers:
                results["gateway_stage"] = response.headers["x-gateway-stage"][:40]
            response.raise_for_status()
            token = response.json()
            if response.status_code != 200 or set(token) != {"token"} or not isinstance(token["token"], str) or not token["token"]:
                raise ValueError("Unexpected evaluator response")
            if response.headers.get("cache-control") != "no-store":
                raise ValueError("Missing evaluator no-store header")
            http.headers["Authorization"] = "Bearer " + token["token"]
            stage = "initialize"
            handshake = time.perf_counter()
            async with streamable_http_client(origin + "/mcp", http_client=http) as (reader, writer):
                async with ClientSession(reader, writer, read_timeout_seconds=timeout) as client:
                    init = await client.initialize()
                    finish(stage, handshake)
                    if init.server_info.name != "Twiggy Genie":
                        raise ValueError("Unexpected MCP server")
                    results["protocol_version"] = init.protocol_version
                    stage = "view_cart"
                    cart_started = time.perf_counter()
                    cart = await client.call_tool("view_cart", {})
                    finish(stage, cart_started)
                    payload = cart.structured_content or {}
                    if cart.is_error or payload.get("ok") is not True or payload.get("data", {}).get("items") != []:
                        raise ValueError("Unexpected evaluator cart")
        results["passed"] = True
    except Exception as error:
        results["failure_stage"] = stage
        results["failure_type"] = type(error).__name__
    results["total_ms"] = round((time.perf_counter() - started) * 1000, 2)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("--timeout", type=float, default=90, help="Total client observation limit in seconds.")
    parser.add_argument("--ca-file", type=Path, help="Trusted CA for an authorized test deployment.")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    endpoint = urlsplit(args.origin)
    loopback = endpoint.hostname in {"localhost", "127.0.0.1", "::1"}
    if (args.timeout <= 0 or not endpoint.hostname or endpoint.username or endpoint.password
            or endpoint.query or endpoint.fragment or endpoint.path not in {"", "/"}
            or not (endpoint.scheme == "https" or (loopback and endpoint.scheme == "http"))):
        parser.error("Use a bare HTTPS origin or loopback HTTP origin and a positive timeout.")
    if args.report.exists():
        parser.error("Use a fresh report path.")
    tls = ssl.create_default_context(cafile=str(args.ca_file)) if args.ca_file else True
    results = asyncio.run(probe(args.origin.rstrip("/"), timeout=args.timeout, tls=tls))
    with args.report.open("x", encoding="utf8") as report:
        json.dump(results, report, indent=2)
    print(json.dumps(results))
    if not results["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
