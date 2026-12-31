"""One read-only LAN share, separate from the localhost-only sender dashboard."""
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
from pathlib import Path
import re
import secrets
import shutil
import socket
import tempfile
import threading
import time
from urllib.parse import quote

from transfer import Cancelled, UserError, file_entry

PRIVATE = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def addresses():
    try:
        ips = socket.gethostbyname_ex(socket.gethostname())[2]
        return list(dict.fromkeys(ip for ip in ips if any(ipaddress.ip_address(ip) in net for net in PRIVATE)))
    except OSError:
        return []


def byte_range(value, size):
    match = re.fullmatch(r"bytes=(\d{0,20})-(\d{0,20})", value.strip())
    if not match or not any(match.groups()):
        raise ValueError()
    a, b = match.groups()
    first = int(a) if a else max(0, size - int(b))
    last = min(size - 1, int(b)) if a and b else size - 1
    if first > last:
        raise ValueError()
    return first, last


class QuietServer(ThreadingHTTPServer):
    allow_reuse_address = False
    request_queue_size = 16

    def handle_error(self, request, client_address):
        # Don't log private URLs or local filenames.
        pass


class QuietHandler(BaseHTTPRequestHandler):
    server_version = "DropLipi"
    sys_version = ""
    timeout = 25

    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy",
                         getattr(self, 'page_policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; "
                         "base-uri 'none'; form-action 'none'; img-src 'self' data:") + "; frame-ancestors 'none'")
        super().end_headers()

    def respond(self, code, payload=b"", kind="text/plain"):
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)


class Download(QuietHandler):
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        share = self.server.share
        if (self.headers.get("Host") != share.host or share.stopped.is_set()
                or self.path not in (share.path, share.path + "/download")):
            return self.respond(404)
        item = share.item
        if self.path == share.path:
            doc = (Path(__file__).resolve().parent / "web" / "receive.html").read_text("utf-8")
            doc = doc.replace("{url}", share.path + "/download").replace("{bytes}", f"{item.size:,}")
            return self.respond(200, doc.replace("{name}", html.escape(item.name)).encode(), "text/html")
        if not share.slots.acquire(blocking=False):
            return self.respond(503, b"Busy. Try again shortly.")
        try:
            try:
                item.check(item.path.lstat())
            except (UserError, OSError):
                return self.respond(410, b"File changed. Ask for a new link.")
            start, end, status = 0, item.size - 1, 200
            if "Range" in self.headers and self.headers.get("If-Range", share.etag) == share.etag:
                try:
                    start, end = byte_range(self.headers["Range"], item.size)
                    status = 206
                except ValueError:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{item.size}")
                    self.send_header("Content-Length", "0")
                    return self.end_headers()
            self.send_response(status)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("ETag", share.etag)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(item.name, safe=""))
            self.send_header("Content-Length", str(end - start + 1))
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{item.size}")
            self.end_headers()
            if self.command != "HEAD":
                item.send(self.wfile.write, share.check, start, end - start + 1)
        except (OSError, Cancelled, UserError):
            self.close_connection = True
        finally:
            share.slots.release()
            if share.stopped.is_set():
                share.cleanup()


class Share:
    def __init__(self, selection, ip, check, progress):
        self.stopped = threading.Event()
        self.slots = threading.BoundedSemaphore(6)
        self.tmp = None
        self.server = None
        self.path = "/s/" + secrets.token_urlsafe(24)
        self.etag = '"' + secrets.token_hex(16) + '"'
        try:
            if selection.packed:
                self.tmp = tempfile.TemporaryDirectory(prefix="DropLipi-", ignore_cleanup_errors=True)
                if shutil.disk_usage(self.tmp.name).free < selection.size + 16 * 1024**2:
                    raise UserError("Not enough temporary disk space for a Wi-Fi ZIP. Send a single file or use Online.")
                path = Path(self.tmp.name) / "bundle.zip"
                with path.open("wb") as fp:
                    def write(buf):
                        fp.write(buf)
                        progress(fp.tell())
                    selection.transfer(write, check)
                self.item = file_entry(path, selection.name)
            else:
                self.item = selection.files[0]
                self.item.check(self.item.path.lstat())
            check()
            self.server = QuietServer((ip, 0), Download)
            self.server.share = self
            self.host = f"{ip}:{self.server.server_port}"
            self.link = "http://" + self.host + self.path
            threading.Thread(target=self.server.serve_forever, args=(0.15,), daemon=True).start()
        except Exception:
            self.cleanup()
            raise

    def check(self):
        if self.stopped.is_set():
            raise Cancelled()

    def cleanup(self):
        if self.tmp:
            try:
                self.tmp.cleanup()
            except OSError:
                pass

    def close(self):
        self.stopped.set()
        if self.server:
            self.server.shutdown()
            self.server.server_close()
        self.cleanup()
