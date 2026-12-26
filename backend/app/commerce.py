import hmac
import secrets
import time
from collections.abc import Callable
from uuid import uuid4

from sqlalchemy import func, select

from backend.app import contract as c
from backend.app.catalog import (
    eligibility, find_dishes, get_dish, get_restaurant, load_customer, read_menu, search_catalog,
    travel_minutes, within_budget,
)
from backend.app.db import (
    cart_items, cart_requests, carts, confirmations, dishes, order_events, order_items, orders,
    restaurants, transaction, upsert,
)
from backend.app.identity import digest, timestamp
from backend.app.web_tables import group_lists


QUOTE_LIFETIME = 300
EXTRA_LIFETIME = 120
HIGH_VALUE_PAISE = 200_000
ORDER_STEPS: tuple[tuple[c.OrderStatus, int], ...] = (
    ("PLACED", 0), ("ACCEPTED", 10), ("PREPARING", 25), ("OUT_FOR_DELIVERY", 60), ("DELIVERED", 120),
)


def _active_cart(connection, owner):
    return connection.execute(select(carts).where(
        carts.c.user_id == owner, carts.c.closed_at.is_(None),
    )).mappings().one()


def _check_version(cart, expected):
    if expected is not None and cart["version"] != expected:
        raise c.CommerceError("STALE_CART", "Your cart changed.", "Read the cart and retry with its current version.")


def _venue_and_lines(connection, cart, *, lock=False):
    if cart["restaurant_id"] is None:
        return None, []
    venue = select(restaurants).where(restaurants.c.id == cart["restaurant_id"])
    items = (select(dishes, cart_items.c.id.label("line_id"), cart_items.c.quantity)
             .join(cart_items, cart_items.c.dish_id == dishes.c.id)
             .where(cart_items.c.cart_id == cart["id"]).order_by(dishes.c.id))
    if lock:
        venue = venue.with_for_update(read=True)
        items = items.with_for_update(read=True, of=dishes)
    return connection.execute(venue).mappings().one(), list(connection.execute(items).mappings())


def _total(lines):
    return sum(line["quantity"] * line["price_paise"] for line in lines)


def _cart_items(lines):
    return [c.CartItem(
        line_id=line["line_id"], dish_id=line["id"], name=line["name"], quantity=line["quantity"],
        unit_price=c.from_paise(line["price_paise"]), line_total=c.from_paise(line["quantity"] * line["price_paise"]),
    ) for line in lines]


def _cart_warnings(venue, lines, profile):
    warnings = []
    for line in lines:
        conflict = eligibility(line, venue, profile)
        if conflict:
            warnings.append((conflict[0], f'{line["name"]}: {conflict[1]}'))
    if not within_budget(_total(lines), profile["budget_paise"]):
        amount = c.from_paise(_total(lines))
        limit = c.from_paise(profile["budget_paise"])
        warnings.append(("BUDGET_EXCEEDED", f"₹{amount:,.2f} exceeds your ₹{limit:,.2f} budget. "
                         "Reduce the quantity or choose a cheaper dish."))
    if lines and profile["rules"].max_eta_minutes is not None:
        eta = max(line["prep_minutes"] for line in lines) + travel_minutes(venue, profile["destination"])
        if eta > profile["rules"].max_eta_minutes:
            warnings.append(("ETA_EXCEEDED", "Estimated delivery exceeds your current ETA limit."))
    return warnings


def _validate_cart(venue, lines, profile):
    warnings = _cart_warnings(venue, lines, profile)
    if warnings:
        code, message = warnings[0]
        raise c.CommerceError(code, message, "Remove or reduce conflicting items, then review the cart.")


def _cart_result(cart, venue, lines, profile):
    total = c.from_paise(_total(lines))
    return c.Cart(
        cart_id=cart["id"], version=cart["version"], restaurant_id=cart["restaurant_id"],
        items=_cart_items(lines), subtotal=total, total=total,
        budget=c.from_paise(max(0, profile["budget_paise"]) if profile["budget_paise"] is not None else None),
        warnings=[message for _, message in _cart_warnings(venue, lines, profile)],
    )


