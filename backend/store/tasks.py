from celery import shared_task
from django.db import transaction
from django.utils import timezone

from .models import Order
from .services import transition


@transaction.atomic
def build_receipt(pk):
    # A paid order with a null receipt is durable pending work. Lock and recheck
    # so duplicate deliveries and overlapping workers are safe.
    order = Order.objects.select_for_update().filter(
        pk=pk, confirmed_at__isnull=False, receipt__isnull=True,
    ).first()
    if order is None:
        return False
    order.receipt = {
        "number": f"RC-{order.pk:06}",
        "order": order.pk,
        "confirmed_at": order.confirmed_at.isoformat(),
        "currency": "INR", "total": order.total,
        "items": list(order.allocations.order_by("id").values(
            "sku", "product_name", "quantity", "unit_price")),
    }
    order.save(update_fields=["receipt"])
    return True


@shared_task
def process_orders():
    expired = Order.objects.filter(status="HELD", expires_at__lte=timezone.now())
    pending = Order.objects.filter(confirmed_at__isnull=False, receipt__isnull=True)
    for pk in list(expired.order_by("expires_at").values_list("pk", flat=True)[:100]):
        transition(pk, "expire")
    for pk in list(pending.order_by("id").values_list("pk", flat=True)[:100]):
        build_receipt(pk)
