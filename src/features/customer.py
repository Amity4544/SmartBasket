"""Generate customer-level purchasing and behavioural features."""

import duckdb


def create_customer_features(
    con: duckdb.DuckDBPyConnection,
    recent_orders: int = 5,
    min_intervals: int = 3,
) -> None:
    """Generate customer features from the active historical snapshot."""

    if recent_orders < 1:
        raise ValueError("recent_orders must be positive.")

    if min_intervals < 2:
        raise ValueError("min_intervals must be at least two.")

    # Aggregate historical purchases at the basket level.
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE customer_baskets AS

        SELECT
            h.user_id,
            h.order_id,
            h.order_number,
            h.days_since_prior_order,

            COUNT(*) AS basket_size,
            SUM(p.reordered)::BIGINT AS repeat_items,
            COUNT(*) - SUM(p.reordered)::BIGINT AS discovery_items

        FROM historical_orders AS h
        INNER JOIN historical_purchases AS p
            USING (user_id, order_id, order_number)

        GROUP BY
            h.user_id,
            h.order_id,
            h.order_number,
            h.days_since_prior_order
        """
    )

    # Combine purchasing behaviour, shopping intervals and category diversity.
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE customer_features AS

        WITH ranked_baskets AS (
            SELECT
                *,
                MAX(order_number) OVER (
                    PARTITION BY user_id
                ) - order_number AS orders_ago

            FROM customer_baskets
        ),

        customer_stats AS (
            SELECT
                user_id,

                COUNT(*) AS customer_total_orders,

                SUM(basket_size)::BIGINT
                    AS customer_total_purchases,

                SUM(discovery_items)::BIGINT
                    AS customer_unique_products,

                AVG(basket_size)
                    AS customer_avg_basket_size,

                MEDIAN(basket_size)
                    AS customer_median_basket_size,

                STDDEV_POP(basket_size)
                    AS customer_basket_size_std,

                ARG_MAX(basket_size, order_number)
                    AS customer_last_basket_size,

                SUM(repeat_items) / SUM(basket_size)
                    AS customer_reorder_ratio,

                SUM(discovery_items) FILTER (
                    WHERE order_number > 1
                ) / NULLIF(
                    SUM(basket_size) FILTER (
                        WHERE order_number > 1
                    ),
                    0
                ) AS customer_discovery_ratio,

                AVG(basket_size) FILTER (
                    WHERE orders_ago < {recent_orders}
                ) AS customer_recent_avg_basket_size,

                SUM(repeat_items) FILTER (
                    WHERE orders_ago < {recent_orders}
                ) / NULLIF(
                    SUM(basket_size) FILTER (
                        WHERE orders_ago < {recent_orders}
                    ),
                    0
                ) AS customer_recent_reorder_ratio

            FROM ranked_baskets
            GROUP BY user_id
        ),

        temporal_stats AS (
            SELECT
                user_id,

                AVG(days_since_prior_order)
                    AS customer_mean_order_interval,

                MEDIAN(days_since_prior_order)
                    AS customer_median_order_interval,

                CASE
                    WHEN COUNT(days_since_prior_order) >= {min_intervals}
                        AND AVG(days_since_prior_order) > 0
                        AND MIN(days_since_prior_order) < 30

                    THEN STDDEV_POP(days_since_prior_order)
                        / AVG(days_since_prior_order)
                END AS customer_interval_cv,

                AVG(
                    (days_since_prior_order IN (7, 14, 21, 28))::INTEGER
                ) FILTER (
                    WHERE days_since_prior_order IS NOT NULL
                ) AS customer_weekly_order_ratio,

                AVG(
                    (days_since_prior_order = 30)::INTEGER
                ) AS customer_capped_interval_ratio

            FROM customer_baskets
            GROUP BY user_id
        ),

        category_stats AS (
            SELECT
                user_id,

                COUNT(DISTINCT aisle_id)
                    AS customer_unique_aisles,

                COUNT(DISTINCT department_id)
                    AS customer_unique_departments

            FROM historical_purchases
            GROUP BY user_id
        )

        SELECT
            c.*,
            t.* EXCLUDE (user_id),
            a.* EXCLUDE (user_id)

        FROM customer_stats AS c
        INNER JOIN temporal_stats AS t
            USING (user_id)
        INNER JOIN category_stats AS a
            USING (user_id)
        """
    )
