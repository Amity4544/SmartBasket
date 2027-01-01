"""Optional read-only checks. Start the storefront on port 8000 before running."""

import json
import sys
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8000"


def request(path, payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    req = Request(BASE + "/api/v1/" + path, data=body, headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=120) as response:
        return json.load(response)


def main():
    with urlopen(BASE + "/analytics", timeout=10) as page:
        assert b'Recommendation performance' in page.read()
    assert request("analytics/models")["test_metrics"]
    profiles = request("profiles")
    assert len({row["user_id"] for row in profiles}) == 4, "Expected four distinct profiles"
    user = profiles[0]["user_id"]
    assert request(f"profiles/random?exclude={user}")["user_id"] != user
    assert request(f"customers/{user}/orders?limit=1")
    assert request(f"recommendations/{user}")["sections"]["personalized"]
    guest = request("profiles/guest", {})
    assert guest["popular"] and not guest["viewed"]
    ids = [item["product_id"] for item in guest["popular"][:2]]
    shelves = request("basket/shelves", {"product_ids": ids, "user_id": user, "limit": 6})
    seen = set(ids)
    for key in ("paired", "similar"):
        assert len(shelves[key]) <= 6
        for item in shelves[key]:
            pid = item["product_id"]
            assert pid not in seen
            seen.add(pid)
            if key == "similar":
                product = request(f"products/{pid}?user_id={user}")["product"]
                assert product["purchases"] == 0
    print("Storefront checks passed.")
    print("Basket matches:", {key: len(rows) for key, rows in shelves.items()})


if __name__ == "__main__":
    try:
        main()
    except (OSError, AssertionError, KeyError, ValueError) as error:
        sys.exit(f"Check failed: {error!r}. Check the server console and installation steps.")
