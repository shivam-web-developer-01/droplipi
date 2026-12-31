"""DropLipi local desktop app. Start with python -B app.py."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import secrets
import sys
import threading
import time
from urllib.parse import urlsplit
import webbrowser

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "vendor"))
import qrcode

import transfer
from transfer import Cancelled, UserError
import lan
import direct

DEFAULT_PORT = 47851


def qr(link):
    code = qrcode.QRCode(border=4, error_correction=qrcode.constants.ERROR_CORRECT_M)
    code.add_data(link)
    code.make(fit=True)
    return code.get_matrix()


def native_files(kind):
    from winpicker import pick
    return pick(kind)


class Desk:
    def __init__(self):
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.selection = None
        self.summary = None
        self.share = None
        self.ips = lan.addresses()
        self.phase = "idle"
        self.mode = "online"
        self.sent = 0
        self.started = 0
        self.message = ""
        self.result = None

    def set_files(self, files):
        selected = transfer.select(files)
        with self.lock:
            self.selection, self.summary = selected, selected.summary()
            self.summary["selectionId"] = secrets.token_urlsafe(18)
            self.phase, self.message, self.sent = "selected", "", 0

    def state(self):
        with self.lock:
            elapsed = time.monotonic() - self.started if self.started else 0
            return dict(phase=self.phase, mode=self.mode, sent=self.sent, ips=self.ips,
                        file=self.summary, result=self.result, message=self.message,
                        speed=int(self.sent / max(elapsed, 0.1)))

    def check(self):
        if self.stop.is_set():
            raise Cancelled()

    def progress(self, sent):
        self.sent = sent

    def finalize(self):
        with self.lock:
            self.check()
            self.phase = "confirming"

    def ready(self, link, message="", share=None):
        matrix = qr(link)
        with self.lock:
            self.share, self.phase, self.message = share, "ready", message
            self.result = dict(link=link, qr=matrix)

    def fail(self, message):
        with self.lock:
            self.phase = "selected" if self.selection else "idle"
            self.sent, self.started, self.message = 0, 0, message

    def work(self, ip):
        share = None
        try:
            if self.mode == "online":
                url, warn = transfer.upload(self.selection, self.check, self.progress, self.finalize)
                self.ready(url, warn)
            else:
                share = lan.Share(self.selection, ip, self.check, self.progress)
                with self.lock:
                    self.check()
                    self.ready(share.link, share=share)
                    share = None
        except Cancelled:
            self.fail("Transfer cancelled. You can start again.")
        except UserError as exc:
            self.fail(str(exc))
        except Exception:
            if self.mode == "online":
                self.fail("Gofile did not confirm the upload. Check the file and network. A retry starts from the beginning.")
            else:
                self.fail("Cannot start sharing. Check your file, disk space and Wi-Fi connection.")
        finally:
            if share is not None:
                share.close()

    def choose(self, kind):
        try:
            files = native_files(kind)
            if files:
                self.set_files(files)
            else:
                self.fail("")
        except UserError as exc:
            self.fail(str(exc))
        except Exception:
            self.fail("Could not open this selection. Check your file permissions and try again.")

    def clear(self):
        if self.share:
            self.share.close()
        self.selection = self.summary = self.result = self.share = None
        self.phase, self.message, self.sent, self.started = "idle", "", 0, 0
        self.mode = "online"

    def action(self, req):
        op = req.get("action")
        with self.lock:
            if op == "cancel" and self.phase == "sending":
                self.stop.set()
                self.phase = "cancelling"
            elif self.phase in ("sending", "confirming", "picking", "cancelling"):
                raise UserError("Please wait for the current operation.")
            elif op == "clear":
                self.clear()
            elif self.phase == "ready":
                raise UserError("Start a new share first.")
            elif op == "pick" and req.get("kind") in ("files", "folder"):
                self.phase, self.message = "picking", ""
                threading.Thread(target=self.choose, args=(req["kind"],), daemon=True).start()
            elif op == "refresh":
                self.ips = lan.addresses()
            elif op == "qr" and not self.selection:
                link = req.get("link")
                if not isinstance(link, str) or len(link.encode()) > 1200 or any(ord(c) < 33 or c == "\\" for c in link):
                    raise UserError("Please enter a shorter, valid HTTPS link.")
                parts = urlsplit(link)
                if parts.scheme != "https" or not parts.hostname or parts.username is not None:
                    raise UserError("Please enter an HTTPS link without embedded credentials.")
                self.mode = "link"
                self.ready(link)
            elif op == "share" and self.phase == "selected" and req.get("mode") in ("online", "wifi"):
                if req.get("selectionId") != self.summary["selectionId"]:
                    raise UserError("Your selection changed in another tab. Reload and review it again.")
                if req.get("consent") is not True:
                    raise UserError("Confirm the sharing notice first.")
                ip = req.get("ip")
                if req["mode"] == "wifi" and ip not in self.ips:
                    raise UserError("Connect to a private Wi-Fi network and refresh.")
                self.stop.clear()
                self.started, self.message, self.sent = time.monotonic(), "", 0
                self.mode, self.phase = req["mode"], "sending"
                threading.Thread(target=self.work, args=(ip,), daemon=True).start()
            else:
                raise UserError("Check your selection and try again.")
            return self.state()


class Dashboard(lan.QuietHandler):
    def valid_host(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def data(self, content, status=200):
        self.respond(status, json.dumps(content, ensure_ascii=True).encode(), "application/json")

    def do_GET(self):
        if not self.valid_host():
            return self.respond(403)
        if self.path == "/direct":
            content, self.page_policy = direct.build()
            return self.respond(200, content, "text/html")
        if self.path == "/api/state":
            return self.data(self.server.desk.state())
        pages = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
                 "/ui.js": ("ui.js", "text/javascript"), "/art.svg": ("art.svg", "image/svg+xml"),
                 "/icon.svg": ("icon.svg", "image/svg+xml")}
        if self.path not in pages:
            return self.respond(404)
        name, mime = pages[self.path]
        self.respond(200, (ROOT / "web" / name).read_bytes(), mime)

    def do_POST(self):
        if (self.path != "/api/action" or not self.valid_host()
                or self.headers.get("Origin") != "http://" + self.headers.get("Host", "")
                or self.headers.get("X-DropLipi") != "1"
                or self.headers.get_content_type() != "application/json"):
            return self.respond(403)
        try:
            size = int(self.headers.get("Content-Length", -1))
            if not 0 < size <= 8192:
                return self.respond(413)
            req = json.loads(self.rfile.read(size))
            if not isinstance(req, dict):
                return self.respond(400)
            self.data(self.server.desk.action(req))
        except UserError as exc:
            self.data(dict(error=str(exc)), 400)
        except (ValueError, TypeError, RecursionError):
            self.data(dict(error="Invalid request or link."), 400)


def server_for(desk, port=0):
    server = lan.QuietServer(("127.0.0.1", port), Dashboard)
    server.desk = desk
    return server


def main():
    parser = argparse.ArgumentParser(description="DropLipi file sharing")
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--select", nargs="+", metavar="FILE", help="Preselect only. Sharing still needs confirmation.")
    args = parser.parse_args()
    desk = Desk()
    if args.select:
        desk.set_files(args.select)
    if args.port is None:
        try:
            server = server_for(desk, DEFAULT_PORT)
        except OSError:
            server = server_for(desk)
    else:
        server = server_for(desk, args.port)
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"\n  DropLipi     {url}\n\n  Keep this window open while sharing.\n  Press Ctrl+C to stop.\n", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        desk.stop.set()
        server.server_close()
        if desk.share:
            desk.share.close()


if __name__ == "__main__":
    main()
