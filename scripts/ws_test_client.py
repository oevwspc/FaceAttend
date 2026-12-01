"""Canlı tanıma WebSocket ucu için komut satırı test istemcisi.

Giriş yapar, oturumun tanıma ucuna bağlanır, verilen görüntüleri sırayla (her cevaptan sonra bir sonraki)
gönderir ve sunucunun her cevabını tek satır JSON olarak yazar. Görüntüler yalnızca okunur, kopyalanmaz.

Örnek:
    python scripts/ws_test_client.py --session-id 3 --username hoca --images ./kareler
"""

import argparse
import asyncio
import getpass
import json
import sys
import time
from pathlib import Path

import httpx
import websockets


def _images(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            files.extend(sorted(p for p in path.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"}))
        else:
            files.append(path)
    return files


def _login(base_http: str, username: str, password: str) -> str:
    response = httpx.post(f"{base_http}/api/v1/auth/login", data={"username": username, "password": password})
    response.raise_for_status()
    return response.json()["access_token"]


async def run(args: argparse.Namespace, token: str, files: list[Path]) -> int:
    url = f"{args.base_url}/api/v1/attendance/sessions/{args.session_id}/recognize"
    interval = 1.0 / args.fps if args.fps > 0 else 0.0
    async with websockets.connect(url, max_size=None) as ws:
        await ws.send(json.dumps({"type": "auth", "token": token}))
        ready = json.loads(await ws.recv())
        print(json.dumps(ready, ensure_ascii=False))
        if ready.get("type") != "ready":
            return 1
        for path in files:
            started = time.monotonic()
            await ws.send(path.read_bytes())
            reply = json.loads(await ws.recv())
            print(json.dumps({"file": path.name, **reply}, ensure_ascii=False))
            if reply.get("type") in ("session_closed", "error") and reply.get("code") != "internal":
                return 1
            await asyncio.sleep(max(0.0, interval - (time.monotonic() - started)))
    return 0


def main() -> int:
    # Windows konsolunda Türkçe karakterler için
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="ws://localhost:8000", help="WebSocket kök adresi")
    parser.add_argument("--session-id", type=int, required=True)
    parser.add_argument("--username", required=True)
    parser.add_argument("--password", help="verilmezse sorulur")
    parser.add_argument("--images", nargs="+", required=True, help="görüntü dosyaları veya klasör(ler)")
    parser.add_argument("--fps", type=float, default=2.0, help="saniyedeki en fazla kare (varsayılan 2)")
    args = parser.parse_args()

    files = _images(args.images)
    if not files:
        parser.error("gönderilecek görüntü bulunamadı")
    password = args.password or getpass.getpass("Parola: ")
    base_http = args.base_url.replace("ws://", "http://").replace("wss://", "https://")
    token = _login(base_http, args.username, password)
    return asyncio.run(run(args, token, files))


if __name__ == "__main__":
    raise SystemExit(main())
