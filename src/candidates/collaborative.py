"""Sparse interaction matrices and collaborative recommendation models."""

from typing import Literal

import duckdb
import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix


WeightingType = Literal["binary", "frequency", "log_frequency"]


def build_interaction_matrix(
    con: duckdb.DuckDBPyConnection,
    weighting: WeightingType = "log_frequency",
) -> tuple[csr_matrix, np.ndarray, np.ndarray]:
    """Build a sparse customer-product matrix from historical purchases."""

    if weighting not in {"binary", "frequency", "log_frequency"}:
        raise ValueError(f"Unsupported weighting method: {weighting}")

    # Keep stable customer and product index mappings.
    user_ids = con.execute(
        """
        SELECT user_id
        FROM customer_features
        ORDER BY user_id
        """
    ).fetchnumpy()["user_id"]

    product_ids = con.execute(
        """
        SELECT product_id
        FROM product_features
        ORDER BY product_id
        """
    ).fetchnumpy()["product_id"]

    interactions = con.execute(
        """
        SELECT
            user_id,
            product_id,
            cp_purchase_count

        FROM interaction_features
        """
    ).fetchnumpy()

    # Map original identifiers to zero-based matrix indices.
    rows = np.searchsorted(
        user_ids,
        interactions["user_id"],
    ).astype(np.int32)

    columns = np.searchsorted(
        product_ids,
        interactions["product_id"],
    ).astype(np.int32)

    if (
        np.any(rows >= len(user_ids))
        or np.any(columns >= len(product_ids))
        or not np.array_equal(user_ids[rows], interactions["user_id"])
        or not np.array_equal(product_ids[columns], interactions["product_id"])
    ):
        raise ValueError("Invalid customer or product index mapping.")

    values = interactions["cp_purchase_count"].astype(np.float32)

    if np.any(values <= 0) or not np.isfinite(values).all():
        raise ValueError("Invalid historical purchase counts.")

    if weighting == "binary":
        values.fill(1.0)

    elif weighting == "log_frequency":
        np.log1p(values, out=values)

    matrix = csr_matrix(
        (values, (rows, columns)),
        shape=(len(user_ids), len(product_ids)),
        dtype=np.float32,
    )

    if matrix.nnz != len(values):
        raise ValueError("Duplicate customer-product interactions detected.")

    matrix.sort_indices()

    return matrix, user_ids, product_ids


def _top_k_indices(
    indices: np.ndarray,
    scores: np.ndarray,
    k: int,
) -> np.ndarray:
    """Select the highest scores with deterministic tie-breaking."""

    if scores.size <= k:
        return np.lexsort((indices, -scores))

    threshold = np.partition(scores, -k)[-k]

    higher = np.flatnonzero(scores > threshold)
    tied = np.flatnonzero(scores == threshold)

    remaining = k - higher.size

    selected = np.concatenate(
        [
            higher,
            tied[np.argsort(indices[tied])[:remaining]],
        ]
    )

    order = np.lexsort(
        (indices[selected], -scores[selected])
    )

    return selected[order]


def build_item_similarity(
    interaction_matrix: csr_matrix,
    n_neighbors: int = 50,
    min_shared_customers: int = 3,
    block_size: int = 256,
) -> csr_matrix:
    """Build a sparse product similarity matrix using cosine similarity."""

    if min(n_neighbors, min_shared_customers, block_size) < 1:
        raise ValueError("Similarity parameters must be positive.")

    if interaction_matrix.nnz == 0:
        raise ValueError("Interaction matrix is empty.")

    if not np.isfinite(interaction_matrix.data).all():
        raise ValueError("Interaction weights must be finite.")

    if np.any(interaction_matrix.data <= 0):
        raise ValueError("Interaction weights must be positive.")

    n_products = interaction_matrix.shape[1]

    if n_neighbors >= n_products:
        raise ValueError("Neighbour count must be below catalogue size.")

    # Normalize product vectors.
    item_matrix = interaction_matrix.T.tocsr().astype(
        np.float32,
        copy=False,
    )

    norms = np.sqrt(
        np.asarray(item_matrix.multiply(item_matrix).sum(axis=1)).ravel()
    )

    inverse_norms = np.divide(
        1.0,
        norms,
        out=np.zeros_like(norms),
        where=norms > 0,
    )

    item_matrix = item_matrix.multiply(
        inverse_norms[:, None]
    ).tocsr()

    # Count distinct customers shared by each product pair.
    binary_matrix = item_matrix.copy()
    binary_matrix.data.fill(1.0)

    item_transpose = item_matrix.T.tocsr()
    binary_transpose = binary_matrix.T.tocsr()

    max_entries = n_products * n_neighbors

    indices = np.empty(max_entries, dtype=np.int32)
    values = np.empty(max_entries, dtype=np.float32)
    indptr = np.zeros(n_products + 1, dtype=np.int32)

    position = 0

    for start in range(0, n_products, block_size):
        end = min(start + block_size, n_products)

        similarities = item_matrix[start:end] @ item_transpose
        support = binary_matrix[start:end] @ binary_transpose

        # Remove product pairs with insufficient shared history.
        support.data = (
            support.data >= min_shared_customers
        ).astype(np.float32)

        support.eliminate_zeros()

        similarities = similarities.multiply(support).tocsr()

        del support

        for local_row in range(end - start):
            product_index = start + local_row

            left = similarities.indptr[local_row]
            right = similarities.indptr[local_row + 1]

            row_indices = similarities.indices[left:right]
            row_scores = similarities.data[left:right]

            valid = (
                (row_indices != product_index)
                & (row_scores > 0)
            )

            row_indices = row_indices[valid]
            row_scores = row_scores[valid]

            selected = _top_k_indices(
                row_indices,
                row_scores,
                n_neighbors,
            )

            size = selected.size

            indices[position : position + size] = row_indices[selected]

            values[position : position + size] = np.minimum(
                row_scores[selected],
                1.0,
            )

            position += size
            indptr[product_index + 1] = position

        del similarities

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


