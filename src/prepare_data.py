"""Build the catalogue and shopping history used by SmartBasket."""

from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import numpy as np
from scipy.sparse import load_npz

from src.config import (
    MODEL_DIR,
    PROCESSED_DIR,
    PROCESSED_FILES,
    SERVING_DIR,
    validate_inputs,
)


def export(db, folder: Path, name: str, query: str) -> None:
    """Read the exported Parquet file back as a view for later steps."""
    path = folder / f"{name}.parquet"
    db.sql(query).write_parquet(str(path), compression="zstd")
    db.read_parquet(str(path)).create_view(name)
    rows = db.execute(f"SELECT count(*) FROM {name}").fetchall()[0][0]
    print(f"{name:<22} {rows:>12,} rows", flush=True)


def prepare_catalog(db, folder: Path) -> None:
    export(
        db,
        folder,
        "products",
        """
        SELECT product_id, product_name, aisle_id, aisle, department_id, department
        FROM raw_products
        JOIN raw_aisles USING (aisle_id)
        JOIN raw_departments USING (department_id)
        ORDER BY product_id
    """,
    )


def prepare_history(db, folder: Path) -> None:
    # The last known basket is held out, even when the next order is unlabelled.
    export(
        db,
        folder,
        "purchase_history",
        """
        WITH known_orders AS (
            SELECT user_id, order_id, order_number, eval_set,
                   max(order_number) OVER (PARTITION BY user_id) - order_number AS order_gap
            FROM raw_orders
            WHERE eval_set IN ('prior', 'train')
        )
        SELECT user_id, order_id, order_number, product_id, order_gap, reordered
        FROM known_orders
        JOIN raw_order_products_prior USING (order_id)
        WHERE eval_set = 'prior' AND order_gap > 0
        ORDER BY user_id, order_number, product_id
    """,
    )

    # Reuse this aggregation for customer profiles, popularity and validation.
    db.execute("""
        CREATE TEMP TABLE purchases AS
        SELECT user_id, product_id, count(*)::INTEGER AS times_bought,
               min(order_gap) AS last_gap
        FROM purchase_history
        GROUP BY user_id, product_id
    """)


def prepare_customers(db, folder: Path) -> None:
    export(
        db,
        folder,
        "customers",
        """
        WITH baskets AS (
            SELECT user_id, order_id, order_number, count(*) AS items
            FROM purchase_history
            GROUP BY user_id, order_id, order_number
        ), profiles AS (
            SELECT user_id, count(*) AS total_orders, sum(items)::BIGINT AS total_items,
                   round(avg(items), 2) AS avg_basket_size,
                   arg_max(order_id, order_number) AS last_order_id
            FROM baskets GROUP BY user_id
        )
        SELECT profiles.*, distinct_products
        FROM profiles JOIN (
            SELECT user_id, count(*) AS distinct_products
            FROM purchases GROUP BY user_id
        ) USING (user_id)
        ORDER BY user_id
    """,
    )


def prepare_popularity(db, folder: Path) -> None:
    export(
        db,
        folder,
        "popular_products",
        """
        SELECT product_id, sum(times_bought)::BIGINT AS purchases,
               count(*) AS customers,
               row_number() OVER (ORDER BY sum(times_bought) DESC, product_id) AS rank
        FROM purchases GROUP BY product_id
        ORDER BY rank
    """,
    )


def validate_data(db) -> None:
    """Match the serving history to the frozen model in small batches."""
    with np.load(MODEL_DIR / "mappings.npz") as mappings:
        users, products = mappings["users"], mappings["products"]

    for table, key, expected in (
        ("products", "product_id", products),
        ("customers", "user_id", users),
    ):
        actual = db.execute(f"SELECT {key} FROM {table} ORDER BY {key}").fetchnumpy()[
            key
        ]
        if not np.array_equal(actual, expected):
            raise ValueError(f"{table} IDs differ from the frozen model.")

    counts, gaps = [
        load_npz(MODEL_DIR / name).tocsr() for name in ("counts.npz", "gap.npz")
    ]
    counts.sort_indices()
    gaps.sort_indices()
    if not (
        counts.shape == gaps.shape == (len(users), len(products))
        and np.array_equal(counts.indptr, gaps.indptr)
        and np.array_equal(counts.indices, gaps.indices)
    ):
        raise ValueError("Frozen counts, gaps and mappings are inconsistent.")

    result = db.execute("SELECT * FROM purchases ORDER BY user_id, product_id")
    start = 0
    while True:
        batch = result.fetch_df_chunk(128)
        if batch is None or batch.empty:
            break
        stop = start + len(batch)
        rows = np.searchsorted(counts.indptr, np.arange(start, stop), side="right") - 1
        if not (
            stop <= counts.nnz
            and np.array_equal(batch.user_id, users[rows])
            and np.array_equal(batch.product_id, products[counts.indices[start:stop]])
            and np.array_equal(batch.times_bought, counts.data[start:stop])
            and np.array_equal(batch.last_gap, gaps.data[start:stop])
        ):
            raise ValueError(
                "Purchase history differs from the frozen model. Check the order cutoff."
            )
        start = stop
    if start != counts.nnz:
        raise ValueError("Incomplete purchase history.")
    print(f"Verified {start:,} customer-product pairs against the frozen model.")


def main() -> None:
    validate_inputs()
    if SERVING_DIR.exists() and any(SERVING_DIR.iterdir()):
        raise FileExistsError(
            f"Existing serving files preserved. Use an empty folder: {SERVING_DIR}"
        )

    # Publish the four files together only after validation succeeds.
    with TemporaryDirectory(dir=SERVING_DIR.parent) as tmp:
        work = Path(tmp)
        stage = work / "ready"
        stage.mkdir()
        with duckdb.connect(
            str(work / "build.duckdb"), config={"threads": 4, "memory_limit": "1GB"}
        ) as db:
            db.execute("SET temp_directory = ?", [str(work / "spill")])
            for filename in PROCESSED_FILES:
                path = PROCESSED_DIR / filename
                db.read_parquet(str(path)).create_view(f"raw_{path.stem}")

            prepare_catalog(db, stage)
            prepare_history(db, stage)
            prepare_customers(db, stage)
            prepare_popularity(db, stage)
            validate_data(db)

        if SERVING_DIR.exists():
            SERVING_DIR.rmdir()  # Only removes an empty directory.
        stage.rename(SERVING_DIR)
    print(f"Serving data ready in {SERVING_DIR}")


if __name__ == "__main__":
    main()
