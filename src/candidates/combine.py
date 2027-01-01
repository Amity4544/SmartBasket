"""Combine candidate generators and preserve retrieval signals."""

import duckdb

SOURCES = (
    "frequency",
    "replenishment",
    "item_knn",
    "als",
    "association",
    "category",
)


def combine_candidates(
    con: duckdb.DuckDBPyConnection,
    batch_size: int = 10_000,
) -> None:
    """Merge candidate tables while preserving source ranks and scores."""

    if type(batch_size) is not int or batch_size < 1:
        raise ValueError("Batch size must be a positive integer.")

    union_sql = " UNION ALL ".join(
        f"SELECT user_id, product_id, rank, score, '{name}' AS src "
        f"FROM {name}_candidates"
        for name in SOURCES
    )

    columns = ", ".join(
        f"MAX({field}) FILTER (WHERE src = '{name}') AS {name}_{field}"
        for name in SOURCES
        for field in ("rank", "score")
    )

    query = f"""
        SELECT
            user_id,
            product_id,
            {columns},

            COUNT(*)::TINYINT AS source_count,

            MIN(rank)::SMALLINT AS best_rank,

            BOOL_OR(
                src IN ('frequency', 'replenishment')
            ) AS is_historical_product

        FROM ({union_sql}) AS candidates

        WHERE user_id >= ? AND user_id < ?

        GROUP BY user_id, product_id
    """

    first, last = con.execute(
        """
        SELECT
            MIN(user_id),
            MAX(user_id)
        FROM customer_features
        """
    ).fetchone()

    if first is None:
        raise ValueError("Customer features are empty.")

    for start in range(first, last + 1, batch_size):
        command = (
            "CREATE OR REPLACE TEMP TABLE candidate_pool AS "
            if start == first
            else "INSERT INTO candidate_pool "
        )

        con.execute(
            command + query,
            [start, start + batch_size],
        )


def rank_candidates(
    con: duckdb.DuckDBPyConnection,
    rrf_k: int = 60,
    batch_size: int = 10_000,
) -> None:
    """Calculate standard and quota-based reciprocal rank fusion."""

    if min(rrf_k, batch_size) < 1:
        raise ValueError("RRF constant and batch size must be positive.")

    score_expression = " + ".join(
        f"COALESCE(1.0 / ({rrf_k} + {name}_rank), 0.0)"
        for name in SOURCES
    )

    query = f"""
        WITH scored AS (
            SELECT
                user_id,
                product_id,
                is_historical_product,
                best_rank,

                {score_expression} AS rrf_score

            FROM candidate_pool

            WHERE user_id >= ? AND user_id < ?
        ),

        ranked AS (
            SELECT
                *,

                ROW_NUMBER() OVER (
                    PARTITION BY user_id
                    ORDER BY
                        rrf_score DESC,
                        best_rank ASC,
                        product_id ASC
                ) AS rrf_rank

            FROM scored
        ),

        grouped AS (
            SELECT
                *,

                ROW_NUMBER() OVER (
                    PARTITION BY user_id, is_historical_product
                    ORDER BY rrf_rank
                ) AS type_rank

            FROM ranked
        )

        SELECT
            user_id,
            product_id,
            is_historical_product,
            rrf_score,
            rrf_rank::SMALLINT AS rrf_rank,

            ROW_NUMBER() OVER (
                PARTITION BY user_id
                ORDER BY
                    type_rank * IF(is_historical_product, 3, 2),
                    is_historical_product DESC
            )::SMALLINT AS quota_rank

        FROM grouped
    """

    first, last = con.execute(
        """
        SELECT
            MIN(user_id),
            MAX(user_id)
        FROM candidate_pool
        """
    ).fetchone()

    if first is None:
        raise ValueError("Candidate pool is empty.")

    for start in range(first, last + 1, batch_size):
        command = (
            "CREATE OR REPLACE TEMP TABLE candidate_ranks AS "
            if start == first
            else "INSERT INTO candidate_ranks "
        )

        con.execute(
            command + query,
            [start, start + batch_size],
        )