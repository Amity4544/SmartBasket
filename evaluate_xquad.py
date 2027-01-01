"""Compare both basket rankings on the same partial orders. Run from SmartBasket."""

import argparse
import csv
from collections import defaultdict
from math import log2
from statistics import mean

from backend.profiles import DIVERSITY_WEIGHT, rank_products
from src.config import OUTPUTS_DIR, PROCESSED_DIR
from src.database import connect

K = 6


def build_sample(db, sample_size):
    """Use only the immediate next labeled order after the serving history."""
    db.read_parquet(str(PROCESSED_DIR / "orders.parquet")).create_view("orders_eval")
    db.read_parquet(str(PROCESSED_DIR / "order_products_prior.parquet")).create_view("prior_eval")
    sources = ["SELECT order_id, product_id, add_to_cart_order FROM prior_eval"]
    train = PROCESSED_DIR / "order_products_train.parquet"
    if train.exists():
        db.read_parquet(str(train)).create_view("train_eval")
        sources.append("SELECT order_id, product_id, add_to_cart_order FROM train_eval")

    # Prefix = items already added. Suffix = hidden products to predict.
    db.execute(f"""
        CREATE TEMP TABLE cases AS
        WITH latest AS (
            SELECT user_id, max(order_number) AS last_seen
            FROM purchase_history GROUP BY user_id
        ), next_orders AS (
            SELECT o.user_id, o.order_id FROM orders_eval o JOIN latest h USING(user_id)
            WHERE o.order_number=h.last_seen+1
        ), baskets AS (
            SELECT n.user_id, n.order_id,
                   list(i.product_id ORDER BY i.add_to_cart_order, i.product_id) AS items
            FROM next_orders n JOIN ({" UNION ALL ".join(sources)}) i USING(order_id)
            GROUP BY n.user_id, n.order_id HAVING count(*) >= 4
        )
        SELECT user_id, order_id, items[1:len(items)//2] AS seeds,
               items[len(items)//2+1:] AS targets
        FROM baskets ORDER BY hash(order_id), order_id LIMIT ?
    """, [sample_size])
    cases = db.execute("SELECT user_id, seeds, targets FROM cases").fetchall()
    if not cases:
        raise RuntimeError("No later labeled orders found. Check serving cutoff and processed files.")
    return cases


def load_links(db, table):
    # A single batched read per source avoids rescanning the history for each basket.
    rows = db.execute(f"""
        SELECT r.product_id, r.related_id, p.department_id, r.rank
        FROM {table} r JOIN products p USING(product_id)
        WHERE r.product_id IN (SELECT unnest(seeds) FROM cases)
    """).fetchall()
    result = defaultdict(list)
    for seed, candidate, dept, rank in rows:
        result[seed].append((candidate, dept, rank))
    return result


def metrics(picks, targets, links, departments):
    # A department is covered when a pick has a link from a seed in that department.
    covered = {dept for pid, dept, _ in links if pid in picks}
    coverage = len(covered) / len(departments)
    if not targets:
        return None, None, coverage
    hits = [1 / log2(i + 2) for i, pid in enumerate(picks) if pid in targets]
    ideal = sum(1 / log2(i + 2) for i in range(min(K, len(targets))))
    return len(hits) / len(targets), sum(hits) / ideal, coverage


def compare(db, size):
    cases = build_sample(db, size)
    departments = dict(db.execute("SELECT product_id, department_id FROM products").fetchall())
    history = defaultdict(set)
    for user, pid in db.execute("""
        SELECT DISTINCT user_id, product_id FROM purchase_history SEMI JOIN cases USING(user_id)
    """).fetchall():
        history[user].add(pid)

    paired = load_links(db, "associations")
    similar = load_links(db, "similar_products")
    results = defaultdict(list)
    for user, seeds, hidden in cases:
        seeds = set(seeds)
        interests = {departments[pid] for pid in seeds}
        targets = set(hidden) - seeds
        new_targets = targets - history[user]
        for method, weight in [('RRF', 0.0), ('RRF+xQuAD', DIVERSITY_WEIGHT)]:
            blocked = set(seeds)
            for shelf, source, truth in [('paired', paired, targets), ('similar', similar, new_targets)]:
                if shelf == 'similar':
                    blocked.update(history[user])
                links = [link for seed in seeds for link in source[seed] if link[0] not in blocked]
                picks = rank_products(links, K, weight)
                blocked.update(picks)
                scores = metrics(picks, truth, links, interests)
                results['all', shelf, method].append(scores)
                if len(interests) > 1:
                    results['mixed', shelf, method].append(scores)

    for key, scores in results.items():
        eligible = [row for row in scores if row[0] is not None]
        recall = mean(row[0] for row in eligible) if eligible else None
        ndcg = mean(row[1] for row in eligible) if eligible else None
        coverage = mean(row[2] for row in scores)
        yield (*key, len(scores), len(eligible), recall, ndcg, coverage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=int, default=1000)
    args = parser.parse_args()
    if args.sample < 1:
        parser.error("--sample must be positive")
    with connect() as db:
        rows = list(compare(db, args.sample))
    path = OUTPUTS_DIR / "basket_xquad.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as output:
        writer = csv.writer(output)
        writer.writerow(['group', 'shelf', 'method', 'orders', 'eligible_orders',
                         'recall_at_6', 'ndcg_at_6', 'interest_coverage'])
        writer.writerows(rows)
    print("Group    Shelf    Method      Orders Eligible  Recall@6  NDCG@6  Coverage")
    for group, shelf, method, total, eligible, *values in rows:
        formatted = [f"{v:.4f}" if v is not None else "N/A" for v in values]
        print(f"{group:8} {shelf:8} {method:11} {total:6} {eligible:7}  " + "   ".join(formatted))
    print("Saved", path)


if __name__ == "__main__":
    main()
