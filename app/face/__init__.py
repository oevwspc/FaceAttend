"""Yüz tanıma: görüntü işleme, model motoru, eşleştirme ve şifreleme."""

import os

# Derinlemesine savunma: OpenCV'nin çözebileceği en büyük görüntü (piksel). cv2 ilk kez içe aktarılmadan
# önce ayarlanmalıdır; app.face.image bu paketi içe aktarırken önce burası çalışır.
os.environ.setdefault("OPENCV_IO_MAX_IMAGE_PIXELS", str(1920 * 1080))
