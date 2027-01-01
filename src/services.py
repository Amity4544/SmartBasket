"""Shopping and analytics queries for SmartBasket."""

import re
from pathlib import Path

from duckdb import DuckDBPyConnection

from src.config import EVALUATION_DIR, SHELF_SIZE, TOP_K
from src.database import connect, fetch_all, fetch_one


# --------------------------------------------------
# Validation
# --------------------------------------------------

def check_limit(limit: int) -> None:
    if not 1 <= limit <= SHELF_SIZE:
        raise ValueError(
            f"Choose a limit between 1 and {SHELF_SIZE}."
        )


# --------------------------------------------------
# Customer information
# --------------------------------------------------

def customer(db: DuckDBPyConnection, user_id: int) -> dict:
    """Retrieve an existing customer."""

    profile = fetch_one(
        db,
        "SELECT * FROM customers WHERE user_id = ?",
        (user_id,),
    )

    if profile is None:
        raise LookupError(f"Unknown customer {user_id}")

    return profile


def order_history(
    db,
    user_id: int,
    limit: int = TOP_K,
    offset: int = 0,
) -> list[dict]:
    """Retrieve complete orders, starting with the latest."""

    customer(db, user_id)
    check_limit(limit)

    if offset < 0:
        raise ValueError("Offset must be nonnegative.")

    return fetch_all(
        db,
        """
        WITH recent AS (
            SELECT
                order_id,
                order_number,
                product_id
            FROM purchase_history
            WHERE user_id = ?
              AND order_gap > ?
              AND order_gap <= ?
        )

        SELECT
            order_id,
            order_number,
            count(*) AS item_count,

            list(
                struct_pack(
                    product_id := p.product_id,
                    product_name := p.product_name
                )
                ORDER BY p.product_name, p.product_id
            ) AS items

        FROM recent
        JOIN products p USING(product_id)

        GROUP BY order_id, order_number
        ORDER BY order_number DESC
        """,
        (user_id, offset, offset + limit),
    )


def customer_analytics(db, user_id: int) -> dict:
    """Summarize customer purchasing behaviour."""

    profile = customer(db, user_id)

    departments = fetch_all(
        db,
        """
        SELECT
            p.department,
            count(*) AS purchases

        FROM purchase_history h
        JOIN products p USING(product_id)

        WHERE h.user_id = ?

        GROUP BY p.department
        ORDER BY purchases DESC, p.department
        LIMIT 5
        """,
        (user_id,),
    )

    return {
        "customer": profile,
        "departments": departments,
        "repeat_share": (
            1 - profile["distinct_products"] / profile["total_items"]
        ),
    }


# --------------------------------------------------
# Product search and filtering
# --------------------------------------------------

def product_filters(db) -> list[dict]:
    """Retrieve available departments and their aisles."""

    return fetch_all(
        db,
        """
        SELECT DISTINCT
            p.department_id,
            p.department,
            p.aisle_id,
            p.aisle

        FROM products p
        JOIN popular_products g USING(product_id)

        ORDER BY p.department, p.aisle
        """,
    )


def search_products(
    db,
    query: str = "",
    department_id: int | None = None,
    limit: int = SHELF_SIZE,
    offset: int = 0,
    aisle_id: int | None = None,
    sort: str = "popular",
) -> list[dict]:
    """Search active products with optional category filters."""

    check_limit(limit)

    if offset < 0:
        raise ValueError("Offset must be nonnegative.")

    if sort not in {"popular", "name"}:
        raise ValueError("Invalid sorting option.")

    return fetch_all(
        db,
        """
        SELECT p.*

        FROM products p
        JOIN popular_products g USING(product_id)

        WHERE contains(
            lower(p.product_name),
            lower(?)
        )

        AND (? IS NULL OR p.department_id = ?)
        AND (? IS NULL OR p.aisle_id = ?)

        ORDER BY
            CASE
                WHEN ? = 'name'
                THEN lower(p.product_name)
            END,
            g.rank,
            p.product_id

        LIMIT ? OFFSET ?
        """,
        (
            query.strip(),
            department_id,
            department_id,
            aisle_id,
            aisle_id,
            sort,
            limit,
            offset,
        ),
    )


