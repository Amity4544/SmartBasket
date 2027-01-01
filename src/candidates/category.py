"""Prepare category affinities and product popularity rankings."""

import math

import duckdb


def create_category_affinities(
    con: duckdb.DuckDBPyConnection,
    half_life: float = 5.0,
) -> None:
    """Calculate customer preferences for aisles and departments."""

    if not math.isfinite(half_life) or half_life <= 0:
        raise ValueError("Half-life must be positive and finite.")

    category_levels = (
        ("aisle", "ca"),
        ("department", "cd"),
    )

    for level, prefix in category_levels:
        con.execute(
            f"""
            CREATE OR REPLACE TEMP TABLE {level}_affinity AS

            WITH preferences AS (
                SELECT
                    f.user_id,
                    f.{level}_id,

                    f.{prefix}_purchase_share AS purchase_share,
                    f.{prefix}_order_ratio AS order_ratio,

                    f.{prefix}_orders_since_last_purchase
                        AS orders_since_last_purchase,

                    POWER(
                        0.5,
                        f.{prefix}_orders_since_last_purchase
                        / {half_life}
                    ) AS recency_score

                FROM customer_{level}_features AS f

                JOIN {level}s AS c
                    ON f.{level}_id = c.{level}_id

                WHERE LOWER(TRIM(c.{level}))
                    NOT IN ('missing', 'other', 'unknown')
            ),

            scored AS (
                SELECT
                    *,

                    (
                        0.50 * order_ratio
                        + 0.30 * purchase_share
                        + 0.20 * recency_score
                    )::FLOAT AS affinity_score

                FROM preferences
            )

            SELECT
                *,

                ROW_NUMBER() OVER (
                    PARTITION BY user_id
                    ORDER BY
                        affinity_score DESC,
                        purchase_share DESC,
                        {level}_id ASC
                )::SMALLINT AS affinity_rank

            FROM scored
            """
        )


def create_category_product_rankings(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """Rank active products within known aisles and departments."""

    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE category_product_rankings AS

        WITH eligible_products AS (
            SELECT
                p.product_id,
                p.aisle_id,
                p.department_id,
                p.product_purchase_count,
                p.product_unique_customers

            FROM product_features AS p

            JOIN aisles AS a
                ON p.aisle_id = a.aisle_id

            JOIN departments AS d
                ON p.department_id = d.department_id

            WHERE p.product_purchase_count > 0

                AND LOWER(TRIM(a.aisle))
                    NOT IN ('missing', 'other', 'unknown')

                AND LOWER(TRIM(d.department))
                    NOT IN ('missing', 'other', 'unknown')
        ),

        ranked AS (
            SELECT
                *,

                ROW_NUMBER() OVER (
                    PARTITION BY aisle_id
                    ORDER BY
                        product_purchase_count DESC,
                        product_unique_customers DESC,
                        product_id ASC
                )::INTEGER AS aisle_product_rank,

                ROW_NUMBER() OVER (
                    PARTITION BY department_id
                    ORDER BY
                        product_purchase_count DESC,
                        product_unique_customers DESC,
                        product_id ASC
                )::INTEGER AS department_product_rank

            FROM eligible_products
        )

        SELECT
            *,

            (1.0 / SQRT(aisle_product_rank))::FLOAT
                AS aisle_popularity_score,

            (1.0 / SQRT(department_product_rank))::FLOAT
                AS department_popularity_score

        FROM ranked
        """
    )


def create_category_candidates(
    con: duckdb.DuckDBPyConnection,
    limit: int = 50,
    aisle_limit: int = 30,
    department_limit: int = 20,
    top_aisles: int = 5,
    top_departments: int = 3,
    aisle_products: int = 30,
    department_products: int = 100,
    batch_size: int = 20_000,
) -> None:
    """Retrieve discovery candidates from familiar categories."""

    parameters = (
        limit,
        aisle_limit,
        department_limit,
        top_aisles,
        top_departments,
        aisle_products,
        department_products,
        batch_size,
    )

    if any(type(value) is not int or value < 1 for value in parameters):
        raise ValueError("Retrieval parameters must be positive integers.")

    if aisle_limit + department_limit != limit:
        raise ValueError("Category candidate limits are inconsistent.")

    if limit > 32_767:
        raise ValueError("Candidate limit exceeds SMALLINT capacity.")

    min_user, max_user = con.execute(
        """
        SELECT MIN(user_id), MAX(user_id)
        FROM customer_features
        """
    ).fetchone()

    if min_user is None:
        raise ValueError("Customer features are empty.")

    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE category_candidates (
            user_id INTEGER,
            product_id INTEGER,
            score FLOAT,
            rank SMALLINT
        )
        """
    )

    for start in range(min_user, max_user + 1, batch_size):
        end = start + batch_size

        con.execute(
            f"""
            INSERT INTO category_candidates

            WITH historical_products AS (
                SELECT
                    user_id,
                    product_id

                FROM interaction_features

                WHERE user_id >= {start}
                    AND user_id < {end}
            ),

            historical_aisles AS (
                SELECT
                    user_id,
                    aisle_id

                FROM customer_aisle_features

                WHERE user_id >= {start}
                    AND user_id < {end}
            ),

            aisle_candidates AS (
                SELECT
                    a.user_id,
                    p.product_id,

                    (
                        a.affinity_score
                        * p.aisle_popularity_score
                    )::FLOAT AS score

                FROM aisle_affinity AS a

                JOIN category_product_rankings AS p
                    ON a.aisle_id = p.aisle_id

                ANTI JOIN historical_products AS h
                    ON a.user_id = h.user_id
                    AND p.product_id = h.product_id

                WHERE a.user_id >= {start}
                    AND a.user_id < {end}
                    AND a.affinity_rank <= {top_aisles}
                    AND p.aisle_product_rank <= {aisle_products}

                QUALIFY ROW_NUMBER() OVER (
                    PARTITION BY a.user_id
                    ORDER BY
                        score DESC,
                        p.product_id ASC
                ) <= {aisle_limit}
            ),

            department_candidates AS (
                SELECT
                    d.user_id,
                    p.product_id,

                    (
                        d.affinity_score
                        * p.department_popularity_score
                    )::FLOAT AS score

                FROM department_affinity AS d

                JOIN category_product_rankings AS p
                    ON d.department_id = p.department_id

                ANTI JOIN historical_aisles AS a
                    ON d.user_id = a.user_id
                    AND p.aisle_id = a.aisle_id

                ANTI JOIN historical_products AS h
                    ON d.user_id = h.user_id
                    AND p.product_id = h.product_id

                WHERE d.user_id >= {start}
                    AND d.user_id < {end}
                    AND d.affinity_rank <= {top_departments}
                    AND p.department_product_rank
                        <= {department_products}

                QUALIFY ROW_NUMBER() OVER (
                    PARTITION BY d.user_id
                    ORDER BY
                        score DESC,
                        p.product_id ASC
                ) <= {department_limit}
            ),

            combined AS (
                SELECT * FROM aisle_candidates

                UNION ALL

                SELECT * FROM department_candidates
            )

            SELECT
                user_id,
                product_id,
                score,

                ROW_NUMBER() OVER (
                    PARTITION BY user_id
                    ORDER BY
                        score DESC,
                        product_id ASC
                )::SMALLINT AS rank

            FROM combined
            """
        )