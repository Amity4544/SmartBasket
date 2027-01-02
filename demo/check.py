"""Check the SmartBasket demo and report intermittent network failures."""
import argparse
import json
import sys
from datetime import datetime, timezone
from http.client import IncompleteRead, RemoteDisconnected
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8001"
MAX_RETRIES = 2
RETRYABLE = (RemoteDisconnected, ConnectionResetError, ConnectionAbortedError, TimeoutError, IncompleteRead)
READ_ONLY_POSTS = {"/api/v1/profiles/guest", "/api/v1/basket/shelves"}
retries = 0


def get(path, body=None, expected=200):
    global retries
    data = None if body is None else json.dumps(body).encode()
    # Both POST endpoints compute recommendations without saving changes.
    limit = MAX_RETRIES if body is None or path in READ_ONLY_POSTS else 0
    for attempt in range(limit + 1):
        req = Request(BASE + path, data=data, headers={"Content-Type": "application/json"})
        label = f"{req.get_method()} {path}"
        try:
            with urlopen(req, timeout=30) as response:
                if response.status != expected:
                    raise RuntimeError(f"{label} returned {response.status}, expected {expected}")
                return response.read()
        except HTTPError as error:
            error.close()
            if error.code == expected:
                return b""
            raise RuntimeError(f"{label} returned HTTP {error.code}, expected {expected}") from error
        except (URLError, *RETRYABLE) as error:
            reason = getattr(error, "reason", error)
            stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
            message = f"{stamp} {label} attempt {attempt + 1}: {reason}"
            if attempt == limit or not isinstance(reason, RETRYABLE):
                raise RuntimeError(message) from error
            retries += 1
            delay = 2 ** attempt
            print(f"{message}. Retrying in {delay}s", flush=True)
            sleep(delay)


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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", nargs="?", default=BASE)
    parser.add_argument("--strict", action="store_true", help="Fail on the first disconnect")
    args = parser.parse_args()
    BASE = args.url.rstrip("/")
    if args.strict:
        MAX_RETRIES = 0
    try:
        main()
    except (RuntimeError, OSError) as error:
        sys.exit(f"FAILED: {error}")
    if retries:
        print(f"Checks passed after {retries} network retries. Connection was intermittent.")
    else:
        print("All checks passed without retries.")
