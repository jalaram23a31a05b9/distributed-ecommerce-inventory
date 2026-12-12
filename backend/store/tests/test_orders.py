from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import IntegrityError, close_old_connections, connections, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone
from redis.exceptions import ConnectionError

from store.catalog import connection, search
from store.models import Movement, Order, Product, Stock, Warehouse
from store.services import Problem, replenish, reserve, transition
from store.tasks import build_receipt, process_orders


def fixtures(case):
    user = get_user_model().objects
    case.alex = user.create_user("alex")
    case.sam = user.create_user("sam")
    case.manager = user.create_user("ops", is_staff=True)
    case.item = Product.objects.create(name="Arc headphones", category="Tech", sku="TE-01",
                                       price=3299, image=2, description="Graphite")
    case.a = Stock.objects.create(product=case.item, on_hand=1,
                                  warehouse=Warehouse.objects.create(name="Hyderabad", code="HYD"))
    case.b = Stock.objects.create(product=case.item, on_hand=0,
                                  warehouse=Warehouse.objects.create(name="Chennai", code="MAA"))
    case.cart = {case.item.pk: 1}


class CheckoutTests(TestCase):
    def setUp(self):
        fixtures(self)

    def test_reserve_then_charge_once(self):
        order, _ = reserve(self.alex, uuid4(), self.cart)
        self.a.refresh_from_db()
        self.assertEqual((self.a.on_hand, self.a.held, self.a.available), (1, 1, 0))
        transition(order.id, "confirm", self.alex)
        with self.assertRaises(Problem):
            transition(order.id, "confirm", self.alex)
        self.a.refresh_from_db()
        self.assertEqual((self.a.on_hand, self.a.held), (0, 0))
        self.assertEqual(order.total, 3299)

    def test_split_largest_first(self):
        self.b.on_hand = 3
        self.b.save()
        order, _ = reserve(self.alex, uuid4(), {self.item.pk: 4})
        lines = order.allocations.order_by("pk").values_list("stock_id", "quantity")
        self.assertEqual(list(lines), [(self.b.id, 3), (self.a.id, 1)])
        self.assertEqual(order.total, 13196)

    def test_short_cart_and_retry_conflict(self):
        missing = Product.objects.create(name="Empty", sku="Z", price=100, image=1)
        with self.assertRaises(Problem):
            reserve(self.alex, uuid4(), {self.item.id: 1, missing.pk: 1})
        self.assertFalse(Order.objects.exists())
        self.assertFalse(Movement.objects.exists())
        key = uuid4()
        reserve(self.alex, key, self.cart)
        with self.assertRaises(Problem):
            reserve(self.alex, key, {self.item.id: 2})

    def test_receipt_uses_snapshot_and_handles_redelivery(self):
        order, _ = reserve(self.alex, uuid4(), self.cart)
        self.assertFalse(build_receipt(order.id))
        transition(order.pk, "confirm", self.alex)
        Product.objects.update(price=77)
        self.assertTrue(build_receipt(order.id))
        self.assertFalse(build_receipt(order.id))
        order.refresh_from_db()
        self.assertEqual(order.receipt["items"][0]["unit_price"], 3299)

    def test_cancel_and_expire_restore_only_once(self):
        order, _ = reserve(self.alex, uuid4(), self.cart)
        transition(order.id, "cancel", self.alex)
        other, _ = reserve(self.sam, uuid4(), self.cart)
        Order.objects.filter(pk=other.id).update(expires_at=timezone.now() - timedelta(seconds=1))
        process_orders()
        process_orders()
        other.refresh_from_db()
        self.a.refresh_from_db()
        self.assertEqual(other.status, "EXPIRED")
        self.assertEqual(self.a.available, 1)
        self.assertEqual(Movement.objects.filter(action="EXPIRE").count(), 1)

    def test_late_confirmation_cannot_buy_expired_units(self):
        order, _ = reserve(self.alex, uuid4(), self.cart)
        Order.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        result = transition(order.pk, "confirm", self.alex)
        self.assertEqual(result.status, "EXPIRED")
        self.assertIsNone(result.confirmed_at)
        self.a.refresh_from_db()
        self.assertEqual(self.a.available, 1)

    def test_transfer_checks_free_units_and_records_pair(self):
        reserve(self.alex, uuid4(), self.cart)
        with self.assertRaises(Problem):
            replenish(self.manager, self.a.id, 1, self.b.id)
        replenish(self.manager, self.a.id, 3)
        replenish(self.manager, self.a.id, 3, self.b.id)
        self.b.refresh_from_db()
        self.assertEqual(self.b.available, 3)
        moves = Movement.objects.exclude(reference=None)
        self.assertEqual(moves.count(), 2)
        self.assertEqual(len(set(moves.values_list("reference", flat=True))), 1)

    def test_database_constraint(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Stock.objects.filter(pk=self.a.id).update(held=2)


class ApiTests(TestCase):
    def setUp(self):
        fixtures(self)
        self.client.force_login(self.alex)

    def post(self, url, body, **headers):
        return self.client.post(url, body, content_type="application/json", **headers)

    def test_other_buyer_and_staff_permissions(self):
        order, _ = reserve(self.sam, uuid4(), self.cart)
        self.assertEqual(self.client.get("/api/orders").json()["orders"], [])
        self.assertEqual(self.post(f"/api/orders/{order.id}", {"action": "cancel"}).status_code, 404)
        self.assertEqual(self.client.get("/api/inventory").status_code, 403)
        self.assertEqual(self.post("/api/inventory/move", {"stock": self.a.id, "quantity": 1}).status_code, 403)

    def test_checkout_replay_and_fulfilment(self):
        key = {"HTTP_IDEMPOTENCY_KEY": str(uuid4())}
        body = {"items": [{"product": self.item.pk, "quantity": 1}]}
        first = self.post("/api/checkout", body, **key)
        self.assertEqual(first.status_code, 201)
        second = self.post("/api/checkout", body, **key)
        self.assertEqual(second.status_code, 200)
        pk = first.json()["order"]["id"]
        self.assertEqual(second.json()["order"]["id"], pk)
        url = f"/api/orders/{pk}"
        self.assertEqual(self.post(url, {"action": "ship"}).status_code, 403)
        self.assertEqual(self.post(url, {"action": "confirm"}).json()["order"]["status"], "CONFIRMED")
        self.client.force_login(self.manager)
        self.assertEqual(self.post(url, {"action": "deliver"}).status_code, 409)
        for action in ("ship", "deliver"):
            self.assertEqual(self.post(url, {"action": action}).status_code, 200)
        self.assertEqual(Order.objects.get(pk=pk).status, "DELIVERED")

    def test_bad_input(self):
        key = {"HTTP_IDEMPOTENCY_KEY": str(uuid4())}
        for qty in (-1, 0, "2", True, 101):
            body = {"items": [{"product": self.item.pk, "quantity": qty}]}
            self.assertEqual(self.post("/api/checkout", body, **key).status_code, 400)
        self.assertEqual(self.post("/api/checkout", {"items": []}).status_code, 400)
        self.assertFalse(Order.objects.exists())

    def test_session_csrf_and_signup(self):
        c = Client(enforce_csrf_checks=True)
        args = dict(content_type="application/json")
        identity = {"username": "demo", "password": uuid4().hex}
        self.assertEqual(c.post("/api/signup", identity, **args).status_code, 403)
        token = c.get("/api/session").json()["csrf"]
        args.update(HTTP_X_CSRFTOKEN=token)
        self.assertEqual(c.post("/api/signup", {**identity, "is_staff": True}, **args).status_code, 400)
        result = c.post("/api/signup", identity, **args).json()
        self.assertFalse(result["user"]["staff"])
        args.update(HTTP_X_CSRFTOKEN=result["csrf"])
        self.assertEqual(c.post("/api/logout", {}, **args).status_code, 200)
        self.assertEqual(c.get("/api/orders").status_code, 401)

    def test_warm_cache_does_not_reuse_availability(self):
        # A unique SKU makes the test independent of live catalog keys.
        sku = uuid4().hex[:16]
        Product.objects.filter(pk=self.item.id).update(sku=sku)
        self.assertTrue(connection().ping())
        self.assertEqual(search(sku, "")["cache"], "MISS")
        reserve(self.sam, uuid4(), self.cart)
        result = search(sku, "")
        self.assertEqual(result["cache"], "HIT")
        self.assertEqual(result["products"][0]["available"], 0)

    def test_redis_failure_falls_back_to_postgres(self):
        with patch("store.catalog.connection", side_effect=ConnectionError()):
            result = self.client.get("/api/products?q=graphite&category=tech").json()
        self.assertEqual(result["cache"], "BYPASS")
        self.assertEqual(result["products"][0]["sku"], "TE-01")


class ConcurrencyTests(TransactionTestCase):
    def setUp(self):
        fixtures(self)

    def race(self, *actions):
        gate = Barrier(len(actions))

        def attempt(action):
            close_old_connections()
            try:
                gate.wait(timeout=8)
                return action()
            except Problem as error:
                return error.status
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(actions)) as pool:
            return list(pool.map(attempt, actions))

    def test_two_buyers_one_unit(self):
        def buy(who):
            reserve(who, uuid4(), self.cart)
            return 201

        results = self.race(lambda: buy(self.alex), lambda: buy(self.sam))
        self.assertCountEqual(results, [201, 409])
        self.a.refresh_from_db()
        self.assertEqual((self.a.held, self.a.available, Order.objects.count()), (1, 0, 1))

    def test_repeated_request_reserves_once(self):
        key = uuid4()

        def retry():
            return reserve(self.alex, key, self.cart)[1]

        self.assertCountEqual(self.race(retry, retry), [True, False])
        self.assertEqual(Movement.objects.count(), 1)

    def test_concurrent_cashier_and_warehouse(self):
        result = self.race(lambda: reserve(self.sam, uuid4(), self.cart),
                           lambda: replenish(self.manager, self.a.id, 1, self.b.id))
        self.assertNotEqual(result[0], 409)
        rows = Stock.objects.all()
        self.assertEqual(sum(s.held for s in rows), 1)
        self.assertEqual(sum(s.on_hand for s in rows), 1)
        self.assertEqual(sum(s.available for s in rows), 0)

    def test_confirmation_and_cancellation_race(self):
        order, _ = reserve(self.alex, uuid4(), self.cart)
        outcomes = self.race(lambda: transition(order.id, "confirm", self.alex),
                             lambda: transition(order.id, "cancel", self.alex))
        self.assertEqual(outcomes.count(409), 1)
        order.refresh_from_db()
        self.a.refresh_from_db()
        self.assertEqual(self.a.held, 0)
        self.assertEqual(self.a.on_hand, int(order.status == "CANCELLED"))
