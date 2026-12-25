"""Generate customer-product interaction features."""

import duckdb


def create_interaction_features(
    con: duckdb.DuckDBPyConnection,
    half_life: int = 5,
) -> None:
    """Generate historical purchase, recency and cart features."""

    if half_life <= 0:
        raise ValueError("half_life must be positive.")

    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE interaction_features AS

        WITH purchase_history AS (
            SELECT
                p.user_id,
                p.product_id,
                p.order_number,
                p.add_to_cart_order,
                b.basket_size,

                c.customer_total_orders AS total_orders,

                c.customer_total_orders - p.order_number
                    AS orders_ago

            FROM historical_purchases AS p

            INNER JOIN customer_features AS c
                USING (user_id)

            INNER JOIN customer_baskets AS b
                USING (user_id, order_id)
        ),

        interaction_stats AS (
            SELECT
                user_id,
                product_id,

                MAX(total_orders) AS total_orders,

                COUNT(*) AS purchase_count,

                MIN(orders_ago) AS orders_since_last,

                MAX(orders_ago) AS orders_since_first,

                COUNT(*) FILTER (
                    WHERE orders_ago < 3
                ) AS purchases_last_3,

                COUNT(*) FILTER (
                    WHERE orders_ago < 5
                ) AS purchases_last_5,

                COUNT(*) FILTER (
                    WHERE orders_ago < 10
                ) AS purchases_last_10,

                SUM(
                    POWER(0.5, orders_ago / {half_life})
                ) AS decayed_frequency,

                AVG(add_to_cart_order)
                    AS avg_cart_position,

                AVG(add_to_cart_order / basket_size)
                    AS avg_relative_cart_position,

                AVG((add_to_cart_order = 1)::INTEGER)
                    AS first_cart_ratio,

                ARG_MAX(add_to_cart_order, order_number)
                    AS last_cart_position

            FROM purchase_history
            GROUP BY user_id, product_id
        )

        SELECT
            user_id,
            product_id,

            purchase_count::INTEGER
                AS cp_purchase_count,

            (purchase_count / total_orders)::FLOAT
                AS cp_purchase_ratio,

            orders_since_last::SMALLINT
                AS cp_orders_since_last_purchase,

            (orders_since_last = 0)::TINYINT
                AS cp_purchased_last_order,

            orders_since_first::SMALLINT
                AS cp_orders_since_first_purchase,

            (purchase_count / (orders_since_first + 1))::FLOAT
                AS cp_purchase_ratio_since_first,

            (purchases_last_3 / LEAST(total_orders, 3))::FLOAT
                AS cp_purchase_ratio_last_3,

            (purchases_last_5 / LEAST(total_orders, 5))::FLOAT
                AS cp_purchase_ratio_last_5,

            (purchases_last_10 / LEAST(total_orders, 10))::FLOAT
                AS cp_purchase_ratio_last_10,

            decayed_frequency::FLOAT
                AS cp_decayed_frequency,

            (
                purchases_last_5 / LEAST(total_orders, 5)
                - purchase_count / total_orders
            )::FLOAT AS cp_purchase_trend,

            avg_cart_position::FLOAT
                AS cp_avg_cart_position,

            avg_relative_cart_position::FLOAT
                AS cp_avg_relative_cart_position,

            first_cart_ratio::FLOAT
                AS cp_first_cart_ratio,

            last_cart_position::SMALLINT
                AS cp_last_cart_position

        FROM interaction_stats
        """
    )


def create_order_timeline(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """Calculate cumulative recorded days and capped gaps per customer."""

    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE order_timeline AS

        SELECT
            user_id,
            order_id,
            order_number,

            SUM(
                COALESCE(days_since_prior_order, 0)
            ) OVER customer_window AS cumulative_days,

            SUM(
                CASE
                    WHEN days_since_prior_order = 30 THEN 1
                    ELSE 0
                END
            ) OVER customer_window AS cumulative_caps

        FROM historical_orders

        WINDOW customer_window AS (
            PARTITION BY user_id
            ORDER BY order_number
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        )
        """
    )