# --------------------------------------------------
# Homepage recommendations
# --------------------------------------------------

def _take(rows, used, limit):
    """Remove duplicate products while preserving ranking."""

    picks = []

    for row in rows:
        product_id = row["product_id"]

        if product_id in used:
            continue

        picks.append(row)
        used.add(product_id)

        if len(picks) == limit:
            break

    return picks


def homepage(
    db,
    user_id: int,
    limit: int = TOP_K,
) -> dict:
    """Build personalized recommendation sections."""

    check_limit(limit)

    profile = customer(db, user_id)

    used = set()
    shelves = {}

    sources = (
        ("personalized", "r.is_repeat, r.purchases"),
        ("discovery", "r.als_rank, r.knn_rank"),
        ("buy_again", "r.purchases, r.order_gap"),
    )

    for name, details in sources:

        # Table and column names come from internal constants.
        cards = fetch_all(
            db,
            f"""
            SELECT
                p.*,
                r.rank AS source_rank,
                {details}

            FROM {name} r
            JOIN products p USING(product_id)

            WHERE r.user_id = ?
            ORDER BY r.rank
            """,
            (user_id,),
        )

        for card in cards:

            if name == "discovery":
                card["reason"] = (
                    "New to you, based on your shopping history"
                )

            elif card["purchases"]:
                purchases = card["purchases"]

                card["reason"] = (
                    f"Purchased {purchases} times"
                    if purchases > 1
                    else "Purchased once"
                )

            else:
                card["reason"] = "New to you"

        shelves[name] = _take(cards, used, limit)

    # Products from the customer's latest order.
    last_order = fetch_all(
        db,
        """
        SELECT
            p.*,
            'In your last order' AS reason

        FROM purchase_history h
        JOIN products p USING(product_id)

        WHERE h.user_id = ?
          AND h.order_id = ?

        ORDER BY p.product_name, p.product_id
        """,
        (user_id, profile["last_order_id"]),
    )

    shelves["last_order"] = _take(
        last_order,
        used,
        limit,
    )

    # Popular products the customer has never purchased.
    popular = fetch_all(
        db,
        """
        SELECT
            p.*,
            g.rank AS source_rank,
            'Popular with shoppers' AS reason

        FROM popular_products g
        JOIN products p USING(product_id)

        ANTI JOIN (
            SELECT product_id
            FROM purchase_history
            WHERE user_id = ?
        ) h USING(product_id)

        ORDER BY g.rank
        LIMIT ?
        """,
        (user_id, limit + len(used)),
    )

    shelves["popular"] = _take(
        popular,
        used,
        limit,
    )

    return {
        "customer": profile,
        "sections": shelves,
    }


# --------------------------------------------------
# Fallback recommendations
# --------------------------------------------------

def _fallback(db, anchors, excluded, limit):
    """Find popular alternatives when recommendations are limited."""

    if limit <= 0:
        return []

    return fetch_all(
        db,
        """
        WITH seed AS (
            SELECT aisle_id, department_id
            FROM products

            WHERE product_id IN (
                SELECT unnest(?::INTEGER[])
            )
        ),

        choices AS (
            SELECT
                p.*,
                g.rank AS popularity_rank,

                CASE
                    WHEN p.aisle_id IN (
                        SELECT aisle_id FROM seed
                    ) THEN 1

                    WHEN p.department_id IN (
                        SELECT department_id FROM seed
                    ) THEN 2

                    ELSE 3
                END AS priority

            FROM popular_products g
            JOIN products p USING(product_id)

            WHERE p.product_id NOT IN (
                SELECT unnest(?::INTEGER[])
            )
        )

        SELECT
            * EXCLUDE(priority),

            CASE priority
                WHEN 1 THEN 'Popular in the same aisle'
                WHEN 2 THEN 'Popular in the same department'
                ELSE 'Popular with shoppers'
            END AS reason

        FROM choices
        ORDER BY priority, popularity_rank
        LIMIT ?
        """,
        (anchors, sorted(excluded), limit),
    )


# --------------------------------------------------
# Similar product recommendations
# --------------------------------------------------

