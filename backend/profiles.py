"""Read-only demo profiles and basket shelves. No guest records are created."""

import re
from collections import defaultdict
from functools import lru_cache
from math import fsum

from fastapi import APIRouter, Query

from backend.schemas import BASKET_SHELF_LIMIT, BasketContext, GuestSession, Profile, Recommendation
from src.config import DEMO
from src.database import connect, fetch_all, fetch_one

router = APIRouter(prefix="/api/v1", tags=["Shopping profiles"])


@router.get("/profiles/random")
def random_customer(exclude: int | None = Query(None, gt=0)) -> dict[str, int]:
    sql = "SELECT user_id FROM customers WHERE user_id <> ? ORDER BY random() LIMIT 1"
    with connect() as db:
        row = fetch_one(db, sql, (exclude or 0,))
    if not row:
        raise LookupError("No other customer is available.")
    return row


@router.get("/profiles")
@lru_cache(maxsize=1)
def profiles() -> list[Profile]:
    """Use the synthetic profiles in the isolated demo build."""
    if DEMO:
        labels = ["Frequent shopper", "Produce shopper", "Snack lover", "Variety seeker"]
        return [Profile(user_id=i, label=label, description="Simulated orders")
                for i, label in enumerate(labels, 1)]

    with connect() as db:
        db.execute("""
            CREATE TEMP TABLE shoppers AS
            SELECT user_id, total_orders, total_items, distinct_products,
                   sum((department = 'produce')::INT) AS produce,
                   sum((department = 'snacks')::INT) AS snacks
            FROM customers
            JOIN purchase_history USING (user_id)
            JOIN products USING (product_id)
            WHERE total_orders >= 10 AND total_items >= 50
            GROUP BY ALL
        """)
        rules = [
            ("Frequent shopper", "total_orders", "total_orders", "orders"),
            ("Produce shopper", "produce/total_items", "produce", "produce purchases"),
            ("Snack lover", "snacks/total_items", "snacks", "snack purchases"),
            (
                "Variety seeker",
                "distinct_products/total_items",
                "distinct_products",
                "different products",
            ),
        ]
        result = []
        for label, score, field, unit in rules:
            # Expressions come exclusively from the fixed rules above.
            profile_sql = f"""
                SELECT user_id, {field} AS evidence FROM shoppers
                WHERE {field} > 0 AND user_id NOT IN (SELECT unnest(?::INTEGER[]))
                ORDER BY {score} DESC, total_items DESC, user_id LIMIT 1
            """
            row = fetch_one(db, profile_sql, ([profile.user_id for profile in result],))
            if row:
                result.append(
                    Profile(label=label, user_id=row["user_id"], description=f"{row['evidence']} {unit}")
                )
        return result


# Set to 0.0 to restore the original RRF ordering on the paired shelf.
DIVERSITY_WEIGHT = 0.20
RRF_K = 20


def rank_products(links, limit=6, weight=DIVERSITY_WEIGHT):
    """Rank (candidate ID, source department, link rank) triples."""
    if not 0 <= weight <= 1:
        raise ValueError("Diversity weight must be between 0 and 1.")
    if links is None or limit <= 0:
        return []

    # Every distinct basket product contributes its original RRF vote.
    votes = defaultdict(list)
    support = defaultdict(dict)
    for product_id, department, rank in links:
        vote = 1.0 / (RRF_K + rank)
        votes[product_id].append(vote)
        strengths = support[product_id]
        # Only the strongest link per department counts towards diversity.
        strength = min(1.0, (RRF_K + 1) * vote)
        strengths[department] = max(strengths.get(department, 0.0), strength)

    if not votes:
        return []

    relevance = {pid: fsum(values) for pid, values in votes.items()}
    remaining = {dept: 1.0 for row in support.values() for dept in row}
    if not weight or len(remaining) < 2:
        return sorted(relevance, key=lambda pid: (-relevance[pid], pid))[:limit]

    # Normalize both components once so the 80/20 blend has a stable scale.
    best_rrf = max(relevance.values())
    best_support = max(fsum(row.values()) for row in support.values())

    def priority(pid):
        gain = fsum(value * remaining[dept] for dept, value in support[pid].items())
        score = (1 - weight) * relevance[pid] / best_rrf + weight * gain / best_support
        return score, relevance[pid], -pid

    selected = []
    for _ in range(min(limit, len(relevance))):
        winner = max(relevance, key=priority)
        selected.append(winner)
        del relevance[winner]
        # Strongly covered interests contribute less on the next selection.
        for dept, value in support[winner].items():
            remaining[dept] *= 1 - value
    return selected


