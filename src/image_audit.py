"""Run from the project root with python -m src.image_audit."""
import csv
from collections import Counter, defaultdict
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "serving"
OUT = ROOT / "outputs" / "image_audit"
SAMPLE = 5000
SECTIONS = ("personalized", "discovery", "buy_again", "last_order", "popular")


def count_cards(db):
    """Simulate one default homepage per sampled customer, including deduplication."""
    db.execute(f"""CREATE TEMP TABLE sample_users AS
        SELECT user_id,last_order_id FROM customers
        ORDER BY hash(user_id),user_id LIMIT {SAMPLE}""")
    profiles = dict(db.execute("SELECT * FROM sample_users").fetchall())
    if not profiles:
        raise ValueError("No customer profiles available")
    shelves = {name: defaultdict(list) for name in SECTIONS}
    for name in SECTIONS[:3]:
        rows = db.execute(f"""SELECT user_id,product_id FROM {name}
            JOIN sample_users USING(user_id) ORDER BY user_id,rank""").fetchall()
        for user, product in rows:
            shelves[name][user].append(product)

    history = defaultdict(set)
    rows = db.execute("""SELECT h.user_id,h.product_id,bool_or(h.order_id=s.last_order_id)
        FROM purchase_history h JOIN sample_users s USING(user_id)
        JOIN products USING(product_id)
        GROUP BY h.user_id,h.product_id,product_name
        ORDER BY h.user_id,product_name,h.product_id""").fetchall()
    for user, product, in_last in rows:
        history[user].add(product)
        if in_last:
            shelves["last_order"][user].append(product)

    popular = [p for p, in db.execute(
        "SELECT product_id FROM popular_products ORDER BY rank").fetchall()]
    counts = {name: Counter() for name in SECTIONS}
    for user in profiles:
        shown = set()
        for name in SECTIONS:
            items = popular if name == "popular" else shelves[name][user]
            taken = 0
            for pid in items:
                if pid in shown or (name == "popular" and pid in history[user]):
                    continue
                shown.add(pid)
                counts[name][pid] += 1
                taken += 1
                if taken == 10:
                    break
    return len(profiles), counts


def main():
    with duckdb.connect(config={"threads": 3, "memory_limit": "1GB"}) as db:
        for name in ("products","customers","purchase_history","popular_products",*SECTIONS[:3]):
            path = DATA / f"{name}.parquet"
            if not path.is_file():
                raise FileNotFoundError(path)
            db.read_parquet(str(path)).create_view(name)
        catalog = db.execute("SELECT product_id,product_name,aisle,department FROM products").fetchall()
        users, counts = count_cards(db)

    totals = sum(counts.values(),Counter())
    if not totals:
        raise ValueError("No cards were found.")
    ranked = sorted(catalog, key=lambda row: (-totals[row[0]], row[0]))
    OUT.mkdir(parents=True,exist_ok=True)
    header = ["product_id","product_name","aisle","department","cards",*SECTIONS]
    records = [[*row,totals[row[0]],*(counts[s][row[0]] for s in SECTIONS)] for row in ranked]
    with (OUT/"image_priority.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(records)
    review = OUT/"image_review.csv"
    # Never overwrite previous manual decisions.
    if not review.exists():
        fields = ["match_type","source_url","external_barcode","credit","license","asset_path","status"]
        with review.open("x",encoding="utf-8-sig",newline="") as f:
            writer=csv.writer(f)
            writer.writerow(header+fields)
            for row in records[:100]:
                if row[4]:
                    writer.writerow(row+[""]*6+["pending"])
    else:
        print("Existing image_review.csv preserved.")
    print(f"Simulated {users:,} homepages and {sum(totals.values()):,} cards.")
    print("Potential card coverage if every selected product gets an image")
    for n in (100,250,500,1000):
        covered=sum(row[4] for row in records[:n])
        print(f"Top {min(n,len(totals)):>4} products: {covered/sum(totals.values()):.2%}")
    print("Reports:", OUT)


if __name__=="__main__":
    main()
