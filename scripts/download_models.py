"""YuNet ve SFace model dosyalarını OpenCV Zoo'dan indirir ve SHA256 ile doğrular.

Kullanım (proje kökünden):
    python scripts/download_models.py [--dest models]

SHA256 değerleri opencv_zoo deposundaki Git LFS işaretçilerinden (`oid sha256:`) alınmıştır;
indirilen dosya bu değerle eşleşmezse silinir ve betik hata koduyla çıkar.
Lisanslar: YuNet — MIT (Copyright (c) 2020 Shiqi Yu); SFace — Apache-2.0.
"""

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

BASE_URL = "https://github.com/opencv/opencv_zoo/raw/main/models"

# dosya adı -> (URL, sha256, bayt)
MODELS: dict[str, tuple[str, str, int]] = {
    "face_detection_yunet_2023mar.onnx": (
        f"{BASE_URL}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
        232_589,
    ),
    "face_recognition_sface_2021dec.onnx": (
        f"{BASE_URL}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
        38_696_353,
    ),
}


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, target: Path, expected_size: int) -> None:
    partial = target.with_suffix(target.suffix + ".part")
    with urllib.request.urlopen(url, timeout=60) as response, partial.open("wb") as out:  # noqa: S310 (sabit https URL)
        written = 0
        while chunk := response.read(1 << 20):
            written += len(chunk)
            if written > expected_size:
                raise ValueError("beklenenden büyük dosya")
            out.write(chunk)
    partial.replace(target)


def main() -> int:
    # Windows konsolunda Türkçe karakterler için
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dest", default="models", help="hedef klasör (varsayılan: models)")
    args = parser.parse_args()

    dest = Path(args.dest)
    dest.mkdir(parents=True, exist_ok=True)
    failed = False
    for name, (url, expected_hash, size) in MODELS.items():
        target = dest / name
        if target.exists() and sha256_of(target) == expected_hash:
            print(f"{name}: zaten var, doğrulandı")
            continue
        print(f"{name}: indiriliyor ({size:,} bayt)...")
        try:
            download(url, target, size)
        except Exception as error:  # ağ veya boyut hatası
            print(f"{name}: indirme başarısız: {error}", file=sys.stderr)
            target.with_suffix(target.suffix + ".part").unlink(missing_ok=True)
            failed = True
            continue
        if sha256_of(target) != expected_hash:
            target.unlink()
            print(f"{name}: SHA256 eşleşmedi, dosya silindi", file=sys.stderr)
            failed = True
            continue
        print(f"{name}: doğrulandı")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
