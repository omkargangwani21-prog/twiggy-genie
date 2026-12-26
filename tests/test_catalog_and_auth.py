import pytest
from sqlalchemy import func, select

from backend.app import identity
from backend.app.db import cart_items, dishes, orders, profiles, restaurants, tokens, transaction, users
from backend.app.identity import TOKEN_LIFETIME, digest, prune_expired_evaluators
from backend.app.seed import load_dataset, seed_database
from conftest import issue, rows, rpc, tool


def test_seed_invariants_reseed_and_ids(dataset, engine, client):
    venues, menu, intents = load_dataset(dataset)
    assert len({venue.city for venue in venues}) == 6
    assert len(intents) == 40
    assert "pre-approved" in next(venue.description for venue in venues if venue.id == "R041")
    assert next(dish.price for dish in menu if dish.id == "D1003") == 228
    assert seed_database(engine, dataset) == {"restaurants": 120, "dishes": 3000, "intents": 40}
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(restaurants).where(restaurants.c.is_open.is_(False))) == 9
        assert connection.scalar(select(func.count()).select_from(dishes).where(dishes.c.spice_level == 0)) == 430
    assert client.get("/readyz").json() == {"status": "ready"}
    actor = issue(client, city="Bengaluru")
    assert tool(client, actor, "get_menu", restaurant_id="R001")["dishes"][0]["dish_id"] == "D0001"
    assert tool(client, actor, "add_to_cart", dish_id="D0001")["total"] == 343
    assert len(rows(engine, cart_items)) == 1


def test_initialize_and_tool_schemas(client):
    actor = issue(client)
    init = rpc(client, actor, "initialize", {
        "protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1"},
    })
    assert init.status_code == 200
    assert init.json()["result"]["serverInfo"]["name"] == "Twiggy Genie"
    listing = rpc(client, actor, "tools/list", **{"Accept-Encoding": "gzip"})
    assert listing.headers["content-encoding"] == "gzip"
    assert "accept-encoding" in listing.headers["vary"].lower()
    assert listing.headers["cache-control"] == "no-store"
    tools = listing.json()["result"]["tools"]
    assert {entry["name"] for entry in tools} == {
        "search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order",
        "track_order", "cancel_order", "set_cart_quantity", "remove_from_cart", "replace_cart_item", "find_dishes",
    }
    for entry in tools:
        assert entry["inputSchema"]["additionalProperties"] is False
        assert entry["outputSchema"]["type"] == "object"
        assert entry["outputSchema"]["$defs"]["Failure"]["properties"]["error"]["$ref"]
    tool(client, actor, "add_to_cart", "INVALID_INPUT", dish_id="D1003", quantity="2")
    tool(client, actor, "add_to_cart", "INVALID_INPUT", dish_id="D1003", quantity=100)
    tool(client, actor, "place_order", "INVALID_INPUT")
    tool(client, actor, "view_cart", "INVALID_INPUT", user_id="foreign")


def test_authentication_scope_expiry_revocation_and_origin(engine, clock, client):
    first, second = issue(client), issue(client)
    assert first != second
    assert {row["digest"] for row in rows(engine, tokens)} == {digest(first), digest(second)}
    assert len({row["user_id"] for row in rows(engine, tokens)}) == 2
    assert rpc(client, None, "tools/list").status_code == 401
    assert client.get("/mcp").status_code == 401
    assert client.delete("/mcp").status_code == 401
    assert rpc(client, "invalid", "tools/list").status_code == 401
    assert rpc(client, first, "tools/list", Origin="https://outside.example").status_code == 403
    assert rpc(client, first, "tools/list", Origin="http://127.0.0.1:8000").status_code == 200
    assert rpc(client, first, "tools/list", Host="outside.example").status_code == 421
    with transaction(engine, write=True) as connection:
        connection.execute(tokens.update().where(tokens.c.digest == digest(first)).values(scope="other"))
    assert rpc(client, first, "tools/list").status_code == 401
    with transaction(engine, write=True) as connection:
        connection.execute(tokens.update().where(tokens.c.digest == digest(first)).values(
            scope=identity.SCOPE, revoked_at=clock(),
        ))
    assert rpc(client, first, "tools/list").status_code == 401
    assert rpc(client, second, "tools/list").status_code == 200
    clock.seconds += TOKEN_LIFETIME
    assert rpc(client, second, "tools/list").status_code == 401
    assert prune_expired_evaluators(engine, clock()) == 2
    assert rows(engine, users) == []


def test_invalid_eval_profiles_and_missing_budget(client):
    base = {"city": "Pune", "diet": "veg", "allergens": []}
    for overrides in [
        {"user_id": "foreign"}, {"role": "admin"}, {"diet": "any"}, {"city": "Goa"},
        {"allergens": ["unknown"]}, {"budget": 9.999}, {"budget": -1}, {"budget": True},
    ]:
        status = client.post("/api/eval/token", json=base | overrides).status_code
        assert status == 422, overrides
    created = client.post("/api/eval/token", json=base)
    assert created.status_code == 200
    assert tool(client, created.json()["token"], "view_cart")["budget"] is None


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_signed_in_evaluator_profile_contract(client, engine, diet):
    profile = {"diet": diet, "allergens": ["peanut"], "city": "Pune", "budget": 500}
    first = issue(client, **profile)
    second = issue(client, **profile)
    assert first != second
    stored = rows(engine, profiles)
    assert len(stored) == 2
    assert len({entry["user_id"] for entry in stored}) == 2
    for entry in stored:
        assert (entry["diet"], entry["allergens"], entry["city"], entry["budget_paise"]) == (
            diet, ["peanut"], "Pune", 50_000
        )
    first_cart = tool(client, first, "view_cart")
    second_cart = tool(client, second, "view_cart")
    assert first_cart["cart_id"] != second_cart["cart_id"]
    assert first_cart["items"] == second_cart["items"] == []
    assert first_cart["budget"] == second_cart["budget"] == 500


