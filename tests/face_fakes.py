"""Yüz tanıma testleri için yardımcılar: sahte vektörler ve sentetik görüntüler.

Gerçek yüz görüntüsü kullanılmaz; tüm veriler sentetiktir.
"""

import numpy as np


def unit_vector(axis: int, dim: int = 128) -> np.ndarray:
    vector = np.zeros(dim, dtype=np.float32)
    vector[axis] = 1.0
    return vector


def vector_with_similarity(base: np.ndarray, similarity: float, other_axis: int) -> np.ndarray:
    """`base` ile kosinüs benzerliği tam olarak `similarity` olan birim vektör üretir."""
    other = unit_vector(other_axis, base.shape[0])
    vector = similarity * base + np.sqrt(max(0.0, 1.0 - similarity**2)) * other
    return (vector / np.linalg.norm(vector)).astype(np.float32)
