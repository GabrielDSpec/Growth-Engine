import json
import os
import tempfile
import unittest
from io import BytesIO
from unittest import mock

from core.video_factory import routes as vf_routes
from core.video_factory import script_generator as sg
from core.video_factory import sfx_organizer as sfx
from core.video_factory import social_publishers as sp
from core.video_factory import voice_cloner as vc
from core.web_server import GrowthEngineHandler
from tools import voxcpm2_server as vox_srv


class _FakeHandler:
    def __init__(self, headers=None, body: bytes = b""):
        self.headers = headers or {}
        self.rfile = BytesIO(body)
        self.wfile = BytesIO()
        self.status = None
        self.json_body = None

    def _send_json(self, payload, status=200):
        self.status = status
        self.json_body = payload

    def send_response(self, status):
        self.status = status

    def send_header(self, key, val):
        pass

    def end_headers(self):
        pass


class SecurityRegressionTests(unittest.TestCase):
    def test_ssrf_blocked_in_social_publishers(self):
        for bad_url in ("file:///etc/passwd", "ftp://evil.com/a", "gopher://127.0.0.1:6379/_INFO", "javascript:alert(1)"):
            with self.assertRaises(ValueError):
                sp._http_post_json(bad_url, {"a": 1})
            with self.assertRaises(ValueError):
                sp._http_get_json(bad_url)
            with self.assertRaises(ValueError):
                sp._validate_http_url(bad_url, allowed_schemes=("http", "https"))

        with self.assertRaises(ValueError):
            sp._validate_http_url("http://insecure.example.com", allowed_schemes=("https",))

    def test_redact_url_secrets_and_token_not_leaked_in_error(self):
        raw = "https://graph.facebook.com/v21.0/123?fields=status_code&access_token=SUPER_SECRET_XYZ"
        redacted = sp._redact_url_secrets(raw)
        self.assertNotIn("SUPER_SECRET_XYZ", redacted)
        self.assertIn("access_token=%2A%2A%2A", redacted)

        import urllib.error

        with mock.patch.object(
            sp.urllib.request,
            "urlopen",
            side_effect=urllib.error.URLError("timeout"),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                sp._http_get_json(raw)
            self.assertNotIn("SUPER_SECRET_XYZ", str(ctx.exception))

    def test_ssrf_blocked_in_voice_cloner(self):
        health = vc.check_voice_server_health(base_url="file:///C:/Windows/win.ini")
        self.assertFalse(health["online"])
        self.assertIn("não permitido", health["error"].lower())

        with self.assertRaises(ValueError):
            vc.synthesize_with_voxcpm2_http("ola", "out.wav", {}, base_url="ftp://evil.com:8095")

    def test_voice_cloner_cli_rejects_null_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                vc.synthesize_with_voxcpm2_cli(
                    "ola\x00mundo",
                    os.path.join(tmp, "out.wav"),
                    {},
                    cmd_template="echo {text}",
                )

    def test_sfx_path_traversal_and_drive_letter_blocked(self):
        with tempfile.TemporaryDirectory() as sfx_dir:
            with mock.patch.dict(os.environ, {"VF_SFX_DIR": sfx_dir}):
                for bad in ("../segredo.wav", "C:/Windows/a.wav", "/etc/passwd.wav", "sub\\..\\..\\x.wav"):
                    with self.assertRaises(ValueError, msg=f"Deveria bloquear: {bad}"):
                        sfx.resolve_safe_sfx_audio_path(bad, sfx_dir=sfx_dir)

                # Query param sfx_dir arbitrário é ignorado na rota HTTP
                with tempfile.TemporaryDirectory() as outside_dir:
                    outside_wav = os.path.join(outside_dir, "secret.wav")
                    with open(outside_wav, "wb") as fh:
                        fh.write(b"RIFF0000WAVEfmt ")
                    h = _FakeHandler()
                    vf_routes.handle_video_factory_request(
                        h,
                        "GET",
                        "/api/video-factory/sfx/audio",
                        {"rel_path": ["secret.wav"], "sfx_dir": [outside_dir]},
                    )
                    # Deve falhar com 404 (procurou dentro de VF_SFX_DIR, não em outside_dir)
                    self.assertEqual(h.status, 404)

    def test_media_root_containment(self):
        with tempfile.TemporaryDirectory() as allowed, tempfile.TemporaryDirectory() as outside:
            from pathlib import Path

            inside_file = os.path.join(allowed, "video.mp4")
            outside_file = os.path.join(outside, "secret.mp4")
            with open(inside_file, "wb") as f1, open(outside_file, "wb") as f2:
                f1.write(b"ok")
                f2.write(b"nope")
            roots = [Path(allowed).resolve()]
            self.assertTrue(vf_routes._ensure_path_within_roots(inside_file, roots).endswith("video.mp4"))
            with self.assertRaises(PermissionError):
                vf_routes._ensure_path_within_roots(outside_file, roots)

    def test_origin_allowlist_blocks_prefix_spoofing_and_delete(self):
        class _DummyServer:
            server_port = 4174

        def _check(headers):
            dummy = object.__new__(GrowthEngineHandler)
            dummy.headers = headers
            dummy.server = _DummyServer()
            return dummy._is_allowed_local_origin()

        self.assertTrue(_check({"Origin": "http://127.0.0.1:4174"}))
        self.assertTrue(_check({"Origin": "http://localhost:4174"}))
        self.assertFalse(_check({"Origin": "http://127.0.0.1:4174.evil.com"}))
        self.assertFalse(_check({"Origin": "https://attacker.example"}))
        self.assertTrue(_check({"Referer": "http://127.0.0.1:4174/index.html"}))
        self.assertFalse(_check({"Referer": "http://127.0.0.1:4174.evil.com/x"}))

    def test_voxcpm2_server_origin_and_payload_limit(self):
        import urllib.error
        import urllib.request
        import threading

        srv = vox_srv.create_server(host="127.0.0.1", port=0, mock=True)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            # GET /health retorna X-Content-Type-Options: nosniff
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as resp:
                self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")

            # Origin maliciosa bloqueada com 403
            req_bad_origin = urllib.request.Request(
                f"http://127.0.0.1:{port}/synthesize",
                data=b'{"text":"oi"}',
                headers={"Content-Type": "application/json", "Origin": "https://evil.example"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req_bad_origin, timeout=3)
            self.assertEqual(ctx.exception.code, 403)

            # Content-Length acima de 2 MB bloqueado com 413 (envia apenas o header para evitar RST no Windows)
            import http.client

            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.putrequest("POST", "/synthesize")
            conn.putheader("Content-Type", "application/json")
            conn.putheader("Content-Length", str(2 * 1024 * 1024 + 100))
            conn.endheaders()
            resp_big = conn.getresponse()
            self.assertEqual(resp_big.status, 413)
            resp_big.read()
            conn.close()
        finally:
            srv.shutdown()
            srv.server_close()

    def test_frontend_no_innerhtml_and_has_is_safe_href(self):
        js_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "frontend", "video_factory.js"
        )
        with open(js_path, "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("innerHTML", src)
        self.assertNotIn("outerHTML", src)
        self.assertNotIn("insertAdjacentHTML", src)
        self.assertIn("function isSafeHref(", src)

    def test_script_generator_blocks_non_http_llm_endpoint(self):
        with mock.patch.dict(os.environ, {"LLM_BASE_URL": "file:///etc/passwd"}):
            with self.assertRaises(ValueError):
                sg.call_llm_chat([{"role": "user", "content": "oi"}], temperature=0.2)


if __name__ == "__main__":
    unittest.main()
