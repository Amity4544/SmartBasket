"""SmartBasket REST API."""

import logging
from collections.abc import Iterator
from typing import Annotated, Literal

import duckdb
from fastapi import APIRouter, Depends, FastAPI, Path, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend import schemas
from src import services
from src.config import SHELF_SIZE, TOP_K
from src.database import connect, fetch_one


# Application configuration
logger = logging.getLogger("smartbasket.api")

app = FastAPI(
    title="SmartBasket API",
    version="1.1.0",
    description="Personalized grocery recommendations, product search, shopping history and model analytics.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

api = APIRouter(prefix="/api/v1")


# Database connection
def get_db() -> Iterator[duckdb.DuckDBPyConnection]:
    """Create an isolated database connection per request."""
    with connect() as db:
        yield db


DB = Annotated[duckdb.DuckDBPyConnection, Depends(get_db)]
ID = Annotated[int, Path(ge=1, le=schemas.MAX_ID)]
Limit = Annotated[int, Query(ge=1, le=SHELF_SIZE)]
Offset = Annotated[int, Query(ge=0)]
OptionalID = Annotated[int | None, Query(gt=0, le=schemas.MAX_ID)]


# Exception handling
@app.exception_handler(LookupError)
async def missing_record(request: Request, exc: LookupError):
    # A missing dictionary key is an internal error, not a missing record.
    if type(exc) is not LookupError:
        raise exc

    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(FileNotFoundError)
@app.exception_handler(duckdb.IOException)
async def unavailable(request: Request, exc: Exception):
    logger.error("Data access failed for %s", request.url.path, exc_info=exc)

    return JSONResponse(status_code=503, content={"detail": "Required SmartBasket data is unavailable."})


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    logger.error("Request failed for %s", request.url.path, exc_info=exc)

    return JSONResponse(status_code=500, content={"detail": "Unable to complete this request."})


# System
@api.get("/health", tags=["System"])
def health(db: DB):
    """Check database availability."""
    row = fetch_one(db, "SELECT count(*) AS customers FROM customers")

    return {"status": "ok", "customers": row["customers"]}


# Customers
@api.get("/customers/{user_id}", tags=["Customers"])
def customer(user_id: ID, db: DB) -> schemas.Customer:
    return services.customer(db, user_id)


@api.get("/customers/{user_id}/orders", tags=["Customers"])
def orders(user_id: ID, db: DB, limit: Limit = TOP_K, offset: Offset = 0) -> list[schemas.Order]:
    return services.order_history(db, user_id, limit, offset)


@api.get("/customers/{user_id}/analytics", tags=["Customers"])
def customer_analytics(user_id: ID, db: DB) -> schemas.CustomerAnalytics:
    return services.customer_analytics(db, user_id)


# Product search and filters
@api.get("/filters", tags=["Products"])
def filters(db: DB) -> list[dict]:
    """Return available departments and aisles."""
    return services.product_filters(db)


@api.get("/products", tags=["Products"], response_model_exclude_none=True)
def products(
    db: DB,
    q: Annotated[str, Query(max_length=150)] = "",
    department_id: OptionalID = None,
    aisle_id: OptionalID = None,
    sort: Literal["popular", "name"] = "popular",
    limit: Limit = SHELF_SIZE,
    offset: Offset = 0,
) -> list[schemas.Product]:
    """Search products using optional filters."""
    return services.search_products(
        db=db,
        query=q,
        department_id=department_id,
        aisle_id=aisle_id,
        sort=sort,
        limit=limit,
        offset=offset,
    )


@api.get("/products/{product_id}", tags=["Products"], response_model_exclude_none=True)
def product_details(
    product_id: ID, db: DB, user_id: OptionalID = None, limit: Limit = 6
) -> schemas.ProductDetails:
    return services.product_details(db, product_id, user_id, limit)


@api.get("/products/{product_id}/similar", tags=["Products"], response_model_exclude_none=True)
def similar(product_id: ID, db: DB, limit: Limit = 6) -> list[schemas.Recommendation]:
    return services.product_details(db, product_id, limit=limit)["similar_products"]


@api.get("/products/{product_id}/together", tags=["Products"], response_model_exclude_none=True)
def together(product_id: ID, db: DB, limit: Limit = 6) -> list[schemas.Recommendation]:
    return services.product_details(db, product_id, limit=limit)["associations"]


# Shopping recommendations
@api.get("/recommendations/{user_id}", tags=["Shopping"], response_model_exclude_none=True)
def homepage(user_id: ID, db: DB, limit: Limit = TOP_K) -> schemas.Homepage:
    return services.homepage(db, user_id, limit)


@api.get("/discovery/{user_id}", tags=["Shopping"], response_model_exclude_none=True)
def discovery(user_id: ID, db: DB, limit: Limit = TOP_K) -> list[schemas.Recommendation]:
    return services.homepage(db, user_id, limit)["sections"]["discovery"]


@api.post("/basket/recommendations", tags=["Shopping"], response_model_exclude_none=True)
def basket(payload: schemas.BasketRequest, db: DB) -> list[schemas.Recommendation]:
    return services.basket_recommendations(db, payload.product_ids, payload.limit)


# Model analytics
@api.get("/analytics/models", tags=["Analytics"])
def model_insights(db: DB) -> schemas.ModelInsights:
    """Return saved validation and test metrics."""
    return services.model_insights(db)


app.include_router(api)