_IGNORE = set("""
    a an and the of with in for or to oz ounce ounces
    fl lb lbs ct pack packs count size bag box bottle
    family value single serving mini large medium small
    big organic natural fresh original classic premium
    pure simply real whole free fat low reduced non
    light unsweetened sweetened salted unsalted extra
    gluten sugar no added style flavor flavored
    flavoured regular all brand
""".split())


def _terms(name: str) -> set[str]:
    """Extract meaningful words from a product name."""

    words = set(
        re.findall(r"[a-z]+", name.lower())
    ) - _IGNORE

    return {
        word.removesuffix("s")
        if len(word) > 3 and not word.endswith("ss")
        else word
        for word in words
        if len(word) > 1
    }


def _similar(db, product, limit):
    """Rank same-aisle products using names and Item KNN."""

    terms = _terms(product["product_name"])

    if not terms:
        return []

    rows = fetch_all(
        db,
        """
        SELECT
            p.*,
            g.rank AS popularity_rank,
            s.similarity,
            s.rank AS knn_position

        FROM products p

        JOIN popular_products g USING(product_id)

        LEFT JOIN similar_products s
            ON s.related_id = p.product_id
           AND s.product_id = ?

        WHERE p.aisle_id = ?
          AND p.product_id <> ?
        """,
        (
            product["product_id"],
            product["aisle_id"],
            product["product_id"],
        ),
    )

    aisle_types = _terms(product["aisle"])
    anchor_types = terms & aisle_types

    matches = []

    for row in rows:

        other = _terms(row["product_name"])

        if anchor_types and not anchor_types.intersection(other):
            continue

        shared = len(terms & other)

        if not shared or 2 * shared < min(len(terms), len(other)):
            continue

        overlap = 2 * shared / (len(terms) + len(other))

        position = row.pop("knn_position")

        row["reason"] = "Similar name in the same aisle"

        ranking_key = (
            -overlap,
            position or float("inf"),
            row["popularity_rank"],
            row["product_id"],
        )

        matches.append((ranking_key, row))

    matches.sort(key=lambda item: item[0])

    return [row for _, row in matches[:limit]]


# --------------------------------------------------
# Product details
# --------------------------------------------------

def product_details(
    db,
    product_id: int,
    user_id: int | None = None,
    limit: int = 6,
) -> dict:
    """Retrieve product details and related recommendations."""

    check_limit(limit)

    product = fetch_one(
        db,
        "SELECT * FROM products WHERE product_id = ?",
        (product_id,),
    )

    if product is None:
        raise LookupError(f"Unknown product {product_id}")

    if user_id is not None:

        customer(db, user_id)

        product["purchases"] = fetch_one(
            db,
            """
            SELECT count(*) AS n
            FROM purchase_history
            WHERE user_id = ?
              AND product_id = ?
            """,
            (user_id, product_id),
        )["n"]

    similar = _similar(db, product, limit)

    used = {
        product_id,
        *(row["product_id"] for row in similar),
    }

    rows = fetch_all(
        db,
        """
        SELECT
            p.*,
            r.shared_orders,
            r.confidence

        FROM associations r
        JOIN products p
            ON p.product_id = r.related_id

        WHERE r.product_id = ?
        ORDER BY r.rank
        """,
        (product_id,),
    )

    together = _take(rows, used, limit)

    for row in together:
        row["reason"] = (
            f"Bought together in {row['shared_orders']} orders"
        )

    missing = 2 * limit - len(similar) - len(together)

    return {
        "product": product,
        "similar_products": similar,
        "associations": together,
        "alternatives": _fallback(
            db,
            [product_id],
            used,
            min(limit, missing),
        ),
    }


# --------------------------------------------------
# Basket recommendations
# --------------------------------------------------

