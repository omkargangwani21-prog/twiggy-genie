from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from backend.app import commerce
from backend.app.db import addresses, dishes, order_events, order_items, orders, profiles, transaction
from backend.app.main import create_app
from backend.app.seed import seed_database
from conftest import issue, rows, tool


def test_opening_scenario_isolation_and_concurrent_replay(client, engine):
    first, second = issue(client), issue(client)
    cart = tool(client, first, "add_to_cart", dish_id="D1003", request_id="one-portion")
    assert cart["restaurant_id"] == "R041"
    assert cart["total"] == 228
    assert tool(client, first, "add_to_cart", dish_id="D1003", request_id="one-portion") == cart
    tool(client, first, "add_to_cart", "REQUEST_ID_REUSED", dish_id="D1003", quantity=2, request_id="one-portion")
    assert tool(client, second, "view_cart")["items"] == []
    tool(client, second, "preview_order", "EMPTY_CART")
    tool(client, second, "remove_from_cart", "CART_LINE_NOT_FOUND",
         line_id=cart["items"][0]["line_id"], expected_version=0)

    original = tool(client, first, "preview_order", expected_version=cart["version"])
    assert original["total"] == 228
    tool(client, second, "place_order", "PREVIEW_NOT_FOUND", confirmation_id=original["confirmation_id"])
    two = tool(client, first, "set_cart_quantity", line_id=cart["items"][0]["line_id"], quantity=2,
               expected_version=cart["version"])
    assert two["total"] == 456
    tool(client, first, "place_order", "STALE_PREVIEW", confirmation_id=original["confirmation_id"])
    assert rows(engine, orders) == []
    fresh = tool(client, first, "preview_order", expected_version=two["version"])
    assert fresh["total"] == 456
    with ThreadPoolExecutor(max_workers=4) as executor:
        receipts = list(executor.map(
            lambda _: tool(client, first, "place_order", confirmation_id=fresh["confirmation_id"]), range(4),
        ))
    assert receipts == [receipts[0]] * 4
    assert receipts[0]["total"] == 456
    assert len(rows(engine, orders)) == len(rows(engine, order_events)) == 1
    assert rows(engine, order_items)[0]["quantity"] == 2
    assert rows(engine, order_items)[0]["unit_price_paise"] == 22_800
    order_id = receipts[0]["order_id"]
    tool(client, second, "track_order", "ORDER_NOT_FOUND", order_id=order_id)
    tool(client, second, "cancel_order", "ORDER_NOT_FOUND", order_id=order_id)
    assert tool(client, first, "view_cart")["items"] == []


def test_high_value_second_approval(client, engine):
    actor = issue(client)
    cart = tool(client, actor, "add_to_cart", dish_id="D1003", quantity=9)
    assert cart["total"] == 2052
    quote = tool(client, actor, "preview_order")
    assert quote["requires_extra_confirmation"]
    args = {"confirmation_id": quote["confirmation_id"]}
    tool(client, actor, "place_order", "INVALID_EXTRA_CONFIRMATION", **args, high_value_confirmation_id="guess")
    challenge = tool(client, actor, "place_order", "EXTRA_CONFIRMATION_REQUIRED", **args)
    assert challenge["total"] == 2052
    assert tool(client, actor, "place_order", "EXTRA_CONFIRMATION_REQUIRED", **args) == challenge
    assert rows(engine, orders) == []
    args["high_value_confirmation_id"] = challenge["high_value_confirmation_id"]
    receipt = tool(client, actor, "place_order", **args)
    assert receipt["total"] == 2052
    assert tool(client, actor, "place_order", **args) == receipt
    assert len(rows(engine, orders)) == 1


def test_expired_second_approval_and_quote_binding(client, clock, engine):
    actor = issue(client)
    tool(client, actor, "add_to_cart", dish_id="D1003", quantity=9)
    quote_id = tool(client, actor, "preview_order")["confirmation_id"]
    challenge = tool(client, actor, "place_order", "EXTRA_CONFIRMATION_REQUIRED", confirmation_id=quote_id)
    clock.seconds += 120
    tool(client, actor, "place_order", "INVALID_EXTRA_CONFIRMATION", confirmation_id=quote_id,
         high_value_confirmation_id=challenge["high_value_confirmation_id"])
    new_quote_id = tool(client, actor, "preview_order")["confirmation_id"]
    new_challenge = tool(client, actor, "place_order", "EXTRA_CONFIRMATION_REQUIRED", confirmation_id=new_quote_id)
    tool(client, actor, "place_order", "INVALID_EXTRA_CONFIRMATION", confirmation_id=new_quote_id,
         high_value_confirmation_id=challenge["high_value_confirmation_id"])
    assert rows(engine, orders) == []
    assert tool(client, actor, "place_order", confirmation_id=new_quote_id,
                high_value_confirmation_id=new_challenge["high_value_confirmation_id"])["total"] == 2052


