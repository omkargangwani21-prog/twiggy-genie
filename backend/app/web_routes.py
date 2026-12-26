import json
import secrets
from uuid import uuid4
from typing import Annotated

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BeforeValidator, Field, model_validator
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from backend.app import browser, contract as c
from backend.app.commerce import order_timeline
from backend.app.catalog import load_customer, read_menu
from backend.app.db import carts, cart_requests, addresses, order_events, order_items, orders, profiles, restaurants as restaurant_table, tokens, transaction
from backend.app.identity import SCOPE, timestamp, digest
from backend.app.turns import enqueue, get_turn_events, TurnRequest
from backend.app.web_tables import group_lists, conversations, order_constraints, turns


router = APIRouter(prefix="/api")


def reading(request: Request):
    return browser.browser_session(request)


def writing(request: Request):
    return browser.browser_session(request, write=True)


ReadSession = Annotated[browser.BrowserSession, Depends(reading)]
WriteSession = Annotated[browser.BrowserSession, Depends(writing)]


def _client(request):
    return request.client.host if request.client else "unknown"


@router.post("/auth/signup", status_code=201)
def signup(args: browser.Signup, request: Request, response: Response):
    browser.browser_origin(request)
    service = request.app.state.commerce
    raw, csrf = browser.signup(service.engine, args, _client(request), request.cookies.get(browser.SESSION_COOKIE), service.now())
    browser.set_cookies(response, raw, csrf)
    return {"authenticated": True, "csrf_token": csrf}


@router.post("/auth/login")
def login(args: browser.Login, request: Request, response: Response):
    browser.browser_origin(request)
    service = request.app.state.commerce
    raw, csrf = browser.login(service.engine, args, _client(request), request.cookies.get(browser.SESSION_COOKIE), service.now())
    browser.set_cookies(response, raw, csrf)
    return {"authenticated": True, "csrf_token": csrf}


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, session: WriteSession):
    service = request.app.state.commerce
    browser.revoke_session(service.engine, session, service.now())
    for name in (browser.SESSION_COOKIE, browser.CSRF_COOKIE):
        response.delete_cookie(name, secure=True, httponly=name == browser.SESSION_COOKIE, samesite="strict")


@router.post("/auth/mcp-tokens", status_code=201)
def issue_token(request: Request, session: WriteSession):
    service = request.app.state.commerce
    browser.limit_browser_requests(service.engine, f"web-token:{session.owner}", service.now(), 8)
    return browser.issue_personal_token(service.engine, session.owner, service.now())


@router.get("/auth/mcp-tokens")
def list_tokens(request: Request, session: ReadSession):
    service = request.app.state.commerce
    with service.engine.connect() as connection:
        rows = connection.execute(select(tokens.c.digest, tokens.c.expires_at).where(
            tokens.c.user_id == session.owner, tokens.c.scope == SCOPE,
            tokens.c.revoked_at.is_(None), tokens.c.expires_at > service.now(),
        ).order_by(tokens.c.expires_at.desc())).mappings()
        return [{"token_id": row["digest"], "expires_at": timestamp(row["expires_at"])} for row in rows]


@router.delete("/auth/mcp-tokens/{token_id}", status_code=204)
def revoke_token(token_id: c.OpaqueId, request: Request, session: WriteSession):
    service = request.app.state.commerce
    browser.revoke_personal_token(service.engine, session.owner, token_id, service.now())


