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


def make_frame(token: int = 0, size: tuple[int, int] = (320, 240), fmt: str = "png", flat: bool = False) -> bytes:
    """Sentetik kare: gürültü dokulu (netlik denetimini geçer) veya düz renk (bulanık sayılır).

    Piksel (0, 0) BGR = (0, 0, token): sahte motor hangi senaryonun istendiğini buradan okur.
    """
    import cv2

    width, height = size
    if flat:
        image = np.full((height, width, 3), 128, dtype=np.uint8)
    else:
        rng = np.random.default_rng(1234)
        image = rng.integers(0, 256, size=(height, width, 3), dtype=np.uint8)
    image[0, 0] = (0, 0, token)
    ext = ".png" if fmt == "png" else ".jpg"
    params = [cv2.IMWRITE_JPEG_QUALITY, 100] if fmt != "png" else []
    ok, buffer = cv2.imencode(ext, image, params)
    assert ok
    return buffer.tobytes()


def png_header_only(width: int, height: int) -> bytes:
    """Yalnızca PNG imzası ve IHDR parçası: başlıkta devasa boyut bildiren küçük dosya."""
    import struct
    import zlib

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    chunk = b"IHDR" + ihdr
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", len(ihdr)) + chunk + struct.pack(">I", zlib.crc32(chunk))


class FakeFaceEngine:
    """`FaceEngine` arayüzünü uygulayan sahte motor; gerçek model kullanmaz.

    Görüntünün (0, 0) pikselindeki kırmızı kanal değeri (token) ile önceden tanımlanmış yüz listesi döner.
    `gate` verilirse `analyze` bu olay set edilene kadar bekler (meşgul senaryoları için).
    """

    model_name = "fake_sface"

    def __init__(self):
        self._scripts: dict[int, list] = {}
        self.gate = None
        self.calls = 0
        self.fallback: list = []  # token'ı okunamayan (ör. küçültülmüş) karelerde dönülecek yüzler

    def script(self, token: int, faces: list) -> None:
        self._scripts[token] = list(faces)

    def analyze(self, image: np.ndarray) -> list:
        self.calls += 1
        if self.gate is not None:
            self.gate.wait(timeout=10)
        token = int(image[0, 0, 2])
        return list(self._scripts.get(token, self.fallback))