def basket_recommendations(
    db,
    product_ids: list[int],
    limit: int = TOP_K,
) -> list[dict]:
    """Combine product associations and Item KNN recommendations."""

    check_limit(limit)

    ids = sorted(set(product_ids))

    if not ids:
        return []

    if len(ids) > 150 or any(
        type(i) is not int or not 1 <= i <= 2147483647
        for i in ids
    ):
        raise ValueError(
            "Provide up to 150 distinct positive product IDs."
        )

    known = fetch_one(
        db,
        """
        SELECT count(*) AS n
        FROM products
        WHERE product_id IN (
            SELECT unnest(?::INTEGER[])
        )
        """,
        (ids,),
    )

    if known["n"] != len(ids):
        raise LookupError("One or more basket products are unknown.")

    rows = fetch_all(
        db,
        """
        WITH basket AS (
            SELECT unnest(?::INTEGER[]) AS product_id
        ),

        links AS (
            SELECT
                product_id,
                related_id,
                1.0 / (20 + rank) AS weight,
                1 AS paired

            FROM associations
            JOIN basket USING(product_id)

            UNION ALL

            SELECT
                product_id,
                related_id,
                0.5 / (20 + rank),
                0

            FROM similar_products
            JOIN basket USING(product_id)
        ),

        candidates AS (
            SELECT
                related_id,
                sum(weight) AS score,
                max(paired) AS paired,
                count(DISTINCT product_id) AS matched_items

            FROM links

            WHERE related_id NOT IN (
                SELECT product_id FROM basket
            )

            GROUP BY related_id
        )

        SELECT
            p.*,
            c.matched_items,

            CASE
                WHEN paired = 1
                THEN 'Bought with items in your basket'
                ELSE 'Related to items in your basket'
            END AS reason

        FROM candidates c
        JOIN products p
            ON p.product_id = c.related_id

        ORDER BY c.score DESC, p.product_id
        LIMIT ?
        """,
        (ids, limit),
    )

    used = set(ids) | {
        row["product_id"] for row in rows
    }

    return rows + _fallback(
        db,
        ids,
        used,
        limit - len(rows),
    )


# --------------------------------------------------
# Model analytics
# --------------------------------------------------

def model_insights(
    db,
    folder: Path = EVALUATION_DIR,
) -> dict:
    """Load saved model evaluation reports."""

    reports = {}

    for name in (
        "validation_top10",
        "validation_retrieval_percent",
        "test_metrics",
        "trial_summary",
    ):

        path = folder / f"{name}.csv"

        if not path.is_file():
            raise FileNotFoundError(path)

        reports[name] = fetch_all(
            db,
            "SELECT * FROM read_csv_auto(?)",
            (str(path),),
        )

    return reports


# --------------------------------------------------
# Service validation
# --------------------------------------------------

def main():

    with connect() as db:

        home = homepage(db, 1)

        print("Customer 1 - homepage recommendations")

        for name, items in home["sections"].items():
            print(f"{name:<18} {len(items)}")

        print("\nCategory filters")

        filters = product_filters(db)

        departments = {
            row["department_id"] for row in filters
        }

        aisles = {
            row["aisle_id"] for row in filters
        }

        print("Departments:", len(departments))
        print("Aisles:", len(aisles))

        assert filters, "No category filters found."

        milk = search_products(db, "milk")

        print("\nMilk search results:", len(milk))

        assert all(
            "milk" in row["product_name"].lower()
            for row in milk
        )

        milk_aisle = next(
            (
                row for row in filters
                if row["aisle"].lower() == "milk"
            ),
            None,
        )

        if milk_aisle:

            filtered = search_products(
                db,
                query="milk",
                department_id=milk_aisle["department_id"],
                aisle_id=milk_aisle["aisle_id"],
                sort="name",
            )

            assert filtered

            assert all(
                row["aisle_id"] == milk_aisle["aisle_id"]
                and row["department_id"] == milk_aisle["department_id"]
                for row in filtered
            )

            print("Filtered milk results:", len(filtered))

            for row in filtered[:5]:
                print(" -", row["product_name"])

        sample = product_details(db, 46061)

        print("\nSimilar to", sample["product"]["product_name"])

        for row in sample["similar_products"]:
            print(" -", row["product_name"])

        basket = [
            row["product_id"]
            for row in home["sections"]["personalized"][:2]
        ]

        print("\nBasket:", basket)

        for row in basket_recommendations(db, basket, 5):
            print(" -", row["product_name"])

        print(
            "\nLatest order:",
            order_history(db, 1, 1)[0]["order_id"],
        )

        print(
            "Top departments:",
            customer_analytics(db, 1)["departments"],
        )

        print(
            "Test NDCG@10:",
            model_insights(db)["test_metrics"][0]["ndcg10"],
        )

        print("\nService checks passed.")


if __name__ == "__main__":
    main()