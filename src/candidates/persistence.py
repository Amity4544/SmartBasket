"""Save and load collaborative filtering artifacts."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from implicit.cpu.als import AlternatingLeastSquares
from scipy.sparse import csr_matrix, load_npz, save_npz


def save_retrieval_models(
    output_dir: Path,
    als_model: AlternatingLeastSquares,
    item_similarity: csr_matrix,
    user_ids: np.ndarray,
    product_ids: np.ndarray,
    metadata: dict,
) -> None:
    """Save retrieval models and their identifier mappings."""

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    if als_model.user_factors.shape[0] != len(user_ids):
        raise ValueError("Customer mapping dimensions do not match.")

    if als_model.item_factors.shape[0] != len(product_ids):
        raise ValueError("Product mapping dimensions do not match.")

    if item_similarity.shape != (len(product_ids), len(product_ids)):
        raise ValueError("Invalid similarity matrix dimensions.")

    with TemporaryDirectory(dir=output_dir) as temp_dir:
        temp_path = Path(temp_dir)

        als_model.save(str(temp_path / "als_model.npz"))

        save_npz(
            temp_path / "item_similarity.npz",
            item_similarity,
            compressed=True,
        )

        np.savez_compressed(
            temp_path / "id_mappings.npz",
            user_ids=user_ids,
            product_ids=product_ids,
        )

        with (temp_path / "metadata.json").open(
            "w",
            encoding="utf-8",
        ) as file:
            json.dump(metadata, file, indent=4)

        # Replace existing files after successful serialization.
        for file_path in temp_path.iterdir():
            file_path.replace(output_dir / file_path.name)


def load_retrieval_models(
    input_dir: Path,
) -> tuple:
    """Load retrieval models and their identifier mappings."""

    input_dir = Path(input_dir)

    required_files = (
        "als_model.npz",
        "item_similarity.npz",
        "id_mappings.npz",
        "metadata.json",
    )

    for filename in required_files:
        if not (input_dir / filename).is_file():
            raise FileNotFoundError(input_dir / filename)

    als_model = AlternatingLeastSquares.load(
        str(input_dir / "als_model.npz")
    )

    item_similarity = load_npz(
        input_dir / "item_similarity.npz"
    ).tocsr()

    with np.load(
        input_dir / "id_mappings.npz",
        allow_pickle=False,
    ) as mappings:
        user_ids = mappings["user_ids"]
        product_ids = mappings["product_ids"]

    with (input_dir / "metadata.json").open(
        encoding="utf-8"
    ) as file:
        metadata = json.load(file)

    if als_model.user_factors.shape[0] != len(user_ids):
        raise ValueError("Invalid customer mapping.")

    if als_model.item_factors.shape[0] != len(product_ids):
        raise ValueError("Invalid product mapping.")

    if item_similarity.shape != (len(product_ids), len(product_ids)):
        raise ValueError("Invalid similarity matrix.")

    return (
        als_model,
        item_similarity,
        user_ids,
        product_ids,
        metadata,
    )