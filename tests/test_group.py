from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from threading import Barrier

from fastapi.testclient import TestClient

from test_web_agent import ORIGIN, signup, web


def test_guest_choice_needs_host_and_expires(web, clock):
    host, _ = web
    headers = signup(host)
    assert host.post("/api/group", headers=headers).status_code == 409
    cart = host.post("/api/cart/items", json={"dish_id": "D1003"}, headers=headers).json()
    invite = host.post("/api/group", headers=headers).json()

    with closing(TestClient(host.app, base_url=ORIGIN)) as guest:
        friend = signup(guest, "guest@example.test")
        def visit(**extra):
            return guest.post("/api/group/visit", headers=friend, json=invite | extra)

        assert guest.post("/api/group/visit", json=invite).status_code == 403
        assert visit(dish_id="D0001").status_code == 409
        assert visit(dish_id="D1003").json()["selected"]
        assert visit(dish_id="D1003").json()["selected"]
        assert not guest.get("/api/group").json()["active"]
        assert not guest.get("/api/cart").json()["items"]
        assert host.get("/api/cart").json() == cart
        choice, = host.get("/api/group").json()["choices"]
        assert "guest" not in choice
        args = dict(dish_id=choice["dish_id"], request_id=choice["request_id"], expected_version=cart["version"])
        for _ in range(2):
            result = host.post("/api/cart/items", json=args, headers=headers).json()
            assert result["items"][0]["quantity"] == 2
        assert not host.get("/api/group").json()["choices"]
        assert not host.get("/api/orders").json()
        invite = host.post("/api/group", headers=headers).json()
        clock.seconds += 1801
        assert visit().status_code == 404
        invite = host.post("/api/group", headers=headers).json()
        host.delete("/api/group", headers=headers).raise_for_status()
        assert visit().status_code == 404


def test_concurrent_group_capacity_and_invitation_rotation(web):
    host, _ = web
    headers = signup(host)
    cart = host.post("/api/cart/items", json={"dish_id": "D1003"}, headers=headers).json()
    first = host.post("/api/group", headers=headers).json()
    invite = host.post("/api/group", headers=headers).json()
    with ExitStack() as stack:
        guests = []
        for i in range(13):
            guest = stack.enter_context(closing(TestClient(host.app, base_url=ORIGIN, client=(f"guest-{i}", 5000))))
            guests.append((guest, signup(guest, f"friend{i}@example.test")))
        visitor, csrf = guests[0]
        assert visitor.post("/api/group/visit", headers=csrf, json=first).status_code == 404
        assert host.post("/api/group/visit", headers=headers, json=invite).status_code == 404
        assert visitor.post("/api/group/visit", headers=csrf, json={"invite": "x"}).status_code == 422

        def choose(index):
            client, auth = guests[index]
            barrier.wait(timeout=15)
            return client.post("/api/group/visit", headers=auth, json=invite | {"dish_id": "D1003"}).status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            barrier = Barrier(2)
            assert list(pool.map(choose, [0, 0])) == [200, 200]
            assert len(host.get("/api/group").json()["choices"]) == 1
            barrier = Barrier(4)
            results = list(pool.map(choose, range(1, 13)))
        assert results.count(200) == 11 and results.count(409) == 1
        choices = host.get("/api/group").json()["choices"]
        assert len({item["request_id"] for item in choices}) == len(choices) == 12
        assert host.get("/api/cart").json() == cart
        line = cart["items"][0]["line_id"]
        host.delete(f"/api/cart/items/{line}?expected_version={cart['version']}", headers=headers).raise_for_status()
        host.post("/api/cart/items", json={"dish_id": "D1003"}, headers=headers).raise_for_status()
        assert visitor.post("/api/group/visit", headers=csrf, json=invite).status_code == 404
        fresh = host.post("/api/group", headers=headers).json()
        quote = host.post("/api/orders/preview", headers=headers, json={}).json()
        approval = {"confirmation_id": quote["confirmation_id"]}
        for _ in range(2):
            assert host.post("/api/orders", headers=headers, json=approval).json()["order_id"]
        assert len(host.get("/api/orders").json()) == 1
        assert visitor.post("/api/group/visit", headers=csrf, json=fresh).status_code == 404