class ProfileEdit(c.StrictModel):
    expected_version: c.Version
    city: c.City | None = None
    diet: c.Diet | None = None
    allergens: Annotated[list[Annotated[c.Allergen, BeforeValidator(c.normalize_allergen)]], Field(max_length=12)] | None = None
    budget: c.Rupees | None = None
    latitude: Annotated[float, Field(ge=-90, le=90)] | None = None
    longitude: Annotated[float, Field(ge=-180, le=180)] | None = None
    reset_chat_constraints: bool = False

    @model_validator(mode="after")
    def complete_updates(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Supply latitude and longitude together.")
        for field in ("city", "diet", "allergens"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError("City, diet and allergens require explicit values.")
        return self


def _profile_json(connection, owner):
    effective, address = load_customer(connection, owner)
    saved = connection.execute(select(profiles).where(profiles.c.user_id == owner)).mappings().one()
    return {"version": saved["version"], "city": saved["city"], "diet": saved["diet"], "allergens": saved["allergens"],
            "budget": c.from_paise(saved["budget_paise"]), "constraints": effective["rules"].model_dump(mode="json"),
            "destination": {"label": address["label"], "latitude": address["lat"], "longitude": address["lng"]}}


@router.get("/me")
def get_profile(request: Request, session: ReadSession):
    with request.app.state.commerce.engine.connect() as connection:
        return _profile_json(connection, session.owner)


@router.patch("/me")
def patch_profile(args: ProfileEdit, request: Request, session: WriteSession):
    owner = session.owner
    service = request.app.state.commerce
    with transaction(service.engine, write=True) as connection:
        profile, address = load_customer(connection, owner, lock=True)
        if profile["version"] != args.expected_version:
            raise HTTPException(409, "The profile changed. Reload your preferences.")
        running = connection.scalar(select(turns.c.id).join(conversations).where(
            conversations.c.user_id == owner, turns.c.state == "running", turns.c.lease_until > service.now(),
        ))
        if running is not None:
            raise HTTPException(409, "Wait for the current turn before changing preferences.")
        changes = args.model_dump(exclude_unset=True, include={"city", "diet", "allergens", "budget"})
        if "budget" in changes:
            changes["budget_paise"] = c.to_paise(changes.pop("budget"))
        if "allergens" in changes:
            changes["allergens"] = sorted(set(changes["allergens"]))
        new_city = args.city or profile["city"]
        if args.latitude is not None or new_city != profile["city"]:
            destination = ({"lat": args.latitude, "lng": args.longitude, "label": f"{new_city} saved destination"}
                           if args.latitude is not None else browser.city_destination(connection, new_city))
            connection.execute(addresses.update().where(addresses.c.user_id == owner).values(
                **destination, version=address["version"] + 1,
            ))
        if args.reset_chat_constraints:
            connection.execute(order_constraints.delete().where(order_constraints.c.user_id == owner))
        connection.execute(profiles.update().where(profiles.c.user_id == owner).values(
            **changes, version=profile["version"] + 1,
        ))
        return _profile_json(connection, owner)


def _commerce(request, owner, method, args):
    result = getattr(request.app.state.commerce, method)(owner, args)
    if isinstance(result, c.Failure):
        return result.model_dump(mode="json")
    return result


@router.get("/restaurants")
def restaurants(request: Request, session: ReadSession, args: Annotated[c.Search, Depends()]):
    return _commerce(request, session.owner, "search_restaurants", args)


@router.get("/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: c.RestaurantId, request: Request, session: ReadSession, query: c.SearchText | None = None):
    return _commerce(request, session.owner, "get_menu", c.Menu(restaurant_id=restaurant_id, query=query))


@router.get("/cart")
def cart(request: Request, session: ReadSession):
    return _commerce(request, session.owner, "view_cart", c.Empty())


@router.post("/cart/items")
def add_item(args: c.Add, request: Request, session: WriteSession):
    return _commerce(request, session.owner, "add_to_cart", args)


class ItemEdit(c.StrictModel):
    expected_version: c.Version
    quantity: c.Quantity | None = None
    dish_id: c.DishId | None = None

    @model_validator(mode="after")
    def one_edit(self):
        if (self.quantity is None) == (self.dish_id is None):
            raise ValueError("Supply a quantity or replacement dish ID.")
        return self


@router.patch("/cart/items/{line_id}")
def edit_item(line_id: c.OpaqueId, args: ItemEdit, request: Request, session: WriteSession):
    if args.quantity is not None:
        action = c.SetQuantity(line_id=line_id, quantity=args.quantity, expected_version=args.expected_version)
    else:
        action = c.Replace(line_id=line_id, dish_id=args.dish_id, expected_version=args.expected_version)
    return _commerce(request, session.owner, "edit_cart", action)


@router.delete("/cart/items/{line_id}")
def remove_item(line_id: c.OpaqueId, expected_version: c.Version, request: Request, session: WriteSession):
    return _commerce(request, session.owner, "edit_cart", c.Remove(line_id=line_id, expected_version=expected_version))


@router.post("/orders/preview")
def preview(args: c.Versioned, request: Request, session: WriteSession):
    return _commerce(request, session.owner, "preview_order", args)


@router.post("/orders")
def place(args: c.Place, request: Request, session: WriteSession):
    return _commerce(request, session.owner, "place_order", args)


@router.get("/orders")
def order_list(request: Request, session: ReadSession):
    with request.app.state.commerce.engine.connect() as connection:
        now = request.app.state.commerce.now()
        last_event = select(func.max(order_events.c.at)).where(
            order_events.c.order_id == orders.c.id,
        ).scalar_subquery()
        rows = connection.execute(select(orders, restaurant_table.c.name.label("restaurant_name"),
                                         last_event.label("last_event"))
                                  .join(carts, carts.c.id == orders.c.cart_id)
                                  .outerjoin(restaurant_table, restaurant_table.c.id == carts.c.restaurant_id)
                                  .where(orders.c.user_id == session.owner)
                                  .order_by(orders.c.placed_at.desc(), orders.c.id).limit(50)).mappings().all()
        lines = {o["id"]: [] for o in rows}
        for item in connection.execute(select(order_items).where(order_items.c.order_id.in_(list(lines)))).mappings():
            lines[item["order_id"]].append({key: item[key] for key in ("dish_id", "name", "quantity")})
        return [{"order_id": o["id"], "items": lines[o["id"]], "total": c.from_paise(o["total_paise"]),
                 "restaurant_name": o["restaurant_name"], "status": order_timeline(o, max(now, o["last_event"] or o["placed_at"]))[-1][0],
                 "placed_at": timestamp(o["placed_at"])}
                for o in rows]


@router.get("/orders/{order_id}")
def track(order_id: c.OpaqueId, request: Request, session: ReadSession):
    return _commerce(request, session.owner, "track_order", c.Track(order_id=order_id))


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: c.OpaqueId, request: Request, session: WriteSession):
    return _commerce(request, session.owner, "cancel_order", c.Cancel(order_id=order_id))


def _last_event(request: Request):
    raw = request.headers.get("last-event-id", "0")
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 10:
        raise HTTPException(422, "Invalid Last-Event-ID.")
    return int(raw)


def _sse(sequence, kind, payload):
    return f"id: {sequence}\nevent: {kind}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _stream(generator):
    return StreamingResponse(generator, media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/chat/turns", status_code=202)
async def start_turn(args: TurnRequest, request: Request, session: WriteSession):
    service = request.app.state.commerce
    turn_id, conversation_id, job = await run_in_threadpool(enqueue, service.engine, session, args, service.now())
    if job is not None:
        request.app.state.jobs.start_soon(request.app.state.agent.run, job)
    return {"turn_id": turn_id, "conversation_id": conversation_id}


@router.get("/chat/turns/{turn_id}/events")
async def turn_stream(turn_id: c.OpaqueId, request: Request, session: ReadSession):
    service = request.app.state.commerce
    after = _last_event(request)
    initial = await run_in_threadpool(get_turn_events, service.engine, session.owner, turn_id, after, service.now())

    async def events():
        last = after
        state, batch = initial
        next_ping = anyio.current_time() + 10
        while True:
            if not await run_in_threadpool(browser.session_by_digest, service.engine, session.key, service.now()):
                return
            for event in batch:
                last = event["sequence"]
                yield _sse(last, event["kind"], event["payload"])
            if state != "running":
                return
            if anyio.current_time() >= next_ping:
                yield ": keepalive\n\n"
                next_ping = anyio.current_time() + 10
            await anyio.sleep(0.15)
            state, batch = await run_in_threadpool(get_turn_events, service.engine, session.owner, turn_id, last, service.now())

    return _stream(events())


@router.get("/orders/{order_id}/events")
async def order_stream(order_id: c.OpaqueId, request: Request, session: ReadSession):
    service = request.app.state.commerce
    args = c.Track(order_id=order_id)
    after = _last_event(request)
    initial = await run_in_threadpool(service.track_order, session.owner, args)

    async def events():
        seen, snapshot = after, initial
        next_ping = anyio.current_time() + 10
        while await run_in_threadpool(browser.session_by_digest, service.engine, session.key, service.now()):
            current = len(snapshot.timeline)
            if current != seen:
                yield _sse(current, "order_status", snapshot.model_dump(mode="json"))
                seen = current
            if snapshot.status in {"DELIVERED", "CANCELLED"}:
                return
            if anyio.current_time() >= next_ping:
                yield ": keepalive\n\n"
                next_ping = anyio.current_time() + 10
            await anyio.sleep(2)
            snapshot = await run_in_threadpool(service.track_order, session.owner, args)

    return _stream(events())


def active_group(owner, now):
    return select(group_lists).join(carts, group_lists.c.cart_id == carts.c.id).where(
        group_lists.c.host == owner, group_lists.c.expires_at > now,
        carts.c.closed_at.is_(None), carts.c.restaurant_id == group_lists.c.restaurant_id,
    )


@router.post("/group")
def invite(request: Request, session: WriteSession):
    service = request.app.state.commerce
    browser.limit_browser_requests(service.engine, f"group:{session.owner}", service.now(), 12)
    raw = secrets.token_urlsafe(32)
    with transaction(service.engine, write=True) as conn:
        load_customer(conn, session.owner, lock=True)
        cart = conn.execute(select(carts).where(carts.c.user_id == session.owner,
                            carts.c.closed_at.is_(None))).mappings().one_or_none()
        if not cart or not cart["restaurant_id"]:
            raise HTTPException(409, "Add a dish before inviting friends.")
        conn.execute(group_lists.delete().where(group_lists.c.host == session.owner))
        conn.execute(group_lists.insert().values(
            host=session.owner, digest=digest(raw), expires_at=service.now() + 1800,
            cart_id=cart["id"], restaurant_id=cart["restaurant_id"], choices=[]))
    return {"invite": raw}


@router.delete("/group", status_code=204)
def revoke_group(request: Request, session: WriteSession):
    with transaction(request.app.state.commerce.engine, write=True) as conn:
        conn.execute(group_lists.delete().where(group_lists.c.host == session.owner))


@router.get("/group")
def group_choices(request: Request, session: ReadSession):
    service = request.app.state.commerce
    with transaction(service.engine) as conn:
        group = conn.execute(active_group(session.owner, service.now())).mappings().one_or_none()
        if not group:
            return {"active": False, "choices": []}
        choices = group["choices"]
        processed = set(conn.scalars(select(cart_requests.c.request_id).where(
            cart_requests.c.user_id == session.owner,
            cart_requests.c.request_id.in_([item["request_id"] for item in choices]))))
        return {"active": True, "choices": [
            {key: value for key, value in item.items() if key != "guest"}
            for item in choices if item["request_id"] not in processed]}


class GroupVisit(c.StrictModel):
    invite: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    dish_id: c.DishId | None = None


@router.post("/group/visit")
def visit_group(args: GroupVisit, request: Request, session: WriteSession):
    service = request.app.state.commerce
    with transaction(service.engine, write=True) as conn:
        profile, address = load_customer(conn, session.owner, lock=True)
        host = conn.scalar(select(group_lists.c.host).where(group_lists.c.digest == digest(args.invite)))
        group = conn.execute(active_group(host, service.now()).where(
            group_lists.c.digest == digest(args.invite)).with_for_update(of=group_lists)).mappings().one_or_none()
        if not group or host == session.owner:
            raise HTTPException(404, "This invitation is unavailable or belongs to you.")
        menu = read_menu(conn, profile, address, c.Menu(restaurant_id=group["restaurant_id"]))
        options = [dish for dish in menu.dishes if dish.eligible]
        choices = group["choices"]
        previous = next((item for item in choices if item["guest"] == session.owner), None)
        if args.dish_id and not previous:
            dish = next((d for d in options if d.dish_id == args.dish_id), None)
            if not dish or len(choices) >= 12:
                raise HTTPException(409, "Dish unavailable or group full.")
            previous = dict(guest=session.owner, dish_id=dish.dish_id, name=dish.name,
                            price=float(dish.price), request_id=uuid4().hex)
            conn.execute(group_lists.update().where(group_lists.c.host == host).values(choices=choices + [previous]))
        return {"restaurant": menu.restaurant_name, "dishes": options,
                "selected": previous["name"] if previous else None}
