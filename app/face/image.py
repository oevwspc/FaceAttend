"""Kareleri yalnızca bellekte çözme ve boyut sınırları.

Kareler hiçbir zaman diske, veritabanına veya loga yazılmaz. Sıkıştırma bombalarına karşı
boyutlar önce dosya başlığından okunur; sınırı aşan görüntü hiç çözülmez.
"""

import struct

import cv2
import numpy as np

from app.core.config import get_settings

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SIGNATURE = b"\xff\xd8\xff"

MAX_LONG_SIDE = 1920
MAX_SHORT_SIDE = 1080
MIN_LONG_SIDE = 160
MIN_SHORT_SIDE = 120
PROCESSING_LONG_SIDE = 1280

# Boyut bilgisi taşıyan JPEG SOF işaretleri (DHT=C4, JPG=C8, DAC=CC hariç).
_SOF_MARKERS = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
# Uzunluk alanı olmayan bağımsız işaretler.
_STANDALONE_MARKERS = {0x01, *range(0xD0, 0xD8)}


class InvalidImage(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code  # decode_failed | unsupported_format | too_large | too_small
        self.message = message


def _png_dimensions(data: bytes) -> tuple[int, int] | None:
    if len(data) < 24 or data[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def _jpeg_dimensions(data: bytes) -> tuple[int, int] | None:
    position = 2
    length = len(data)
    while position + 4 <= length:
        if data[position] != 0xFF:
            return None
        marker = data[position + 1]
        if marker == 0xFF:  # dolgu baytı
            position += 1
            continue
        if marker in _STANDALONE_MARKERS:
            position += 2
            continue
        if marker in (0xD9, 0xDA):  # EOI / SOS: boyut bulunamadan veri başladı
            return None
        segment_length = struct.unpack(">H", data[position + 2 : position + 4])[0]
        if segment_length < 2:
            return None
        if marker in _SOF_MARKERS:
            if position + 9 > length:
                return None
            height, width = struct.unpack(">HH", data[position + 5 : position + 9])
            return width, height
        position += 2 + segment_length
    return None


def read_dimensions(data: bytes) -> tuple[int, int] | None:
    """Dosya başlığından (genişlik, yükseklik) okur; okunamazsa None."""
    if data.startswith(PNG_SIGNATURE):
        return _png_dimensions(data)
    if data.startswith(JPEG_SIGNATURE):
        return _jpeg_dimensions(data)
    return None


def _check_dimensions(width: int, height: int) -> None:
    long_side, short_side = max(width, height), min(width, height)
    if long_side > MAX_LONG_SIDE or short_side > MAX_SHORT_SIDE:
        raise InvalidImage("too_large", f"Görüntü çok büyük (en fazla {MAX_LONG_SIDE}x{MAX_SHORT_SIDE}).")
    if long_side < MIN_LONG_SIDE or short_side < MIN_SHORT_SIDE:
        raise InvalidImage("too_small", f"Görüntü çok küçük (en az {MIN_LONG_SIDE}x{MIN_SHORT_SIDE}).")


def decode_frame(data: bytes) -> np.ndarray:
    """JPEG/PNG baytlarını BGR uint8 diziye çözer; sınırları uygular, büyük kareyi küçültür."""
    return decode_frame_with_size(data)[0]


def decode_frame_with_size(data: bytes) -> tuple[np.ndarray, tuple[int, int]]:
    """`decode_frame` gibi; ek olarak gönderilen karenin özgün (genişlik, yükseklik) değerini döner.

    İşlenen dizi küçültülmüş olabilir; koordinatları özgün kareye çevirmek için kullanılır.
    """
    max_bytes = get_settings().face_max_frame_bytes
    if len(data) > max_bytes:
        raise InvalidImage("too_large", f"Görüntü dosyası çok büyük (en fazla {max_bytes} bayt).")
    if not (data.startswith(PNG_SIGNATURE) or data.startswith(JPEG_SIGNATURE)):
        raise InvalidImage("unsupported_format", "Desteklenmeyen görüntü biçimi; yalnızca JPEG ve PNG kabul edilir.")

    dimensions = read_dimensions(data)
    if dimensions is None:
        # Boyutu başlıktan okunamayan dosya hiç çözülmez (sıkıştırma bombası koruması).
        raise InvalidImage("decode_failed", "Görüntü çözülemedi; dosya bozuk olabilir.")
    _check_dimensions(*dimensions)

    try:
        image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    except cv2.error:  # ör. OPENCV_IO_MAX_IMAGE_PIXELS sınırı
        raise InvalidImage("decode_failed", "Görüntü çözülemedi; dosya bozuk olabilir.") from None
    if image is None or image.ndim != 3 or image.shape[2] != 3:
        raise InvalidImage("decode_failed", "Görüntü çözülemedi; dosya bozuk olabilir.")
    height, width = image.shape[:2]
    _check_dimensions(width, height)

    long_side = max(width, height)
    if long_side > PROCESSING_LONG_SIDE:
        scale = PROCESSING_LONG_SIDE / long_side
        size = (max(1, round(width * scale)), max(1, round(height * scale)))
        image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
    return image, (width, height)
