"""Shared paths and defaults for SmartBasket."""

import os
from pathlib import Path


# Project directories
PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = PROJECT_ROOT / "data"
PROCESSED_DIR = DATA_DIR / "processed"
DEMO = os.getenv("SMARTBASKET_DEMO") == "1"
SERVING_DIR = DATA_DIR / ("demo" if DEMO else "serving")

OUTPUTS_DIR = PROJECT_ROOT / "outputs"
EVALUATION_DIR = OUTPUTS_DIR / "final_model_selection"
MODEL_DIR = EVALUATION_DIR / "frozen_model"


# Recommendation settings
BATCH_SIZE = 256
TOP_K = 10
SHELF_SIZE = 20
MIN_SHARED_ORDERS = 5


# Required processed datasets
PROCESSED_FILES = (
    "orders.parquet",
    "order_products_prior.parquet",
    "products.parquet",
    "aisles.parquet",
    "departments.parquet",
)


# Frozen model artifacts required for serving data preparation
MODEL_FILES = (
    "selection.json",
    "mappings.npz",
    "counts.npz",
    "gap.npz",
    "tuned_als.npz",
    "tuned_knn.npz",
    "top10.parquet",
)


def validate_inputs() -> None:
    """Report all missing build inputs in one pass."""

    required = {
        PROCESSED_DIR: PROCESSED_FILES,
        MODEL_DIR: MODEL_FILES,
    }

    missing = [
        folder / name
        for folder, names in required.items()
        for name in names
        if not (folder / name).is_file()
    ]

    if missing:
        paths = "\n".join(f"  - {path}" for path in missing)
        raise FileNotFoundError(
            f"Missing SmartBasket inputs:\n{paths}"
        )


if __name__ == "__main__":

    print(f"Project root: {PROJECT_ROOT}")
    print(f"Serving directory: {SERVING_DIR}")

    try:
        validate_inputs()
    except FileNotFoundError as error:
        raise SystemExit(str(error)) from None

    print("All serving inputs found.")