# SmartBasket

SmartBasket predicts what shoppers will buy in their next grocery order. It combines products they buy regularly with new items they may like, then ranks the **top 10** for each customer.

Across **206,209 customers**, at least one top-10 recommendation appeared in the next order for **86.86%** of shoppers in the held-out test.

[Results](#test-results) · [Run locally](#run-locally) · [ML pipeline](src/README.md) · [API](backend/README.md) · [Storefront](frontend/README.md)


## Live Demo

[Launch SmartBasket](https://smartbasket-app.jollyplant-be134e7b.centralindia.azurecontainerapps.io/)

The application is containerised using Docker and deployed on Microsoft Azure Container Apps.

- Explore the store as a guest or choose from four fictional customer profiles.
- Discover personalised recommendations, similar products and frequently bought-together items.
- Explore the analytics dashboard to understand the recommendation models and their offline performance.

The demo uses fictional customer histories, while the reported model metrics are based on the original offline evaluation across 206,209 customers.

The application scales to zero when idle, so the first request may take a few moments.

![Personalised groceries for a returning shopper, with For you, New to you and Buy again sections](reports/screenshots/personalized_homepage.webp)

## Explore the demo

- **Returning shoppers** can revisit recent purchases, reorder favourites and discover new products.
- **Guests** start with popular items. Suggestions adapt as they browse products and departments.
- **The basket** shows similar alternatives and frequently bought-together items. Prices are simulated in INR.
- **The analytics page** explains the models and displays offline evaluation results.

<details>
<summary><strong>See the store in action · 5 screenshots</strong></summary>

### Start as a guest

Explore popular items or switch to a shopper with a purchase history.

![Guest homepage with the demo shopper menu open](reports/screenshots/guest_homepage.webp)

### Explore products bought together

Shoppers bought organic garlic and organic yellow onions together in 21,606 orders.

![Organic yellow onion with related products and shared order counts](reports/screenshots/product_associations.webp)

### Build a mixed basket

This basket combines coconut water, chocolate ice cream and trail mix. The first row suggests products frequently bought with the basket items.

![Mixed basket with a simulated total of ₹370 and complementary suggestions](reports/screenshots/shopping_basket.webp)

### Compare alternatives and discover new items

The first three alternatives each match a different basket item. The next row uses the shopper’s history to suggest products they haven’t bought before.

![Similar picks for each basket item and a separate New to you row](reports/screenshots/basket_recommendations.webp)

### Review the model results

![Offline evaluation dashboard showing hit rate, catalogue coverage, repeat recall, recall and NDCG](reports/screenshots/analytics_dashboard.webp)

</details>

## How it works

1. **Prepare the data.** DuckDB validates the Instacart order records and converts the CSV files to Parquet. The catalogue contains 49,688 products.
2. **Learn shopping habits.** Purchase frequency, time since the last purchase and typical reorder intervals help identify products a shopper may need again.
3. **Build a shortlist.** Item KNN and implicit ALS find new products. Reciprocal rank fusion combines them with repeat purchases into a shortlist of up to 150 items.
4. **Rank the products.** LightGBM uses 14 features to select the top 10. Optuna tunes the retrieval and ranking settings on validation data.
5. **Serve recommendations.** FastAPI reads precomputed results from Parquet through DuckDB. Basket suggestions update as items change.

## Test results

The [held-out evaluation](outputs/final_model_selection/test_metrics.csv) compares the top 10 recommendations with each customer's next order.

| Metric | Result | What it measures |
|---|---:|---|
| Hit rate@10 | 86.86% | Customers with at least one correct suggestion |
| Recall@10 | 35.07% | Average share of the next basket recovered |
| Precision@10 | 29.44% | Average share of suggestions purchased |
| NDCG@10 | 0.4226 | How highly the system ranks correct suggestions |
| Catalogue coverage | 73.35% | Products recommended to at least one customer |

Repeat purchases are easier to predict. The storefront gives new products a separate discovery section so they remain visible.

## Run locally

Use Python 3.12 from the repository root. The store needs nine generated Parquet files in `data/serving/`. They are excluded from Git. **Starting from a fresh clone?** Follow the [data preparation guide](src/README.md#build-the-serving-data) first.

With the serving files available, run these commands in an activated environment.

```bash
python -m pip install -r requirements-app.txt
python -m uvicorn backend.storefront:app --port 8000
```

Open the [store](http://127.0.0.1:8000), [analytics](http://127.0.0.1:8000/analytics) or [API documentation](http://127.0.0.1:8000/docs). Run `python check_smartbasket.py` in a second terminal to check the running store.