def test_address_and_profile_changes_invalidate_previews(client, engine):
    actor = issue(client)
    tool(client, actor, "add_to_cart", dish_id="D1003")
    quote_id = tool(client, actor, "preview_order")["confirmation_id"]
    with transaction(engine, write=True) as connection:
        connection.execute(addresses.update().values(version=1, label="Updated simulated destination"))
    tool(client, actor, "place_order", "STALE_PREVIEW", confirmation_id=quote_id)
    quote_id = tool(client, actor, "preview_order")["confirmation_id"]
    with transaction(engine, write=True) as connection:
        connection.execute(profiles.update().values(version=1, allergens=["dairy"]))
    tool(client, actor, "place_order", "STALE_PREVIEW", confirmation_id=quote_id)
    tool(client, actor, "preview_order", "ALLERGEN_CONFLICT")
    assert rows(engine, orders) == []


@pytest.mark.parametrize("price_paise,extra", [(199_999, False), (200_000, False), (200_001, True), (200_100, True)])
def test_high_value_threshold_synthetic_prices(client, engine, price_paise, extra):
    with transaction(engine, write=True) as connection:
        connection.execute(dishes.update().where(dishes.c.id == "D1003").values(price_paise=price_paise))
    actor = issue(client)
    tool(client, actor, "add_to_cart", dish_id="D1003")
    preview = tool(client, actor, "preview_order")
    assert preview["total"] == price_paise / 100
    assert preview["requires_extra_confirmation"] is extra
    result = tool(client, actor, "place_order", "EXTRA_CONFIRMATION_REQUIRED" if extra else None,
                  confirmation_id=preview["confirmation_id"])
    assert result["total"] == price_paise / 100
    assert len(rows(engine, orders)) == (0 if extra else 1)


def test_expired_superseded_and_repriced_quote(client, engine, clock):
    actor = issue(client)
    tool(client, actor, "add_to_cart", dish_id="D1003")
    first = tool(client, actor, "preview_order")
    second = tool(client, actor, "preview_order")
    tool(client, actor, "place_order", "STALE_PREVIEW", confirmation_id=first["confirmation_id"])
    clock.seconds += 300
    tool(client, actor, "place_order", "EXPIRED_PREVIEW", confirmation_id=second["confirmation_id"])
    third = tool(client, actor, "preview_order")
    with transaction(engine, write=True) as connection:
        connection.execute(dishes.update().where(dishes.c.id == "D1003").values(price_paise=22_801))
    tool(client, actor, "place_order", "STALE_PREVIEW", confirmation_id=third["confirmation_id"])
    assert rows(engine, orders) == []


@pytest.mark.parametrize("extra", [False, True])
def test_approval_expiry_during_catalogue_read(client, engine, clock, monkeypatch, extra):
    actor = issue(client)
    tool(client, actor, "add_to_cart", dish_id="D1003", quantity=9 if extra else 1)
    quote = tool(client, actor, "preview_order")
    args = {"confirmation_id": quote["confirmation_id"]}
    if extra:
        challenge = tool(client, actor, "place_order", "EXTRA_CONFIRMATION_REQUIRED", **args)
        args["high_value_confirmation_id"] = challenge["high_value_confirmation_id"]
        clock.seconds += 119
    else:
        clock.seconds += 299
    read_catalogue = commerce._venue_and_lines

    def complete_at_expiry(*args, **kwargs):
        result = read_catalogue(*args, **kwargs)
        clock.seconds += 1
        return result

    monkeypatch.setattr(commerce, "_venue_and_lines", complete_at_expiry)
    tool(client, actor, "place_order", "INVALID_EXTRA_CONFIRMATION" if extra else "EXPIRED_PREVIEW", **args)
    assert rows(engine, orders) == []


