from django.urls import path
from store import api

urlpatterns = [
    path("api/health", api.health),
    path("api/session", api.session),
    path("api/login", api.sign_in, {"mode": "login"}),
    path("api/signup", api.sign_in, {"mode": "signup"}),
    path("api/logout", api.sign_out),
    path("api/products", api.products),
    path("api/orders", api.orders),
    path("api/checkout", api.checkout),
    path("api/orders/<int:pk>", api.update_order),
    path("api/inventory", api.inventory),
    path("api/inventory/move", api.change_stock),
]
