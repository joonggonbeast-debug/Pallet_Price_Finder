# -*- coding: utf-8 -*-
"""
server.py — 로컬 웹앱 서버 (표준 라이브러리만 사용 → pip 설치 불필요).

실행:
    python server.py                # 브라우저 자동 오픈, mock 백엔드
    python server.py --port 8001

API:
    GET  /api/config        설정(품목 탭 + 국가별 사이트) 조회
    POST /api/run           파이프라인 실행
    POST /api/sites         사이트 추가/삭제  {action:add|delete, country, site, tmpl?}
    POST /api/items         품목 탭 추가/삭제 {action:add|delete, ...}
"""
from __future__ import annotations
import os
import json
import argparse
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from pipeline import run_and_trace
import config_store

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body, ctype="text/html; charset=utf-8"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False),
                   "application/json; charset=utf-8")

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8") if length else "{}"
        return json.loads(raw)

    # ---- GET ----
    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            try:
                with open(os.path.join(WEB_DIR, "index.html"), encoding="utf-8") as f:
                    self._send(200, f.read())
            except FileNotFoundError:
                self._send(500, "web/index.html 파일을 찾을 수 없습니다.")
        elif path == "/api/config":
            self._json(config_store.load_config())
        else:
            self._send(404, "Not Found")

    # ---- POST ----
    def do_POST(self):
        path = urlparse(self.path).path
        try:
            if path == "/api/run":
                self._json(self._handle_run(self._body()))
            elif path == "/api/sites":
                self._json(self._handle_sites(self._body()))
            elif path == "/api/items":
                self._json(self._handle_items(self._body()))
            else:
                self._send(404, "Not Found")
        except Exception as e:
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"}, 200)

    def _handle_run(self, payload: dict) -> dict:
        backend = payload.pop("backend", "mock")
        api_key = payload.pop("api_key", None)
        model = payload.pop("model", None)
        # 품목 id → keyword 보강 (config 기준)
        cfg = config_store.load_config()
        item_id = payload.get("item", "pallet")
        item = next((it for it in cfg["items"] if it["id"] == item_id), None)
        if item and not payload.get("keyword"):
            payload["keyword"] = item["keyword"]
        # 국가별 등록 사이트 전달 (없으면 None → 기본 사이트 사용)
        sites = cfg["sites"].get(str(payload.get("country", "")).strip().title())
        return run_and_trace(payload, backend, api_key=api_key, model=model, sites=sites)

    def _handle_sites(self, payload: dict) -> dict:
        action = payload.get("action")
        if action == "add":
            cfg = config_store.add_site(payload.get("country"), payload.get("site"),
                                        payload.get("tmpl", ""))
        elif action == "delete":
            cfg = config_store.delete_site(payload.get("country"), payload.get("site"))
        else:
            raise ValueError("action 은 add 또는 delete")
        return {"ok": True, "config": cfg}

    def _handle_items(self, payload: dict) -> dict:
        action = payload.get("action")
        if action == "add":
            cfg = config_store.add_item(payload.get("item", {}))
        elif action == "delete":
            cfg = config_store.delete_item(payload.get("id"))
        else:
            raise ValueError("action 은 add 또는 delete")
        return {"ok": True, "config": cfg}

    def log_message(self, *args):
        pass


def find_port(start: int) -> int:
    import socket
    for p in range(start, start + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    return start


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-open", action="store_true")
    args = ap.parse_args()

    port = find_port(args.port)
    url = f"http://127.0.0.1:{port}/"
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)

    print("=" * 60)
    print(f"  품목 현지가격 탐색 웹앱 실행 중 →  {url}")
    print(f"  (Ctrl+클릭으로 열기 / 종료: Ctrl+C)")
    print("=" * 60)

    if not args.no_open:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n종료합니다.")
        server.shutdown()


if __name__ == "__main__":
    main()
