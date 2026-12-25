from contextlib import closing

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
