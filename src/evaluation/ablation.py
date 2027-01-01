"""Evaluate candidate generator removal under a fixed retrieval budget."""

import duckdb
import pandas as pd

from src.candidates.combine import SOURCES


def evaluate_generator_ablation(
    con: duckdb.DuckDBPyConnection,
    excluded_source: str | tuple[str, ...] | None = None,
    budget: int = 150,
    rrf_k: int = 60,
) -> pd.DataFrame:
    """Evaluate retrieval after excluding one or more generators."""

    if budget < 1 or rrf_k < 1:
        raise ValueError("Budget and RRF constant must be positive.")

    if excluded_source is None:
        excluded = ()
    elif isinstance(excluded_source, str):
        excluded = (excluded_source,)
    else:
        excluded = tuple(excluded_source)

    unknown_sources = set(excluded) - set(SOURCES)

    if unknown_sources:
        raise ValueError(f"Unknown generators: {unknown_sources}")

    active_sources = [
        source
        for source in SOURCES
        if source not in excluded
    ]

    if not active_sources:
        raise ValueError("At least one generator must remain active.")

    rank_columns = ", ".join(
        f"{source}_rank"
        for source in active_sources
    )

    score_expression = " + ".join(
        f"COALESCE(1.0 / ({rrf_k} + {source}_rank), 0.0)"
        for source in active_sources
    )

    result = con.execute(
        f"""
        WITH scored AS (
            SELECT
                user_id,
                product_id,
                is_historical_product,

                {score_expression} AS rrf_score,

                LEAST({rank_columns}) AS best_rank

            FROM candidate_pool
        ),

        ordered AS (
            SELECT
                user_id,
                product_id,
                is_historical_product,

                ROW_NUMBER() OVER (
                    PARTITION BY user_id, is_historical_product
                    ORDER BY
                        rrf_score DESC,
                        best_rank ASC,
                        product_id ASC
                ) AS type_rank

            FROM scored

            WHERE best_rank IS NOT NULL
        ),

        selected AS (
            SELECT
                user_id,
                product_id

            FROM ordered

            QUALIFY ROW_NUMBER() OVER (
                PARTITION BY user_id
                ORDER BY
                    type_rank * IF(is_historical_product, 3, 2),
                    is_historical_product DESC
            ) <= ?
        ),

        customer_hits AS (
            SELECT
                t.user_id,

                COUNT(*) AS items,

                SUM(t.is_repeat) AS repeats,

                COUNT(s.product_id) AS hits,

                COUNT(s.product_id) FILTER (
                    WHERE t.is_repeat = 1
                ) AS repeat_hits

            FROM target_ranks AS t

            LEFT JOIN selected AS s
                ON t.user_id = s.user_id
                AND t.product_id = s.product_id

            GROUP BY t.user_id
        )

        SELECT
            COUNT(*) AS customers,

            SUM(hits)::BIGINT AS hits,

            SUM(repeat_hits)::BIGINT AS repeat_hits,

            SUM(hits - repeat_hits)::BIGINT AS discovery_hits,

            AVG(hits / items) AS recall,

            AVG(
                repeat_hits / NULLIF(repeats, 0)
            ) AS repeat_recall,

            AVG(
                (hits - repeat_hits)
                / NULLIF(items - repeats, 0)
            ) AS discovery_recall,

            AVG((hits > 0)::INTEGER) AS hit_rate,

            COUNT(*) FILTER (
                WHERE hits = 0
            ) AS zero_hit_customers

        FROM customer_hits
        """,
        [budget],
    ).df()

    excluded_label = ", ".join(excluded) if excluded else "none"

    result.insert(0, "excluded_source", excluded_label)
    result.insert(1, "active_generators", len(active_sources))
    result.insert(2, "budget", budget)

    return result