def _quote_snapshot(venue, lines, address):
    return {
        "lines": [{key: line[key] for key in ("line_id", "id", "name", "quantity", "price_paise")} for line in lines],
        "total_paise": _total(lines),
        "eta_minutes": max(line["prep_minutes"] for line in lines) + travel_minutes(venue, address),
        "destination": address["label"],
    }


def _advance_cart(connection, cart, restaurant_id):
    updated = dict(cart, version=cart["version"] + 1, restaurant_id=restaurant_id)
    connection.execute(carts.update().where(carts.c.id == cart["id"]).values(
        version=updated["version"], restaurant_id=restaurant_id,
    ))
    return updated


class Commerce:
    def __init__(self, engine, now: Callable[[], int] | None = None):
        self.engine = engine
        self.now = now or (lambda: int(time.time()))

    def search_restaurants(self, owner, args: c.Search):
        with transaction(self.engine) as connection:
            profile, address = load_customer(connection, owner)
            return search_catalog(connection, profile, address, args)

    def get_menu(self, owner, args: c.Menu):
        with transaction(self.engine) as connection:
            profile, address = load_customer(connection, owner)
            return read_menu(connection, profile, address, args)

    def find_dishes(self, owner, args: c.FindDishes):
        with transaction(self.engine, write=True) as connection:
            profile, address = load_customer(connection, owner, lock=True)
            cart = _active_cart(connection, owner)
            venue, lines = _venue_and_lines(connection, cart)
            return find_dishes(connection, profile, address, args, cart_venue=venue, cart_lines=lines)

    def view_cart(self, owner, _: c.Empty):
        with transaction(self.engine, write=True) as connection:
            profile, _ = load_customer(connection, owner, lock=True)
            cart = _active_cart(connection, owner)
            venue, lines = _venue_and_lines(connection, cart)
            return _cart_result(cart, venue, lines, profile)

    def add_to_cart(self, owner, args: c.Add):
        with transaction(self.engine, write=True) as connection:
            profile, _ = load_customer(connection, owner, lock=True)
            canonical = args.model_dump(exclude={"request_id"}, mode="json")
            if args.request_id:
                replay = connection.execute(select(cart_requests).where(
                    cart_requests.c.user_id == owner, cart_requests.c.request_id == args.request_id,
                )).mappings().one_or_none()
                if replay:
                    if replay["arguments"] != canonical:
                        raise c.CommerceError("REQUEST_ID_REUSED", "This request ID belongs to a different add.",
                                              "Use a new request ID for a new operation.")
                    return c.Cart.model_validate(replay["result"])

            cart = _active_cart(connection, owner)
            _check_version(cart, args.expected_version)
            dish = get_dish(connection, args.dish_id)
            restaurant_id = dish["restaurant_id"]
            if args.restaurant_id is not None and args.restaurant_id != restaurant_id:
                raise c.CommerceError("RESTAURANT_MISMATCH", "That dish belongs to another restaurant.", "Read its menu again.")
            if cart["restaurant_id"] not in {None, restaurant_id}:
                raise c.CommerceError("MIXED_RESTAURANTS", "A cart can contain food from one restaurant.",
                                      "Remove the current items before choosing a different restaurant.")
            existing = connection.execute(select(cart_items).where(
                cart_items.c.cart_id == cart["id"], cart_items.c.dish_id == dish["id"],
            )).mappings().one_or_none()
            if existing:
                quantity = existing["quantity"] + args.quantity
                if quantity > 99:
                    raise c.CommerceError("QUANTITY_OUT_OF_RANGE", "A line can contain at most 99 portions.", "Choose fewer portions.")
                connection.execute(cart_items.update().where(cart_items.c.id == existing["id"]).values(quantity=quantity))
            else:
                connection.execute(cart_items.insert().values(
                    id=uuid4().hex, cart_id=cart["id"], dish_id=dish["id"], quantity=args.quantity,
                ))
            cart = _advance_cart(connection, cart, restaurant_id)
            venue, lines = _venue_and_lines(connection, cart, lock=True)
            _validate_cart(venue, lines, profile)
            result = _cart_result(cart, venue, lines, profile)
            if args.request_id:
                connection.execute(cart_requests.insert().values(
                    user_id=owner, request_id=args.request_id, arguments=canonical, result=result.model_dump(mode="json"),
                ))
            return result

    def edit_cart(self, owner, args: c.Remove | c.SetQuantity | c.Replace):
        with transaction(self.engine, write=True) as connection:
            profile, _ = load_customer(connection, owner, lock=True)
            cart = _active_cart(connection, owner)
            _check_version(cart, args.expected_version)
            line = connection.execute(select(cart_items).where(
                cart_items.c.cart_id == cart["id"], cart_items.c.id == args.line_id,
            )).mappings().one_or_none()
            if line is None:
                raise c.CommerceError("CART_LINE_NOT_FOUND", "Line not found in your active cart.", "Read your current cart.")
            validate = False
            mutation = cart_items.update().where(cart_items.c.id == line["id"])
            if isinstance(args, c.SetQuantity):
                if args.quantity == line["quantity"]:
                    venue, lines = _venue_and_lines(connection, cart)
                    return _cart_result(cart, venue, lines, profile)
                validate = args.quantity > line["quantity"]
                connection.execute(mutation.values(quantity=args.quantity))
            elif isinstance(args, c.Replace):
                dish = get_dish(connection, args.dish_id)
                if dish["id"] == line["dish_id"]:
                    venue, lines = _venue_and_lines(connection, cart)
                    return _cart_result(cart, venue, lines, profile)
                if dish["restaurant_id"] != cart["restaurant_id"]:
                    raise c.CommerceError("MIXED_RESTAURANTS", "Choose a replacement from the same restaurant.",
                                          "Read the current restaurant menu.")
                already_exists = connection.scalar(select(cart_items.c.id).where(
                    cart_items.c.cart_id == cart["id"], cart_items.c.dish_id == dish["id"],
                ))
                if already_exists:
                    raise c.CommerceError("DISH_ALREADY_IN_CART", "The replacement is already in the cart.",
                                          "Set the existing line quantity directly.")
                validate = True
                connection.execute(mutation.values(dish_id=dish["id"]))
            else:
                connection.execute(cart_items.delete().where(cart_items.c.id == line["id"]))
            venue, lines = _venue_and_lines(connection, cart, lock=True)
            if validate:
                _validate_cart(venue, lines, profile)
            if not lines:
                connection.execute(group_lists.delete().where(group_lists.c.host == owner))
            cart = _advance_cart(connection, cart, cart["restaurant_id"] if lines else None)
            return _cart_result(cart, venue, lines, profile)

    def preview_order(self, owner, args: c.Versioned):
        with transaction(self.engine, write=True) as connection:
            profile, address = load_customer(connection, owner, lock=True)
            cart = _active_cart(connection, owner)
            _check_version(cart, args.expected_version)
            venue, lines = _venue_and_lines(connection, cart, lock=True)
            if not lines:
                raise c.CommerceError("EMPTY_CART", "Your cart is empty.", "Add an eligible dish before previewing.")
            _validate_cart(venue, lines, profile)
            now = self.now()
            expiry = now + QUOTE_LIFETIME
            snapshot = _quote_snapshot(venue, lines, address)
            raw = secrets.token_urlsafe(32)
            connection.execute(confirmations.update().where(
                confirmations.c.cart_id == cart["id"], confirmations.c.consumed_at.is_(None),
                confirmations.c.superseded_at.is_(None),
            ).values(superseded_at=now))
            connection.execute(confirmations.insert().values(
                digest=digest(raw), user_id=owner, cart_id=cart["id"], cart_version=cart["version"],
                profile_version=profile["version"], address_version=address["version"], snapshot=snapshot, expires_at=expiry,
            ))
            return c.Preview(
                confirmation_id=raw, expires_at=timestamp(expiry), cart_version=cart["version"], items=_cart_items(lines),
                total=c.from_paise(snapshot["total_paise"]), eta_minutes=snapshot["eta_minutes"],
                destination=snapshot["destination"], requires_extra_confirmation=snapshot["total_paise"] > HIGH_VALUE_PAISE,
            )

    def place_order(self, owner, args: c.Place):
        with transaction(self.engine, write=True) as connection:
            profile, address = load_customer(connection, owner, lock=True)
            key = digest(args.confirmation_id)
            quote = connection.execute(select(confirmations).where(
                confirmations.c.digest == key, confirmations.c.user_id == owner,
            )).mappings().one_or_none()
            if quote is None:
                raise c.CommerceError("PREVIEW_NOT_FOUND", "Order preview not found.", "Preview your current cart first.")
            if quote["consumed_at"] is not None:
                order = connection.execute(select(orders).where(
                    orders.c.confirmation_digest == key, orders.c.user_id == owner,
                )).mappings().one()
                return _receipt(order)

            cart = _active_cart(connection, owner)
            stale = c.CommerceError("STALE_PREVIEW", "The order changed after this review.",
                                    "Request a fresh preview and approve its updated total.")
            if (quote["superseded_at"] is not None or quote["cart_id"] != cart["id"]
                or quote["cart_version"] != cart["version"] or quote["profile_version"] != profile["version"]
                or quote["address_version"] != address["version"]):
                raise stale
            venue, lines = _venue_and_lines(connection, cart, lock=True)
            # Catalogue locks can wait behind a reseed. Check expiry after obtaining them.
            now = self.now()
            if now >= quote["expires_at"]:
                raise c.CommerceError("EXPIRED_PREVIEW", "This order preview expired.", "Request and approve a fresh preview.")
            if not lines or _cart_warnings(venue, lines, profile):
                raise stale
            snapshot = _quote_snapshot(venue, lines, address)
            if snapshot != quote["snapshot"]:
                raise stale

            total = snapshot["total_paise"]
            if total > HIGH_VALUE_PAISE:
                challenge_failure = _verify_extra(connection, quote, args, now, total)
                if challenge_failure:
                    return challenge_failure
            elif args.high_value_confirmation_id is not None:
                raise c.CommerceError("INVALID_EXTRA_CONFIRMATION", "This quote needs only one approval.", "Use the current preview ID.")

            order = {
                "id": uuid4().hex, "user_id": owner, "cart_id": cart["id"], "confirmation_digest": key,
                "total_paise": total, "eta_minutes": snapshot["eta_minutes"], "destination": snapshot["destination"],
                "placed_at": now,
            }
            connection.execute(orders.insert().values(**order))
            connection.execute(order_items.insert(), [
                {"order_id": order["id"], "dish_id": line["id"], "name": line["name"],
                 "unit_price_paise": line["price_paise"], "quantity": line["quantity"]}
                for line in snapshot["lines"]
            ])
            connection.execute(order_events.insert().values(order_id=order["id"], status="PLACED", at=now))
            connection.execute(confirmations.update().where(confirmations.c.digest == key).values(consumed_at=now))
            connection.execute(group_lists.delete().where(group_lists.c.host == owner))
            connection.execute(carts.update().where(carts.c.id == cart["id"]).values(closed_at=now))
            connection.execute(carts.insert().values(id=uuid4().hex, user_id=owner, version=cart["version"] + 1))
            return _receipt(order)

    def track_order(self, owner, args: c.Track):
        with transaction(self.engine, write=True) as connection:
            order = _owned_order(connection, owner, args.order_id)
            now = _effective_order_time(connection, order, self.now())
            return _tracking(connection, order, now)

    def cancel_order(self, owner, args: c.Cancel):
        with transaction(self.engine, write=True) as connection:
            order = _owned_order(connection, owner, args.order_id)
            if order["cancelled_at"] is not None:
                return c.Cancellation(order_id=order["id"], cancelled_at=timestamp(order["cancelled_at"]))
            now = _effective_order_time(connection, order, self.now())
            track = _tracking(connection, order, now)
            if track.can_cancel:
                connection.execute(orders.update().where(orders.c.id == order["id"]).values(
                    cancelled_at=now, cancel_reason=args.reason,
                ))
                connection.execute(order_events.insert().values(order_id=order["id"], status="CANCELLED", at=now))
                return c.Cancellation(order_id=order["id"], cancelled_at=timestamp(now))
        # Commit the observed stage even when cancellation has closed.
        raise c.CommerceError("CANCELLATION_CLOSED", "The order has started preparation.",
                              "Track the order for current status.")


