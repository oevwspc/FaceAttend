import cv2
import numpy as np
import pytest

from app.core.config import get_settings
from app.face import image as image_module
from app.face.image import InvalidImage, decode_frame, read_dimensions
from tests.face_fakes import make_frame, png_header_only

pytestmark = pytest.mark.security


def _code(data: bytes) -> str:
    with pytest.raises(InvalidImage) as error:
        decode_frame(data)
    assert error.value.message  # Türkçe açıklama
    return error.value.code


def test_decodes_png_and_jpeg():
    for fmt in ("png", "jpg"):
        frame = decode_frame(make_frame(1, fmt=fmt))
        assert frame.shape == (240, 320, 3) and frame.dtype == np.uint8


def test_rejects_unknown_format():
    assert _code(b"GIF89a" + b"\x00" * 100) == "unsupported_format"


def test_rejects_empty_payload():
    assert _code(b"") == "unsupported_format"


def test_rejects_garbage_with_png_signature():
    assert _code(b"\x89PNG\r\n\x1a\n" + b"\x01" * 500) == "decode_failed"


def test_rejects_garbage_with_jpeg_signature():
    assert _code(b"\xff\xd8\xff" + b"\x00" * 500) == "decode_failed"


def test_rejects_oversized_bytes():
    limit = get_settings().face_max_frame_bytes
    assert _code(b"\xff\xd8\xff" + b"\x00" * limit) == "too_large"


def test_rejects_header_declaring_huge_dimensions(monkeypatch):
    def must_not_decode(*args, **kwargs):
        raise AssertionError("cv2.imdecode çağrılmamalıydı")

    monkeypatch.setattr(image_module.cv2, "imdecode", must_not_decode)
    data = png_header_only(30000, 30000)
    assert len(data) < 100
    assert _code(data) == "too_large"


def test_rejects_jpeg_header_declaring_huge_dimensions(monkeypatch):
    monkeypatch.setattr(image_module.cv2, "imdecode", lambda *a, **k: pytest.fail("imdecode çağrıldı"))
    # Geçerli bir JPEG'in SOF boyutlarını 30000x30000 olarak değiştir.
    data = bytearray(make_frame(1, fmt="jpg"))
    sof = data.find(b"\xff\xc0")
    data[sof + 5 : sof + 9] = (30000).to_bytes(2, "big") * 2
    assert _code(bytes(data)) == "too_large"


def test_jpeg_with_junk_before_marker_is_not_decoded(monkeypatch):
    """İnceleme bulgusu C2: segmentler arasına çöp bayt konunca başlık okunamıyordu ve görüntü tam çözülüyordu.
    libjpeg bu baytları atlayıp 8000x8000 görüntüyü belleğe açabilir; başlığı okunamayan dosya hiç çözülmemeli."""
    monkeypatch.setattr(image_module.cv2, "imdecode", lambda *a, **k: pytest.fail("imdecode çağrıldı"))
    data = bytearray(make_frame(1, fmt="jpg", flat=True))
    sof = data.find(b"\xff\xc0")
    data[sof + 5 : sof + 9] = (8000).to_bytes(2, "big") * 2
    app0_end = 2 + 2 + int.from_bytes(data[4:6], "big")  # SOI + APP0 işareti + APP0 uzunluğu
    junk = bytes(data[:app0_end]) + b"\x00\x00" + bytes(data[app0_end:])
    assert read_dimensions(junk) is None
    assert _code(junk) == "decode_failed"


def test_opencv_pixel_limit_configured():
    import os

    assert int(os.environ["OPENCV_IO_MAX_IMAGE_PIXELS"]) <= 1920 * 1080


def test_opencv_limit_error_becomes_decode_failed(monkeypatch):
    def raise_cv2_error(*args, **kwargs):
        raise cv2.error("pixels <= CV_IO_MAX_IMAGE_PIXELS")

    monkeypatch.setattr(image_module.cv2, "imdecode", raise_cv2_error)
    assert _code(make_frame(1)) == "decode_failed"


def test_rejects_too_small():
    assert _code(make_frame(1, size=(100, 80))) == "too_small"


def test_rejects_too_wide():
    assert _code(make_frame(1, size=(2000, 600))) == "too_large"


def test_portrait_1080x1920_allowed_and_downscaled():
    frame = decode_frame(make_frame(1, size=(1080, 1920), fmt="jpg", flat=True))
    assert max(frame.shape[:2]) == 1280


def test_small_frame_not_upscaled():
    assert decode_frame(make_frame(1, size=(640, 480))).shape == (480, 640, 3)


def test_read_dimensions_png_and_progressive_jpeg():
    assert read_dimensions(make_frame(1, size=(321, 241))) == (321, 241)
    img = np.zeros((200, 300, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_PROGRESSIVE, 1])
    assert read_dimensions(buf.tobytes()) == (300, 200)


def test_read_dimensions_unknown_returns_none():
    assert read_dimensions(b"\xff\xd8\xff\xe0" + b"\x00" * 10) is None
