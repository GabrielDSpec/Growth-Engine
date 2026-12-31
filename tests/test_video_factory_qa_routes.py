"""Rotas da fábrica sob entrada hostil: sem 500, sem arquivo fora das pastas e sem origem externa."""

import http.client
import json
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from core import database
from core.video_factory import storage
from core.web_server import GrowthEngineHandler

API = "/api/video-factory"
TRAVERSALS = ("..%2f..%2f.env", "..%5c..%5c.env", "%2e%2e%2f%2e%2e%2fcore%2fconfig.py", "C:%5cWindows%5cwin.ini", "%00")


class _QuietHandler(GrowthEngineHandler):
    def log_message(self, *args):
        pass


class VideoFactoryRouteHardeningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        for patcher in (
            mock.patch.object(database, "DB_PATH", str(root / "routes.db")),
            mock.patch.object(storage, "STORAGE_ROOT", str(root / "media")),
            mock.patch.dict(os.environ, {"VF_CAST_DIR": str(root / "cast")}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        database.init_db()
        storage.ensure_vf_tables()
        self.channel_id = storage.create_channel(nome="Canal Rotas", slug="canal-rotas")
        storage.create_video_job("vid_rotas", self.channel_id, status="erro")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _QuietHandler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=30)
        self.addCleanup(connection.close)
        headers = {"X-Profile-Id": "1", **(headers or {})}
        if isinstance(body, dict):
            body = json.dumps(body).encode()
            headers.setdefault("Content-Type", "application/json")
        connection.request(method, API + path, body=body, headers=headers)
        response = connection.getresponse()
        return response.status, response.read()

    def assert_refused(self, method, path, body=None):
        status, payload = self.request(method, path, body)
        self.assertLess(status, 500, f"{method} {path}: {payload[:200]}")
        for secret in (b"GEMINI_API", b"MAX_UPLOAD_BYTES", b"[fonts]"):
            self.assertNotIn(secret, payload, f"{method} {path}")
        return status

    def test_traversal_never_reads_outside_the_allowed_folders(self):
        for evil in TRAVERSALS:
            for path in (
                f"/sfx/audio?rel_path={evil}",
                f"/3d/iso-sprites/{evil}/file/{evil}",
                f"/pz/character-previews/{evil}",
                f"/pz/character-skins/{evil}",
                f"/media/{evil}/video",
                f"/channels/{self.channel_id}/voice/audio?file={evil}",
            ):
                self.assertGreaterEqual(self.assert_refused("GET", path), 400, path)
            self.assert_refused("POST", f"/channels/{self.channel_id}/assets/delete", {"kind": "broll", "filename": evil})
            self.assert_refused("POST", "/3d/models/delete", {"role": evil, "filename": evil})

    def test_malformed_bodies_are_client_errors(self):
        for path in ("/channels", "/jobs/create", "/cast", "/scheduler/toggle", "/jobs/vid_rotas/script", "/jobs/vid_rotas/resume"):
            for body in (b"{nao json", b"[1,2]", b'"texto"'):
                status, payload = self.request("POST", path, body, {"Content-Type": "application/json"})
                self.assertTrue(400 <= status < 500, f"{path} {body}: {status} {payload[:200]}")

    def test_foreign_origin_cannot_write(self):
        for method in ("POST", "DELETE"):
            for path in ("/channels", "/jobs/create", "/cast"):
                status, _ = self.request(method, path, {}, {"Origin": "http://evil.example"})
                self.assertEqual(status, 403, f"{method} {path}")


if __name__ == "__main__":
    unittest.main()