def basket_rows(db, ids, excluded, limit, *, paired=False, user=None, weight=DIVERSITY_WEIGHT):
    """Rank all links using the department of the originating basket item."""
    if not ids:
        return []
    source = "associations" if paired else "similar_products"
    history = ""
    params = []
    if user is not None:
        params.append(user)
        history = """
            ANTI JOIN purchase_history AS h ON h.user_id = ? AND h.product_id = r.related_id
        """
    params.extend((ids, excluded))
    links_sql = f"""
        SELECT r.related_id, seed.department_id, r.rank
        FROM {source} AS r
        JOIN products AS seed ON seed.product_id = r.product_id
        {history}
        WHERE r.product_id IN (SELECT unnest(?::INTEGER[]))
          AND r.related_id NOT IN (SELECT unnest(?::INTEGER[]))
    """
    links = db.execute(links_sql, params).fetchall()
    selected = rank_products(links, limit, weight)
    if not selected:
        return []
    products = products_by_id(db, selected)
    return [products[pid] for pid in selected]


def products_by_id(db, ids):
    sql = "SELECT * FROM products WHERE product_id IN (SELECT unnest(?::INTEGER[]))"
    return {row["product_id"]: row for row in fetch_all(db, sql, (ids,))}


def label_rows(rows, reason):
    return [dict(row, reason=reason) for row in rows]


@router.post("/profiles/guest")
def guest(session: GuestSession) -> dict[str, list[Recommendation]]:
    with connect() as db:
        excluded = session.basket + session.viewed
        viewed = basket_rows(db, session.viewed, excluded, 10, weight=0.0)
        excluded += [p["product_id"] for p in viewed]
        category = []
        if session.department:
            category = popular(db, excluded, session.department)
            excluded += [p["product_id"] for p in category]
        return {
            "viewed": label_rows(viewed, "Similar to items you viewed"),
            "category": label_rows(category, "Popular in a department you explored"),
            "popular": label_rows(popular(db, excluded), "Popular with shoppers"),
        }


def popular(db, excluded, department=None):
    sql = """
        SELECT p.* FROM popular_products g JOIN products p USING (product_id)
        WHERE product_id NOT IN (SELECT unnest(?::INTEGER[]))
          AND (? IS NULL OR p.department_id = ?)
        ORDER BY g.rank, product_id LIMIT 10
    """
    return fetch_all(db, sql, (excluded, department, department))


# A purchase neighbour can be a complement. Require a product match first.
_GENERIC = set(
    """
    a an and the for from with of in on by or to oz ml fl ct lb lbs count pack packs
    ounce ounces size family value organic natural premium original classic fresh
    pure real simply extra large small medium free low reduced fat sugar no added
    flavored flavour flavor style regular brand bag box bottle single unsweetened
    unsalted non gluten recycled ply roll rolls sheet sheets unscented soft
""".split()
)


@lru_cache(maxsize=60000)
def keywords(name):
    """Normalize common variants while keeping product nouns such as milk and oil."""
    name = re.sub(r"\b(?:bath(?:room)? tissues?|toilet paper)\b", "toilettissue", name.lower())
    words = set(re.findall(r"[a-z]{2,}", name)) - _GENERIC

    # Keep singular words intact, including milk, glass and citrus.
    def singular(word):
        if word.endswith("berries"):
            return word[:-3] + "y"
        if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
            return word[:-1]
        return word

    return frozenset(singular(word) for word in words)


def alternatives(seed, aisle, positions, limit):
    """Rank name overlap first, then learned neighbours and popularity."""
    terms = keywords(seed["product_name"])
    types = terms & keywords(seed["aisle"])
    if seed["aisle"] == "paper goods":
        types = terms & {"towel", "toilettissue", "napkin", "tissue", "plate", "cup"}
    matches = []
    for item in aisle:
        other = keywords(item["product_name"])
        shared = terms & other
        if not shared or (types and types.isdisjoint(shared)):
            continue
        if 2 * len(shared) < min(len(terms), len(other)):
            continue
        score = 2 * len(shared) / (len(terms) + len(other))
        pid = item["product_id"]
        key = (-score, positions.get(pid, float("inf")), item["popularity_rank"], pid)
        matches.append((key, item))
    matches.sort(key=lambda match: match[0])
    return [item for _, item in matches[:limit]]


