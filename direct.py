"""Self-contained peer page. The same bytes work on loopback and from a local file."""
import base64
from functools import lru_cache
import hashlib
from pathlib import Path

WEB = Path(__file__).resolve().parent / "web"
LIBS = ("lib/peerjs.min.js", "lib/qrcode.js", "lib/jsQR.js", "direct.js")


@lru_cache(maxsize=1)
def build():
    html = (WEB / "direct.template.html").read_text("utf-8")
    scripts, hashes = [], []
    for name in LIBS:
        source = (WEB / name).read_text("utf-8")
        if "</script" in source.lower():
            raise ValueError(name)
        scripts.append("<script>" + source + "\n</script>")
        digest = hashlib.sha256((source + "\n").encode()).digest()
        hashes.append("'sha256-" + base64.b64encode(digest).decode() + "'")
    policy = ("default-src 'none'; script-src " + " ".join(hashes)
              + "; style-src 'unsafe-inline'; img-src data: blob:; "
              "connect-src 'self' https://0.peerjs.com wss://0.peerjs.com; base-uri 'none'; "
              "object-src 'none'; form-action 'none'")
    style = "\n".join((WEB / name).read_text("utf-8") for name in ("style.css", "direct.css"))
    icon = "data:image/svg+xml;base64," + base64.b64encode((WEB / "icon.svg").read_bytes()).decode()
    licenses = "\n\n".join(p.name + "\n" + p.read_text("utf-8") for p in sorted((WEB / "lib").glob("*-LICENSE.txt")))
    html = (html.replace("{{policy}}", policy).replace("{{styles}}", style)
            .replace("{{icon}}", icon).replace("{{scripts}}", "\n".join(scripts)))
    return (html + "\n<!--\n" + licenses.replace("--", "- -") + "\n-->\n").encode(), policy


if __name__ == "__main__":
    dest = Path("dist")
    dest.mkdir(exist_ok=True)
    (dest / "DropLipi-Direct.html").write_bytes(build()[0])
