"""SFace eşiklerini rıza vermiş katılımcıların fotoğraflarıyla değerlendirir (FAR / FRR).

Klasör yapısı (depoya KONMAZ, yalnızca yerelde):
    <faces-dir>/<kişi>/<foto>.jpg|png
Her kişinin ilk `--enroll-count` fotoğrafı kayıt örneği, kalanları sorgu olarak kullanılır.

- Gerçek eşleşme (genuine): sorgu ↔ aynı kişinin kaydı. Eşiğin altında kalırsa yanlış ret (FRR).
- Sahte eşleşme (impostor): sorgu ↔ başka kişinin kaydı. Eşiğin üstünde kalırsa yanlış kabul (FAR).
Puan = kişinin kayıt örneklerine en yüksek kosinüs benzerliği (uygulamadaki eşleştirmeyle aynı).
FAR burada 1:1'dir (bir sorgu ↔ bir kişi). Canlı tanıma en iyi eşleşmeyi derse kayıtlı N öğrenci arasından
seçtiği için gerçek yanlış kabul riski N ile artar; `FAR@N` sütunu bunun kaba tahminidir (--gallery-size).
Fotoğraflar canlı tanımadaki gibi 1280 piksele küçültülmez; yüksek çözünürlüklü kamera kareleri biraz farklı
sonuç verebilir.
Görüntüler kopyalanmaz, saklanmaz; çıktı yalnızca sayılardır. Puanlar olasılık değildir.

Kullanım:
    python scripts/evaluate_thresholds.py --faces-dir D:/rizali-fotograflar --enroll-count 3
"""

import argparse
import sys
from pathlib import Path


def compute_rates(
    genuine: list[float], impostor: list[float], thresholds: list[float]
) -> list[tuple[float, float, float]]:
    """Her eşik için (eşik, FAR, FRR). Eşik değerine eşit puan kabul sayılır (uygulamadaki >= kuralı)."""
    rows = []
    for threshold in thresholds:
        far = sum(score >= threshold for score in impostor) / len(impostor) if impostor else 0.0
        frr = sum(score < threshold for score in genuine) / len(genuine) if genuine else 0.0
        rows.append((threshold, far, frr))
    return rows


def gallery_far(far: float, gallery_size: int) -> float:
    """1:1 FAR'dan, N öğrencilik bir galeride yanlış kabul olasılığının kaba tahmini: 1 - (1 - FAR)^N.

    Canlı tanıma bir yüzü derse kayıtlı tüm öğrencilerle karşılaştırıp en iyisini seçer; kayıtlı olmayan
    biri için en az bir öğrencinin eşiği geçme olasılığı öğrenci sayısıyla artar. Karşılaştırmaların bağımsız
    olduğu varsayılır (gerçekte benzer görünen kişiler bu tahmini aşabilir).
    """
    if gallery_size <= 0:
        return 0.0
    return 1.0 - (1.0 - far) ** gallery_size


def _collect(faces_dir: Path) -> dict[str, list[Path]]:
    people = {}
    for person in sorted(p for p in faces_dir.iterdir() if p.is_dir()):
        images = sorted(p for p in person.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
        if images:
            people[person.name] = images
    return people


def _embed(engine, path: Path):
    import cv2

    image = cv2.imread(str(path))
    if image is None:
        return None
    faces = engine.analyze(image)
    del image
    if len(faces) != 1:
        return None
    return faces[0].embedding


def main() -> int:
    # Windows konsolunda Türkçe karakterler için
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--faces-dir", required=True, type=Path, help="kişi klasörlerini içeren yerel klasör")
    parser.add_argument("--enroll-count", type=int, default=3, help="kişi başına kayıt örneği sayısı (varsayılan 3)")
    parser.add_argument("--models-dir", type=Path, default=Path("models"))
    parser.add_argument("--min", type=float, default=0.20)
    parser.add_argument("--max", type=float, default=0.80)
    parser.add_argument("--step", type=float, default=0.01)
    parser.add_argument("--gallery-size", type=int, default=40,
                        help="derste tanınabilecek öğrenci sayısı; FAR@N tahmini için (varsayılan 40)")
    args = parser.parse_args()

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import numpy as np

    from app.face.engine import OpenCVFaceEngine

    engine = OpenCVFaceEngine(args.models_dir, pool_size=1)
    people = _collect(args.faces_dir)
    enrolled: dict[str, np.ndarray] = {}
    queries: dict[str, list] = {}
    skipped = 0
    for name, images in people.items():
        vectors = [_embed(engine, p) for p in images]
        usable = [v for v in vectors if v is not None]
        skipped += len(vectors) - len(usable)
        if len(usable) <= args.enroll_count:
            print(f"uyarı: {name} için yeterli kullanılabilir fotoğraf yok, atlandı", file=sys.stderr)
            continue
        enrolled[name] = np.vstack(usable[: args.enroll_count])
        queries[name] = usable[args.enroll_count :]
    if len(enrolled) < 2:
        print("hata: en az 2 kişi gerekli (sahte eşleşme ölçmek için)", file=sys.stderr)
        return 1

    genuine, impostor = [], []
    for name, query_vectors in queries.items():
        for vector in query_vectors:
            for other, matrix in enrolled.items():
                score = float(np.max(matrix @ vector))
                (genuine if other == name else impostor).append(score)

    steps = int(round((args.max - args.min) / args.step)) + 1
    thresholds = [round(args.min + i * args.step, 4) for i in range(steps)]
    rows = compute_rates(genuine, impostor, thresholds)

    print(f"kişi: {len(enrolled)}  gerçek eşleşme: {len(genuine)}  sahte eşleşme: {len(impostor)}  "
          f"atlanan foto (0 veya >1 yüz): {skipped}")
    n = args.gallery_size
    print(f"{'eşik':>6} {'FAR':>8} {'FRR':>8} {f'FAR@{n}':>10}")
    for threshold, far, frr in rows:
        print(f"{threshold:>6.2f} {far:>8.4f} {frr:>8.4f} {gallery_far(far, n):>10.4f}")
    print(f"FAR@{n}: tanınmayan bir kişinin {n} öğrencilik bir derste en az bir öğrenciyle eşleşme olasılığının "
          "kaba tahmini (karşılaştırmalar bağımsız varsayılır).")
    eer = min(rows, key=lambda r: abs(r[1] - r[2]))
    print(f"yaklaşık EER: eşik {eer[0]:.2f} (FAR {eer[1]:.4f}, FRR {eer[2]:.4f})")
    strict = [r for r in rows if r[1] <= 0.001]
    if strict:
        print(f"FAR <= %0.1 sağlayan en düşük eşik: {strict[0][0]:.2f} (FRR {strict[0][2]:.4f})")
    else:
        print("bu aralıkta FAR <= %0.1 sağlayan eşik yok")
    print("Not: küçük örneklemlerde oranlar güvenilir değildir; daha çok katılımcı ve fotoğraf kullanın.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