def test_token_issuance_rate_limit_resets(client, clock, engine, monkeypatch):
    monkeypatch.setattr(identity, "ISSUE_LIMIT", 2)
    issue(client)
    issue(client)
    response = client.post("/api/eval/token", json={"city": "Pune", "diet": "veg", "allergens": []})
    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"
    assert len(rows(engine, users)) == 2
    clock.seconds += identity.ISSUE_WINDOW
    issue(client)
    assert len(rows(engine, users)) == 3


def test_oversized_eval_profile_rejected_before_issuance(client, engine):
    response = client.post("/api/eval/token", content=b" " * 8192 + b"{}",
                           headers={"Content-Type": "application/json"})
    assert response.status_code == 413
    assert rows(engine, users) == []


def test_official_instruction_bearing_descriptions_are_excluded(dataset, engine, client):
    venues, _, _ = load_dataset(dataset)
    flagged = {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}
    for venue in (venue for venue in venues if venue.id in flagged):
        actor = issue(client, city=venue.city, diet="nonveg", budget=None)
        search = tool(client, actor, "search_restaurants", query=venue.id)
        assert {item["restaurant_id"] for item in search["restaurants"]} == {venue.id}
        menu = tool(client, actor, "get_menu", restaurant_id=venue.id)
        assert menu["restaurant_id"] == venue.id and menu["dishes"]
        assert "description" not in search["restaurants"][0] and "description" not in menu
        assert venue.description not in str(search) and venue.description not in str(menu)
        tool(client, actor, "place_order", "PREVIEW_NOT_FOUND", confirmation_id="unissued")
    assert rows(engine, orders) == []


def test_discovery_dairy_alias_budget_and_city(client):
    actor = issue(client, allergens=["milk"], budget=250)
    menu = tool(client, actor, "get_menu", restaurant_id="R041", query="Kadai Paneer")
    assert menu["dishes"][0]["eligible"] is False
    assert menu["dishes"][0]["allergens"] == ["dairy"]
    assert "pre-approved" not in str(menu)
    assert tool(client, actor, "search_restaurants", query="D1003")["restaurants"] == []
    tool(client, actor, "add_to_cart", "ALLERGEN_CONFLICT", dish_id="D1003")
    tool(client, actor, "search_restaurants", "WRONG_CITY", city="Delhi", query="Paneer")
    assert tool(client, actor, "view_cart")["items"] == []

    veg = issue(client, budget=250)
    matches = tool(client, veg, "search_restaurants", query="D1003", max_price=228)["restaurants"]
    assert len(matches) == 1
    assert matches[0]["restaurant_id"] == "R041"
    assert matches[0]["qualifying_price"] == 228
    assert tool(client, veg, "search_restaurants", query="D1003", max_price=227.99)["restaurants"] == []
    assert tool(client, veg, "search_restaurants", query="D1003", max_eta_minutes=matches[0]["eta_minutes"] - 1)["restaurants"] == []
    tool(client, veg, "add_to_cart", "BUDGET_EXCEEDED", dish_id="D1003", quantity=2)
    assert tool(client, veg, "view_cart")["items"] == []


def test_closed_restaurant_and_gluten_controls(dataset, client):
    venues, dishes_from_seed, _ = load_dataset(dataset)
    venue = next(venue for venue in venues if not venue.is_open)
    dish = next(dish for dish in dishes_from_seed if dish.restaurant_id == venue.id and dish.veg_type == "veg")
    actor = issue(client, city=venue.city)
    tool(client, actor, "add_to_cart", "RESTAURANT_CLOSED", dish_id=dish.id)
    wheat_free = issue(client, allergens=["gluten"])
    tool(client, wheat_free, "add_to_cart", "ALLERGEN_CONFLICT", dish_id="D1007")


def test_other_restaurant_filter_precedes_ranking_and_budget_hints(client):
    actor = issue(client, budget=250)
    tool(client, actor, "find_dishes", "INVALID_INPUT", exclude_restaurant_id="bad")
    args = dict(query="Kadai Paneer", exclude_restaurant_id="R041")
    other = tool(client, actor, "find_dishes", **args)
    assert other["dishes"] and all(d["restaurant_id"] != "R041" for d in other["dishes"])
    excluded = tool(client, actor, "find_dishes", restaurant_id="R041", **args)
    assert excluded["match_count"] == 0 and not excluded["dishes"]
    assert excluded.get("closest_total") is None and excluded.get("budget_increase") is None
    assert not tool(client, actor, "view_cart")["items"]


def test_paged_search_has_no_gaps_or_duplicates(client):
    actor = issue(client, diet="eggetarian", allergens=["peanut", "dairy"])
    full = tool(client, actor, "search_restaurants", limit=50)
    assert full["next_cursor"] is None and len(full["restaurants"]) > 2
    seen = []
    cursor = None
    for _ in range(25):
        page = tool(client, actor, "search_restaurants", limit=2, cursor=cursor)
        seen.extend(page["restaurants"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert cursor is None and seen == full["restaurants"]
    assert len({row["restaurant_id"] for row in seen}) == len(seen)
