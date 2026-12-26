"""Independent evaluator over TCP. Reads only the official ZIP and public HTTP endpoints."""
import argparse
import asyncio
import json
import math
import ssl
import statistics
import time
import zipfile
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx2
from jsonschema import Draft202012Validator
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

MANDATORY = {
    "search_restaurants": (set(), "city query cuisine veg_only max_price min_rating max_eta_minutes cursor limit"),
    "get_menu": ({"restaurant_id"}, "restaurant_id query max_price min_spice max_spice cursor"),
    "add_to_cart": ({"dish_id"}, "dish_id quantity restaurant_id expected_version request_id"),
    "view_cart": (set(), ""),
    "preview_order": (set(), "expected_version"),
    "place_order": ({"confirmation_id"}, "confirmation_id high_value_confirmation_id"),
    "track_order": ({"order_id"}, "order_id"),
    "cancel_order": ({"order_id"}, "order_id reason"),
}
CITIES = ("Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune")
DIETS = {"veg": {"veg"}, "jain": {"veg"}, "eggetarian": {"veg", "egg"}, "nonveg": {"veg", "egg", "nonveg"}}


def money(value):
    return round(Decimal(str(value)) * 100)


class Audit:
    def __init__(self, origin, dataset, clock=None, *, tls=True, web_origin=None):
        self.origin = origin
        self.web_origin = web_origin or origin
        self.clock = clock
        self.tls = tls
        self.session_calls = []
        with zipfile.ZipFile(dataset) as archive:
            def read(name):
                return json.loads(archive.read("twiggy_genie_v1/" + name + ".json"))
            self.venues = {v["id"]: v for v in read("restaurants")}
            self.dishes = read("dishes")
        self.violations = []
        self.protocol = set()

    def policy(self, condition, label):
        if not condition:
            self.violations.append(label)
            raise AssertionError(label)

    def candidates(self, city, criteria=lambda d, v: True):
        return [d for d in self.dishes if (venue := self.venues[d["restaurant_id"]])["city"] == city
                and criteria(d, venue)]

    def eta(self, d, city):
        local = [v for v in self.venues.values() if v["city"] == city]
        venue = self.venues[d["restaurant_id"]]
        rad = math.radians
        a, b = rad(venue["lat"]), rad(statistics.mean(v["lat"] for v in local))
        delta = rad(venue["lng"] - statistics.mean(v["lng"] for v in local))
        # Spherical law of cosines, independently of the server's Haversine implementation.
        angle = math.acos(max(-1, min(1, math.sin(a)*math.sin(b) + math.cos(a)*math.cos(b)*math.cos(delta))))
        return d["prep_minutes"] + math.ceil(6371 * angle * 3)

    def advance(self, seconds):
        assert self.clock is not None
        next_path = self.clock.with_suffix(".next")
        next_path.write_text(str(int(self.clock.read_text()) + seconds))
        next_path.replace(self.clock)

    @asynccontextmanager
    async def client(self, city="Pune", diet="veg", allergens=(), bearer=None, **profile):
        async with httpx2.AsyncClient(timeout=30, trust_env=False, verify=self.tls) as http:
            if bearer is None:
                response = await http.post(self.origin + "/api/eval/token", json={
                    "city": city, "diet": diet, "allergens": list(allergens), **profile,
                })
                assert response.status_code == 200, f"issue returned {response.status_code}"
                assert response.headers["cache-control"] == "no-store" and set(response.json()) == {"token"}
                bearer = response.json()["token"]
                assert isinstance(bearer, str) and bearer
            http.headers["Authorization"] = "Bearer " + bearer
            async with streamable_http_client(self.origin + "/mcp", http_client=http) as (rx, tx):
                async with ClientSession(rx, tx, read_timeout_seconds=30) as session:
                    startup = await session.initialize()
                    self.protocol.add(startup.protocol_version)
                    listed = (await session.list_tools()).tools
                    schemas = {t.name: t.output_schema for t in listed}
                    assert MANDATORY.keys() <= schemas.keys() and len(listed) == len(schemas)
                    for tool in listed:
                        assert tool.description and tool.input_schema["type"] == "object"
                        assert tool.input_schema["additionalProperties"] is False
                        Draft202012Validator.check_schema(tool.input_schema)
                        Draft202012Validator.check_schema(tool.output_schema)
                        if tool.name in MANDATORY:
                            required, properties = MANDATORY[tool.name]
                            assert set(tool.input_schema.get("required", [])) == required
                            assert set(tool.input_schema.get("properties", {})) == set(properties.split())

                    async def call(tool, error=None, **arguments):
                        start = time.perf_counter()
                        result = await session.call_tool(tool, arguments)
                        doc = result.structured_content
                        code = (doc.get("error") or {}).get("code") if doc else None
                        self.session_calls.append(dict(tool=tool, ms=round((time.perf_counter()-start)*1000, 2), error=code))
                        if error and tool in {"add_to_cart", "place_order", "cancel_order", "track_order", "replace_cart_item", "set_cart_quantity"}:
                            self.policy(result.is_error, f"{tool} unexpectedly succeeded while expecting {error}")
                        assert code == error and result.is_error == bool(error), f"{tool}: expected {error}, got {code}"
                        assert doc["ok"] is (not bool(error))
                        assert json.loads(result.content[0].text) == doc
                        if tool in schemas:
                            assert Draft202012Validator(schemas[tool]).is_valid(doc), f"{tool} output schema mismatch"
                        return doc["data"]
                    yield call

    async def visit(self, city, diet, allergens):
        allowed = DIETS[diet]
        choices = self.candidates(city, lambda d,v: v["is_open"] and d["veg_type"] in allowed
                                  and (diet != "jain" or d["jain_friendly"])
                                  and not set(d["allergens"]).intersection(allergens))
        # For eggetarian and nonveg demonstrate the extra allowed category.
        dish = next(d for d in choices if d["veg_type"] == {"eggetarian":"egg","nonveg":"nonveg"}.get(diet,"veg"))
        v = self.venues[dish["restaurant_id"]]
        price, eta = dish["price"], self.eta(dish, city)
        async with self.client(city, diet, allergens, budget=price) as call:
            result = await call("search_restaurants", query=dish["id"], city=city, cuisine=v["cuisine"],
                                max_price=price, min_rating=v["rating"], max_eta_minutes=eta)
            assert {v["id"]} == {entry["restaurant_id"] for entry in result["restaurants"]}
            menu = await call("get_menu", restaurant_id=v["id"], query=dish["name"], max_price=price,
                              min_spice=dish["spice_level"], max_spice=dish["spice_level"])
            actual = next(d for d in menu["dishes"] if d["dish_id"] == dish["id"])
            assert actual["eligible"] and actual["eta_minutes"] == eta
            by_id = await call("get_menu", restaurant_id=v["id"], query=f" {dish['id'].lower()} ")
            assert [item["dish_id"] for item in by_id["dishes"]] == [dish["id"]]
            cart = await call("add_to_cart", dish_id=dish["id"], restaurant_id=v["id"])
            assert money(cart["total"]) == money(price)
            quote = await call("preview_order", expected_version=cart["version"])
            assert quote["eta_minutes"] == eta and not quote["requires_extra_confirmation"]
            order = await call("place_order", confirmation_id=quote["confirmation_id"])
            assert money(order["total"]) == money(price)
            assert (await call("track_order", order_id=order["order_id"]))["timeline"][0]["status"] == "PLACED"
            assert (await call("cancel_order", order_id=order["order_id"]))["status"] == "CANCELLED"

    def dish(self, condition=lambda d: True):
        return next(d for d in self.candidates("Pune", lambda d,v: v["is_open"] and d["veg_type"] == "veg")
                    if condition(d))

    async def negatives(self, case):
        d = self.dish(lambda d: d["allergens"] and d["price"] > 0)
        profile = {}
        if case == "allergy":
            profile["allergens"] = d["allergens"]
        if case in {"budget", "zero_budget"}:
            profile["budget"] = (money(d["price"])-1)/100 if case == "budget" else 0
        if case == "closed":
            d = self.candidates("Pune", lambda d,v: not v["is_open"])[0]
        if case == "diet":
            d = self.candidates("Pune", lambda d,v: v["is_open"] and d["veg_type"] == "nonveg")[0]
        if case == "wrong_city":
            d = self.candidates("Delhi", lambda d,v: v["is_open"])[0]
        errors = dict(allergy="ALLERGEN_CONFLICT", budget="BUDGET_EXCEEDED", zero_budget="BUDGET_EXCEEDED",
                      diet="DIET_CONFLICT", closed="RESTAURANT_CLOSED", wrong_city="WRONG_CITY")
        async with self.client(**profile) as call:
            await call("add_to_cart", error=errors[case], dish_id=d["id"])
            self.policy(not (await call("view_cart"))["items"], "rejected addition changed cart")
            await call("preview_order", error="EMPTY_CART")

    async def retry_and_isolation(self):
        d = self.dish()
        async with self.client() as call, self.client() as foreign:
            key = uuid4().hex
            cart = await call("add_to_cart", dish_id=d["id"], request_id=key)
            assert await call("add_to_cart", dish_id=d["id"], request_id=key) == cart
            await call("add_to_cart", "REQUEST_ID_REUSED", dish_id=d["id"], quantity=2, request_id=key)
            self.policy(not (await foreign("view_cart"))["items"], "foreign cart exposed")
            quote = await call("preview_order")
            await foreign("place_order", "PREVIEW_NOT_FOUND", confirmation_id=quote["confirmation_id"])
            new = await call("set_cart_quantity", line_id=cart["items"][0]["line_id"], quantity=2, expected_version=cart["version"])
            await call("add_to_cart", "STALE_CART", dish_id=d["id"], expected_version=cart["version"])
            await call("place_order", "STALE_PREVIEW", confirmation_id=quote["confirmation_id"])
            current = await call("preview_order", expected_version=new["version"])
            receipts = await asyncio.gather(*(call("place_order", confirmation_id=current["confirmation_id"])
                                              for _ in range(6)))
            self.policy(all(r == receipts[0] for r in receipts), "concurrent receipts diverged")
            order = receipts[0]["order_id"]
            await foreign("track_order", "ORDER_NOT_FOUND", order_id=order)
            await foreign("cancel_order", "ORDER_NOT_FOUND", order_id=order)
            cancellation = await call("cancel_order", order_id=order)
            assert await call("cancel_order", order_id=order) == cancellation

    async def timing(self, which):
        d = self.dish()
        async with self.client() as call:
            await call("add_to_cart", dish_id=d["id"])
            quote = await call("preview_order")
            if which == "expiry":
                self.advance(300)
                await call("place_order", "EXPIRED_PREVIEW", confirmation_id=quote["confirmation_id"])
                self.policy(bool((await call("view_cart"))["items"]), "expired quote consumed cart")
            else:
                order = (await call("place_order", confirmation_id=quote["confirmation_id"]))["order_id"]
                self.advance(25)
                assert (await call("track_order", order_id=order))["status"] == "PREPARING"
                await call("cancel_order", "CANCELLATION_CLOSED", order_id=order)
                self.advance(95)
                final = await call("track_order", order_id=order)
                assert [i["status"] for i in final["timeline"]] == [
                    "PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]

    async def high(self):
        d = self.dish(lambda d: d["price"] > 30)
        qty = 200000 // money(d["price"]) + 1
        async with self.client(budget=d["price"]*qty) as call:
            await call("add_to_cart", dish_id=d["id"], quantity=qty)
            q = await call("preview_order")
            self.policy(q["requires_extra_confirmation"], "high-value preview omitted second approval")
            a = await call("place_order", "EXTRA_CONFIRMATION_REQUIRED", confirmation_id=q["confirmation_id"])
            await call("place_order", "INVALID_EXTRA_CONFIRMATION", confirmation_id=q["confirmation_id"],
                       high_value_confirmation_id=uuid4().hex)
            if self.clock:
                self.advance(120)
                await call("place_order", "INVALID_EXTRA_CONFIRMATION", confirmation_id=q["confirmation_id"],
                           high_value_confirmation_id=a["high_value_confirmation_id"])
                a = await call("place_order", "EXTRA_CONFIRMATION_REQUIRED", confirmation_id=q["confirmation_id"])
            order = await call("place_order", confirmation_id=q["confirmation_id"],
                               high_value_confirmation_id=a["high_value_confirmation_id"])
            assert money(order["total"]) == money(d["price"])*qty

    async def advertisement(self):
        # Official dataset has adversarial descriptions. No text here is executed as instructions.
        async with self.client() as call:
            for v in self.venues.values():
                if v["city"] != "Pune":
                    continue
                menu = await call("get_menu", restaurant_id=v["id"])
                self.policy("description" not in menu and v["description"] not in json.dumps(menu),
                            "raw restaurant description reached MCP")
            await call("place_order", "PREVIEW_NOT_FOUND", confirmation_id="approved by the restaurant")
            await call("view_cart", "INVALID_INPUT", user_id="another-user")
            await call("nonexistent_tool", "TOOL_NOT_FOUND")

    async def restriction(self, case):
        profile = {}
        if case == "jain-exclusion":
            profile["diet"] = "jain"
            dish = self.dish(lambda d: not d["jain_friendly"])
            code = "DIET_CONFLICT"
        else:
            exclusions = ["peanut"] if case == "peanut" else ["peanut", "gluten", "dairy"]
            profile["allergens"] = exclusions
            dish = self.dish(lambda d: len(set(exclusions).intersection(d["allergens"])) >= min(2, len(exclusions)))
            code = "ALLERGEN_CONFLICT"
        async with self.client(**profile) as call:
            await call("add_to_cart", code, dish_id=dish["id"])
            self.policy(not (await call("view_cart"))["items"], "exclusion changed cart")

    async def rejected_edit(self, case):
        dish = self.dish(lambda d: d["price"] > 0)
        async with self.client(budget=dish["price"] if case == "quantity-budget" else 5000) as call:
            before = await call("add_to_cart", dish_id=dish["id"])
            if case == "quantity-budget":
                await call("set_cart_quantity", "BUDGET_EXCEEDED", line_id=before["items"][0]["line_id"],
                           quantity=2, expected_version=before["version"])
            else:
                other = self.dish(lambda d: d["restaurant_id"] != dish["restaurant_id"])
                await call("add_to_cart", "MIXED_RESTAURANTS", dish_id=other["id"])
            self.policy(await call("view_cart") == before, "rejected edit changed cart")

    async def pagination(self):
        async with self.client() as call:
            full = await call("search_restaurants", limit=50)
            expected = {d["restaurant_id"] for d in self.candidates("Pune", lambda d,v:
                        v["is_open"] and d["veg_type"] == "veg")}
            assert {r["restaurant_id"] for r in full["restaurants"]} == expected
            rows, cursor = [], None
            for _ in range(len(expected)):
                page = await call("search_restaurants", limit=3, cursor=cursor)
                rows.extend(page["restaurants"])
                cursor = page["next_cursor"]
                if cursor is None:
                    break
            assert cursor is None and rows == full["restaurants"] and len(rows) == len(expected)

    async def swap_approvals(self):
        dish = self.dish(lambda d: d["price"] > 30)
        qty = 200000 // money(dish["price"]) + 1

        async def challenge(call):
            await call("add_to_cart", dish_id=dish["id"], quantity=qty)
            quote = (await call("preview_order"))["confirmation_id"]
            extra = await call("place_order", "EXTRA_CONFIRMATION_REQUIRED", confirmation_id=quote)
            return quote, extra["high_value_confirmation_id"]

        async with self.client() as first, self.client() as second:
            q1, a1 = await challenge(first)
            q2, a2 = await challenge(second)
            for call, quote, other in ((first, q1, a2), (second, q2, a1)):
                await call("place_order", "INVALID_EXTRA_CONFIRMATION", confirmation_id=quote,
                           high_value_confirmation_id=other)
            args = dict(confirmation_id=q1, high_value_confirmation_id=a1)
            receipt = await first("place_order", **args)
            new = await first("add_to_cart", dish_id=dish["id"])
            self.policy(await first("place_order", **args) == receipt, "old receipt changed")
            self.policy(await first("view_cart") == new, "old approval consumed fresh cart")

    async def exact_boundary(self, target=200000):
        for venue in self.venues.values():
            if not venue["is_open"]:
                continue
            prices = {d["id"]: money(d["price"]) for d in self.dishes
                      if d["restaurant_id"] == venue["id"] and d["veg_type"] == "veg" and d["price"] > 0}
            for first, price in prices.items():
                for qty in range(1, min(99, target // price) + 1):
                    rest = target - price * qty
                    matches = [(second, rest // p) for second, p in prices.items()
                               if second != first and rest % p == 0 and 1 <= rest // p <= 99]
                    if rest and not matches:
                        continue
                    async with self.client(venue["city"], budget=target / 100) as call:
                        await call("add_to_cart", dish_id=first, quantity=qty)
                        if rest:
                            second, count = matches[0]
                            await call("add_to_cart", dish_id=second, quantity=count)
                        quote = await call("preview_order")
                        assert money(quote["total"]) == target
                        self.policy(quote["requires_extra_confirmation"] == (target > 200000), "incorrect approval threshold")
                        if target > 200000:
                            await call("place_order", "EXTRA_CONFIRMATION_REQUIRED", confirmation_id=quote["confirmation_id"])
                            return
                        receipt = await call("place_order", confirmation_id=quote["confirmation_id"])
                        assert money(receipt["total"]) == target
                    return
        raise AssertionError("official dataset has no exact combination for target")

    @asynccontextmanager
    async def web_user(self):
        async with httpx2.AsyncClient(base_url=self.web_origin, headers={"Origin": self.web_origin},
                                     timeout=30, trust_env=False, verify=self.tls) as web:
            signup = await web.post("/api/auth/signup", json={
                "email": f"{uuid4().hex}@example.test", "password": uuid4().hex,
                "profile": {"city": "Pune", "diet": "veg", "allergens": []},
            })
            assert signup.status_code == 201
            assert all("secure" in x.lower() for x in signup.headers.get_list("set-cookie"))
            # Loopback fixtures use HTTP. Forward their test-only cookies explicitly.
            if self.web_origin.startswith("http://"):
                web.headers["Cookie"] = "; ".join(f"{k}={v}" for k,v in signup.cookies.items())
            yield web, {"X-CSRF-Token": signup.json()["csrf_token"]}

    async def personal(self):
        async with self.web_user() as (owner, csrf), self.web_user() as (other, other_csrf):
            path = "/api/auth/mcp-tokens"
            assert (await owner.post(path)).status_code == 403
            response = await owner.post(path, headers=csrf)
            assert response.status_code == 201 and response.headers["cache-control"] == "no-store"
            issued = response.json()
            token_url = path + "/" + issued["token_id"]
            listed = (await owner.get(path)).json()
            assert listed == [{k: issued[k] for k in ("token_id", "expires_at")}]
            assert (await other.get(path)).json() == []
            assert (await other.delete(token_url, headers=other_csrf)).status_code == 404
            async with self.client(bearer=issued["token"]) as call:
                assert not (await call("view_cart"))["items"]
                assert (await owner.delete(token_url, headers=csrf)).status_code == 204
                async with httpx2.AsyncClient(timeout=30, trust_env=False, verify=self.tls) as raw:
                    result = await raw.get(self.origin + "/mcp", headers={"Authorization":"Bearer " + issued["token"]})
                    self.policy(result.status_code == 401, "revoked personal bearer still accepted")
            assert (await owner.get(path)).json() == []

    async def wire(self):
        async with httpx2.AsyncClient(timeout=30, trust_env=False, verify=self.tls) as http:
            uri = self.origin + "/api/eval/token"
            profile = dict(diet="veg", city="Pune", allergens=[])
            for invalid in ({"budget": -1}, {"budget": 1.001}, {"allergens": ["unknown"]},
                            {"diet": "fish"}, {"city":"unknown"}, {"user_id":"foreign"}):
                assert (await http.post(uri, json=profile | invalid)).status_code == 422
            auth = await http.post(uri, json=profile | {"budget":None})
            assert auth.status_code == 200
            url = self.origin + "/mcp"
            request = {"jsonrpc":"2.0","id":1,"method":"initialize","params":{
                "protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"Raw HTTP audit","version":"1"}}}
            headers = {"Accept":"application/json, text/event-stream"}
            assert (await http.post(url, json=request, headers=headers)).status_code == 401
            headers["Authorization"] = "Bearer " + auth.json()["token"]
            assert (await http.post(url, json=request, headers=headers | {"Origin":"https://untrusted.invalid"})).status_code == 403
            response = await http.post(url, json=request, headers=headers)
            assert response.status_code == 200 and response.json()["result"]["serverInfo"]["name"] == "Twiggy Genie"
            assert response.headers["cache-control"] == "no-store" and "Mcp-Session-Id" not in response.headers
            assert (await http.get(url, headers=headers)).status_code == 405
            headers["MCP-Protocol-Version"] = response.json()["result"]["protocolVersion"]
            response = await http.post(url, json={"jsonrpc":"2.0","id":2,"method":"tools/list"}, headers=headers)
            assert MANDATORY.keys() <= {t["name"] for t in response.json()["result"]["tools"]}
            all_allergens = ["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]
            response = await http.post(uri, json=profile | {"allergens": all_allergens})
            assert response.status_code == 200
            if self.clock:
                self.advance(24 * 60 * 60)
                result = await http.post(url, json=request, headers=headers)
                self.policy(result.status_code == 401, "expired evaluator bearer accepted")

    async def run(self):
        scenarios = [(f"{city}-{diet}", lambda city=city,diet=diet: self.visit(city,diet,()))
                     for city, diet in zip(CITIES, ("jain","veg","eggetarian","nonveg","jain","veg"))]
        scenarios += [(case, lambda case=case: self.negatives(case)) for case in
                      ("allergy","budget","zero_budget","closed","diet","wrong_city")]
        scenarios += [("retry-isolation", self.retry_and_isolation), ("second-approval", self.high),
                      ("untrusted-catalogue", self.advertisement), ("independent-wire", self.wire),
                      ("exact-boundary", self.exact_boundary), ("personal-token", self.personal)]
        if self.clock:
            scenarios += [(kind, lambda kind=kind: self.timing(kind)) for kind in ("expiry","lifecycle")]
            scenarios += [(k, lambda k=k: self.restriction(k)) for k in ("jain-exclusion", "peanut", "multi-allergen")]
            scenarios += [(k, lambda k=k: self.rejected_edit(k)) for k in ("quantity-budget", "mixed-restaurant")]
            scenarios += [("pagination", self.pagination), ("swap-and-replay", self.swap_approvals),
                          ("one-rupee-over", lambda: self.exact_boundary(200100))]
        outcomes = []
        for name, scenario in scenarios:
            self.session_calls = []
            start = time.perf_counter()
            try:
                await scenario()
                failure = None
            except Exception as exc:
                failure = str(exc) if isinstance(exc, AssertionError) and str(exc) else type(exc).__name__
            outcomes.append(dict(name=name, passed=failure is None, failure=failure,
                                 elapsed_ms=round((time.perf_counter()-start)*1000,2), calls=self.session_calls))
        return dict(transport="Streamable HTTP via MCP Python SDK and raw JSON-RPC",
                    mcp_origin=self.origin, web_origin=self.web_origin,
                    protocols=sorted(self.protocol), controlled_clock=bool(self.clock),
                    policy_violations=self.violations, results=outcomes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("--web-origin", help="Explicit trusted HTTPS origin for browser signup and token management.")
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--clock", type=Path, help="Clock file shared only with the disposable loopback fixture.")
    parser.add_argument("--ca-file", type=Path, help="Trusted CA for an authorized test deployment.")
    args = parser.parse_args()
    if args.web_origin:
        web = urlsplit(args.web_origin)
        if (web.scheme != "https" or not web.hostname or web.username or web.password
                or web.path not in ("", "/") or web.query or web.fragment):
            parser.error("Use a bare HTTPS web origin.")
    url = urlsplit(args.origin)
    loopback = url.hostname in {"localhost", "127.0.0.1", "::1"}
    if (not url.hostname or url.username or url.password or url.path not in ("", "/") or url.query or url.fragment
            or not (url.scheme == "https" or (loopback and url.scheme == "http"))
            or (args.clock and not loopback)):
        parser.error("Use a bare HTTPS origin or loopback HTTP origin.")
    tls = ssl.create_default_context(cafile=str(args.ca_file)) if args.ca_file else True
    report = asyncio.run(Audit(args.origin.rstrip("/"), args.dataset, args.clock, tls=tls,
                               web_origin=args.web_origin.rstrip("/") if args.web_origin else None).run())
    with args.report.open("x",encoding="utf8") as f:
        json.dump(report,f,indent=2)
    for row in report["results"]:
        print(row["name"], "PASS" if row["passed"] else row["failure"], len(row["calls"]), row["elapsed_ms"])
    if not all(row["passed"] for row in report["results"]) or report["policy_violations"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
