"""A local server that speaks the LibreSpeed back-end protocol (``empty.php``, ``garbage.php``) and Cloudflare's (``__down``, ``__up``)."""

from __future__ import annotations

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from sardiping.services.download import CHUNK


class Config:
    def __init__(self) -> None:
        self.status, self.delay, self.cap_mib, self.hits = 200, 0.0, 20, []


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args) -> None:
        pass

    def _reply(self, code: int) -> None:
        self.send_response(code)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        cfg: Config = self.server.cfg  # type: ignore[attr-defined]
        cfg.hits.append(self.path)
        if cfg.delay:
            time.sleep(cfg.delay)
        if cfg.status != 200:
            return self._reply(cfg.status)
        path, _, query = self.path.partition("?")
        if path.endswith("empty.php"):
            return self._reply(200)
        if path.endswith("__down") and int(parse_qs(query)["bytes"][0]) == 0:
            return self._reply(200)
        if path.endswith(("garbage.php", "__down")):
            q = parse_qs(query)
            mib = min(int(q["ckSize"][0]) if "ckSize" in q else int(q["bytes"][0]) // (1 << 20) + 1, cfg.cap_mib)
            self.send_response(200)
            self.send_header("Content-Length", str(mib << 20))
            self.end_headers()
            try:
                for _ in range(mib * 16):
                    self.wfile.write(b"\0" * CHUNK)
            except OSError:
                self.close_connection = True
            return None
        return self._reply(404)

    def do_POST(self) -> None:
        self.server.cfg.hits.append(self.path)  # type: ignore[attr-defined]
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            while size := int(self.rfile.readline().split(b";")[0].strip() or b"0", 16):
                self.rfile.read(size)
                self.rfile.readline()
            self.rfile.readline()
        else:
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self._reply(200)


def start_server() -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    httpd.cfg = Config()  # type: ignore[attr-defined]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    httpd.url = f"http://127.0.0.1:{httpd.server_address[1]}/backend/"  # type: ignore[attr-defined]
    return httpd