def _verify_extra(connection, quote, args, now, total):
    nonce, expiry = quote["extra_nonce"], quote["extra_expires_at"]
    if args.high_value_confirmation_id is not None:
        if nonce is None or now >= expiry or not hmac.compare_digest(
            digest(args.high_value_confirmation_id), digest(_extra_id(nonce, args.confirmation_id)),
        ):
            raise c.CommerceError("INVALID_EXTRA_CONFIRMATION", "The second approval is invalid or expired.",
                                  "Request a current challenge and confirm the amount again.")
        return None
    if nonce is None or now >= expiry:
        nonce = secrets.token_hex(32)
        expiry = min(quote["expires_at"], now + EXTRA_LIFETIME)
        connection.execute(confirmations.update().where(confirmations.c.digest == quote["digest"]).values(
            extra_nonce=nonce, extra_expires_at=expiry,
        ))
    return c.Failure(
        data=c.Challenge(high_value_confirmation_id=_extra_id(nonce, args.confirmation_id),
                         total=c.from_paise(total), expires_at=timestamp(expiry)),
        error=c.ErrorDetail(
            code="EXTRA_CONFIRMATION_REQUIRED", message="Orders above ₹2,000 need a second approval.",
            recovery="Show the total again and get a separate explicit approval before passing both IDs.",
        ),
    )


