# Recommendation pipeline

[SmartBasket](../README.md) trains and evaluates models offline. The running store reads prepared tables and uses the current basket to generate suggestions.

| File or folder | Responsibility |
|---|---|
| [config.py](config.py) | Shared paths, limits and input checks |
| [features/](features/) | Customer, product, interaction and category features from historical orders |
| [candidates/](candidates/) | Repeat and discovery candidates, rank fusion and model storage |
| [evaluation/](evaluation/) | Measure how retrieval changes when sources are removed |
| [prepare_data.py](prepare_data.py) | Prepare the catalogue, customers, purchase history and popular products |
| [recommendations.py](recommendations.py) | Generate personalised, buy-again, discovery, similar-product and basket association tables |
| [database.py](database.py) | Connect DuckDB to the nine serving tables and check their structure |
| [services.py](services.py) | Answer product, recommendation, order history and analytics requests |
| [image_audit.py](image_audit.py) | Identify products that appear most often on homepages to prioritise photos |

## Build the serving data

1. Download [Instacart Market Basket Analysis](https://www.kaggle.com/competitions/instacart-market-basket-analysis/data). Extract the six CSV files into `data/raw/` at the project root. Include orders, products, aisles, departments and both order-product files.
2. In a Python 3.12 environment, run `python -m pip install -r requirements.txt`. Select that environment as your notebook kernel.
3. Run the [notebooks](../notebooks/) in numerical order. **01–03** prepare and explore the data and establish baselines. **04–06** build features and evaluate candidate retrieval. **07–08** tune the models and select the final configuration.
4. Check that `data/processed/` contains the prepared Parquet files and `outputs/final_model_selection/frozen_model/` contains the selected model artifacts. If you already have both, you can skip the notebook runs.
5. From the project root, build and validate the serving tables in order.

```bash
python -m src.prepare_data
python -m src.recommendations
python -m src.database
python -m src.services
python -m backend.schemas
```

The first two commands write nine Parquet tables to `data/serving/`. The analytics page also reads four CSV files from [final_model_selection](../outputs/final_model_selection/). Once the checks pass, [start the storefront](../README.md#run-locally).
