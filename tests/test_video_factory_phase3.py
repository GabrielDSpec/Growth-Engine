import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from core.video_factory import (
    routes,
    scheduler as vf_scheduler,
    script_generator,
    storage,
    youtube_publisher,
)


class FakeHandler:
    def __init__(self, body: bytes = b"", headers: dict = None):
        self.headers = dict(headers or {})
        if body and "Content-Length" not in self.headers:
            self.headers["Content-Length"] = str(len(body))
        self.rfile = io.BytesIO(body)
        self.wfile = io.BytesIO()
        self.status = None
        self.response_headers = {}
        self.json_payload = None

    def _send_json(self, payload, status=200):
        self.status = status
        self.json_payload = payload

    def send_response(self, status):
        self.status = status

    def send_header(self, key, value):
        self.response_headers[key] = value

    def end_headers(self):
        pass


class VideoFactoryPhase3Tests(unittest.TestCase):
    def test_assets_upload_list_delete_and_anti_path_traversal(self):
        channel_id = storage.create_channel(nome="Canal Assets Test P3", formato="16:9")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                broll_src = os.path.join(tmp, "Gameplay PZ.mp4")
                bgm_src = os.path.join(tmp, "Trilha Tensa.mp3")
                with open(broll_src, "wb") as f:
                    f.write(b"\x00\x00\x00\x18ftypmp42BROLL")
                with open(bgm_src, "wb") as f:
                    f.write(b"ID3FAKEBGMCONTENT")

                # Upload B-roll via JSON local_path
                body_b = json.dumps({"kind": "broll", "local_path": broll_src}).encode("utf-8")
                h_up_b = FakeHandler(body=body_b, headers={"Content-Type": "application/json"})
                routes.handle_video_factory_request(h_up_b, "POST", f"/api/video-factory/channels/{channel_id}/assets/upload", {})
                self.assertEqual(h_up_b.status, 201)
                self.assertEqual(h_up_b.json_payload["filename"], "gameplay-pz.mp4")

                # Upload BGM via JSON local_path
                body_m = json.dumps({"kind": "bgm", "local_path": bgm_src}).encode("utf-8")
                h_up_m = FakeHandler(body=body_m, headers={"Content-Type": "application/json"})
                routes.handle_video_factory_request(h_up_m, "POST", f"/api/video-factory/channels/{channel_id}/assets/upload", {})
                self.assertEqual(h_up_m.status, 201)
                self.assertEqual(h_up_m.json_payload["filename"], "trilha-tensa.mp3")

                # List assets
                h_list = FakeHandler()
                routes.handle_video_factory_request(h_list, "GET", f"/api/video-factory/channels/{channel_id}/assets", {})
                self.assertEqual(h_list.status, 200)
                self.assertEqual(len(h_list.json_payload["brolls"]), 1)
                self.assertEqual(len(h_list.json_payload["bgm"]), 1)

                # Anti path-traversal na exclusão
                for evil_name in ("../ref1.mp4", "..\\secret.json", "sub/clip.mp4"):
                    h_evil = FakeHandler(
                        body=json.dumps({"kind": "broll", "filename": evil_name}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                    )
                    routes.handle_video_factory_request(h_evil, "POST", f"/api/video-factory/channels/{channel_id}/assets/delete", {})
                    self.assertEqual(h_evil.status, 400)

                # Delete válido
                h_del = FakeHandler(
                    body=json.dumps({"kind": "broll", "filename": "gameplay-pz.mp4"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                routes.handle_video_factory_request(h_del, "POST", f"/api/video-factory/channels/{channel_id}/assets/delete", {})
                self.assertEqual(h_del.status, 200)
                self.assertEqual(len(h_del.json_payload["assets"]["brolls"]), 0)
        finally:
            storage.delete_channel(channel_id, remove_files=True)

    def test_seo_metadata_and_topic_anti_repetition(self):
        channel_id = storage.create_channel(
            nome="Canal PZ SEO Test",
            nicho="Project Zomboid",
            default_template="pz_3d_isometric",
        )
        try:
            channel = storage.get_channel(channel_id, enriched=True)
            t1 = script_generator.suggest_next_topic(channel, allow_llm=False)
            storage.add_topic_history(channel_id, t1)
            t2 = script_generator.suggest_next_topic(channel, allow_llm=False)
            self.assertNotEqual(t1, t2)
            self.assertFalse(storage.has_topic_been_used(channel_id, t2))

            demo = script_generator.build_demo_script(channel, "A" * 120, "pz_3d_isometric")
            meta = script_generator.generate_youtube_metadata(
                channel,
                demo,
                scenes_timing=[{"start_sec": 0.0}, {"start_sec": 3.5}],
                use_llm=False,
            )
            self.assertLessEqual(len(meta["yt_title"]), 95)
            self.assertIn("00:00", meta["yt_description"])
            self.assertIn("00:04", meta["yt_description"])
            self.assertIn("#", meta["yt_description"])
            self.assertGreater(len(meta["yt_tags"]), 0)
        finally:
            storage.delete_channel(channel_id, remove_files=True)

    def test_youtube_publisher_dry_run_quota_block_and_publish_at(self):
        channel_id = storage.create_channel(
            nome="Canal Publish Test P3",
            usar_publish_at=1,
            horarios_postagem=["11:00", "18:00"],
            fuso_horario="America/Sao_Paulo",
            declarar_conteudo_sintetico=1,
        )
        job_id = "vid_pub_dryrun_p3"
        try:
            with tempfile.TemporaryDirectory() as tmp:
                mp4 = os.path.join(tmp, "video.mp4")
                thumb = os.path.join(tmp, "thumbnail.jpg")
                with open(mp4, "wb") as f:
                    f.write(b"\x00\x00\x00\x18ftypmp42VIDEO")
                with open(thumb, "wb") as f:
                    f.write(b"\xff\xd8\xff\xe0FAKEJPEG")

                storage.create_video_job(
                    job_id,
                    channel_id,
                    tipo="pz_3d_isometric",
                    status="aguardando_aprovacao",
                    progresso=100.0,
                    etapa="concluido",
                    caminho_mp4=mp4,
                    caminho_thumb=thumb,
                    tema="Teste Publish",
                    titulo="Título SEO Teste",
                    descricao="Descrição SEO Teste",
                    tags=["zomboid", "guia"],
                    checkpoint_json={"job_dir": tmp, "thumbnail_path": thumb},
                )

                # 1. Dry-run funciona sem OAuth real, calcula publishAt futuro e NÃO consome cota
                dry = youtube_publisher.publish_video_job(job_id, dry_run=True, date_str="2026-12-28")
                self.assertTrue(dry["dry_run"])
                self.assertEqual(dry["privacy_status"], "private")
                self.assertTrue(dry["publish_at"].endswith("Z"))
                self.assertTrue(dry["contains_synthetic_media"])
                self.assertTrue(dry["thumbnail_ready"])
                self.assertEqual(
                    youtube_publisher.get_channel_quota_status(channel_id, "2026-12-28")["unidades_usadas"],
                    0,
                )

                # 2. Colisão de slot em calculate_next_publish_at pula para próximo horário
                channel = storage.get_channel(channel_id, enriched=True)
                fixed_now = datetime(2026, 12, 28, 13, 0, 0, tzinfo=timezone.utc)  # 10:00 BRT
                slot1 = youtube_publisher.calculate_next_publish_at(channel, now_utc=fixed_now)
                self.assertEqual(slot1, "2026-12-28T14:00:00Z")  # 11:00 BRT

                storage.update_video_job(job_id, publish_at=slot1, status="agendado")
                slot2 = youtube_publisher.calculate_next_publish_at(channel, now_utc=fixed_now)
                self.assertEqual(slot2, "2026-12-28T21:00:00Z")  # 18:00 BRT

                # 3. Bloqueio por limite de cota em vf_quota_usage
                storage.update_quota_usage(channel_id, "2026-12-28", increment=9000, unidades_limite=10000)
                with self.assertRaises(youtube_publisher.QuotaExceededError):
                    youtube_publisher.publish_video_job(job_id, dry_run=True, date_str="2026-12-28")

                # 4. Rota GET /quota e GET /media/<job_id>/thumbnail e POST /metadata e POST /reject
                h_q = FakeHandler()
                routes.handle_video_factory_request(h_q, "GET", f"/api/video-factory/channels/{channel_id}/quota", {})
                self.assertEqual(h_q.status, 200)

                with patch.dict(os.environ, {"VF_RENDER_DIR": tmp}):
                    h_t = FakeHandler()
                    routes.handle_video_factory_request(h_t, "GET", f"/api/video-factory/media/{job_id}/thumbnail", {})
                    self.assertEqual(h_t.status, 200)
                self.assertEqual(h_t.response_headers.get("Content-Type"), "image/jpeg")

                h_m = FakeHandler(
                    body=json.dumps({"yt_title": "Novo Título SEO", "yt_tags": "a, b"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                routes.handle_video_factory_request(h_m, "POST", f"/api/video-factory/jobs/{job_id}/metadata", {})
                self.assertEqual(h_m.status, 200)
                self.assertEqual(h_m.json_payload["job"]["yt_title"], "Novo Título SEO")

                h_r = FakeHandler(
                    body=json.dumps({"motivo": "Teste rejeição"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                routes.handle_video_factory_request(h_r, "POST", f"/api/video-factory/jobs/{job_id}/reject", {})
                self.assertEqual(h_r.status, 200)
                self.assertEqual(h_r.json_payload["status"], "rejeitado")
        finally:
            storage.delete_channel(channel_id, remove_files=True)

    def test_scheduler_run_cycle_respects_daily_limit_without_duplicates(self):
        from core import database

        with tempfile.TemporaryDirectory() as tmp:
            iso_db = os.path.join(tmp, "sched_p3.db")
            iso_storage = os.path.join(tmp, "media_vf")
            with (
                patch.object(database, "DB_PATH", iso_db),
                patch.object(storage, "STORAGE_ROOT", iso_storage),
                patch.object(storage, "_TABLES_ENSURED", False),
            ):
                storage.ensure_vf_tables()
                channel_id = storage.create_channel(
                    nome="Canal Scheduler P3",
                    ativo=1,
                    videos_por_dia=1,
                    default_template="pz_3d_isometric",
                )
                sched = vf_scheduler.VideoFactoryScheduler(state_path=os.path.join(tmp, "sched.json"))
                self.assertFalse(sched.get_status()["enabled"])
                sched.set_enabled(True)

                dispatched = []

                def fake_start(channel_id, tema, template_type="dna_2d", modo_teste_rapido=False):
                    jid = f"vid_sched_{len(dispatched) + 1}"
                    storage.create_video_job(jid, channel_id, tipo=template_type, status="aguardando_aprovacao", tema=tema)
                    dispatched.append((channel_id, tema, template_type))
                    return jid

                with patch.object(vf_scheduler, "start_video_production", side_effect=fake_start):
                    res1 = sched.run_cycle(dry_run=False)
                    self.assertTrue(res1["ok"])
                    self.assertEqual(len(dispatched), 1)
                    self.assertEqual(dispatched[0][2], "pz_3d_isometric")

                    # Segundo ciclo no mesmo dia NÃO pode duplicar job para este canal
                    res2 = sched.run_cycle(dry_run=False)
                    self.assertTrue(res2["ok"])
                    self.assertEqual(len(dispatched), 1)


if __name__ == "__main__":
    unittest.main()
