"""Generate chronological training and validation snapshots."""

from typing import Literal

import duckdb

SnapshotType = Literal["train", "validation"]


def create_snapshot_boundaries(con: duckdb.DuckDBPyConnection) -> None:
    """Define historical and target order boundaries for each customer."""

    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE snapshot_boundaries AS

        WITH customer_partitions AS (
            SELECT
                user_id,

                COUNT(*) FILTER (
                    WHERE data_split = 'development'
                ) AS development_orders,

                MAX(order_number) FILTER (
                    WHERE data_split = 'development'
                ) AS last_development_order,

                MAX(order_number) FILTER (
                    WHERE data_split = 'validation'
                ) AS validation_order

            FROM order_splits
            WHERE data_split IN ('development', 'validation')
            GROUP BY user_id
        )

        SELECT
            user_id,
            development_orders,

            CASE
                WHEN development_orders >= 2
                    THEN last_development_order - 1
                ELSE last_development_order
            END AS train_history_end,

            CASE
                WHEN development_orders >= 2
                    THEN last_development_order
            END AS train_target_order,

            last_development_order AS validation_history_end,
            validation_order AS validation_target_order,
            development_orders >= 2 AS eligible_for_training

        FROM customer_partitions
        """
    )


def create_snapshot(
    con: duckdb.DuckDBPyConnection,
    snapshot: SnapshotType,
) -> None:
    """Create historical and target datasets for the selected snapshot."""

    if snapshot not in {"train", "validation"}:
        raise ValueError("Snapshot must be 'train' or 'validation'.")

    history_column = f"{snapshot}_history_end"
    target_column = f"{snapshot}_target_order"
    target_split = "development" if snapshot == "train" else "validation"

    # Historical orders available before the target basket.
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE historical_orders AS

        SELECT
            s.user_id,
            s.order_id,
            s.order_number,
            o.order_dow,
            o.order_hour_of_day,
            o.days_since_prior_order

        FROM order_splits AS s
        INNER JOIN snapshot_boundaries AS b
            USING (user_id)
        INNER JOIN orders AS o
            ON s.order_id = o.order_id

        WHERE s.data_split = 'development'
            AND s.order_number <= b.{history_column}
        """
    )

    # Target orders for training or validation.
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE target_orders AS

        SELECT
            s.user_id,
            s.order_id,
            s.order_number

        FROM order_splits AS s
        INNER JOIN snapshot_boundaries AS b
            USING (user_id)

        WHERE s.data_split = '{target_split}'
            AND s.order_number = b.{target_column}
        """
    )

    # Historical purchases with product category information.
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE historical_purchases AS

        SELECT
            h.user_id,
            h.order_id,
            h.order_number,
            p.product_id,
            p.add_to_cart_order,
            p.reordered,
            pr.aisle_id,
            pr.department_id

        FROM historical_orders AS h
        INNER JOIN order_products_prior AS p
            USING (order_id)
        INNER JOIN products AS pr
            USING (product_id)
        """
    )

    # Target purchases used for label construction and evaluation.
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE target_purchases AS

        SELECT
            t.user_id,
            t.order_id,
            t.order_number,
            p.product_id,
            p.reordered AS is_repeat

        FROM target_orders AS t
        INNER JOIN order_products_prior AS p
            USING (order_id)
        """
    )


def validate_snapshot(
    con: duckdb.DuckDBPyConnection,
    snapshot: SnapshotType,
) -> dict[str, int]:
    """Check snapshot completeness, order sequences and data leakage."""

    if snapshot not in {"train", "validation"}:
        raise ValueError("Snapshot must be 'train' or 'validation'.")

    history_column = f"{snapshot}_history_end"
    target_column = f"{snapshot}_target_order"

    result = con.execute(
        f"""
        WITH history_summary AS (
            SELECT
                user_id,
                COUNT(*) AS total_orders,
                COUNT(DISTINCT order_id) AS unique_orders,
                COUNT(DISTINCT order_number) AS unique_sequences,
                MIN(order_number) AS first_order,
                MAX(order_number) AS last_order

            FROM historical_orders
            GROUP BY user_id
        ),

        target_summary AS (
            SELECT
                user_id,
                COUNT(*) AS total_targets,
                MAX(order_number) AS target_order

            FROM target_orders
            GROUP BY user_id
        )

        SELECT
            COUNT(h.user_id) AS historical_customers,
            COALESCE(SUM(h.total_orders), 0) AS historical_orders,
            COUNT(t.user_id) AS target_customers,
            COALESCE(SUM(t.total_targets), 0) AS target_orders,

            COUNT(*) FILTER (
                WHERE h.user_id IS NULL
                    OR h.first_order != 1
                    OR h.last_order != b.{history_column}
                    OR h.total_orders != b.{history_column}
                    OR h.total_orders != h.unique_orders
                    OR h.total_orders != h.unique_sequences
            ) AS invalid_history,

            COUNT(*) FILTER (
                WHERE t.target_order IS DISTINCT FROM b.{target_column}
                    OR t.total_targets > 1
            ) AS invalid_targets,

            COUNT(*) FILTER (
                WHERE h.last_order >= t.target_order
            ) AS chronological_violations,

            (
                SELECT COUNT(*)
                FROM historical_orders
                INNER JOIN target_orders USING (order_id)
            ) AS overlapping_orders,

            (
                SELECT COUNT(*)
                FROM historical_purchases
            ) AS historical_purchases,

            (
                SELECT COUNT(*)
                FROM target_purchases
            ) AS target_purchases,

            (
                SELECT COUNT(*)
                FROM historical_orders
                ANTI JOIN historical_purchases USING (order_id)
            ) AS missing_history_baskets,

            (
                SELECT COUNT(*)
                FROM target_orders
                ANTI JOIN target_purchases USING (order_id)
            ) AS missing_target_baskets

        FROM snapshot_boundaries AS b
        LEFT JOIN history_summary AS h
            USING (user_id)
        LEFT JOIN target_summary AS t
            USING (user_id)
        """
    )

    columns = [column[0] for column in result.description]
    values = result.fetchone()

    return dict(zip(columns, map(int, values), strict=True))
