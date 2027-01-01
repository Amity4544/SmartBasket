"""Request and response models for the SmartBasket API (Pydantic v2)."""

from typing import Annotated

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    PositiveInt,
    TypeAdapter,
    ValidationError,
    field_validator,
)

from src.config import SHELF_SIZE, TOP_K

MAX_ID = 2_147_483_647
MAX_BASKET_ITEMS = 150
BASKET_SHELF_LIMIT = 12

ProductId = Annotated[int, Field(strict=True, ge=1, le=MAX_ID)]
Fraction = Annotated[float, Field(ge=0, le=1)]
Percent = Annotated[float, Field(ge=0, le=100)]


class BasketRequest(BaseModel):
    """One entry per product. An empty cart returns no suggestions."""

    model_config = ConfigDict(extra="forbid")
    product_ids: list[ProductId] = Field(max_length=MAX_BASKET_ITEMS)
    limit: int = Field(default=TOP_K, strict=True, ge=1, le=SHELF_SIZE)

    @field_validator("product_ids")
    @classmethod
    def unique_products(cls, ids: list[int]) -> list[int]:
        # Preserve basket order and count each product once.
        return list(dict.fromkeys(ids))


class Profile(BaseModel):
    label: str
    user_id: PositiveInt
    description: str


class GuestSession(BaseModel):
    viewed: list[ProductId] = Field(default_factory=list, max_length=8)
    basket: list[ProductId] = Field(default_factory=list, max_length=MAX_BASKET_ITEMS)
    department: PositiveInt | None = None


class BasketContext(BasketRequest):
    limit: int = Field(default=BASKET_SHELF_LIMIT, strict=True, ge=1, le=SHELF_SIZE)
    user_id: PositiveInt | None = None


# Customer history and shopping activity
class Customer(BaseModel):
    user_id: PositiveInt
    total_orders: PositiveInt
    total_items: PositiveInt
    avg_basket_size: float = Field(gt=0)
    last_order_id: PositiveInt
    distinct_products: PositiveInt


class OrderItem(BaseModel):
    product_id: ProductId
    product_name: str


class Order(BaseModel):
    order_id: PositiveInt
    order_number: PositiveInt
    item_count: PositiveInt
    items: list[OrderItem]


class DepartmentStats(BaseModel):
    department: str
    purchases: PositiveInt


class CustomerAnalytics(BaseModel):
    customer: Customer
    departments: list[DepartmentStats]
    repeat_share: Fraction


# Catalogue and recommendation responses
class Product(OrderItem):
    aisle_id: PositiveInt
    aisle: str
    department_id: PositiveInt
    department: str
    purchases: NonNegativeInt | None = None


class Recommendation(Product):
    """Different recommendation sources supply different evidence."""

    reason: str = Field(min_length=1)
    source_rank: PositiveInt | None = None
    is_repeat: bool | None = None
    order_gap: PositiveInt | None = None
    als_rank: PositiveInt | None = None
    knn_rank: PositiveInt | None = None
    shared_orders: PositiveInt | None = None
    confidence: Fraction | None = None
    similarity: float | None = None
    popularity_rank: PositiveInt | None = None
    matched_items: PositiveInt | None = None


class HomepageSections(BaseModel):
    # A shelf can be empty after the service removes duplicate products.
    personalized: list[Recommendation]
    discovery: list[Recommendation]
    buy_again: list[Recommendation]
    last_order: list[Recommendation]
    popular: list[Recommendation]


class Homepage(BaseModel):
    customer: Customer
    sections: HomepageSections


class ProductDetails(BaseModel):
    product: Product
    associations: list[Recommendation]
    similar_products: list[Recommendation]
    alternatives: list[Recommendation]


# DuckDB assigns names such as column00 to unnamed CSV index columns.
class MethodRow(BaseModel):
    method: str = Field(validation_alias=AliasChoices("method", "column0", "column00", "column000"))


class RankingMetrics(MethodRow):
    ndcg10: Fraction
    recall10: Fraction
    precision10: Fraction
    hit10: Fraction
    repeat10: Fraction
    discovery10: Fraction
    new_share10: Fraction
    customers: PositiveInt
    repeat_customers: NonNegativeInt
    discovery_customers: NonNegativeInt
    catalogue_coverage: Fraction


class RetrievalMetrics(MethodRow):
    recall150: Percent = Field(validation_alias=AliasChoices("recall150", "Recall@150"))
    repeat: Percent = Field(validation_alias=AliasChoices("repeat", "Repeat"))
    discovery: Percent = Field(validation_alias=AliasChoices("discovery", "Discovery"))
    hit_rate: Percent = Field(validation_alias=AliasChoices("hit_rate", "Hit rate"))


class TrialSummary(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    stage: str = Field(validation_alias="Stage")
    completed: NonNegativeInt = Field(validation_alias="Completed")
    best_trial: PositiveInt = Field(validation_alias="Best trial")
    first_score: float = Field(validation_alias="First score")
    best_score: float = Field(validation_alias="Best score")
    minutes: float = Field(validation_alias="Minutes", ge=0)


class ModelInsights(BaseModel):
    validation_top10: list[RankingMetrics]
    validation_retrieval_percent: list[RetrievalMetrics]
    test_metrics: list[RankingMetrics]
    trial_summary: list[TrialSummary]


def main() -> None:
    """Validate sample service responses without changing any stored data."""
    from src import services
    from src.database import connect

    for invalid in ([0], [True], ["196"], list(range(1, 152))):
        try:
            BasketRequest(product_ids=invalid)
        except ValidationError:
            continue
        raise RuntimeError("An invalid basket passed validation.")
    if BasketRequest(product_ids=[3, 1, 3]).product_ids != [3, 1]:
        raise RuntimeError("Basket deduplication changed the product order.")
    print("Basket input checks passed.")

    with connect() as db:
        home = Homepage.model_validate(services.homepage(db, 1))
        ids = [p.product_id for p in home.sections.personalized[:2]]
        basket = BasketRequest(product_ids=ids)
        if not ids:
            raise RuntimeError("Customer 1 has no personalized products to test.")
        TypeAdapter(list[Order]).validate_python(services.order_history(db, 1))
        CustomerAnalytics.model_validate(services.customer_analytics(db, 1))
        print("Order history and customer analytics passed.")
        TypeAdapter(list[Product]).validate_python(services.search_products(db, "milk"))
        ProductDetails.model_validate(services.product_details(db, basket.product_ids[0], 1))
        picks = services.basket_recommendations(db, basket.product_ids, basket.limit)
        TypeAdapter(list[Recommendation]).validate_python(picks)
        print("Product search, details and basket suggestions passed.")
        report = ModelInsights.model_validate(services.model_insights(db))
        print("Verified test score:", report.test_metrics[0].ndcg10)
    print("Schema checks passed.")


if __name__ == "__main__":
    main()
