"""Local selection, ZIP64 streaming, and the only external upload in DropLipi."""
from __future__ import annotations
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import stat
import time
import zipfile
from dataclasses import dataclass

BLOCK = 1024 * 1024
PAGE = re.compile(r"https://gofile\.io/d/[A-Za-z0-9_-]{1,128}")
PRIVATE = {".git", ".svn", ".aws", ".ssh", "id_rsa", "id_ed25519", "desktop.ini",
           "thumbs.db", ".ds_store", "gofile.guest", ".npmrc", ".netrc", "credentials.json"}


class UserError(Exception):
    pass


class Cancelled(Exception):
    pass


def _link(st):
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & 1024)


def _hidden(path, st):
    s = path.name.lower()
    return (s.startswith(".") or s in PRIVATE or s.endswith((".pem", ".key", ".p12", ".pfx"))
            or getattr(st, "st_file_attributes", 0) & 6)


def safe_name(name):
    if not name or name in {".", ".."} or re.search(r'[\x00-\x1f<>:"/\\|?*]', name):
        raise UserError("A name contains unsupported characters. Please rename it and try again.")
    return name


@dataclass(frozen=True)
class Entry:
    path: Path
    name: str
    size: int
    mtime: int
    inode: int

    def check(self, st):
        if (_link(st) or not stat.S_ISREG(st.st_mode)
                or (st.st_size, st.st_mtime_ns, st.st_ino) != (self.size, self.mtime, self.inode)):
            raise UserError("A file changed. Choose your files again.")

    def open(self):
        self.check(self.path.lstat())
        fp = self.path.open("rb")
        try:
            self.check(os.fstat(fp.fileno()))
        except Exception:
            fp.close()
            raise
        return fp

    def send(self, write, check, offset=0, length=None):
        left = self.size if length is None else length
        with self.open() as fp:
            fp.seek(offset)
            while left:
                check()
                buf = fp.read(min(BLOCK, left))
                if not buf:
                    raise UserError("A file changed. Choose your files again.")
                write(buf)
                left -= len(buf)
            self.check(os.fstat(fp.fileno()))


def file_entry(path, name):
    st = path.lstat()
    if _link(st) or not stat.S_ISREG(st.st_mode):
        raise UserError("Choose regular files only. Shortcuts and links are unsupported.")
    return Entry(path, name, st.st_size, st.st_mtime_ns, st.st_ino)


def select(paths):
    """Only called with paths from the native picker or a local CLI argument."""
    paths = [Path(p).absolute() for p in paths]
    if not paths:
        raise UserError("Choose a file or folder.")
    folder = len(paths) == 1 and paths[0].is_dir()
    items, skipped = [], 0

    def visit(path, prefix, nested):
        nonlocal skipped
        st = path.lstat()
        if _link(st) or _hidden(path, st) or not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode)):
            if not nested:
                raise UserError("Choose a regular file or folder. Hidden files, private keys and links are excluded.")
            skipped += 1
            return
        name = prefix + safe_name(path.name)
        if len(name.encode("utf8")) > 65535:
            raise UserError("A folder path is too long for a ZIP file.")
        if stat.S_ISDIR(st.st_mode):
            for child in sorted(path.iterdir(), key=lambda p: p.name.casefold()):
                visit(child, name + "/", True)
        else:
            items.append(file_entry(path, name))
    for path in paths:
        visit(path, "", False)
    if not items:
        raise UserError("No shareable files found in this folder.")
    if len({e.name.casefold() for e in items}) != len(items):
        raise UserError("Two files have the same name. Rename one or choose their parent folder.")
    packed = folder or len(paths) > 1
    name = paths[0].name + ".zip" if folder else ("DropLipi-files.zip" if packed else items[0].name)
    return Selection(name, items, packed, skipped)


def zip_length(items):
    """Exact length of the unseekable ZIP_STORED stream below. No data pre-read."""
    end, central = 0, 0
    limit = zipfile.ZIP64_LIMIT
    for entry in items:
        n = len(entry.name.encode("utf8"))
        # CPython uses a 5% safety margin for ZIP64 local headers.
        wide = entry.size * 1.05 > limit
        extra = (16 if entry.size > limit else 0) + (8 if end > limit else 0)
        central += 46 + n + (4 + extra if extra else 0)
        end += 30 + n + (20 if wide else 0) + entry.size + (24 if wide else 16)
    wide_end = (len(items) > zipfile.ZIP_FILECOUNT_LIMIT or end > limit or central > limit)
    return end + central + 22 + (76 if wide_end else 0)


