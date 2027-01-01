"""Train an implicit ALS recommendation model."""

import duckdb
import numpy as np
import pandas as pd
from implicit.cpu.als import AlternatingLeastSquares
from scipy.sparse import csr_matrix
from threadpoolctl import threadpool_limits


def train_als_model(
    interaction_matrix: csr_matrix,
    factors: int = 64,
    regularization: float = 0.05,
    alpha: float = 20.0,
    iterations: int = 15,
    num_threads: int = 2,
    random_state: int = 42,
) -> AlternatingLeastSquares:
    """Train ALS using historical customer-product interactions."""

    if interaction_matrix.nnz == 0:
        raise ValueError("Interaction matrix is empty.")

    if not interaction_matrix.has_canonical_format:
        raise ValueError("Interaction matrix must have canonical format.")

    if not np.isfinite(interaction_matrix.data).all():
        raise ValueError("Interaction weights must be finite.")

    if np.any(interaction_matrix.data <= 0):
        raise ValueError("Interaction weights must be positive.")

    if min(factors, iterations, num_threads) < 1:
        raise ValueError("Model parameters must be positive.")

    if regularization <= 0 or alpha <= 0:
        raise ValueError("Regularization and alpha must be positive.")

    # Prevent nested BLAS parallelism during training.
    with threadpool_limits(limits=1, user_api="blas"):
        model = AlternatingLeastSquares(
            factors=factors,
            regularization=regularization,
            alpha=alpha,
            iterations=iterations,
            dtype=np.float32,
            use_native=True,
            use_cg=True,
            num_threads=num_threads,
            random_state=random_state,
        )

        model.fit(
            interaction_matrix,
            show_progress=True,
        )

    return model


def create_als_candidates(
    con: duckdb.DuckDBPyConnection,
    model: AlternatingLeastSquares,
    interaction_matrix: csr_matrix,
    user_ids: np.ndarray,
    product_ids: np.ndarray,
    limit: int = 80,
    batch_size: int = 1_000,
    exclude_purchased: bool = True,
) -> None:
    """Generate personalized ALS candidates in batches."""

    if not 1 <= limit <= 32_767:
        raise ValueError("Invalid candidate limit.")

    if batch_size < 1:
        raise ValueError("Batch size must be positive.")

    if interaction_matrix.shape != (user_ids.size, product_ids.size):
        raise ValueError("Interaction matrix dimensions do not match.")

    if model.user_factors.shape[0] != user_ids.size:
        raise ValueError("Customer embedding dimensions do not match.")

    if model.item_factors.shape[0] != product_ids.size:
        raise ValueError("Product embedding dimensions do not match.")

    active_products = np.asarray(
        interaction_matrix.getnnz(axis=0)
    ).ravel() > 0

    excluded_items = np.flatnonzero(
        ~active_products
    ).astype(np.int32)

    available_products = np.count_nonzero(active_products)

    if exclude_purchased:
        available_products -= int(
            np.diff(interaction_matrix.indptr).max()
        )

    if limit > available_products:
        raise ValueError("Insufficient eligible products.")

    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE als_candidates (
            user_id INTEGER,
            product_id INTEGER,
            score FLOAT,
            rank SMALLINT
        )
        """
    )

    candidate_ranks = np.arange(
        1,
        limit + 1,
        dtype=np.int16,
    )

    with threadpool_limits(limits=1, user_api="blas"):
        for start in range(0, user_ids.size, batch_size):
            end = min(start + batch_size, user_ids.size)

            batch_indices = np.arange(
                start,
                end,
                dtype=np.int32,
            )

            indices, scores = model.recommend(
                userid=batch_indices,
                user_items=interaction_matrix[start:end],
                N=limit,
                filter_already_liked_items=exclude_purchased,
                filter_items=excluded_items,
            )

            if indices.shape != (end - start, limit):
                raise ValueError("Unexpected ALS recommendation shape.")

            if np.any(indices < 0) or np.any(indices >= product_ids.size):
                raise ValueError("Invalid ALS product indices.")

            if not np.isfinite(scores).all():
                raise ValueError("Invalid ALS recommendation scores.")

            candidate_batch = pd.DataFrame(
                {
                    "user_id": np.repeat(
                        user_ids[start:end],
                        limit,
                    ),
                    "product_id": product_ids[indices.ravel()],
                    "score": scores.ravel().astype(
                        np.float32,
                        copy=False,
                    ),
                    "rank": np.tile(
                        candidate_ranks,
                        end - start,
                    ),
                }
            )

            con.register("als_candidate_batch", candidate_batch)

            try:
                con.execute(
                    """
                    INSERT INTO als_candidates
                    SELECT
                        user_id,
                        product_id,
                        score,
                        rank
                    FROM als_candidate_batch
                    """
                )
            finally:
                con.unregister("als_candidate_batch")