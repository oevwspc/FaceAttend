# Üçüncü taraf bileşenler

FaceAttend'in kendi kaynak kodu [MIT Lisansı](LICENSE) ile lisanslanmıştır. Aşağıdaki bileşenler bu projenin
parçası değildir ve **kendi lisanslarına tabidir**. Projenin MIT lisansı bu lisansların yerini almaz ve onları
değiştirmez.

## Yüz tanıma modelleri

Model dosyaları bu depoda **bulunmaz**. `scripts/download_models.py` dosyaları resmi kaynaktan indirir ve SHA256 ile
doğrular. Kaynak: [opencv/opencv_zoo](https://github.com/opencv/opencv_zoo), `main` dalı.

| Model | Dosya | Lisans | Telif |
|---|---|---|---|
| YuNet (yüz algılama) | `models/face_detection_yunet/face_detection_yunet_2023mar.onnx` | MIT | Copyright (c) 2020 Shiqi Yu |
| SFace (yüz tanıma) | `models/face_recognition_sface/face_recognition_sface_2021dec.onnx` | Apache-2.0 | SFace katkısı: Yaoyao Zhong (opencv_zoo) |

- Lisanslar OpenCV Zoo'daki ilgili klasörlerin `LICENSE` dosyalarından alınmıştır. MIT ve Apache-2.0 dağıtıma ve
  ticari kullanıma izin verir.
- Model dosyaları bu projeyle birlikte dağıtılırsa (örneğin bir Docker imajına konursa) ilgili `LICENSE` metinleri
  ve telif bildirimleri de eklenmelidir. Varsayılan kurulumda modeller imaja konmaz.
- Eğitim verisi ve model ağırlıklarına ilişkin ek koşullar için kaynak depoya bakın:
  [ShiqiYu/libfacedetection.train](https://github.com/ShiqiYu/libfacedetection.train) ve
  [zhongyy/SFace](https://github.com/zhongyy/SFace).

## Python bağımlılıkları (`requirements.txt`)

| Paket | Lisans |
|---|---|
| fastapi | MIT |
| uvicorn | BSD-3-Clause |
| sqlalchemy | MIT |
| psycopg | LGPL-3.0 (değiştirilmeden kütüphane olarak kullanılır) |
| alembic | MIT |
| pydantic-settings | MIT |
| email-validator | Unlicense |
| pyjwt | MIT |
| argon2-cffi | MIT |
| python-multipart | Apache-2.0 |
| tzdata | Apache-2.0 |
| opencv-python-headless | Apache-2.0. Tekerlek (wheel), kendi lisansları olan üçüncü taraf kütüphaneler içerir; bkz. paketin `LICENSE-3RD-PARTY.txt` dosyası. |
| numpy | BSD-3-Clause (ve paketlenmiş bileşenler için 0BSD, MIT, Zlib vb.) |
| cryptography | Apache-2.0 veya BSD-3-Clause |

Geliştirme bağımlılıkları (`requirements-dev.txt`): pytest (MIT), httpx (BSD-3-Clause).

Lisans bilgileri, kurulu paketlerin üst verisinden (`importlib.metadata`) 2026-12-02 tarihinde okunmuştur.
Sürüm güncellemelerinde yeniden kontrol edin.
