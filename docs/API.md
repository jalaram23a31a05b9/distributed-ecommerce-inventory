# HTTP API and data model

The client uses same-origin JSON. All amounts are integer rupees. The application simulates payment and fulfilment, without external providers.

## Session protocol

1. GET `/api/session` with a cookie jar. Keep both the CSRF cookie and the returned `csrf` value.
2. Send `Content-Type: application/json` and `X-CSRFToken` on each POST. Use the same cookie jar.
3. POST a username and password to `/api/login` or `/api/signup`. Use the new CSRF value returned with the session. Only demo setup creates staff accounts.
4. POST `{}` to `/api/logout` to end the session.

| Endpoint | Access | Result or request body |
| --- | --- | --- |
| GET /api/health | Public | Checks database access |
| GET /api/session | Public | User, CSRF token and hold duration |
| POST /api/login | Public | `{"username":"buyer","password":"your-local-demo-password"}` |
| POST /api/signup | Public | A new buyer with a unique lowercase username and password |
| POST /api/logout | Signed in | Ends the session |
| GET /api/products?q=arc&category=Tech | Public | Matching items, current availability and cache status |
| POST /api/checkout | Buyer | Cart lines and an Idempotency-Key header |
| GET /api/orders | Signed in | Buyers see their orders. The manager sees all orders |
| POST /api/orders/{id} | Owner or manager | `{"action":"confirm"}`, cancel, ship or deliver as allowed below |
| GET /api/inventory | Manager | Stock balances and the most recent 150 movements |
| POST /api/inventory/move | Manager | Restock or transfer units |

## Checkout

Send one UUID as the `Idempotency-Key` header. Resend the same key and same cart after an uncertain response. A new key represents a new purchase attempt. For example, in a fresh demo the first product is the Field backpack.

```json
{"items":[{"product":1,"quantity":7}]}
```

Use the product ID returned by the catalog. Each order accepts 1 to 50 distinct products and 1 to 100 units of each. The server controls the price and warehouse selection. It does not accept prices or totals from a browser.

On a fresh database the response includes these values.

```json
{
  "created": true,
  "order": {
    "id": 1,
    "status": "HELD",
    "total": 17493,
    "items": [
      {"sku":"TR-01","name":"Field backpack","qty":5,"price":2499,"warehouse":"Hyderabad"},
      {"sku":"TR-01","name":"Field backpack","qty":2,"price":2499,"warehouse":"Bengaluru"}
    ]
  }
}
```

The full order also includes timestamps, buyer, events and receipt. A first checkout returns 201. A matching retry returns 200 with the existing order. Reusing a key with a different cart returns 409.

## Order transitions

| Current state | Action and role | Result | Stock effect |
| --- | --- | --- | --- |
| HELD | Owner confirms before deadline | CONFIRMED | Decrease on hand and held by the same quantity |
| HELD | Owner cancels | CANCELLED | Release held units |
| HELD | Worker finds an overdue hold | EXPIRED | Release held units |
| CONFIRMED | Manager ships | SHIPPED | None |
| SHIPPED | Manager records delivery | DELIVERED | None |

The server checks the deadline while holding an order lock. A late confirmation becomes EXPIRED even if the periodic task has not yet run. The client must inspect the returned status. The Celery worker creates a downloadable JSON receipt asynchronously using the prices and names stored on the order.

## Inventory

Use stock row IDs from the inventory endpoint. Each row represents one SKU at one warehouse. Examples assume those IDs exist and refer to the same SKU.

- Restock a row with `{"stock":1,"quantity":10}`.
- Transfer between two rows with `{"stock":1,"destination":2,"quantity":3}`.

Transfers accept only free units. A transfer writes a debit and a credit with the same reference inside one transaction. The ledger stores both signed changes and the resulting balances. Orders have a separate status history.

## Consistency and failures

The buyer row serializes simultaneous retries for one account. Checkout and inventory changes lock balances in product ID and warehouse ID order. An order transition locks the order before touching any balances. The application allocates the largest free balance first with warehouse ID breaking ties. A shortage aborts the entire cart. A unique constraint protects a buyer's request key. PostgreSQL also enforces nonnegative units and held units at or below on-hand units.

Redis database 0 caches descriptive search results for 60 seconds. Every search separately reads availability from PostgreSQL. The API returns HIT, MISS or BYPASS. A cache connection failure falls back to PostgreSQL. Redis database 1 carries Celery tasks. Beat schedules a sweep every ten seconds. Each sweep handles up to 100 expired holds and 100 missing receipts. Rechecking the locked order makes repeated execution safe. If the worker is down, free stock may remain understated until processing resumes.

| Code | Meaning |
| --- | --- |
| 400 | Invalid fields, quantity, key or transfer destination |
| 401 | Missing session or incorrect credentials |
| 403 | Invalid CSRF token or insufficient privileges |
| 404 | Unknown product, order or stock row, including another buyer's order |
| 405 / 415 | Wrong method or content type |
| 409 | Insufficient units, key conflict, duplicate username or invalid transition |

Errors return a JSON object with an `error` string. Search terms are limited to 80 characters. Categories are Travel, Desk and Tech.
