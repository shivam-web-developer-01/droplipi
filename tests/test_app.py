"""No internet, personal files or guest credentials used by the tests."""
import http.client
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
import zipfile

import app
import lan
import transfer


def noop(*args):
    pass


class Suite(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "Demo"
        self.root.mkdir()
        self.text = self.root / "hello.txt"
        self.payload = b"sample" * 200000
        self.text.write_bytes(self.payload)

    def test_large_offsets(self):
        tb = 1024 ** 4
        self.assertEqual(lan.byte_range(f"bytes={tb+10}-", 2*tb), (tb+10,2*tb-1))
        self.assertEqual(lan.byte_range("bytes=-500", 2*tb), (2*tb-500,2*tb-1))
        for value in ["bytes=99-", "bytes=-0","bytes=2-1","x=1-2","bytes=0-1,3-4","bytes=-"]:
            with self.assertRaises(ValueError):
                lan.byte_range(value,6)

    def test_folder(self):
        (self.root / ".env").write_bytes(b"hidden")
        (self.root / "client.key").write_bytes(b"hidden")
        (self.root / ".git").mkdir()
        (self.root / "sub").mkdir()
        (self.root / "sub" / "\u0928\u092e\u0938\u094d\u0924\u0947.txt").write_bytes(b"hello")
        (self.root / "empty").write_bytes(b"")
        selection = transfer.select([self.root])
        self.assertEqual(selection.skipped,3)
        self.assertEqual(len(selection.files),3)
        # Reduce interpreter thresholds to exercise ZIP64 in a small fixture.
        for threshold in [zipfile.ZIP64_LIMIT, 1000, int(len(self.payload)*1.02)]:
            with patch.object(zipfile, "ZIP64_LIMIT",threshold):
                buffer = io.BytesIO()
                selection.transfer(buffer.write, noop)
                self.assertEqual(len(buffer.getvalue()),selection.size)
                with zipfile.ZipFile(buffer) as z:
                    self.assertIsNone(z.testzip())
                    self.assertEqual(z.read("Demo/hello.txt"),self.payload)
                    self.assertEqual(len(z.namelist()),3)

    def test_multiple_and_revocation(self):
        extra = self.root / "other"
        extra.write_bytes(b"2")
        sel = transfer.select([self.text,extra])
        self.assertTrue(sel.packed)
        share = lan.Share(sel, "127.0.0.1",noop,noop)
        self.addCleanup(share.close)
        self.assertTrue(share.item.path.exists())
        with zipfile.ZipFile(share.item.path) as z:
            self.assertEqual(z.namelist(),["hello.txt","other"])
        share.close()
        self.assertFalse(share.item.path.exists())

    def test_resume_and_changed_file(self):
        sel = transfer.select([self.text])
        share = lan.Share(sel, "127.0.0.1",noop,noop)
        self.addCleanup(share.close)
        def request(path, headers=None, method="GET"):
            c = http.client.HTTPConnection(share.host,timeout=4)
            c.request(method,path,headers=headers or {})
            r = c.getresponse()
            data = r.read()
            c.close()
            return r,data
        src = urlsplit(share.link).path + "/download"
        self.assertEqual(request("/api/state")[0].status,404)
        self.assertEqual(request(src+"?spoof")[0].status,404)
        self.assertEqual(request(src,{"Host":"fake.invalid"})[0].status,404)
        head,body = request(src,method="HEAD")
        self.assertEqual((head.status,body),(200,b""))
        self.assertEqual(head.getheader("Content-Length"),str(len(self.payload)))
        first,a = request(src,{"Range":"bytes=0-600000"})
        second,b = request(src,{"Range":"bytes=600001-","If-Range":first.getheader("ETag")})
        self.assertEqual((first.status,second.status),(206,206))
        self.assertEqual(a+b,self.payload)
        self.assertEqual(request(src,{"Range":"bytes=12345678-"})[0].status,416)
        self.assertEqual(request(src,{"Range":"bytes=1-","If-Range":"stale"})[1],self.payload)
        self.text.write_bytes(b"updated")
        self.assertEqual(request(src)[0].status,410)

    def test_cancel(self):
        s = transfer.select([self.root])
        def stop():
            raise transfer.Cancelled()
        with self.assertRaises(transfer.Cancelled):
            s.transfer(noop,stop)

    def test_local_guard(self):
        desk = app.Desk()
        desk.set_files([self.text])
        previous = desk.summary["selectionId"]
        desk.set_files([self.text])
        with self.assertRaises(transfer.UserError):
            desk.action({"action":"share","mode":"online","consent":True,"selectionId":previous})
        server = app.server_for(desk)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        for origin, expected in [("https://example.org",403),("http://127.0.0.1:"+str(server.server_port),400)]:
            c = http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=4)
            c.request("POST","/api/action",json.dumps({"action":"share","mode":"online","consent":False,
                                                      "selectionId":desk.summary["selectionId"]}),
                      headers={"Origin":origin,"X-DropLipi":"1","Content-Type":"application/json"})
            r=c.getresponse()
            self.assertEqual(r.status,expected)
            r.read()
            c.close()
        for url in ["javascript:alert(1)", "http://test", "https://user:pass@example.org"]:
            with self.assertRaises(transfer.UserError):
                app.Desk().action({"action":"qr","link":url})
        self.assertNotIn(str(self.root),json.dumps(desk.state()))

    def test_multipart_and_token(self):
        for paths in ([self.root],[self.text]):
            selection = transfer.select(paths)
            url = "https://gofile.io/d/DEMO"
            for token in ("","guest-test"):
                with patch("transfer.http.client.HTTPSConnection") as conn, patch("transfer.save_token") as save, \
                     patch("transfer.read_token",return_value=token):
                    client = conn.return_value
                    response=client.getresponse.return_value
                    response.status=200
                    data = dict(downloadPage=url, guestToken="fake-only", size=selection.size)
                    response.read.return_value=json.dumps({"status":"ok","data":data}).encode()
                    result, warning = transfer.upload(selection,noop,noop,noop)
                    self.assertEqual((result,warning),(url,""))
                    headers = dict(call.args for call in client.putheader.call_args_list)
                    self.assertEqual("Authorization" in headers,bool(token))
                    self.assertEqual(save.called,not token)
                    body=b"".join(call.args[0] for call in client.send.call_args_list)
                    self.assertEqual(len(body),int(headers["Content-Length"]))
                    self.assertIn(self.payload,body)
                    self.assertNotIn(b"folderId",body)
                    self.assertNotIn(b"guest-test",body)
                    for key, value in [("downloadPage","https://example.org/d/injected"),("size",-1)]:
                        response.read.return_value=json.dumps({"status":"ok","data":{**data,key:value}}).encode()
                        with self.assertRaises(transfer.UserError):
                            transfer.upload(selection,noop,noop,noop)


if __name__ == "__main__":
    unittest.main()
