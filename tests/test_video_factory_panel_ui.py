"""Fumaça do painel "Estúdio & Fila": servidor real + Chromium do Remotion."""

import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from core import database
from core.video_factory import routes, storage
from core.video_factory.storage import create_channel, create_video_job, ensure_vf_tables, update_video_job
from core.web_server import GrowthEngineHandler

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "tests" / "support" / "panel_ui_driver.mjs"
CHROME = next(iter((ROOT / "remotion_studio" / "node_modules" / ".remotion" / "chrome-headless-shell").rglob("chrome-headless-shell.exe")), None)
STEPS = ["Gancho", "Cenário", "Problema", "Loop aberto", "Tensão", "Virada", "Clímax", "Resultado"]


class _QuietHandler(GrowthEngineHandler):
    def log_message(self, *args):
        pass


@unittest.skipUnless(CHROME and shutil.which("node"), "Chromium do Remotion ou Node ausente")
class PanelUiSmokeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.object(database, "DB_PATH", str(Path(self.tmp.name) / "panel.db"))
        patcher.start()
        self.addCleanup(patcher.stop)
        for sandbox in (
            mock.patch.object(storage, "STORAGE_ROOT", str(Path(self.tmp.name) / "media")),
            mock.patch.dict(os.environ, {"VF_CAST_DIR": str(Path(self.tmp.name) / "cast")}),
        ):
            sandbox.start()
            self.addCleanup(sandbox.stop)
        database.init_db()
        ensure_vf_tables()
        self.channel_id = create_channel(nome="Canal Painel", slug="canal-painel")
        self.created = []
        producer = mock.patch.object(routes, "start_video_production", self._fake_production)
        producer.start()
        self.addCleanup(producer.stop)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _QuietHandler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        create_video_job("vid_rodando", self.channel_id, tema="Em andamento", status="running", progresso=1.0)
        stop = threading.Event()

        def advance():
            progress = 1.0
            while not stop.wait(0.7):
                progress += 1
                update_video_job("vid_rodando", progresso=progress)

        worker = threading.Thread(target=advance, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 5)
        self.addCleanup(stop.set)

    def _fake_production(self, **kwargs):
        """Para no roteiro pausado: sem LLM, TTS nem render."""
        self.created.append(kwargs)
        scenes = [
            {"id": f"cena_{i}", "narration": f"Frase da etapa {i}.", "step": {"key": f"etapa_{i}", "label": f"{i}. {label}"}}
            for i, label in enumerate(STEPS, 1)
        ]
        create_video_job(
            "vid_painel",
            kwargs["channel_id"],
            tema=kwargs["tema"],
            status="revisao_roteiro",
            template_type=kwargs["template_type"],
            roteiro_json=json.dumps({"title": "Painel", "scenes": scenes}, ensure_ascii=False),
        )
        return "vid_painel"

    def test_new_controls_badges_and_create_payload(self):
        url = f"http://127.0.0.1:{self.server.server_port}/"
        run = subprocess.run(
            [shutil.which("node"), str(DRIVER), str(CHROME), url, str(Path(self.tmp.name) / "chrome")],
            capture_output=True,
            encoding="utf-8",
            timeout=120,
        )
        self.assertTrue(run.stdout.strip(), run.stderr)
        report = json.loads(run.stdout.strip().splitlines()[-1])

        # A falha de salvamento simulada é respondida dentro da página e não gera erro de console.
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["draft"], {"value": "Texto ainda não salvo", "focused": True})
        self.assertEqual(report["cast"], ["Dona Lúcia", "Novo personagem"])
        self.assertEqual(report["nicho"], "Nicho digitado")
        form = report["form"]
        for label in ("Estrutura de Roteiro", "Perfil de Duração", "Briefing de fatos (opcional)"):
            self.assertIn(label, form["text"])
        self.assertEqual(form["structures"], ["retention_8_steps", "narrative_story"])
        self.assertEqual(form["profiles"], ["short_punch", "short_full_8", "long_16_9"])
        self.assertEqual(form["briefing"], "TEXTAREA")

        payload = report["payload"]
        self.assertEqual(payload["channel_id"], self.channel_id)
        self.assertEqual(payload["template_type"], "universal_styles")
        self.assertEqual(payload["script_structure"], "retention_8_steps")
        self.assertEqual(payload["duration_profile"], "short_full_8")
        self.assertEqual(payload["briefing"], "O orelhão foi desligado em 1998.")
        self.assertEqual(self.created[0]["script_structure"], "retention_8_steps")
        self.assertEqual(self.created[0]["duration_profile"], "short_full_8")
        self.assertEqual(self.created[0]["briefing"], "O orelhão foi desligado em 1998.")

        self.assertEqual(report["badges"], [f"{i}. {label}" for i, label in enumerate(STEPS, 1)])


if __name__ == "__main__":
    unittest.main()
