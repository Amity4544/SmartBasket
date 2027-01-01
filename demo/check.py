"""Smoke-test the demo locally or on Azure. No Azure credentials needed."""
import json
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8001"


def get(path, body=None, expected=200):
    data = None if body is None else json.dumps(body).encode()
    req = Request(BASE + path, data=data, headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=30) as response:
            if response.status != expected:
                raise RuntimeError(f"{path} returned {response.status}, expected {expected}")
            return response.read()
    except HTTPError as error:
        if error.code != expected:
            raise


def api(path, body=None):
    return json.loads(get("/api/v1/" + path, body))


def main():
    if not __debug__:
        raise SystemExit("Run without -O so that all checks execute.")
    for path in ("/", "/analytics"):
        assert b"<html" in get(path).lower(), path
    assert b"demo = true" in get("/store/js/mode.js")
    assert api("health") == {"status": "ok", "customers": 4}
    users = {row["user_id"] for row in api("profiles")}
    assert users == {1, 2, 3, 4}
    assert api("analytics/models")["test_metrics"]
    popular = api("profiles/guest", {})["popular"]
    ids = [item["product_id"] for item in popular[:2]]
    assert len(ids) == 2
    for user in sorted(users):
        assert api(f"profiles/random?exclude={user}")["user_id"] in users - {user}
        orders = api(f"customers/{user}/orders?limit=1")
        assert orders and orders[0]["items"]
        sections = api(f"recommendations/{user}")["sections"]
        assert all(sections[key] for key in ("personalized", "discovery", "buy_again"))
        shelves = api("basket/shelves", {"product_ids": ids, "user_id": user})
        assert shelves["discovery"]
        assert set(shelves) == {"paired", "similar", "discovery"}
    print("Guest, four fictional shoppers, baskets and offline metrics passed.")

    for path in ("customers/5", "customers/5/orders", "customers/5/analytics",
                 "recommendations/5", "discovery/5", f"products/{ids[0]}?user_id=5"):
        get("/api/v1/" + path, expected=404)
    get("/api/v1/basket/shelves", {"product_ids": ids, "user_id": 5}, expected=404)
    get("/api/v1/customers/164055", expected=404)
    print("Seven out-of-range requests and the original customer ID returned 404.")


if __name__ == "__main__":
    main()