def _extra_id(nonce: str, quote: str) -> str:
    return hmac.digest(bytes.fromhex(nonce), quote.encode(), "sha256").hex()


def _receipt(order):
    return c.Receipt(
        order_id=order["id"], total=c.from_paise(order["total_paise"]), status="PLACED", placed_at=timestamp(order["placed_at"]),
    )


def _owned_order(connection, owner, order_id):
    order = connection.execute(select(orders).where(
        orders.c.id == order_id, orders.c.user_id == owner,
    ).with_for_update()).mappings().one_or_none()
    if order is None:
        raise c.CommerceError("ORDER_NOT_FOUND", "Order not found.", "Use an order ID from your own receipt.")
    return order


def _effective_order_time(connection, order, now):
    last_event = connection.scalar(select(func.max(order_events.c.at)).where(
        order_events.c.order_id == order["id"],
    ))
    return max(now, last_event if last_event is not None else order["placed_at"])


def order_timeline(order, now):
    placed, cancelled = order["placed_at"], order["cancelled_at"]
    cutoff = cancelled if cancelled is not None else now
    timeline = [
        (status, placed + offset) for status, offset in ORDER_STEPS
        if placed + offset <= cutoff or status == "PLACED"
    ]
    if cancelled is not None:
        timeline.append(("CANCELLED", cancelled))
    return timeline


def _tracking(connection, order, now):
    timeline = order_timeline(order, now)
    insert = upsert(connection, order_events)
    connection.execute(insert.on_conflict_do_nothing(), [
        {"order_id": order["id"], "status": status, "at": at} for status, at in timeline
    ])
    status = timeline[-1][0]
    return c.Tracking(
        order_id=order["id"], status=status, eta_minutes=order["eta_minutes"],
        timeline=[c.OrderEvent(status=step, at=timestamp(at)) for step, at in timeline],
        can_cancel=status in {"PLACED", "ACCEPTED"},
    )
