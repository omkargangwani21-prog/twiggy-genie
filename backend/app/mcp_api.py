import json
import logging
import os
from contextvars import ContextVar
from dataclasses import dataclass
from types import MappingProxyType

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from backend.app import contract as c
from backend.app.identity import resolve_mcp_user


logger = logging.getLogger(__name__)
mcp_owner: ContextVar[str] = ContextVar("mcp_owner")


@dataclass(frozen=True)
class Tool:
    arguments: type[c.StrictModel]
    result: type[c.StrictModel]
    method: str
    description: str
    read_only: bool = False
    idempotent: bool = False


TOOLS = MappingProxyType({
    "search_restaurants": Tool(c.Search, c.RestaurantPage, "search_restaurants",
                               "Find open restaurants with a dish fitting the current profile and supplied filters.", True),
    "get_menu": Tool(c.Menu, c.MenuPage, "get_menu",
                     "Read original dish IDs, prices, listed allergens, eligibility and estimated delivery.", True),
    "find_dishes": Tool(c.FindDishes, c.Recommendations, "find_dishes",
                        "Find eligible dishes for the requested portions. Use restaurant_id for one open venue, exclude_restaurant_id to search elsewhere, meal for a soft ranking preference and exclude_name to omit a dish family.", True),
    "add_to_cart": Tool(c.Add, c.Cart, "add_to_cart",
                        "Add eligible portions. Reuse the same request_id and arguments when retrying an uncertain write."),
    "view_cart": Tool(c.Empty, c.Cart, "view_cart", "Read your current cart, exact total and version.", True),
    "set_cart_quantity": Tool(c.SetQuantity, c.Cart, "edit_cart",
                              "Set an absolute quantity using the current cart version."),
    "remove_from_cart": Tool(c.Remove, c.Cart, "edit_cart", "Remove a line from the current cart version."),
    "replace_cart_item": Tool(c.Replace, c.Cart, "edit_cart", "Replace a line atomically, preserving its quantity."),
    "preview_order": Tool(c.Versioned, c.Preview, "preview_order",
                          "Quote the current order. Show the items and total and ask for explicit approval."),
    "place_order": Tool(c.Place, c.Receipt, "place_order",
                        "Place a simulated order only after explicit approval of this exact preview. Above ₹2,000, "
                        "show the returned total and ask for a distinct second approval before passing both IDs.",
                        idempotent=True),
    "track_order": Tool(c.Track, c.Tracking, "track_order", "Read your order's persisted simulation timeline.", True),
    "cancel_order": Tool(c.Cancel, c.Cancellation, "cancel_order",
                         "Cancel your order before preparation. Replays return the original cancellation.", idempotent=True),
})


def _result(payload):
    structured = payload.model_dump(mode="json")
    return types.CallToolResult(
        structuredContent=structured, content=[types.TextContent(type="text", text=json.dumps(structured, ensure_ascii=False))],
        isError=isinstance(payload, c.Failure),
    )


def _failure(code, message, recovery):
    return _result(c.Failure(error=c.ErrorDetail(code=code, message=message, recovery=recovery)))


def _config_values(name, default):
    return [value.strip() for value in os.getenv(name, default).split(",") if value.strip()]


def make_mcp_service(commerce):
    listed = [
        types.Tool(
            name=name, description=tool.description, inputSchema=tool.arguments.model_json_schema(),
            outputSchema={"type": "object", **TypeAdapter(c.Success[tool.result] | c.Failure).json_schema()},
            annotations=types.ToolAnnotations(
                readOnlyHint=tool.read_only, destructiveHint=name in {
                    "cancel_order", "place_order", "remove_from_cart", "replace_cart_item", "set_cart_quantity",
                },
                idempotentHint=tool.read_only or tool.idempotent, openWorldHint=False,
            ),
        )
        for name, tool in TOOLS.items()
    ]

    async def list_tools(_context, _params):
        return types.ListToolsResult(tools=listed)

    async def call_tool(_context, params):
        tool = TOOLS.get(params.name)
        if tool is None:
            return _failure("TOOL_NOT_FOUND", "Tool not found.", "List the available tools.")
        try:
            arguments = tool.arguments.model_validate_json(json.dumps(params.arguments or {}), strict=True)
        except ValidationError:
            return _failure("INVALID_INPUT", "Tool arguments did not match the input schema.", "Review tools/list and try again.")
        try:
            outcome = await run_in_threadpool(getattr(commerce, tool.method), mcp_owner.get(), arguments)
            return _result(outcome if isinstance(outcome, c.Failure) else c.Success[tool.result](data=outcome))
        except c.CommerceError as error:
            return _result(error.result)
        except Exception as error:
            logger.error("MCP %s failed (%s)", params.name, type(error).__name__)
            return _failure("COMMERCE_UNAVAILABLE", "The operation could not be confirmed.",
                            "Read the current cart or order before retrying. Reuse an existing operation ID when available.")

    server = Server("Twiggy Genie", version="0.1.0", on_list_tools=list_tools, on_call_tool=call_tool)
    allowed_origins = _config_values("TWIGGY_ALLOWED_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000")
    transport = server.streamable_http_app(
        stateless_http=True, json_response=True, max_request_body_size=64 * 1024,
        transport_security=TransportSecuritySettings(
            allowed_hosts=_config_values("TWIGGY_ALLOWED_HOSTS", "localhost:*,127.0.0.1:*,[::1]:*"),
            allowed_origins=allowed_origins,
        ),
    )

    async def authenticated_transport(scope, receive, send):
        if scope["type"] != "http" or scope["path"] != "/mcp":
            await transport(scope, receive, send)
            return
        headers = Headers(scope=scope)
        origins = headers.getlist("origin")
        if origins and (len(origins) != 1 or origins[0] not in allowed_origins):
            await JSONResponse({"detail": "Origin not allowed."}, status_code=403)(scope, receive, send)
            return
        auth = headers.getlist("authorization")
        scheme, _, raw = auth[0].partition(" ") if len(auth) == 1 else ("", "", "")
        if scheme.lower() != "bearer" or not 1 <= len(raw) <= 128 or not raw.isascii():
            user_id = None
        else:
            try:
                user_id = await run_in_threadpool(resolve_mcp_user, commerce.engine, raw, commerce.now())
            except SQLAlchemyError:
                await JSONResponse({"detail": "Identity store unavailable."}, status_code=503)(scope, receive, send)
                return
        if user_id is None:
            await JSONResponse({"detail": "A valid MCP bearer is required."}, status_code=401,
                               headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})(scope, receive, send)
            return
        # This endpoint serves request-scoped JSON. It has no standalone event stream or session to delete.
        if scope["method"] in {"GET", "DELETE"}:
            await JSONResponse({"detail": "Send MCP requests using POST."}, status_code=405,
                               headers={"Allow": "POST", "Cache-Control": "no-store"})(scope, receive, send)
            return
        context = mcp_owner.set(user_id)

        async def no_cache_send(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), (b"cache-control", b"no-store")]
            await send(message)

        try:
            await transport(scope, receive, no_cache_send)
        finally:
            mcp_owner.reset(context)

    return server, authenticated_transport