class Stream:
    def __init__(self, send):
        self.send = send
        self.count = 0
        self.failed = False

    def write(self, data):
        if not self.failed and data:
            try:
                self.send(data)
            except Exception:
                self.failed = True
                raise
        self.count += len(data)
        return len(data)

    def flush(self):
        pass


@dataclass
class Selection:
    name: str
    files: list[Entry]
    packed: bool
    skipped: int

    @property
    def size(self):
        return zip_length(self.files) if self.packed else self.files[0].size

    def summary(self):
        return dict(name=self.name, count=len(self.files), packed=self.packed,
                    skipped=self.skipped, size=self.size,
                    preview=[e.name for e in self.files[:100]])

    def transfer(self, send, check):
        if not self.packed:
            self.files[0].send(send, check)
            return
        sink = Stream(send)
        with zipfile.ZipFile(sink, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
            for entry in self.files:
                check()
                dt = time.localtime(entry.mtime / 1e9)[:6]
                info = zipfile.ZipInfo(entry.name, dt if 1980 <= dt[0] <= 2107 else (1980,1,1,0,0,0))
                info.file_size = entry.size
                with archive.open(info, "w") as out:
                    entry.send(out.write, check)
        if sink.count != self.size:
            raise UserError("ZIP length changed. Update DropLipi and try again.")


def token_path():
    return Path(os.getenv("LOCALAPPDATA", Path.home() / ".local" / "share")) / "DropLipi" / "gofile.guest"


def read_token():
    path = token_path()
    if not path.exists():
        return ""
    token = path.read_text("ascii").strip()
    if not re.fullmatch(r"[\x21-\x7e]{1,1024}", token):
        raise UserError("The local Gofile guest token is invalid.")
    return token


def save_token(token):
    if isinstance(token, str) and re.fullmatch(r"[\x21-\x7e]{1,1024}", token):
        path = token_path()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as fp:
            fp.write(token)
    else:
        raise ValueError("Invalid guest token")


def upload(selection, check, progress, finalizing):
    """One HTTPS POST. The sender's local file paths and guest token stay out of the UI."""
    token = read_token()
    boundary = "DropLipi" + secrets.token_hex(20)
    lead = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
            f'filename="{safe_name(selection.name)}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode()
    tail = f"\r\n--{boundary}--\r\n".encode()
    total = selection.size
    connection = http.client.HTTPSConnection("upload.gofile.io", timeout=90)
    sent = 0

    def send(buf):
        nonlocal sent
        check()
        if sent + len(buf) > total:
            raise UserError("File size changed. Choose your files again.")
        connection.send(buf)
        sent += len(buf)
        progress(sent)

    try:
        check()
        connection.putrequest("POST", "/uploadfile")
        connection.putheader("User-Agent", "DropLipi/1.0")
        connection.putheader("Content-Type", f"multipart/form-data; boundary={boundary}")
        connection.putheader("Content-Length", str(len(lead) + total + len(tail)))
        if token:
            connection.putheader("Authorization", "Bearer " + token)
        connection.endheaders()
        connection.send(lead)
        selection.transfer(send, check)
        if sent != total:
            raise UserError("Incomplete upload. Choose your files again.")
        finalizing()
        connection.send(tail)
        response = connection.getresponse()
        if response.status == 429:
            raise UserError("Gofile's request limit was reached. Try again later.")
        if response.status == 413:
            raise UserError("Gofile rejected the file size. Try Same Wi-Fi.")
        if response.status != 200:
            raise UserError(f"Gofile returned HTTP {response.status}. Check your connection and try later.")
        reply = json.loads(response.read(131072))
    finally:
        connection.close()
    if not isinstance(reply, dict) or reply.get("status") != "ok" or not isinstance(reply.get("data"), dict):
        raise UserError("Gofile did not confirm the upload. Check your limits and try later.")
    info = reply["data"]
    page = info.get("downloadPage")
    if not isinstance(page, str) or not PAGE.fullmatch(page) or int(info.get("size", -1)) != total:
        raise UserError("Could not verify the Gofile link or file size. The upload may still exist.")
    warning = ""
    if not token:
        try:
            if not info.get("guestToken"):
                raise OSError()
            save_token(info["guestToken"])
        except (OSError, ValueError):
            warning = "Upload complete but the guest token could not be saved."
    return page, warning
