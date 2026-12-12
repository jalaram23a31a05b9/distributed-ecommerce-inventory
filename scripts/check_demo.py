"""Exercise a fresh local demo over HTTP. Creates orders, so run on a disposable stack."""
import argparse
import json
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.cookiejar import CookieJar
from threading import Barrier
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler, Request


class Shopper:
    def __init__(self, base, username, password):
        self.base = base
        self.http = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
        self.token = self.request("session")["csrf"]
        self.token = self.request("login", dict(username=username, password=password))["csrf"]

    def request(self, path, data=None, key=None):
        req = Request(self.base + "/api/" + path)
        if data is not None:
            req.add_header("Content-Type", "application/json")
            req.add_header("X-CSRFToken", self.token)
            req.data = json.dumps(data).encode()
        if key:
            req.add_header("Idempotency-Key", key)
        with self.http.open(req, timeout=10) as response:
            return json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    base = f"http://127.0.0.1:{args.port}"
    password = os.environ["DEMO_PASSWORD"]
    users = [Shopper(base, name, password) for name in ("buyer", "buyer2")]
    manager = Shopper(base, "manager", password)
    product = users[0].request("products?q=TE-01")["products"][0]
    assert product["available"] == 1, "Run this on a fresh demo database"
    assert users[1].request("products?q=TE-01")["cache"] == "HIT"
    body = {"items": [{"product": product["id"], "quantity": 1}]}
    gate = Barrier(2)

    def reserve(shopper):
        key = str(uuid.uuid4())
        gate.wait(timeout=8)
        try:
            result = shopper.request("checkout", body, key)
            assert result["created"]
            assert not shopper.request("checkout", body, key)["created"]
            return result["order"]["id"]
        except HTTPError as exc:
            if exc.code != 409:
                raise
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(reserve, users))
    assert ids.count(None) == 1, ids
    print("Two HTTP buyers, one order, one conflict and one safe retry")
    buyer = users[1 if ids[0] is None else 0]
    order_id = next(i for i in ids if i)
    path = "orders/" + str(order_id)
    assert buyer.request(path, {"action": "confirm"})["order"]["status"] == "CONFIRMED"
    assert buyer.request("products?q=TE-01")["products"][0]["available"] == 0
    deadline = time.monotonic() + 70
    while time.monotonic() < deadline:
        order = next(o for o in buyer.request("orders")["orders"] if o["id"] == order_id)
        if order["receipt"]:
            assert order["receipt"]["total"] == product["price"]
            print("Celery generated", order["receipt"]["number"])
            break
        time.sleep(1)
    else:
        raise AssertionError("Worker did not produce a receipt")
    for action in ("ship", "deliver"):
        manager.request(path, {"action": action})
    assert buyer.request("orders")["orders"][0]["status"] == "DELIVERED"
    print("Manager fulfilment and buyer history verified")


if __name__ == "__main__":
    main()
