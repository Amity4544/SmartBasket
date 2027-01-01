"""Build five recommendation tables from SmartBasket's frozen snapshot."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import numpy as np
import pandas as pd
from implicit.cpu.als import AlternatingLeastSquares
from scipy import sparse
from threadpoolctl import threadpool_limits

from src.config import (
    BATCH_SIZE,
    MIN_SHARED_ORDERS,
    MODEL_DIR,
    SERVING_DIR,
    SHELF_SIZE,
    TOP_K,
    validate_inputs,
)
from src.prepare_data import export, validate_data

INPUTS = ("products", "customers", "purchase_history", "popular_products")
OUTPUTS = ("personalized", "buy_again", "discovery", "similar_products", "associations")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def register_inputs(db):
    """Verify that the four serving tables belong to this model snapshot."""
    for name in INPUTS:
        db.read_parquet(str(SERVING_DIR / f"{name}.parquet")).create_view(name)
    db.read_parquet(str(MODEL_DIR / "top10.parquet")).create_view("frozen_top")
    db.execute("""
        CREATE TEMP TABLE purchases AS
        SELECT user_id, product_id, count(*)::INTEGER AS times_bought,
               min(order_gap) AS last_gap
        FROM purchase_history GROUP BY user_id, product_id
    """)
    validate_data(db)


def prepare_rankings(db, folder):
    # Preserve the original rank, including ties resolved during evaluation.
    export(
        db,
        folder,
        "personalized",
        """
        SELECT user_id, product_id, rank, times_bought IS NOT NULL AS is_repeat,
               coalesce(times_bought,0) AS purchases, last_gap AS order_gap
        FROM frozen_top LEFT JOIN purchases USING (user_id,product_id)
        ORDER BY user_id,rank
    """,
    )
    # Halve the purchase weight every five orders.
    export(
        db,
        folder,
        "buy_again",
        f"""
        SELECT user_id,product_id,times_bought AS purchases,last_gap AS order_gap,
               row_number() OVER (PARTITION BY user_id
                   ORDER BY times_bought * power(2.0,-last_gap/5.0) DESC, product_id) AS rank
        FROM purchases QUALIFY rank <= {SHELF_SIZE}
        ORDER BY user_id,rank
    """,
    )


def load_models():
    settings = json.loads(
        (MODEL_DIR / "selection.json").read_text(encoding="utf-8-sig")
    )
    require(
        settings["selected"] == "Tuned / LightGBM",
        "Expected the tuned LightGBM snapshot.",
    )
    with np.load(MODEL_DIR / "mappings.npz") as maps:
        users, products = maps["users"], maps["products"]
    counts = sparse.load_npz(MODEL_DIR / "counts.npz").tocsr()
    knn = sparse.load_npz(MODEL_DIR / "tuned_knn.npz").tocsr()
    als = AlternatingLeastSquares.load(str(MODEL_DIR / "tuned_als.npz"))
    als.num_threads = 4
    require(
        knn.shape == (len(products), len(products))
        and not knn.diagonal().any()
        and np.isfinite(knn.data).all()
        and (knn.data > 0).all(),
        "Invalid KNN matrix.",
    )
    for factors, size in [
        (als.user_factors, len(users)),
        (als.item_factors, len(products)),
    ]:
        require(
            factors.shape == (size, settings["tuned"]["als"]["factors"])
            and np.isfinite(factors).all(),
            "Invalid ALS factors.",
        )
    return users, products, counts, knn, als, settings["tuned"]["hybrid"]


def append_rows(db, table, rows):
    if rows:
        frame = pd.DataFrame.from_records(rows)
        db.register("batch_rows", frame)
        try:
            db.execute(f"INSERT INTO {table} SELECT * FROM batch_rows")
        finally:
            db.unregister("batch_rows")


def fuse(als_ids, knn_ids, constant):
    """Combine source ranks without comparing scores on different scales."""
    ar = {int(j): r for r, j in enumerate(als_ids, 1)}
    kr = {int(j): r for r, j in enumerate(knn_ids, 1)}
    scores = {
        j: (1 / (constant + ar[j]) if j in ar else 0)
        + (1 / (constant + kr[j]) if j in kr else 0)
        for j in ar.keys() | kr.keys()
    }
    for rank, j in enumerate(
        sorted(scores, key=lambda j: (-scores[j], j))[:SHELF_SIZE], 1
    ):
        yield j, rank, ar.get(j), kr.get(j), scores[j]


def generate_discovery(db, folder, users, products, counts, knn, als, params):
    """Score only active products that the customer has never bought."""
    db.execute("""CREATE TEMP TABLE discoveries(user_id INT,product_id INT,
                rank INT,als_rank INT,knn_rank INT,score DOUBLE)""")
    active = counts.getnnz(axis=0) > 0
    inactive = np.flatnonzero(~active).tolist()
    depth = min(params["als"], int(active.sum()) - int(np.diff(counts.indptr).max()))
    require(depth > 0, "No unseen products available for at least one customer.")
    for start in range(0, len(users), BATCH_SIZE):
        rows = np.arange(start, min(start + BATCH_SIZE, len(users)), dtype=np.int32)
        hist = counts[rows]
        ids, scores = als.recommend(
            rows,
            hist,
            N=depth,
            filter_already_liked_items=True,
            filter_items=inactive or None,
        )
        require(
            (ids >= 0).all()
            and (ids < len(products)).all()
            and np.isfinite(scores).all()
            and (scores > -1e30).all(),
            "Invalid ALS recommendations.",
        )
        related = (hist @ knn).tocsr()
        batch = []
        for i, u in enumerate(rows):
            seen = hist.indices[hist.indptr[i] : hist.indptr[i + 1]]
            sl = slice(related.indptr[i], related.indptr[i + 1])
            idx, values = related.indices[sl], related.data[sl]
            ok = active[idx] & ~np.isin(idx, seen)
            idx, values = idx[ok], values[ok]
            neighbours = idx[np.lexsort((idx, -values))[: params["knn"]]]
            for j, rank, ar, kr, score in fuse(ids[i], neighbours, params["rrf"]):
                batch.append((users[u], products[j], rank, ar, kr, score))
        append_rows(db, "discoveries", batch)
        if start % (50 * BATCH_SIZE) == 0:
            print(f"Discovery {rows[-1] + 1:,}/{len(users):,}", flush=True)
    export(db, folder, "discovery", "SELECT * FROM discoveries ORDER BY user_id,rank")


def generate_similar(db, folder, products, knn):
    graph = knn.tocoo()
    frame = pd.DataFrame(
        {
            "product_id": products[graph.row],
            "related_id": products[graph.col],
            "similarity": graph.data,
        }
    )
    db.register("neighbours", frame)
    export(
        db,
        folder,
        "similar_products",
        f"""
        SELECT *,row_number() OVER (PARTITION BY product_id
            ORDER BY similarity DESC,related_id) AS rank
        FROM neighbours QUALIFY rank<={SHELF_SIZE} ORDER BY product_id,rank
    """,
    )
    db.unregister("neighbours")


def basket_matrix(db, products):
    """Build sparse product rows directly from ordered purchase records."""
    freq = db.execute("""SELECT product_id,count(*) AS n FROM purchase_history
                       GROUP BY product_id ORDER BY product_id""").fetchnumpy()
    index = np.searchsorted(products, freq["product_id"])
    sizes = np.zeros(len(products), np.int64)
    sizes[index] = freq["n"]
    ptr = np.r_[0, sizes.cumsum()]
    orders = np.empty(ptr[-1], np.int32)
    result = db.execute(
        "SELECT order_id FROM purchase_history ORDER BY product_id,order_id"
    )
    start = 0
    while True:
        chunk = result.fetch_df_chunk(128)
        if chunk is None or chunk.empty:
            break
        orders[start : start + len(chunk)] = chunk.order_id
        start += len(chunk)
    matrix = sparse.csr_matrix(
        (np.ones(len(orders), np.int32), orders, ptr),
        shape=(len(products), int(orders.max()) + 1),
    )
    require(matrix.has_canonical_format, "Repeated product in the same order.")
    return matrix


def generate_associations(db, folder, products):
    """Rank co-purchases by cosine similarity with a minimum support filter."""
    items = basket_matrix(db, products)
    baskets = items.T.tocsr()
    freq = np.diff(items.indptr).astype(float)
    db.execute("""CREATE TEMP TABLE pairs(product_id INT,related_id INT,
                  shared_orders INT,confidence DOUBLE,score DOUBLE)""")
    # Multiply a block at a time to avoid a dense catalogue-by-catalogue matrix.
    for start in range(0, len(products), BATCH_SIZE):
        block = items[start : start + BATCH_SIZE] @ baskets
        batch = []
        for i in range(block.shape[0]):
            a = start + i
            sl = slice(block.indptr[i], block.indptr[i + 1])
            b, n = block.indices[sl], block.data[sl]
            ok = (a != b) & (n >= MIN_SHARED_ORDERS)
            b, n = b[ok], n[ok]
            score = n / np.sqrt(freq[a] * freq[b])
            for j in np.lexsort((b, -score))[:SHELF_SIZE]:
                batch.append(
                    (products[a], products[b[j]], n[j], n[j] / freq[a], score[j])
                )
        append_rows(db, "pairs", batch)
        if start % (20 * BATCH_SIZE) == 0:
            print(
                f"Associations {min(start + BATCH_SIZE, len(products)):,}/{len(products):,}",
                flush=True,
            )
    export(
        db,
        folder,
        "associations",
        """
        SELECT *,row_number() OVER(PARTITION BY product_id ORDER BY score DESC,related_id) AS rank
        FROM pairs ORDER BY product_id,rank
    """,
    )


def validate_outputs(db):
    def scalar(query):
        return db.execute(query).fetchall()[0][0]

    customers = scalar("SELECT count(*) FROM customers")
    for name in OUTPUTS:
        personal = name in ("personalized", "buy_again", "discovery")
        key, item = (
            ("user_id", "product_id") if personal else ("product_id", "related_id")
        )
        parent = "customers" if personal else "popular_products"
        require(
            not scalar(f"SELECT count(*) FROM {name} ANTI JOIN {parent} USING({key})"),
            f"Invalid owner in {name}",
        )
        require(
            not scalar(f"""SELECT count(*) FROM {name} a ANTI JOIN popular_products p
                            ON a.{item}=p.product_id"""),
            f"Invalid item in {name}",
        )
        groups, bad = db.execute(f"""
            SELECT count(*),count(*) FILTER (WHERE n<>items OR n<>ranks OR lo<>1 OR hi<>n
                OR n>{SHELF_SIZE} {"OR n<>" + str(TOP_K) if name == "personalized" else ""})
            FROM (SELECT {key},count(*) n,count(DISTINCT {item}) items,
                  count(DISTINCT rank) ranks,min(rank) lo,max(rank) hi
                  FROM {name} GROUP BY 1)
        """).fetchall()[0]
        require(
            not bad and (not personal or groups == customers),
            f"Invalid coverage or ranks in {name}",
        )
        if not personal:
            require(
                not scalar(f"SELECT count(*) FROM {name} WHERE product_id=related_id"),
                f"Self-link in {name}",
            )
    require(
        not scalar(
            "SELECT count(*) FROM discovery JOIN purchases USING(user_id,product_id)"
        ),
        "Discovery includes past purchases.",
    )


def main():
    validate_inputs()
    files = [SERVING_DIR / f"{name}.parquet" for name in OUTPUTS]
    for name in INPUTS:
        if not (SERVING_DIR / f"{name}.parquet").is_file():
            raise FileNotFoundError(
                f"Missing {name}.parquet. Run python -m src.prepare_data first."
            )
    for path in files:
        if path.exists():
            raise FileExistsError(f"Existing file preserved: {path}")

    with (
        TemporaryDirectory(dir=SERVING_DIR.parent) as tmp,
        threadpool_limits(1, user_api="blas"),
    ):
        stage = Path(tmp)
        with duckdb.connect(
            str(stage / "work.duckdb"), config={"threads": 4, "memory_limit": "1GB"}
        ) as db:
            register_inputs(db)
            prepare_rankings(db, stage)
            users, products, counts, knn, als, params = load_models()
            generate_discovery(db, stage, users, products, counts, knn, als, params)
            generate_similar(db, stage, products, knn)
            del users, counts, knn, als
            generate_associations(db, stage, products)
            validate_outputs(db)

        # Publish only after all five checks pass.
        published = []
        try:
            for path in files:
                if path.exists():
                    raise FileExistsError(path)
                (stage / path.name).rename(path)
                published.append(path)
        except OSError:
            for path in published:
                path.unlink()
            raise
    print(f"All five recommendation tables validated and saved in {SERVING_DIR}")


if __name__ == "__main__":
    main()