def _build_seed_matrix(
    con: duckdb.DuckDBPyConnection,
    user_ids: np.ndarray,
    product_ids: np.ndarray,
    n_seeds: int,
) -> csr_matrix:
    """Build a sparse matrix of customer seed products."""

    seeds = con.execute(
        """
        SELECT
            user_id,
            product_id,
            score
        FROM frequency_candidates
        WHERE rank <= ?
        """,
        [n_seeds],
    ).fetchnumpy()

    rows = np.searchsorted(user_ids, seeds["user_id"])
    cols = np.searchsorted(product_ids, seeds["product_id"])

    if (
        np.any(rows >= user_ids.size)
        or np.any(cols >= product_ids.size)
        or not np.array_equal(user_ids[rows], seeds["user_id"])
        or not np.array_equal(product_ids[cols], seeds["product_id"])
    ):
        raise ValueError("Invalid seed customer or product mapping.")

    weights = seeds["score"].astype(np.float32, copy=False)

    if not np.isfinite(weights).all() or np.any(weights <= 0):
        raise ValueError("Seed weights must be positive and finite.")

    return csr_matrix(
        (weights, (rows, cols)),
        shape=(user_ids.size, product_ids.size),
        dtype=np.float32,
    )


def _rank_discovery_candidates(
    scores: csr_matrix,
    history: csr_matrix,
    batch_user_ids: np.ndarray,
    product_ids: np.ndarray,
    limit: int,
) -> pd.DataFrame:
    """Exclude historical products and rank discovery candidates."""

    max_rows = batch_user_ids.size * limit

    users = np.empty(max_rows, dtype=np.int32)
    products = np.empty(max_rows, dtype=np.int32)
    values = np.empty(max_rows, dtype=np.float32)
    ranks = np.empty(max_rows, dtype=np.int16)

    position = 0

    scores.sort_indices()

    for row, user_id in enumerate(batch_user_ids):
        left, right = scores.indptr[row : row + 2]

        candidate_indices = scores.indices[left:right]
        candidate_scores = scores.data[left:right]

        if candidate_indices.size == 0:
            continue

        history_left, history_right = history.indptr[row : row + 2]

        purchased = history.indices[history_left:history_right]

        # Remove all previously purchased products.
        valid = ~np.isin(
            candidate_indices,
            purchased,
            assume_unique=True,
        )

        candidate_indices = candidate_indices[valid]
        candidate_scores = candidate_scores[valid]

        if candidate_indices.size == 0:
            continue

        selected = _top_k_indices(
            candidate_indices,
            candidate_scores,
            limit,
        )

        size = selected.size
        end = position + size

        users[position:end] = user_id

        products[position:end] = product_ids[
            candidate_indices[selected]
        ]

        values[position:end] = candidate_scores[selected]

        ranks[position:end] = np.arange(
            1,
            size + 1,
            dtype=np.int16,
        )

        position = end

    return pd.DataFrame(
        {
            "user_id": users[:position],
            "product_id": products[:position],
            "score": values[:position],
            "rank": ranks[:position],
        }
    )


def create_similarity_candidates(
    con: duckdb.DuckDBPyConnection,
    interaction_matrix: csr_matrix,
    similarity_matrix: csr_matrix,
    user_ids: np.ndarray,
    product_ids: np.ndarray,
    generator: Literal["item_knn", "association"] = "item_knn",
    limit: int = 60,
    n_seeds: int = 10,
    batch_size: int = 1_000,
) -> None:
    """Generate discovery candidates from product similarities."""

    if generator not in {"item_knn", "association"}:
        raise ValueError(f"Unknown similarity generator: {generator}")

    if not 1 <= limit <= 32_767:
        raise ValueError("Invalid candidate limit.")

    if n_seeds < 1 or batch_size < 1:
        raise ValueError("Seed count and batch size must be positive.")

    if interaction_matrix.shape != (user_ids.size, product_ids.size):
        raise ValueError("Interaction matrix dimensions do not match.")

    if similarity_matrix.shape != (product_ids.size, product_ids.size):
        raise ValueError("Similarity matrix dimensions do not match.")

    if not interaction_matrix.has_canonical_format:
        raise ValueError("Interaction matrix must have canonical format.")

    if not similarity_matrix.has_canonical_format:
        raise ValueError("Similarity matrix must have canonical format.")

    seed_matrix = _build_seed_matrix(
        con,
        user_ids,
        product_ids,
        n_seeds,
    )

    table_name = f"{generator}_candidates"

    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE {table_name} (
            user_id INTEGER,
            product_id INTEGER,
            score FLOAT,
            rank SMALLINT
        )
        """
    )

    for start in range(0, user_ids.size, batch_size):
        end = min(start + batch_size, user_ids.size)

        scores = seed_matrix[start:end] @ similarity_matrix

        scores.sum_duplicates()
        scores.eliminate_zeros()

        candidate_batch = _rank_discovery_candidates(
            scores=scores,
            history=interaction_matrix[start:end],
            batch_user_ids=user_ids[start:end],
            product_ids=product_ids,
            limit=limit,
        )

        if candidate_batch.empty:
            continue

        con.register("similarity_candidate_batch", candidate_batch)

        try:
            con.execute(
                f"""
                INSERT INTO {table_name}
                SELECT
                    user_id,
                    product_id,
                    score,
                    rank
                FROM similarity_candidate_batch
                """
            )
        finally:
            con.unregister("similarity_candidate_batch")