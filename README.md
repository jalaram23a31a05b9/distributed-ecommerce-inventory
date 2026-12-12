# Aisle · Distributed E-Commerce & Inventory Management System

[![Test Aisle](https://github.com/jalaram23a31a05b9/distributed-ecommerce-inventory/actions/workflows/ci.yml/badge.svg)](https://github.com/jalaram23a31a05b9/distributed-ecommerce-inventory/actions/workflows/ci.yml)
[PowerPoint with speaker notes](https://github.com/jalaram23a31a05b9/distributed-ecommerce-inventory/raw/refs/heads/main/docs/Aisle.pptx) · [API and data model](docs/API.md) · [Concurrency tests](backend/store/tests/test_orders.py)

<img src="frontend/public/catalog.jpg" alt="Nine demo products, including the Field backpack and Arc headphones" align="right" width="220">

What happens when two shoppers try to buy the last pair of headphones? Aisle lets both shoppers browse the same catalog. At checkout, PostgreSQL locks the stock rows so only one buyer can reserve the last pair.

Buyers can search by name, description or SKU, filter by category, manage a cart, place an order and download a receipt. Warehouse managers can restock, transfer free units between three locations, inspect stock movements and track fulfilment.

This local demo uses simulated payments and delivery updates. All prices are in Indian rupees.

<br clear="right">

## Run locally

Install Docker with Compose v2. Start Docker Desktop if you use Windows or macOS. From a terminal, run the following commands.

```sh
git clone https://github.com/jalaram23a31a05b9/distributed-ecommerce-inventory.git
cd distributed-ecommerce-inventory
cp .env.example .env
```

On Windows PowerShell, use `Copy-Item .env.example .env` for the last step. Open `.env` and replace the three sample values for `POSTGRES_PASSWORD`, `DJANGO_SECRET_KEY` and `DEMO_PASSWORD` before the first launch. Choose a demo password with 10 to 128 characters. Keep this file private.

```sh
docker compose build web
docker compose up --no-build --wait
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The web service applies migrations and creates nine products, three warehouses and these accounts. Each account initially uses your local `DEMO_PASSWORD`.

| Sign in as | What to try |
| --- | --- |
| `buyer` or `buyer2` | Search, reserve, confirm or cancel a hold, view order history and download JSON receipts |
| `manager` | Inspect inventory, restock, transfer units, review movements and mark orders shipped or delivered |

You can also register a new buyer. The API checks permissions for each action. The seed command preserves existing passwords and stock on restart. To change a password, use `docker compose exec web python manage.py changepassword buyer` with the desired username.

Set `PORT` in `.env` if 8000 is busy. To view service status, run `docker compose ps`. To inspect startup or job errors, run `docker compose logs --tail 80 web worker beat`. To stop the stack and keep the data, use `docker compose down`.

## Try the two checkout scenarios

### One order across two warehouses

Sign in as `buyer` and reserve seven Field backpacks (`TR-01`) on a fresh database. At ₹2,499 each, the order totals **₹17,493**. Aisle takes stock from the warehouse with the most free units first. Warehouse ID breaks ties.

| Warehouse | Available before | Reserved | Available after |
| --- | ---: | ---: | ---: |
| Hyderabad | 5 | 5 | 0 |
| Bengaluru | 3 | 2 | 1 |
| Chennai | 2 | 0 | 2 |
| **Total** | **10** | **7** | **3** |

Open **Orders** and confirm the demo purchase. The receipt appears after a worker processes the order. Sign in as `manager` to inspect **Movements** and update **Fulfilment**. To see expiry instead, leave a new hold unconfirmed for 15 minutes. You can shorten this interval by setting `HOLD_MINUTES=1` and rerunning `docker compose up --no-build --wait`.

### Two buyers and the last unit

1. Use separate browser profiles for `buyer` and `buyer2`. Search for Arc headphones (`TE-01`) in both profiles. The demo starts with one pair.
2. Add the headphones to both carts. Reserve them in one profile and try the second cart. The second buyer sees zero available or receives an HTTP 409 conflict at checkout.
3. Cancel the winning hold to release the pair, or confirm it to complete the sale. The stock ledger shows how each step affected on-hand and held units.

## How it works

| Component | Responsibility |
| --- | --- |
| React 19 and Vite | Storefront, per-buyer cart, order timeline and manager dashboard |
| Django 5.2 and Gunicorn | Session authentication, CSRF validation, JSON endpoints and transactional order rules. WhiteNoise serves the built React files on the same origin |
| PostgreSQL 16 | Shared source of truth for users, products, stock, allocations, order events, receipts and the movement ledger |
| Redis 7 | Caches product matches for 60 seconds in database 0 and carries Celery messages in database 1 |
| Celery worker and Beat | A scheduler queues a sweep every 10 seconds. The worker releases expired reservations and generates missing receipts |

The web processes and background workers share one PostgreSQL database. The Docker setup runs on one host. Each warehouse has its own balance per product.

- **Stock safety.** Available units equal on-hand units minus held units. [Checkout and transfers](backend/store/services.py) lock rows in product and warehouse order with `select_for_update()` inside a transaction. If any item is short, the entire cart fails. Database constraints keep held units between zero and the on-hand balance.
- **Safe retries.** A buyer and request UUID identify one checkout. A retry with the same cart returns the original order. Reusing the key with a different cart returns a conflict.
- **Fresh quantities.** [Search](backend/store/catalog.py) reads quantities from PostgreSQL even on a Redis hit. When Redis is unavailable, search falls back to the database. Checkout rechecks stock and uses the server price.
- **Delayed jobs.** [Background tasks](backend/store/tasks.py) recheck orders under a lock. If processing stops, expired holds can temporarily reduce availability. The API rejects late confirmations, and the worker catches up when service resumes.

The allocation rule considers availability only. It does not estimate distance, shipping cost or transit time. The demo has no payment gateway, carrier integration or public deployment.

## Run the checks

With the stack running, run the 18 Django tests against a separate PostgreSQL test database and Redis database 2.

```sh
docker compose exec -T -e REDIS_URL=redis://redis:6379/2 web python manage.py test store.tests -v 2
```

For the six React tests and the production build, use Node.js 24.

```sh
cd frontend
npm ci
npm test
npm run build
cd ..
```

[GitHub Actions](.github/workflows/ci.yml) also builds the five-service stack and runs a [two-buyer HTTP test](scripts/check_demo.py) against a fresh database. The script races the buyers, retries the winning request, waits for a Celery receipt and checks fulfilment. It consumes the demo's last pair of headphones. To run it locally, use a disposable fresh stack, set the host environment variable `DEMO_PASSWORD` to match your local configuration and run `python3 scripts/check_demo.py`. If you changed the port, pass `--port` followed by the new port number.
