from pathlib import Path

import cv2
import numpy as np
import pytest

from app.face.matcher import Decision, Gallery, Match, match_faces
from tests.face_fakes import unit_vector, vector_with_similarity

LOW, HIGH = 0.363, 0.5


def test_score_is_best_sample_cosine():
    base = unit_vector(0)
    gallery = Gallery.from_samples({7: [vector_with_similarity(base, 0.2, 5), vector_with_similarity(base, 0.8, 6)]})
    [match] = match_faces(gallery, [base], LOW, HIGH)
    assert match.student_id == 7
    assert match.similarity == pytest.approx(0.8, abs=1e-5)
    assert match.decision == Decision.RECORD


@pytest.mark.parametrize(
    ("similarity", "decision"),
    [(0.5, Decision.RECORD), (0.4999, Decision.REVIEW), (0.363, Decision.REVIEW), (0.3629, Decision.UNKNOWN)],
)
def test_decision_boundaries(similarity, decision):
    base = unit_vector(0)
    gallery = Gallery.from_samples({1: [base]})
    [match] = match_faces(gallery, [vector_with_similarity(base, similarity, 9)], LOW, HIGH)
    assert match.decision == decision


def test_similarity_never_exceeds_one():
    """float32 yuvarlaması iç çarpımı 1'in çok az üstüne çıkarabilir; puan yine de 0-1 aralığında kalmalı."""
    base = unit_vector(0)
    rounded_up = base * np.nextafter(np.float32(1), np.float32(2))
    assert float(base @ rounded_up) > 1.0
    [match] = match_faces(Gallery.from_samples({1: [base]}), [rounded_up], LOW, HIGH)
    assert match == Match(1, 1.0, Decision.RECORD)


def test_unknown_has_no_identity():
    gallery = Gallery.from_samples({1: [unit_vector(0)]})
    [match] = match_faces(gallery, [unit_vector(1)], LOW, HIGH)
    assert match == Match(None, None, Decision.UNKNOWN)


def test_empty_gallery_gives_unknown():
    gallery = Gallery.from_samples({})
    assert len(gallery) == 0
    assert match_faces(gallery, [unit_vector(0)], LOW, HIGH) == [Match(None, None, Decision.UNKNOWN)]


def test_no_faces_gives_empty_list():
    assert match_faces(Gallery.from_samples({1: [unit_vector(0)]}), [], LOW, HIGH) == []


def test_picks_best_student_among_many():
    base = unit_vector(0)
    gallery = Gallery.from_samples({
        1: [vector_with_similarity(base, 0.4, 10)],
        2: [vector_with_similarity(base, 0.9, 11)],
        3: [vector_with_similarity(base, 0.6, 12)],
    })
    [match] = match_faces(gallery, [base], LOW, HIGH)
    assert match.student_id == 2


def test_two_faces_same_student_keeps_best():
    base = unit_vector(0)
    gallery = Gallery.from_samples({7: [base]})
    faces = [vector_with_similarity(base, 0.7, 20), vector_with_similarity(base, 0.9, 21)]
    first, second = match_faces(gallery, faces, LOW, HIGH)
    assert first == Match(None, None, Decision.UNKNOWN)
    assert second.student_id == 7 and second.similarity == pytest.approx(0.9, abs=1e-5)


def test_second_face_does_not_fall_back_to_next_student():
    a, b = unit_vector(0), unit_vector(1)
    gallery = Gallery.from_samples({1: [a], 2: [b]})
    # İki yüz de öğrenci 1'e en yakın; ikinci yüz öğrenci 2'ye de 0.45 benzer ama ona atanmaz.
    face1 = vector_with_similarity(a, 0.95, 30)
    face2 = (0.8 * a + 0.45 * b + 0.1 * unit_vector(31)).astype(np.float32)
    face2 /= np.linalg.norm(face2)
    first, second = match_faces(gallery, [face1, face2], LOW, HIGH)
    assert first.student_id == 1
    assert second == Match(None, None, Decision.UNKNOWN)


@pytest.mark.real_models
@pytest.mark.skipif(not Path("models/face_recognition_sface_2021dec.onnx").exists(), reason="SFace modeli yok")
def test_cosine_matches_opencv_fr_cosine():
    recognizer = cv2.FaceRecognizerSF.create("models/face_recognition_sface_2021dec.onnx", "")
    rng = np.random.default_rng(7)
    f1 = rng.normal(size=(1, 128)).astype(np.float32)
    f2 = rng.normal(size=(1, 128)).astype(np.float32)
    expected = recognizer.match(f1, f2, cv2.FaceRecognizerSF_FR_COSINE)
    n1, n2 = f1.ravel() / np.linalg.norm(f1), f2.ravel() / np.linalg.norm(f2)
    [match] = match_faces(Gallery.from_samples({1: [n2]}), [n1], -1.0, -0.99)
    assert match.similarity == pytest.approx(expected, abs=1e-4)
