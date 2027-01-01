"""Generate candidates from historical purchasing behaviour."""

import duckdb


def _validate_limit(limit: int) -> None:
    if type(limit) is not int or not 1 <= limit <= 32_767:
        raise ValueError("Candidate limit must be between 1 and 32,767.")


def create_frequency_candidates(
    con: duckdb.DuckDBPyConnection,
    limit: int = 60,
) -> None:
    """Rank historical products by recency-weighted frequency."""

    _validate_limit(limit)

    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE frequency_candidates AS

        SELECT
            user_id,
            product_id,
            cp_decayed_frequency::FLOAT AS score,

            ROW_NUMBER() OVER (
                PARTITION BY user_id
                ORDER BY
                    cp_decayed_frequency DESC,
                    cp_orders_since_last_purchase ASC,
                    product_id ASC
            )::SMALLINT AS rank

        FROM interaction_features

        QUALIFY rank <= {limit}
        """
    )


def create_replenishment_candidates(
    con: duckdb.DuckDBPyConnection,
    limit: int = 25,
) -> None:
    """Rank products by expected replenishment and purchase regularity."""

    _validate_limit(limit)

    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE replenishment_candidates AS

        WITH eligible_products AS (
            SELECT
                user_id,
                product_id,
                cp_decayed_frequency,
                cp_order_gap_cv,

                (cp_orders_since_last_purchase + 1.0)
                    / cp_mean_order_gap AS expected_ratio

            FROM interaction_features

            WHERE cp_repurchase_intervals >= 3
                AND cp_mean_order_gap > 0
                AND cp_order_gap_cv IS NOT NULL
                AND cp_order_gap_cv >= 0
        ),

        scored_products AS (
            SELECT
                user_id,
                product_id,
                cp_decayed_frequency,

                (
                    EXP(-ABS(LN(expected_ratio)))
                    / (1.0 + cp_order_gap_cv)
                )::FLOAT AS score

            FROM eligible_products
        )

        SELECT
            user_id,
            product_id,
            score,

            ROW_NUMBER() OVER (
                PARTITION BY user_id
                ORDER BY
                    score DESC,
                    cp_decayed_frequency DESC,
                    product_id ASC
            )::SMALLINT AS rank

        FROM scored_products

        QUALIFY rank <= {limit}
        """
    )