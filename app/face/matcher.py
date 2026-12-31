"""Kosinüs benzerliğiyle eşleştirme ve üç seviyeli karar.

Vektörler L2-normalize olduğundan kosinüs benzerliği iç çarpımdır (OpenCV FR_COSINE ile aynı değer).
Benzerlik puanı olasılık değildir; eşikler ayarlanabilir ve kalibre edilmelidir.
"""

from dataclasses import dataclass
from enum import StrEnum

import numpy as np


class Decision(StrEnum):
    RECORD = "record"  # puan >= HIGH
    REVIEW = "review"  # LOW <= puan < HIGH
    UNKNOWN = "unknown"  # puan < LOW veya aday yok


@dataclass(frozen=True)
class Match:
    student_id: int | None
    similarity: float | None
    decision: Decision


UNKNOWN = Match(None, None, Decision.UNKNOWN)


class Gallery:
    """Bir dersin aktif yüz kayıtları: her satır bir örnek vektörü, `owners` satırın öğrencisi."""

    def __init__(self, owners: np.ndarray, matrix: np.ndarray, student_count: int):
        self.owners = owners
        self.matrix = matrix
        self._student_count = student_count

    @classmethod
    def from_samples(cls, samples: dict[int, list[np.ndarray]]) -> "Gallery":
        owners: list[int] = []
        rows: list[np.ndarray] = []
        for student_id, vectors in samples.items():
            for vector in vectors:
                v = np.asarray(vector, dtype=np.float32).ravel()
                norm = float(np.linalg.norm(v))
                if norm == 0.0:
                    continue
                owners.append(student_id)
                rows.append(v / norm)
        matrix = np.vstack(rows) if rows else np.zeros((0, 128), dtype=np.float32)
        return cls(np.asarray(owners, dtype=np.int64), matrix, len(set(owners)))

    def __len__(self) -> int:
        return self._student_count

    def best(self, embedding: np.ndarray) -> tuple[int, float] | None:
        if self.matrix.shape[0] == 0:
            return None
        scores = self.matrix @ np.asarray(embedding, dtype=np.float32).ravel()
        index = int(np.argmax(scores))  # öğrencinin en iyi örneği aynı zamanda genel en iyidir
        # float32 yuvarlaması puanı 1'in çok az üstüne çıkarabilir; veritabanı 0-1 aralığını zorunlu tutar.
        return int(self.owners[index]), min(float(scores[index]), 1.0)


def decide(similarity: float, low: float, high: float) -> Decision:
    if similarity >= high:
        return Decision.RECORD
    if similarity >= low:
        return Decision.REVIEW
    return Decision.UNKNOWN


def match_faces(gallery: Gallery, embeddings: list[np.ndarray], low: float, high: float) -> list[Match]:
    """Her yüz için en iyi öğrenciyi bulur ve karar verir.

    Aynı karede iki yüz aynı öğrenciye eşleşirse yalnızca en yüksek puanlı yüz o öğrenciye atanır;
    diğerleri bilinmeyen sayılır (başka öğrenciye kaydırılmaz).
    """
    candidates: list[tuple[int, float] | None] = [gallery.best(e) for e in embeddings]
    winner: dict[int, int] = {}
    for index, candidate in enumerate(candidates):
        if candidate is None or decide(candidate[1], low, high) == Decision.UNKNOWN:
            continue
        student_id, score = candidate
        current = winner.get(student_id)
        if current is None or score > candidates[current][1]:  # type: ignore[index]
            winner[student_id] = index

    results: list[Match] = []
    for index, candidate in enumerate(candidates):
        if candidate is None:
            results.append(UNKNOWN)
            continue
        student_id, score = candidate
        decision = decide(score, low, high)
        if decision == Decision.UNKNOWN or winner.get(student_id) != index:
            results.append(UNKNOWN)
        else:
            results.append(Match(student_id, score, decision))
    return results
