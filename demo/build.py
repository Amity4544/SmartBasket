"""Build four fictional shoppers from aggregate product data in the demo image."""
from pathlib import Path

import duckdb

from src.config import SERVING_DIR
from src.database import COLUMNS

# Keep the same profile order as the storefront menu.
SHOPPERS = [(1, None, 20), (2, "produce", 10), (3, "snacks", 10), (4, None, 10)]


def build(db):
    # Export only known columns. Never copy a shopper table from the host.
    for name in ("products", "popular_products", "associations", "similar_products"):
        columns = ", ".join(COLUMNS[name].split())
        db.execute(f"""
            CREATE VIEW {name} AS
            SELECT {columns} FROM read_parquet('catalog/{name}.parquet')
        """)

    db.execute("CREATE TABLE orders(user_id INT, order_number INT, product_id INT)")
    for user, department, count in SHOPPERS:
        products = db.execute("""
            SELECT product_id FROM popular_products JOIN products USING (product_id)
            WHERE (? IS NULL OR department = ?) ORDER BY rank, product_id LIMIT 100
        """, [department, department]).fetchall()
        if len(products) < 60:
            raise ValueError(f"Need 60 popular products for profile {user}")
        # Repeat staples and rotate the rest. The variety shopper changes more often.
        staples = 2 if user == 4 else 5
        rotating = products[staples:]
        rows = []
        for n in range(1, count + 1):
            start = (n - 1) * (5 if user == 4 else 2)
            basket = products[:staples] + [rotating[(start + i) % len(rotating)] for i in range(6)]
            rows.extend((user, n, pid) for pid, in basket)
        db.executemany("INSERT INTO orders VALUES (?, ?, ?)", rows)

    db.execute("""
        CREATE VIEW purchase_history AS
        SELECT user_id, user_id*1000 + order_number AS order_id, order_number, product_id,
               1 + max(order_number) OVER (PARTITION BY user_id) - order_number AS order_gap,
               (row_number() OVER (PARTITION BY user_id, product_id ORDER BY order_number) > 1)::INT AS reordered
        FROM orders;

        CREATE VIEW customers AS
        SELECT user_id, count(DISTINCT order_id) AS total_orders, count(*) AS total_items,
               total_items / total_orders AS avg_basket_size, max(order_id) AS last_order_id,
               count(DISTINCT product_id) AS distinct_products
        FROM purchase_history GROUP BY user_id;

        CREATE VIEW repeat_items AS
        SELECT user_id, product_id, count(*) AS purchases, min(order_gap) AS order_gap,
               row_number() OVER (PARTITION BY user_id ORDER BY count(*) DESC, min(order_gap), product_id) AS rank
        FROM purchase_history GROUP BY user_id, product_id;

        CREATE VIEW personalized AS
        SELECT *, true AS is_repeat FROM repeat_items WHERE rank <= 10;

        CREATE VIEW buy_again AS
        SELECT * FROM repeat_items WHERE rank <= 20;

        -- Prefer neighbours of frequently purchased products, then fill from popularity.
        CREATE VIEW discovery AS
        WITH affinity AS (
            SELECT h.user_id, s.related_id AS product_id, sum(h.purchases / (20 + s.rank)) AS score
            FROM repeat_items h JOIN similar_products s USING (product_id)
            GROUP BY h.user_id, s.related_id
        )
        SELECT * FROM (
            SELECT c.user_id, g.product_id, a.score, NULL::INT AS als_rank, NULL::INT AS knn_rank,
                   row_number() OVER (PARTITION BY c.user_id ORDER BY a.score DESC NULLS LAST, g.rank, g.product_id) AS rank
            FROM customers c CROSS JOIN popular_products g
            LEFT JOIN affinity a ON a.user_id = c.user_id AND a.product_id = g.product_id
            ANTI JOIN repeat_items h ON h.user_id = c.user_id AND h.product_id = g.product_id
        ) ranked WHERE rank <= 20
    """)

    SERVING_DIR.mkdir(parents=True, exist_ok=False)
    for name in COLUMNS:
        db.table(name).write_parquet(str(SERVING_DIR / f"{name}.parquet"))


if __name__ == "__main__":
    if SERVING_DIR.name != "demo":
        raise SystemExit("Only run this inside the demo build.")
    with duckdb.connect() as db:
        build(db)
