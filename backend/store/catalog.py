import json
from functools import lru_cache
from hashlib import sha256

import redis
from django.conf import settings
from django.db.models import F, Q, Sum
from redis.backoff import NoBackoff
from redis.retry import Retry

from .models import Product, Stock


@lru_cache(maxsize=1)
def connection():
    return redis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=0.25,
                                socket_timeout=0.25, retry=Retry(NoBackoff(), 0))


def search(query, category):
    # Cache only descriptive matches. Quantities are read from PostgreSQL on every request.
    digest = sha256(json.dumps([query, category]).encode()).hexdigest()
    key = "aisle:catalog:v1:" + digest
    products, mode = None, "MISS"
    try:
        cached = connection().get(key)
        if cached:
            products = json.loads(cached)
            mode = "HIT"
    except (redis.RedisError, ValueError):
        mode = "BYPASS"
    if products is None:
        matches = Product.objects.order_by("image", "id")
        if query:
            matches = matches.filter(Q(name__icontains=query) | Q(sku__icontains=query) |
                                     Q(description__icontains=query))
        if category:
            matches = matches.filter(category__iexact=category)
        products = list(matches.values("id", "name", "sku", "category", "description", "price", "image"))
        if mode != "BYPASS":
            try:
                connection().setex(key, 60, json.dumps(products))
            except redis.RedisError:
                mode = "BYPASS"
    ids = [p["id"] for p in products]
    units = Stock.objects.filter(product_id__in=ids).values("product_id").annotate(
        available=Sum(F("on_hand") - F("held")))
    totals = {row["product_id"]: row["available"] for row in units}
    return {"products": [dict(p, available=totals.get(p["id"], 0)) for p in products], "cache": mode}
