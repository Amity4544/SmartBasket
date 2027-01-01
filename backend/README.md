# Backend

[SmartBasket](../README.md) uses FastAPI to serve the storefront and its data from one address. Start the complete application with `python -m uvicorn backend.storefront:app` from the project root.

| File | Responsibility |
|---|---|
| [storefront.py](storefront.py) | Connects the shopping profiles router and serves the store, basket, analytics and static assets. |
| [main.py](main.py) | Defines the main API routes, opens database connections and handles errors. |
| [profiles.py](profiles.py) | Selects demo shoppers, builds guest suggestions and balances basket recommendations across products. |
| [schemas.py](schemas.py) | Validates incoming requests and outgoing responses with Pydantic. |

## Try the API

Open [Swagger UI](http://127.0.0.1:8000/docs) with the server running.

| Request | What to check |
|---|---|
| `GET /api/v1/health` | Database availability and customer count |
| `GET /api/v1/recommendations/1` | Personalised sections for customer 1 |
| `GET /api/v1/products?q=milk` | Product search |
| `POST /api/v1/basket/shelves` | Similar items, complementary products and personalised discovery |
| `GET /api/v1/analytics/models` | Saved validation and test results |

Try this basket request, then remove `user_id` to see the guest experience.

```json
{"product_ids": [196, 12427], "user_id": 1, "limit": 12}
```

The customer selector switches between demonstration profiles. It does not authenticate users.
