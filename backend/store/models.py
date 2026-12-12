from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Product(models.Model):
    sku = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=90)
    category = models.CharField(max_length=40, db_index=True)
    description = models.CharField(max_length=200)
    price = models.PositiveIntegerField(help_text="Whole Indian rupees")
    image = models.PositiveSmallIntegerField()


class Warehouse(models.Model):
    code = models.CharField(max_length=5, unique=True)
    name = models.CharField(max_length=50)


class Stock(models.Model):
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="stocks")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT)
    on_hand = models.PositiveIntegerField(default=0)
    held = models.PositiveIntegerField(default=0)
    threshold = models.PositiveIntegerField(default=3)

    @property
    def available(self):
        return self.on_hand - self.held

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["product", "warehouse"], name="one_balance_per_location"),
            models.CheckConstraint(condition=Q(held__lte=F("on_hand")), name="holds_fit_stock"),
        ]


class Order(models.Model):
    class State(models.TextChoices):
        HELD = "HELD"
        CONFIRMED = "CONFIRMED"
        SHIPPED = "SHIPPED"
        DELIVERED = "DELIVERED"
        EXPIRED = "EXPIRED"
        CANCELLED = "CANCELLED"

    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    key = models.UUIDField()
    fingerprint = models.CharField(max_length=64)
    status = models.CharField(max_length=12, choices=State.choices, default=State.HELD, db_index=True)
    total = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(db_index=True)
    confirmed_at = models.DateTimeField(null=True)
    receipt = models.JSONField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["buyer", "key"], name="one_order_per_request")]


class Allocation(models.Model):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="allocations")
    stock = models.ForeignKey(Stock, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    unit_price = models.PositiveIntegerField()
    product_name = models.CharField(max_length=90)
    sku = models.CharField(max_length=20)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["order", "stock"], name="one_allocation_per_balance"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="positive_allocation"),
        ]


class Movement(models.Model):
    stock = models.ForeignKey(Stock, on_delete=models.PROTECT)
    order = models.ForeignKey(Order, null=True, on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    action = models.CharField(max_length=20)
    delta = models.IntegerField()
    held_delta = models.IntegerField()
    on_hand = models.PositiveIntegerField()
    held = models.PositiveIntegerField()
    reference = models.UUIDField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)


class OrderEvent(models.Model):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="events")
    status = models.CharField(max_length=12)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["order", "status"], name="one_event_per_state")]
