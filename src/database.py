"""DuckDB access to SmartBasket's nine serving tables."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import duckdb

from src.config import DEMO, SERVING_DIR, TOP_K

# Keep the interface between the offline pipeline and the application explicit.
COLUMNS = {
    "products": "product_id product_name aisle_id aisle department_id department",
    "customers": "user_id total_orders total_items avg_basket_size last_order_id distinct_products",
    "purchase_history": "user_id order_id order_number product_id order_gap reordered",
    "popular_products": "product_id purchases customers rank",
    "personalized": "user_id product_id rank is_repeat purchases order_gap",
    "buy_again": "user_id product_id purchases order_gap rank",
    "discovery": "user_id product_id rank als_rank knn_rank score",
    "similar_products": "product_id related_id similarity rank",
    "associations": "product_id related_id shared_orders confidence score rank",
}


@contextmanager
def connect(folder: Path = SERVING_DIR) -> Iterator[duckdb.DuckDBPyConnection]:
    """Open an isolated connection and close it when the caller finishes."""
    files = {name: folder / f"{name}.parquet" for name in COLUMNS}
    missing = [path.name for path in files.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"Missing files in {folder}: {', '.join(missing)}")

    with duckdb.connect(":memory:", config={"threads": 2}) as db:
        for name, path in files.items():
            table = db.read_parquet(str(path))
            absent = set(COLUMNS[name].split()).difference(table.columns)
            if absent:
                raise ValueError(
                    f"{path.name} lacks columns: {', '.join(sorted(absent))}"
                )
            if DEMO and "user_id" in table.columns:
                table = table.filter("user_id IN (1, 2, 3, 4)")
            table.create_view(name)
        yield db


def fetch_all(
    db: duckdb.DuckDBPyConnection, sql: str, params: tuple = ()
) -> list[dict]:
    """Return a bounded query result as records. Bind values through ? placeholders."""
    result = db.execute(sql, params)
    fields = [column[0] for column in result.description]
    return [dict(zip(fields, row, strict=True)) for row in result.fetchall()]


def fetch_one(
    db: duckdb.DuckDBPyConnection, sql: str, params: tuple = ()
) -> dict | None:
    """Use for unique keys or queries that return a single aggregate."""
    rows = fetch_all(db, sql, params)
    if len(rows) > 1:
        raise ValueError("Expected at most one row. Use fetch_all for multiple rows.")
    return rows[0] if rows else None


def product_coverage(db: duckdb.DuckDBPyConnection) -> dict:
    """Count catalogue products without outgoing recommendations of each type."""
    return fetch_one(
        db,
        """
        SELECT count(*) AS total,
               count(*) FILTER (WHERE s.product_id IS NULL) AS no_similar,
               count(*) FILTER (WHERE a.product_id IS NULL) AS no_associations,
               count(*) FILTER (WHERE s.product_id IS NULL AND a.product_id IS NULL) AS neither
        FROM products p
        LEFT JOIN (SELECT DISTINCT product_id FROM similar_products) s ON s.product_id=p.product_id
        LEFT JOIN (SELECT DISTINCT product_id FROM associations) a ON a.product_id=p.product_id
    """,
    )


def main() -> None:
    with connect() as db:
        print("Serving tables")
        for name in COLUMNS:
            # Table names come exclusively from the fixed list above.
            count = fetch_one(db, f"SELECT count(*) AS n FROM {name}")["n"]
            print(f"{name:<22} {count:>12,} rows")

        coverage = product_coverage(db)
        print(f"\nCoverage across {coverage['total']:,} products")
        print(f"Without similar products: {coverage['no_similar']:,}")
        print(f"Without basket associations: {coverage['no_associations']:,}")
        print(f"Without either type: {coverage['neither']:,}")

        customer = fetch_one(db, "SELECT min(user_id) AS id FROM customers")["id"]
        picks = fetch_all(
            db,
            """
            SELECT r.rank, p.product_name, r.is_repeat
            FROM personalized r JOIN products p USING (product_id)
            WHERE r.user_id = ? ORDER BY r.rank LIMIT ?
        """,
            (customer, TOP_K),
        )
        if [p["rank"] for p in picks] != list(range(1, TOP_K + 1)):
            raise ValueError(f"Incomplete ranking for customer {customer}")
        print(f"\nTop {TOP_K} for customer {customer}")
        for pick in picks:
            label = "Buy again" if pick["is_repeat"] else "New to you"
            print(f"{pick['rank']:>2}. {pick['product_name']} ({label})")
        print("\nDatabase checks passed.")


if __name__ == "__main__":
    main()
