"""Offline checks for app packaging and isolation of the P2P utility."""
import base64
import hashlib
import http.client
import re
import threading
import unittest

import app
import direct


class DirectPage(unittest.TestCase):
    def test_self_contained_page(self):
        body, policy = direct.build()
        scripts = re.findall(rb"<script>(.*?)</script>", body, re.S)
        self.assertEqual(len(scripts), len(direct.LIBS))
        self.assertNotIn(b"<script src", body)
        self.assertNotIn(b"{{policy}}", body)
        for source in scripts:
            digest = base64.b64encode(hashlib.sha256(source).digest()).decode()
            self.assertIn("'sha256-" + digest + "'", policy)
        self.assertIn("wss://0.peerjs.com",policy)
        self.assertIn(b"stun:stun.cloudflare.com:3478",scripts[-1])
        self.assertNotIn(b"turn:", scripts[-1])
        self.assertNotIn(b"upload.gofile.io", body)
        self.assertNotIn(b"/api/action", body)

    def test_dashboard(self):
        server = app.server_for(app.Desk())
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        for path in ["/","/direct"]:
            client = http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=10)
            client.request("GET",path)
            res=client.getresponse()
            data=res.read()
            client.close()
            self.assertEqual(res.status,200)
            policy=res.getheader("Content-Security-Policy")
            self.assertIn("frame-ancestors 'none'",policy)
            if path=="/direct":
                self.assertEqual(data,direct.build()[0])
                self.assertIn(direct.build()[1],policy)
            else:
                self.assertIn(b'href="/direct"',data)
                self.assertNotIn("peerjs.com",policy)
        self.assertEqual(server.desk.state()["phase"],"idle")
