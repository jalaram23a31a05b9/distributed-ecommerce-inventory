import json
import re
from functools import wraps
from uuid import UUID

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, get_user_model
from django.db import IntegrityError, connection
from django.http import JsonResponse
from django.middleware.csrf import get_token

from .catalog import search
from .models import Movement, Order, Stock
from .services import Problem, replenish, reserve, transition


def csrf_error(request, reason=""):
    return JsonResponse({"error": "Refresh the page and try again."}, status=403)


def endpoint(methods, access="user"):
    def wrap(fn):
        @wraps(fn)
        def handle(request, **params):
            try:
                if request.method not in methods.split():
                    raise Problem("Method not allowed", 405)
                if access != "public" and not request.user.is_authenticated:
                    raise Problem("Please sign in", 401)
                if access == "staff" and not request.user.is_staff:
                    raise Problem("Manager access required", 403)
                if access == "buyer" and request.user.is_staff:
                    raise Problem("Use a buyer account to shop", 403)
                if request.method == "POST":
                    if request.content_type != "application/json":
                        raise Problem("JSON body required", 415)
                    try:
                        body = json.loads(request.body)
                    except (ValueError, UnicodeDecodeError):
                        raise Problem("Invalid JSON", 400) from None
                    if not isinstance(body, dict):
                        raise Problem("Expected a JSON object", 400)
                    request.data = body
                payload = fn(request, **params)
                response = payload if isinstance(payload, JsonResponse) else JsonResponse(payload)
            except Problem as exc:
                response = JsonResponse({"error": str(exc)}, status=exc.status)
            response["Cache-Control"] = "no-store"
            return response
        return handle
    return wrap


def positive(value, maximum=2_147_483_647):
    if type(value) is not int or not 1 <= value <= maximum:
        raise Problem(f"Enter a whole number between 1 and {maximum}", 400)
    return value


def session_data(request):
    account = request.user
    return {"user": {"name": account.username, "staff": account.is_staff}
            if account.is_authenticated else None,
            "csrf": get_token(request), "hold_minutes": settings.HOLD_MINUTES}


@endpoint("GET", "public")
def health(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM store_product LIMIT 1")
    return {"status": "ok", "demo": True}


@endpoint("GET", "public")
def session(request):
    return session_data(request)


@endpoint("POST", "public")
def sign_in(request, mode):
    body = request.data
    user, password = body.get("username"), body.get("password")
    if set(body) != {"username", "password"} or not isinstance(user, str) or not isinstance(password, str):
        raise Problem("Enter a username and password", 400)
    user = user.lower().strip()
    if not re.fullmatch(r"[a-z0-9_.-]{3,32}", user) or not 10 <= len(password) <= 128:
        raise Problem("Use a 3–32 character username and a 10–128 character password", 400)
    if mode == "signup":
        try:
            account = get_user_model().objects.create_user(username=user, password=password)
        except IntegrityError:
            raise Problem("Username already taken") from None
    else:
        account = authenticate(request, username=user, password=password)
        if account is None:
            raise Problem("Incorrect username or password", 401)
    login(request, account)
    return session_data(request)


@endpoint("POST")
def sign_out(request):
    logout(request)
    return session_data(request)


@endpoint("GET", "public")
def products(request):
    query = request.GET.get("q", "").strip().lower()
    category = request.GET.get("category", "").strip().lower()
    if len(query) > 80 or category not in {"", "travel", "tech", "desk"}:
        raise Problem("Invalid search filters", 400)
    return search(query, category)


def describe(order):
    return {
        "id": order.id, "buyer": order.buyer.username, "status": order.status,
        "total": order.total, "created_at": order.created_at, "expires_at": order.expires_at,
        "receipt": order.receipt,
        "items": [{"sku": line.sku, "name": line.product_name, "qty": line.quantity,
                   "price": line.unit_price, "warehouse": line.stock.warehouse.name}
                  for line in order.allocations.all()],
        "events": [{"status": e.status, "at": e.created_at} for e in order.events.all()],
    }


@endpoint("GET")
def orders(request):
    rows = Order.objects.select_related("buyer").prefetch_related(
        "allocations__stock__warehouse", "events").order_by("-id")
    if not request.user.is_staff:
        rows = rows.filter(buyer=request.user)
    return {"orders": [describe(o) for o in rows]}


@endpoint("POST", "buyer")
def checkout(request):
    try:
        key = UUID(request.headers.get("Idempotency-Key", ""))
    except ValueError:
        raise Problem("Send a UUID in Idempotency-Key", 400) from None
    items = request.data.get("items")
    if set(request.data) != {"items"} or not isinstance(items, list) or not 1 <= len(items) <= 50:
        raise Problem("Provide between 1 and 50 cart lines", 400)
    cart = {}
    for item in items:
        if not isinstance(item, dict) or set(item) != {"product", "quantity"}:
            raise Problem("Expected product and quantity only", 400)
        pk = positive(item["product"])
        if pk in cart:
            raise Problem("Combine duplicate products into one line", 400)
        cart[pk] = positive(item["quantity"], 100)
    order, created = reserve(request.user, key, cart)
    return JsonResponse({"order": describe(order), "created": created}, status=201 if created else 200)


@endpoint("POST")
def update_order(request, pk):
    if not 1 <= pk <= 2**63 - 1:
        raise Problem("Order not found", 404)
    action = request.data.get("action")
    if action not in ("confirm", "cancel", "ship", "deliver"):
        raise Problem("Unknown order action", 400)
    order = transition(pk, action, request.user)
    return {"order": describe(order)}


@endpoint("GET", "staff")
def inventory(request):
    rows = Stock.objects.select_related("warehouse", "product").order_by("product_id", "warehouse_id")
    ledger = Movement.objects.select_related("actor", "stock__warehouse", "stock__product").order_by("-id")
    return {
        "stock": [{"id": s.pk, "sku": s.product.sku, "name": s.product.name,
                   "warehouse": s.warehouse.name, "on_hand": s.on_hand, "held": s.held,
                   "available": s.available, "threshold": s.threshold} for s in rows],
        "movements": [{"id": m.pk, "sku": m.stock.product.sku, "warehouse": m.stock.warehouse.name,
                       "actor": m.actor.username if m.actor else "System", "action": m.action,
                       "delta": m.delta, "held_delta": m.held_delta, "on_hand": m.on_hand,
                       "held": m.held, "order": m.order_id, "reference": m.reference, "at": m.created_at}
                      for m in ledger[:150]],
    }


@endpoint("POST", "staff")
def change_stock(request):
    body = request.data
    if set(body) not in ({"stock", "quantity"}, {"stock", "quantity", "destination"}):
        raise Problem("Expected stock and quantity, with optional destination", 400)
    target = positive(body["destination"]) if "destination" in body else None
    replenish(request.user, positive(body["stock"]), positive(body["quantity"], 100000), target)
    return {"ok": True}
