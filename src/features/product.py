"""Generate product-level popularity and purchasing features."""

import duckdb


def create_product_features(
    con: duckdb.DuckDBPyConnection,
    recent_orders: int = 5,
) -> None:
    """Generate product features from the active historical snapshot."""

    if recent_orders < 1:
        raise ValueError("recent_orders must be positive.")

    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE product_features AS

        WITH customer_product_counts AS (
            SELECT
                product_id,
                user_id,
                COUNT(*) AS purchase_count

            FROM historical_purchases
            GROUP BY product_id, user_id
        ),

        customer_stats AS (
            SELECT
                product_id,

                COUNT(*) AS product_unique_customers,

                AVG(purchase_count)
                    AS product_avg_purchases_per_customer,

                AVG((purchase_count > 1)::INTEGER)
                    AS product_repeat_customer_ratio

            FROM customer_product_counts
            GROUP BY product_id
        ),

        basket_details AS (
            SELECT
                user_id,
                order_id,
                basket_size,

                MAX(order_number) OVER (
                    PARTITION BY user_id
                ) - order_number AS orders_ago

            FROM customer_baskets
        ),

        purchase_stats AS (
            SELECT
                p.product_id,

                COUNT(*) AS product_purchase_count,

                AVG(p.reordered)
                    AS product_reorder_ratio,

                AVG(p.add_to_cart_order)
                    AS product_avg_cart_position,

                AVG(
                    p.add_to_cart_order / b.basket_size
                ) AS product_avg_relative_cart_position,

                AVG(
                    (p.add_to_cart_order = 1)::INTEGER
                ) AS product_first_cart_ratio,

                AVG(b.basket_size)
                    AS product_avg_basket_size,

                AVG(
                    (b.orders_ago < {recent_orders})::INTEGER
                ) AS product_recent_purchase_ratio

            FROM historical_purchases AS p
            INNER JOIN basket_details AS b
                USING (user_id, order_id)

            GROUP BY p.product_id
        )

        SELECT
            pr.product_id,
            pr.aisle_id,
            pr.department_id,

            COALESCE(p.product_purchase_count, 0)
                AS product_purchase_count,

            COALESCE(c.product_unique_customers, 0)
                AS product_unique_customers,

            p.product_reorder_ratio,
            c.product_avg_purchases_per_customer,
            c.product_repeat_customer_ratio,
            p.product_avg_cart_position,
            p.product_avg_relative_cart_position,
            p.product_first_cart_ratio,
            p.product_avg_basket_size,
            p.product_recent_purchase_ratio

        FROM products AS pr

        LEFT JOIN purchase_stats AS p
            USING (product_id)

        LEFT JOIN customer_stats AS c
            USING (product_id)
        """
    )