def similar_picks(db, ids, limit):
    """Read each aisle once, then share the available slots across basket items."""
    if not ids:
        return []
    seeds = products_by_id(db, ids)
    if not seeds:
        return []
    aisles = defaultdict(list)
    aisle_sql = """
        SELECT p.*, g.rank AS popularity_rank
        FROM products p JOIN popular_products g USING (product_id)
        WHERE p.aisle_id IN (SELECT unnest(?::INTEGER[]))
          AND p.product_id NOT IN (SELECT unnest(?::INTEGER[]))
    """
    aisle_ids = sorted({s["aisle_id"] for s in seeds.values()})
    for item in fetch_all(db, aisle_sql, (aisle_ids, ids)):
        aisles[item["aisle_id"]].append(item)

    positions = defaultdict(dict)
    neighbor_sql = """
        SELECT product_id, related_id, rank FROM similar_products
        WHERE product_id IN (SELECT unnest(?::INTEGER[]))
    """
    for source, target, rank in db.execute(neighbor_sql, (ids,)).fetchall():
        positions[source][target] = rank

    pools = {}
    for pid in ids:
        if pid not in seeds:
            continue
        seed = seeds[pid]
        options = alternatives(seed, aisles[seed["aisle_id"]], positions[pid], limit)
        if options:
            pools[pid] = options

    return distribute(pools, seeds, limit)


def distribute(pools, seeds, limit):
    """Give each source one distinct match per round before offering seconds."""
    used = set()
    result = []
    owners = {}

    def assign(pid, visited):
        # Try a free match first. If needed, move a previous choice to a backup.
        options = [p for p in pools[pid] if p["product_id"] not in used]
        for item in sorted(options, key=lambda p: p["product_id"] in owners):
            target = item["product_id"]
            if target in visited:
                continue
            visited.add(target)
            if target not in owners or assign(owners[target], visited):
                owners[target] = pid
                return True
        return False

    while len(result) < limit:
        owners.clear()
        for pid in pools:
            assign(pid, set())
            if len(result) + len(owners) == limit:
                break
        if not owners:
            break
        used.update(owners)
        for target, pid in owners.items():
            item = next(p for p in pools[pid] if p["product_id"] == target)
            result.append(dict(item, reason=f"Similar to {seeds[pid]['product_name']}"))
    return result


def discovery_rows(db, user_id, excluded, limit):
    """Keep the customer's discovery ranking and exclude past purchases."""
    sql = """
        SELECT p.*, d.rank AS source_rank, d.als_rank, d.knn_rank
        FROM discovery d
        JOIN products p ON p.product_id = d.product_id
        ANTI JOIN purchase_history h
          ON h.user_id = d.user_id AND h.product_id = d.product_id
        WHERE d.user_id = ? AND d.product_id NOT IN (SELECT unnest(?::INTEGER[]))
        ORDER BY d.rank, d.product_id
        LIMIT ?
    """
    return fetch_all(db, sql, (user_id, excluded, limit))


@router.post("/basket/shelves")
def shelves(basket: BasketContext) -> dict[str, list[Recommendation]]:
    ids = basket.product_ids
    limit = min(BASKET_SHELF_LIMIT, basket.limit)
    with connect() as db:
        if basket.user_id and not fetch_one(
            db, "SELECT 1 FROM customers WHERE user_id = ?", (basket.user_id,)
        ):
            raise LookupError("Unknown customer.")
        # Reserve substitutes before filling the complementary and discovery rows.
        similar = similar_picks(db, ids, limit)
        blocked = ids + [p["product_id"] for p in similar]
        pairs = basket_rows(db, ids, blocked, limit, paired=True)
        discovery = []
        if basket.user_id and ids:
            blocked.extend(p["product_id"] for p in pairs)
            discovery = discovery_rows(db, basket.user_id, blocked, limit)
    return {
        "paired": label_rows(pairs, "Bought with items in your basket"),
        "similar": similar,
        "discovery": label_rows(discovery, "Recommended from your shopping history"),
    }
