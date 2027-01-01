"""Build historical basket representations for product associations."""

import duckdb
import numpy as np
from scipy.sparse import csr_matrix
from src.candidates.collaborative import _top_k_indices


def create_historical_baskets(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """Select historical orders using snapshot-specific boundaries."""

    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE association_orders AS

        SELECT
            o.order_id,
            o.user_id,
            o.order_number

        FROM orders AS o

        JOIN order_splits AS s
            ON o.order_id = s.order_id

        JOIN customer_features AS c
            ON o.user_id = c.user_id

        WHERE s.data_split = 'development'
            AND o.order_number <= c.customer_total_orders
        """
    )

    con.execute(
        """
        CREATE OR REPLACE TEMP VIEW association_purchases AS

        SELECT
            o.order_id,
            p.product_id

        FROM association_orders AS o

        JOIN order_products_prior AS p
            ON o.order_id = p.order_id
        """
    )


def build_basket_matrix(
    con: duckdb.DuckDBPyConnection,
    product_ids: np.ndarray,
    batch_size: int = 500_000,
) -> tuple[csr_matrix, np.ndarray]:
    """Build a binary order-product matrix using historical baskets."""

    if batch_size < 1:
        raise ValueError("Batch size must be positive.")

    if product_ids.size == 0 or np.any(np.diff(product_ids) <= 0):
        raise ValueError("Product IDs must be sorted and unique.")

    order_ids = con.execute(
        """
        SELECT order_id
        FROM association_orders
        ORDER BY order_id
        """
    ).fetchnumpy()["order_id"]

    if order_ids.size == 0:
        raise ValueError("No historical orders available.")

    if np.any(np.diff(order_ids) <= 0):
        raise ValueError("Historical order IDs must be unique.")

    n_purchases = con.execute(
        """
        SELECT COUNT(*)
        FROM association_purchases
        """
    ).fetchone()[0]

    if n_purchases == 0:
        raise ValueError("No historical purchases available.")

    indices = np.empty(n_purchases, dtype=np.int32)

    order_counts = np.zeros(
        order_ids.size,
        dtype=np.int32,
    )

    position = 0

    result = con.execute(
        """
        SELECT
            order_id,
            product_id

        FROM association_purchases

        ORDER BY order_id, product_id
        """
    )

    vectors_per_batch = max(1, batch_size // 2048)

    while True:
        batch = result.fetch_df_chunk(vectors_per_batch)

        if batch.empty:
            break

        batch_orders = batch["order_id"].to_numpy()
        batch_products = batch["product_id"].to_numpy()

        rows = np.searchsorted(order_ids, batch_orders)
        cols = np.searchsorted(product_ids, batch_products)

        if (
            np.any(rows >= order_ids.size)
            or np.any(cols >= product_ids.size)
            or not np.array_equal(order_ids[rows], batch_orders)
            or not np.array_equal(product_ids[cols], batch_products)
        ):
            raise ValueError("Invalid order or product mapping.")

        end = position + len(batch)

        indices[position:end] = cols

        np.add.at(order_counts, rows, 1)

        position = end

    if position != n_purchases:
        raise ValueError("Historical purchase count mismatch.")

    if np.any(order_counts == 0):
        raise ValueError("Empty historical baskets detected.")

    indptr = np.empty(order_ids.size + 1, dtype=np.int32)

    indptr[0] = 0

    np.cumsum(
        order_counts,
        dtype=np.int32,
        out=indptr[1:],
    )

    values = np.ones(n_purchases, dtype=np.float32)

    matrix = csr_matrix(
        (values, indices, indptr),
        shape=(order_ids.size, product_ids.size),
        dtype=np.float32,
    )

    if not matrix.has_canonical_format:
        raise ValueError("Duplicate or unsorted basket interactions.")

    return matrix, order_ids


def build_basket_similarity(
    basket_matrix: csr_matrix,
    n_neighbors: int = 50,
    min_support: int = 5,
    block_size: int = 128,
) -> csr_matrix:
    """Calculate product similarities from shared historical baskets."""

    if min(n_neighbors, min_support, block_size) < 1:
        raise ValueError("Similarity parameters must be positive.")

    if basket_matrix.nnz == 0:
        raise ValueError("Basket matrix is empty.")

    if not basket_matrix.has_canonical_format:
        raise ValueError("Basket matrix must have canonical format.")

    if not np.all(basket_matrix.data == 1):
        raise ValueError("Basket interactions must be binary.")

    n_products = basket_matrix.shape[1]

    if n_neighbors >= n_products:
        raise ValueError("Neighbour count must be below catalogue size.")

    # Prepare product vectors and historical purchase counts.
    baskets = basket_matrix.astype(np.float32, copy=False)

    product_matrix = baskets.T.tocsr()

    purchase_counts = np.diff(
        product_matrix.indptr
    ).astype(np.float64)

    norms = np.sqrt(purchase_counts)

    max_entries = n_products * n_neighbors

    indices = np.empty(max_entries, dtype=np.int32)
    values = np.empty(max_entries, dtype=np.float32)
    indptr = np.zeros(n_products + 1, dtype=np.int32)

    position = 0

    for start in range(0, n_products, block_size):
        end = min(start + block_size, n_products)

        # Calculate co-occurrences once for each product block.
        cooccurrence = product_matrix[start:end] @ baskets

        for local_row in range(end - start):
            product_index = start + local_row

            left = cooccurrence.indptr[local_row]
            right = cooccurrence.indptr[local_row + 1]

            neighbors = cooccurrence.indices[left:right]
            counts = cooccurrence.data[left:right]

            valid = (
                (neighbors != product_index)
                & (counts >= min_support)
            )

            neighbors = neighbors[valid]
            counts = counts[valid]

            if neighbors.size == 0:
                indptr[product_index + 1] = position
                continue

            similarities = counts / (
                norms[product_index] * norms[neighbors]
            )

            selected = _top_k_indices(
                neighbors,
                similarities,
                n_neighbors,
            )

            size = selected.size
            next_position = position + size

            indices[position:next_position] = neighbors[selected]

            values[position:next_position] = np.minimum(
                similarities[selected],
                1.0,
            )

            position = next_position
            indptr[product_index + 1] = position

        del cooccurrence

    similarity_matrix = csr_matrix(
        (
            values[:position].copy(),
            indices[:position].copy(),
            indptr,
        ),
        shape=(n_products, n_products),
        dtype=np.float32,
    )

    similarity_matrix.sort_indices()

    return similarity_matrix