def create_replenishment_features(
    con: duckdb.DuckDBPyConnection,
    min_intervals: int = 3,
) -> None:
    """Calculate repurchase intervals and replenishment indicators."""

    if min_intervals < 2:
        raise ValueError("min_intervals must be at least two.")

    create_order_timeline(con)

    # Calculate completed intervals between consecutive product purchases.
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE repurchase_stats AS

        WITH purchase_sequence AS (
            SELECT
                p.user_id,
                p.product_id,

                p.order_number
                    - LAG(p.order_number) OVER purchase_window
                    AS order_gap,

                t.cumulative_days
                    - LAG(t.cumulative_days) OVER purchase_window
                    AS day_gap,

                t.cumulative_caps
                    - LAG(t.cumulative_caps) OVER purchase_window
                    AS capped_gaps

            FROM historical_purchases AS p

            INNER JOIN order_timeline AS t
                USING (user_id, order_id, order_number)

            WINDOW purchase_window AS (
                PARTITION BY p.user_id, p.product_id
                ORDER BY p.order_number
            )
        )

        SELECT
            user_id,
            product_id,

            COUNT(*)::SMALLINT AS interval_count,

            AVG(day_gap)::FLOAT AS mean_days,

            MEDIAN(day_gap)::FLOAT AS median_days,

            AVG(order_gap)::FLOAT AS mean_order_gap,

            STDDEV_POP(day_gap)::FLOAT AS std_days,

            STDDEV_POP(order_gap)::FLOAT AS std_order_gap,

            AVG((order_gap = 1)::INTEGER)::FLOAT
                AS consecutive_ratio,

            AVG((capped_gaps > 0)::INTEGER)::FLOAT
                AS capped_ratio,

            COUNT(*) FILTER (
                WHERE capped_gaps > 0
            )::SMALLINT AS capped_intervals

        FROM purchase_sequence

        WHERE order_gap IS NOT NULL

        GROUP BY user_id, product_id
        """
    )

    # Calculate elapsed time from each order to the latest historical order.
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE order_recency AS

        SELECT
            user_id,

            (
                MAX(order_number) OVER customer_window
                - order_number
            )::SMALLINT AS orders_ago,

            (
                MAX(cumulative_days) OVER customer_window
                - cumulative_days
            )::INTEGER AS days_ago,

            (
                MAX(cumulative_caps) OVER customer_window
                - cumulative_caps
            )::SMALLINT AS caps_since_order

        FROM order_timeline

        WINDOW customer_window AS (
            PARTITION BY user_id
        )
        """
    )

    # Combine existing interactions with replenishment statistics.
    con.execute(
        f"""
        CREATE OR REPLACE TEMP VIEW interaction_features_enriched AS

        SELECT
            i.*,

            r.days_ago AS cp_days_since_last_purchase,

            COALESCE(s.interval_count, 0)::SMALLINT
                AS cp_repurchase_intervals,

            s.mean_days AS cp_mean_repurchase_days,

            s.median_days AS cp_median_repurchase_days,

            s.mean_order_gap AS cp_mean_order_gap,

            CASE
                WHEN s.interval_count >= {min_intervals}
                    AND s.mean_days > 0
                    AND s.capped_intervals < s.interval_count
                THEN s.std_days / s.mean_days
            END::FLOAT AS cp_day_interval_cv,

            CASE
                WHEN s.interval_count >= {min_intervals}
                THEN s.std_order_gap / s.mean_order_gap
            END::FLOAT AS cp_order_gap_cv,

            s.consecutive_ratio AS cp_consecutive_ratio,

            s.capped_ratio AS cp_capped_interval_ratio,

            CASE
                WHEN s.interval_count >= {min_intervals}
                    AND s.mean_days > 0
                    AND s.capped_intervals < s.interval_count
                    AND r.caps_since_order = 0
                THEN r.days_ago / s.mean_days
            END::FLOAT AS cp_day_replenishment_ratio,

            CASE
                WHEN s.interval_count >= {min_intervals}
                THEN i.cp_orders_since_last_purchase
                    / s.mean_order_gap
            END::FLOAT AS cp_order_replenishment_ratio

        FROM interaction_features AS i

        LEFT JOIN repurchase_stats AS s
            USING (user_id, product_id)

        LEFT JOIN order_recency AS r
            ON i.user_id = r.user_id
            AND i.cp_orders_since_last_purchase = r.orders_ago
        """
    )
