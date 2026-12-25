"""Generate customer-level aisle and department affinity features."""

import duckdb


def create_category_features(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """Generate historical customer-category affinity features."""

    categories = {
        "aisle_id": ("customer_aisle_features", "ca"),
        "department_id": ("customer_department_features", "cd"),
    }

    for category_id, (table_name, prefix) in categories.items():
        con.execute(
            f"""
            CREATE OR REPLACE TEMP TABLE {table_name} AS

            WITH category_stats AS (
                SELECT
                    user_id,
                    {category_id},

                    COUNT(*) AS purchase_count,

                    COUNT(DISTINCT order_id) AS order_count,

                    MAX(order_number) AS last_purchase_order,

                    AVG(reordered) AS reorder_ratio

                FROM historical_purchases

                GROUP BY user_id, {category_id}
            )

            SELECT
                s.user_id,
                s.{category_id},

                s.purchase_count::INTEGER
                    AS {prefix}_purchase_count,

                (
                    s.purchase_count / c.customer_total_purchases
                )::FLOAT AS {prefix}_purchase_share,

                (
                    s.order_count / c.customer_total_orders
                )::FLOAT AS {prefix}_order_ratio,

                s.reorder_ratio::FLOAT
                    AS {prefix}_reorder_ratio,

                (
                    c.customer_total_orders - s.last_purchase_order
                )::SMALLINT AS {prefix}_orders_since_last_purchase

            FROM category_stats AS s

            INNER JOIN customer_features AS c
                USING (user_id)
            """
        )
