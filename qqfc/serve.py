"""Loopback-only viewer and single-player replay import API."""

import json
import re
import struct
import threading
import zipfile
import zlib
from argparse import ArgumentParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from shutil import copyfileobj

from qqfc.dataset import inventory
from qqfc.imports import history, import_replay
from qqfc.qr import LIMIT

RESOURCE = re.compile(r"/api/runs/([a-f0-9]{64})/(trajectory\.json|race_frames\.csv|analysis\.zip)")


class Viewer(BaseHTTPRequestHandler):
    timeout = 40

    def trusted(self, write=False):
        port = self.server.server_port
        host = self.headers.get("Host")
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False
        origin = self.headers.get("Origin")
        return (not write and not origin) or origin == "http://" + host

    def headers_for(self, code, mime, size, attachment=None):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(size))
        if attachment:
            self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
        self.end_headers()

    def respond(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
        self.headers_for(code, "application/json; charset=utf-8", len(body))
        self.wfile.write(body)

    def do_GET(self):
        if not self.trusted():
            return self.send_error(403)
        root = self.server.root
        attachment = None
        if self.path in ("/", "/index.html"):
            path = root / "index.html"
            mime = "text/html; charset=utf-8"
        elif self.path == "/api/runs":
            return self.respond(history(root))
        elif self.path == "/api/dataset":
            with self.server.import_lock:
                return self.respond(inventory(root))
        elif match := RESOURCE.fullmatch(self.path):
            key, name = match.groups()
            path = root / "uploads" / key / name
            mime = {
                ".json": "application/json",
                ".csv": "text/csv; charset=utf-8",
                ".zip": "application/zip",
            }[path.suffix]
            if path.suffix != ".json":
                attachment = f"qqfc-{key[:10]}-{name}"
        else:
            return self.send_error(404)
        try:
            page = path.open("rb")
        except FileNotFoundError:
            return self.send_error(404)
        with page:
            self.headers_for(200, mime, page.seek(0, 2), attachment)
            page.seek(0)
            copyfileobj(page, self.wfile)

    def do_POST(self):
        if not self.trusted(write=True) or self.headers.get("X-QQFC-Import") != "1":
            return self.respond({"error": "请从本机预览页上传"}, 403)
        if self.path not in ("/api/import/rep", "/api/import/poster"):
            return self.send_error(404)
        length = self.headers.get("Content-Length", "")
        if (
            self.headers.get("Transfer-Encoding")
            or not re.fullmatch(r"[0-9]{1,10}", length)
            or not 0 < int(length) <= LIMIT
        ):
            return self.respond({"error": "文件不能为空或超过 32 MiB"}, 413)
        if not self.server.import_lock.acquire(blocking=False):
            return self.respond({"error": "另一份影子正在解析，请稍后再试"}, 409)
        try:
            data = self.rfile.read(int(length))
            if len(data) != int(length):
                raise ValueError("文件传输不完整")
            key, reused = import_replay(
                self.server.root, data, poster=self.path.endswith("/poster")
            )
            entry = json.loads(
                (self.server.root / "uploads" / key / "entry.json").read_text(encoding="utf8")
            )
        except ImportError:
            return self.respond(
                {"error": "未安装二维码识别依赖，请安装项目的 qr 可选依赖或直接上传 REP"}, 503
            )
        except TimeoutError:
            return self.respond({"error": "读取超时，请重试或使用本地 REP"}, 504)
        except ValueError as exc:
            reason = str(exc)
            if not any("\u4e00" <= c <= "\u9fff" for c in reason):
                reason = "影子数据异常，请检查文件及录制版本"
            return self.respond({"error": reason[:160]}, 422)
        except (
            struct.error,
            zipfile.BadZipFile,
            zlib.error,
            IndexError,
            KeyError,
            RuntimeError,
            EOFError,
            OverflowError,
        ):
            return self.respond({"error": "录像包损坏或协议不受支持"}, 422)
        except OSError:
            return self.respond({"error": "读取分享文件或保存本地结果失败"}, 500)
        finally:
            self.server.import_lock.release()
        self.respond({"entry": entry, "reused": reused}, 200 if reused else 201)


def create_server(root, port):
    server = ThreadingHTTPServer(("127.0.0.1", port), Viewer)
    server.root = Path(root).resolve()
    server.import_lock = threading.Lock()
    return server


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--port", type=int, default=8741)
    p.add_argument("--exports", type=Path, default=Path("exports"))
    args = p.parse_args()
    with create_server(args.exports, args.port) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