@pytest.mark.parametrize("first_observation", ["track", "cancel"])
def test_preparation_persists_when_clock_moves_back(client, clock, engine, first_observation):
    actor = issue(client)
    tool(client, actor, "add_to_cart", dish_id="D1003")
    preview = tool(client, actor, "preview_order")
    receipt = tool(client, actor, "place_order", confirmation_id=preview["confirmation_id"])
    order = {"order_id": receipt["order_id"]}
    clock.seconds += 25
    if first_observation == "track":
        assert tool(client, actor, "track_order", **order)["status"] == "PREPARING"
    else:
        tool(client, actor, "cancel_order", "CANCELLATION_CLOSED", **order)
    clock.seconds -= 15
    tool(client, actor, "cancel_order", "CANCELLATION_CLOSED", **order)
    assert tool(client, actor, "track_order", **order)["status"] == "PREPARING"
    assert rows(engine, orders)[0]["cancelled_at"] is None


def test_cancel_boundary_and_terminal_after_app_restart(dataset, client, engine, clock):
    first, second = issue(client), issue(client)
    for token in (first, second):
        tool(client, token, "add_to_cart", dish_id="D1003")
    first_quote = tool(client, first, "preview_order")
    second_quote = tool(client, second, "preview_order")
    first_order = tool(client, first, "place_order", confirmation_id=first_quote["confirmation_id"])["order_id"]
    second_order = tool(client, second, "place_order", confirmation_id=second_quote["confirmation_id"])["order_id"]
    clock.seconds += 24
    assert tool(client, first, "track_order", order_id=first_order)["status"] == "ACCEPTED"
    cancelled = tool(client, first, "cancel_order", order_id=first_order)
    clock.seconds += 1
    tool(client, second, "cancel_order", "CANCELLATION_CLOSED", order_id=second_order)
    assert tool(client, second, "track_order", order_id=second_order)["status"] == "PREPARING"
    clock.seconds += 120
    with transaction(engine, write=True) as connection:
        connection.execute(dishes.update().where(dishes.c.id == "D1003").values(price_paise=99_900))
    seed_database(engine, dataset)
    with TestClient(create_app(engine, clock), base_url="http://127.0.0.1:8000") as restarted:
        track = tool(restarted, first, "track_order", order_id=first_order)
        assert [event["status"] for event in track["timeline"]] == ["PLACED", "ACCEPTED", "CANCELLED"]
        assert tool(restarted, first, "cancel_order", order_id=first_order) == cancelled
        assert tool(restarted, second, "track_order", order_id=second_order)["status"] == "DELIVERED"
        assert {row["unit_price_paise"] for row in rows(engine, order_items)} == {22_800}


def test_failed_cart_edits_roll_back(client):
    actor = issue(client, allergens=["gluten"], budget=250)
    cart = tool(client, actor, "add_to_cart", dish_id="D1003")
    args = {"line_id": cart["items"][0]["line_id"], "expected_version": cart["version"]}
    tool(client, actor, "replace_cart_item", "ALLERGEN_CONFLICT", **args, dish_id="D1007")
    tool(client, actor, "set_cart_quantity", "BUDGET_EXCEEDED", **args, quantity=2)
    tool(client, actor, "add_to_cart", "STALE_CART", dish_id="D1003", expected_version=0)
    assert tool(client, actor, "view_cart") == cart
    empty = tool(client, actor, "remove_from_cart", **args)
    assert empty["total"] == 0 and empty["items"] == [] and empty["restaurant_id"] is None


def test_two_customers_cannot_swap_approvals_and_retry_preserves_new_bag(client, engine):
    first, second = issue(client), issue(client)

    def challenge(actor):
        tool(client, actor, "add_to_cart", dish_id="D1003", quantity=9)
        quote = tool(client, actor, "preview_order")["confirmation_id"]
        result = tool(client, actor, "place_order", "EXTRA_CONFIRMATION_REQUIRED", confirmation_id=quote)
        return quote, result["high_value_confirmation_id"]

    q1, approval1 = challenge(first)
    q2, approval2 = challenge(second)
    for actor, quote, other in ((first, q1, approval2), (second, q2, approval1)):
        tool(client, actor, "place_order", "INVALID_EXTRA_CONFIRMATION",
             confirmation_id=quote, high_value_confirmation_id=other)
    assert rows(engine, orders) == []
    args = dict(confirmation_id=q1, high_value_confirmation_id=approval1)
    receipt = tool(client, first, "place_order", **args)
    fresh = tool(client, first, "add_to_cart", dish_id="D1003")
    assert tool(client, first, "place_order", **args) == receipt
    assert tool(client, first, "view_cart") == fresh
    assert len(rows(engine, orders)) == 1
