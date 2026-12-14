import pytest
from day11_try_it_1_embeddings import (
    nearest_neighbors,
    normalize_vector,
    similarity_matrix,
)


def test_normalized_and_raw_similarity_can_rank_neighbors_differently() -> None:
    labels = ["query", "large off-angle vector", "small aligned vector"]
    vectors = [[1.0, 0.0], [2.0, 100.0], [1.0, 0.1]]

    normalized = similarity_matrix(vectors, normalize=True)
    raw = similarity_matrix(vectors, normalize=False)

    assert nearest_neighbors(labels, normalized)[0][0] == 2
    assert nearest_neighbors(labels, raw)[0][0] == 1
    assert normalized[0][0] == pytest.approx(1.0)


def test_similarity_matrix_rejects_mismatched_dimensions() -> None:
    with pytest.raises(ValueError, match="same non-zero number of dimensions"):
        similarity_matrix([[1.0, 0.0], [1.0]], normalize=True)


def test_normalize_vector_rejects_zero_vector() -> None:
    with pytest.raises(ValueError, match="zero-length"):
        normalize_vector([0.0, 0.0])
