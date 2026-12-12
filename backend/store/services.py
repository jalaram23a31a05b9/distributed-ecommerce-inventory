"""Stock invariants are enforced in PostgreSQL, never in the search cache."""
from collections import defaultdict
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from .models import Allocation, Movement, Order, OrderEvent, Product, Stock


class Problem(Exception):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def adjust(stock, action, actor=None, delta=0, reserved=0, order=None, reference=None):
    # Caller holds this balance's row lock or created it in the current transaction.
    stock.on_hand += delta
    stock.held += reserved
    if not 0 <= stock.held <= stock.on_hand <= 2_147_483_647:
        raise Problem("Insufficient free units or warehouse capacity exceeded")
    stock.save(update_fields=["on_hand", "held"])
    Movement.objects.create(stock=stock, action=action, actor=actor, order=order,
                            delta=delta, held_delta=reserved, on_hand=stock.on_hand,
                            held=stock.held, reference=reference)


def lock_stock(query):
    # The same global order is used for transfers, checkout and releasing holds.
    return list(query.select_for_update().order_by("product_id", "warehouse_id"))


@transaction.atomic
def reserve(buyer, key, cart):
    """cart maps product IDs to validated positive quantities."""
    fingerprint = sha256(repr(sorted(cart.items())).encode()).hexdigest()
    # Concurrent retries from one buyer must see the first committed result.
    get_user_model().objects.select_for_update().get(pk=buyer.pk)
    previous = Order.objects.filter(buyer=buyer, key=key).first()
    if previous:
        if previous.fingerprint != fingerprint:
            raise Problem("This request key already belongs to a different cart")
        return previous, False

    balances = defaultdict(list)
    for row in lock_stock(Stock.objects.filter(product_id__in=cart)):
        balances[row.product_id].append(row)
    products = Product.objects.in_bulk(cart)
    if len(products) != len(cart):
        raise Problem("Unknown product", 404)
    plan = []
    for pid, quantity in sorted(cart.items()):
        # Use the largest free balance first, then warehouse ID for stable ties.
        for row in sorted(balances[pid], key=lambda x: (-x.available, x.warehouse_id)):
            amount = min(quantity, row.available)
            if amount:
                plan.append((row, amount, products[pid]))
                quantity -= amount
            if not quantity:
                break
        if quantity:
            raise Problem(f"Insufficient stock for {products[pid].name}. Refresh your cart.")

    order = Order.objects.create(
        buyer=buyer, key=key, fingerprint=fingerprint,
        total=sum(p.price * count for _, count, p in plan),
        expires_at=timezone.now() + timedelta(minutes=settings.HOLD_MINUTES),
    )
    for row, count, product in plan:
        adjust(row, "HOLD", buyer, reserved=count, order=order)
        Allocation.objects.create(order=order, stock=row, quantity=count, unit_price=product.price,
                                  product_name=product.name, sku=product.sku)
    OrderEvent.objects.create(order=order, status=order.status)
    return order, True


@transaction.atomic
def transition(order_id, action, actor=None):
    """Only the periodic expiry task calls this without an actor."""
    orders = Order.objects.select_for_update()
    if actor is not None and not actor.is_staff:
        orders = orders.filter(buyer=actor)
    order = orders.filter(pk=order_id).first()
    if order is None:
        raise Problem("Order not found", 404)
    if actor is None and action != "expire":
        raise Problem("Authentication required", 401)
    if actor is not None:
        allowed = {"ship", "deliver"} if actor.is_staff else {"confirm", "cancel"}
        if action not in allowed:
            raise Problem("This role cannot perform that action", 403)

    now = timezone.now()
    if action == "expire" and (order.status != "HELD" or order.expires_at > now):
        return order
    if order.status == "HELD" and order.expires_at <= now:
        action = "expire"
    steps = {
        ("HELD", "confirm"): "CONFIRMED", ("HELD", "cancel"): "CANCELLED",
        ("HELD", "expire"): "EXPIRED", ("CONFIRMED", "ship"): "SHIPPED",
        ("SHIPPED", "deliver"): "DELIVERED",
    }
    target = steps.get((order.status, action))
    if not target:
        raise Problem("Order status changed. Refresh and try again.")
    if order.status == "HELD":
        amounts = dict(order.allocations.values_list("stock_id", "quantity"))
        for row in lock_stock(Stock.objects.filter(pk__in=amounts)):
            count = amounts[row.pk]
            adjust(row, action.upper(), actor, delta=-count if action == "confirm" else 0,
                   reserved=-count, order=order)
    order.status = target
    if target == "CONFIRMED":
        order.confirmed_at = now
    order.save(update_fields=["status", "confirmed_at"])
    OrderEvent.objects.create(order=order, status=target)
    return order


@transaction.atomic
def replenish(actor, source, quantity, destination=None):
    if not actor.is_staff:
        raise Problem("Staff access required", 403)
    ids = {source} if destination is None else {source, destination}
    rows = {r.pk: r for r in lock_stock(Stock.objects.filter(pk__in=ids))}
    if len(rows) != len(ids):
        raise Problem("Stock row not found", 404)
    if destination is None:
        adjust(rows[source], "RESTOCK", actor, delta=quantity)
        return
    if source == destination or rows[source].product_id != rows[destination].product_id:
        raise Problem("Choose another warehouse for the same product", 400)
    reference = uuid4()
    adjust(rows[source], "TRANSFER_OUT", actor, delta=-quantity, reference=reference)
    adjust(rows[destination], "TRANSFER_IN", actor, delta=quantity, reference=reference)
