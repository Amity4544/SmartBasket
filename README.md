# SmartBasket

Can a grocery recommender help shoppers discover new products while still finding the staples they buy regularly?

SmartBasket is a next-basket recommendation project using the Instacart grocery dataset. The planned experiment compares a fixed mix of repeat and unfamiliar items with a mix personalized to each shopper’s purchase history.

**Status — Data validation and Parquet conversion complete.** Recommendation training and evaluation are upcoming. The results below measure data processing.

## Data and validation

The [data understanding notebook](notebooks/01_data_understanding.ipynb) uses DuckDB SQL to inspect six CSV files covering 206,209 customers, 3,421,083 orders and 49,688 products.

- Reconstructed the reorder flag for **33,819,106 product-order records** by sequencing purchases within each customer–product pair. All flags matched.
- Verified that all 206,209 missing purchase intervals occurred on first orders. Preserved those nulls because zero represents a same-day order.
- Found that **11.49%** of recorded intervals reached the 30-day cap. Treat these as potentially longer gaps when estimating purchase patterns.
- Validated key uniqueness, foreign keys, order sequences and cart positions. Checked row counts, column types and record equivalence after casting for all six Parquet files.

## Local performance results

Converting the six CSV files to typed, ZSTD-compressed Parquet reduced their combined size from **680.32 MiB to 134.22 MiB**, an **80.27% reduction**.

| DuckDB workload | CSV | Optimized Parquet | Speedup |
|---|---:|---:|---:|
| Product frequency | 2.6874 s | 0.3936 s | 6.83× |
| Repeat purchase count | 2.5598 s | 0.1300 s | 19.69× |
| Department popularity | 6.7329 s | 0.2777 s | 24.25× |

Each query returned identical results across formats. Timings are medians of five local executions after a warm-up. The comparison combines changes in data types, file format and compression. Results depend on hardware and cache state.

[Storage chart](reports/figures/storage_comparison.png) · [Query performance chart](reports/figures/query_performance.png) · [Validation and benchmark reports](reports/metrics/)

## Run the notebook locally

1. Download [Instacart Market Basket Analysis](https://www.kaggle.com/competitions/instacart-market-basket-analysis/data) from Kaggle. Extract any nested archives and place the six CSVs in `data/raw/` at the repository root. The dataset is excluded from Git.

   - `orders.csv`, `products.csv`, `aisles.csv`, `departments.csv`
   - `order_products__prior.csv`, `order_products__train.csv`

2. From the repository root in Anaconda Prompt on Windows, create the environment and register its kernel.

   ```bat
   conda create --prefix .\smartbasket_env python=3.12 -y
   conda activate .\smartbasket_env
   python -m pip install -r requirements.txt
   python -m ipykernel install --user --name smartbasket_env --display-name "Python 3.12 (SmartBasket)"
   ```

3. Open the notebook in VS Code with the Jupyter extension. Select **Python 3.12 (SmartBasket)** and run the cells in order with `notebooks/` as the working directory. The notebook generates Parquet files under `data/processed/` and refreshes the reports under `reports/`.

## Next experiment

Reserve later baskets for evaluation and use earlier purchases to estimate each shopper’s repeat and discovery behaviour. Compare personal-frequency and last-basket baselines with a learned ranking model. Report Recall@10 and NDCG@10 alongside separate recall for familiar and first-time items. A first-time item means a product absent from the shopper’s recorded history.

## Phase 2 — Exploratory Data Analysis

Exploratory analysis was conducted on historical customer transactions
to identify purchasing patterns, recommendation opportunities and
potential modelling limitations.

A chronological customer-level split was implemented to preserve
evaluation boundaries and reduce temporal data leakage.

### Dataset Overview

| Metric | Value |
|---|---:|
| Customers | 206,209 |
| Development orders | 2,933,665 |
| Development purchases | 29,524,435 |
| Active products | 49,641 |
| Customer-product interactions | 12,084,910 |
| User-product matrix sparsity | 99.8821% |

### Key Findings

| Analysis | Finding |
|---|---|
| Repeat purchases | 59.07% of development purchases |
| Product popularity | 9.03% of products generate approximately 80% of purchases |
| Product discovery | 84.74% of classified discoveries occur within familiar departments |
| Shopping frequency | Median recorded order interval of 7 days |
| Product replenishment | Median recorded repurchase interval of 15 days |
| Recent purchases | 83.66% of observed repurchases occur within five subsequent orders |
| Replenishment coverage | 45.47% of repurchase events have at least three previously completed intervals |
| Sparse storage | Estimated 99.76% memory reduction using CSR representation |

### Selected Visualizations

#### Product Popularity Concentration

![Product popularity](reports/figures/eda/product_popularity_pareto.png)

Historical purchases demonstrate a pronounced long-tail distribution,
motivating personalized ranking and popularity-aware evaluation.

#### Product Discovery by Purchase History

![Product discovery](reports/figures/eda/discovery_by_purchase_history.png)

Customers with extensive purchase histories demonstrate greater
category familiarity when purchasing previously unseen products.

#### Product Repurchase Behaviour

![Product repurchase](reports/figures/eda/product_repurchase_distributions.png)

Repurchase patterns are analysed using both elapsed days and order
gaps to investigate personalized replenishment opportunities.

#### Product Association Analysis

![Product associations](reports/figures/eda/product_cosine_associations.png)

Product relationships are explored using co-occurrence, basket-size
weighting, cosine similarity, confidence and lift.

### Modelling Implications

The exploratory findings motivate the following recommendation strategies.

- Personalized product repurchase prediction.
- Category-aware product discovery.
- Item-based collaborative filtering.
- Basket completion using product associations.
- Temporal and order-based replenishment features.
- Sparse matrix representations for efficient computation.
- History-aware recommendation ranking.

These strategies will be evaluated using chronological validation
and ranking-based recommendation metrics.

### Analysis Resources

- [Exploratory Analysis Notebook](notebooks/02_exploratory_analysis.ipynb)
- [EDA Visualizations](reports/figures/eda/)
- [Analytical Reports](reports/metrics/eda/)
- [Feature Engineering Plan](reports/metrics/eda/feature_engineering_plan.csv)