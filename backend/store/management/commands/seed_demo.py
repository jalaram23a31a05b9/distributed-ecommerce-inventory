import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from store.models import Product, Stock, Warehouse
from store.services import adjust

# SKU, title, group, description, INR, opening balances in HYD / BLR / MAA.
PRODUCTS = [
    ("TR-01", "Field backpack", "Travel", "Forest canvas, 20 litres", 2499, (5, 3, 2)),
    ("TR-02", "Ripple bottle", "Travel", "Insulated steel, 750 ml", 849, (12, 5, 9)),
    ("TE-01", "Arc headphones", "Tech", "Over-ear, graphite", 3299, (1, 0, 0)),
    ("DE-01", "Pivot lamp", "Desk", "Adjustable steel, marigold", 1799, (2, 6, 4)),
    ("DE-02", "Clay notebook", "Desk", "A5 hardback, ruled pages", 399, (15, 12, 9)),
    ("TE-02", "Pebble mouse", "Tech", "Wireless, ivory", 1199, (8, 4, 1)),
    ("TR-03", "Transit pouch", "Travel", "Zip organiser, tangerine", 699, (4, 8, 10)),
    ("TE-03", "Echo speaker", "Tech", "Portable Bluetooth, charcoal", 2199, (3, 3, 0)),
    ("DE-03", "Sage mug", "Desk", "Glazed ceramic, 350 ml", 549, (7, 8, 4)),
]


class Command(BaseCommand):
    help = "Create sample accounts and missing catalog balances without resetting live data"

    @transaction.atomic
    def handle(self, *args, **kwargs):
        password = os.environ.get("DEMO_PASSWORD", "")
        if not 10 <= len(password) <= 128:
            raise CommandError("Set DEMO_PASSWORD to 10–128 characters")
        for name in ("buyer", "buyer2", "manager"):
            account, created = get_user_model().objects.get_or_create(
                username=name, defaults={"is_staff": name == "manager"})
            if created:
                account.set_password(password)
                account.save()
        warehouses = [Warehouse.objects.get_or_create(code=code, defaults={"name": name})[0]
                      for code, name in [("HYD", "Hyderabad"), ("BLR", "Bengaluru"), ("MAA", "Chennai")]]
        for image, (sku, name, category, description, price, balances) in enumerate(PRODUCTS):
            product, _ = Product.objects.get_or_create(sku=sku, defaults={
                "name": name, "category": category, "description": description,
                "price": price, "image": image})
            for warehouse, qty in zip(warehouses, balances):
                stock, created = Stock.objects.get_or_create(product=product, warehouse=warehouse)
                if created and qty:
                    adjust(stock, "OPENING", delta=qty)
        self.stdout.write("Demo catalog ready")
