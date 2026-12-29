import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from core.video_factory import routes, sfx_organizer, storage, visual_presets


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


def _write_fake_wav(path: str, payload: bytes = b"RIFF0000WAVEfmt ") -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(payload)


class VideoFactoryPhase4Tests(unittest.TestCase):
    def test_visual_presets_route_clamp_and_channel_inheritance(self):
        # 1. Rota GET /api/video-factory/presets retorna os 6 presets oficiais
        h = FakeHandler()
        handled = routes.handle_video_factory_request(h, "GET", "/api/video-factory/presets", {})
        self.assertTrue(handled)
        self.assertEqual(h.status, 200)
        ids = {p["id"] for p in h.json_payload["presets"]}
        self.assertTrue(
            {
                "pz_dark_isometric",
                "retro_vhs_crt",
                "ps1_dither_diorama",
                "vox_editorial_collage",
                "noir_investigative",
                "cyber_dark_tech",
            }.issubset(ids)
        )

        # 2. resolve_visual_preset herda preset padrão do canal + aplica clamp 0..1 nos overrides
        ch_id = storage.create_channel(
            nome="Canal Preset Test P4",
            visual_preset="noir_investigative",
        )
        try:
            channel = storage.get_channel(ch_id, enriched=True)
            self.assertEqual(channel["visual_preset"], "noir_investigative")
            resolved = visual_presets.resolve_visual_preset(
                preset_id=None,
                overrides={"grain": 2.5, "vignette": -0.4, "bloom": 0.77, "dithering": 0.5},
                channel=channel,
            )
            self.assertEqual(resolved["id"], "noir_investigative")
            self.assertEqual(resolved["shader"]["grain"], 1.0)
            self.assertEqual(resolved["shader"]["vignette"], 0.0)
            self.assertAlmostEqual(resolved["shader"]["bloom"], 0.77, places=2)
            self.assertAlmostEqual(resolved["shader"]["dithering"], 0.5, places=2)
        finally:
            storage.delete_channel(ch_id, remove_files=True)

    def test_sfx_organizer_heuristic_llm_mock_fallback_and_incremental(self):
        with tempfile.TemporaryDirectory() as root_tmp:
            target_dir = root_tmp
            pack1 = os.path.join(root_tmp, "Pack_Raw_1")
            _write_fake_wav(os.path.join(pack1, "SWSH_FastAir_09.wav"))
            _write_fake_wav(os.path.join(pack1, "BTN_Click_Dry.wav"))
            _write_fake_wav(os.path.join(pack1, "RAIN_Storm_Loop_Night.wav"))
            _write_fake_wav(os.path.join(pack1, "HRR_Heartbeat_Panic.wav"))
            _write_fake_wav(os.path.join(pack1, "IMP_SubBoom_01.wav"))
            _write_fake_wav(os.path.join(pack1, "X99_Desconhecido.wav"))

            # 1. Dry-run com IA mockada classificando o item ambíguo X99_Desconhecido.wav
            fake_llm_resp = {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "items": [
                                        {
                                            "id": 6,
                                            "category": "riser",
                                            "clean_name": "tension_swell",
                                            "tags": ["riser", "tension"],
                                        }
                                    ]
                                }
                            )
                        }
                    }
                ]
            }

            class FakeResp:
                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    pass

                def read(self):
                    return json.dumps(fake_llm_resp).encode("utf-8")

            with (
                patch.object(sfx_organizer, "_probe_duration_safe", return_value=1.2),
                patch.object(sfx_organizer.urllib.request, "urlopen", return_value=FakeResp()),
            ):
                dry = sfx_organizer.organize_sfx_directory(
                    source_dir=pack1,
                    target_dir=target_dir,
                    mode="copy",
                    use_ai=True,
                    dry_run=True,
                )
            self.assertTrue(dry["dry_run"])
            self.assertEqual(dry["scanned_count"], 6)
            self.assertEqual(dry["processed_count"], 0)
            by_orig = {p["original_name"]: p for p in dry["plan"]}
            self.assertEqual(by_orig["SWSH_FastAir_09.wav"]["category"], "whoosh")
            self.assertEqual(by_orig["BTN_Click_Dry.wav"]["category"], "ui")
            self.assertEqual(by_orig["RAIN_Storm_Loop_Night.wav"]["category"], "ambience")
            self.assertEqual(by_orig["HRR_Heartbeat_Panic.wav"]["category"], "alert")
            self.assertEqual(by_orig["IMP_SubBoom_01.wav"]["category"], "impact")
            self.assertEqual(by_orig["X99_Desconhecido.wav"]["category"], "riser")
            self.assertEqual(by_orig["X99_Desconhecido.wav"]["classified_by"], "ia")
            self.assertFalse(os.path.exists(os.path.join(target_dir, "sfx_index.json")))

            # 2. Execução real (copy) com fallback quando LLM falha
            with (
                patch.object(sfx_organizer, "_probe_duration_safe", return_value=1.2),
                patch.object(sfx_organizer.urllib.request, "urlopen", side_effect=OSError("LLM offline")),
            ):
                res1 = sfx_organizer.organize_sfx_directory(
                    source_dir=pack1,
                    target_dir=target_dir,
                    mode="copy",
                    use_ai=True,
                    dry_run=False,
                )
            self.assertEqual(res1["processed_count"], 6)
            self.assertTrue(any("fallback" in w.lower() for w in res1["warnings"]))
            # Originais preservados no modo copy
            self.assertTrue(os.path.isfile(os.path.join(pack1, "SWSH_FastAir_09.wav")))
            idx1 = sfx_organizer.load_sfx_index(target_dir)
            self.assertEqual(idx1["total"], 6)

            # 3. Proteção contra re-scan quando source_dir == target_dir (ignora as 9 pastas de categoria)
            # Cria 2º pack com colisão de nome (SWSH_FastAir_09.wav) e executa em modo move
            pack2 = os.path.join(root_tmp, "Pack_Raw_2")
            _write_fake_wav(os.path.join(pack2, "SWSH_FastAir_09.wav"))
            with patch.object(sfx_organizer, "_probe_duration_safe", return_value=0.8):
                # Re-escanear root_tmp (pai de target_dir) deve achar apenas pack1 (6) + pack2 (1), nunca as 9 categorias!
                scanned_parent = sfx_organizer.scan_sfx_source(root_tmp, target_dir, probe_duration=False)
                self.assertEqual(len(scanned_parent), 7)

                res2 = sfx_organizer.organize_sfx_directory(
                    source_dir=pack2,
                    target_dir=target_dir,
                    mode="move",
                    use_ai=False,
                    dry_run=False,
                )
            self.assertEqual(res2["processed_count"], 1)
            # Modo move remove original do pack2 e resolve colisão com _02
            self.assertFalse(os.path.exists(os.path.join(pack2, "SWSH_FastAir_09.wav")))
            self.assertTrue(res2["plan"][0]["after"].endswith("_02.wav"))
            idx2 = sfx_organizer.load_sfx_index(target_dir)
            self.assertEqual(idx2["total"], 7)
            self.assertEqual(idx2["counts"]["whoosh"], 2)

            # 4. pick_sfx_for_video aplica curadoria estrita (1 SFX pontual por cena, cooldown >= 2.5s, ambience só em externa/chuva)
            scenes = [
                {"id": "c1", "visual_type": "hook", "environment": "street_night", "headline": "ALERTA", "moodles": ["panic"], "chart_data": [], "start_frame": 0, "duration_frames": 90},
                {"id": "c2", "visual_type": "chart", "environment": "street_night", "headline": "DADOS", "moodles": [], "chart_data": [{"label": "A", "value": 10}], "start_frame": 90, "duration_frames": 90},
                {"id": "c3", "visual_type": "info", "environment": "street_night", "headline": "FIM", "moodles": [], "chart_data": [], "start_frame": 180, "duration_frames": 90},
                {"id": "c4", "visual_type": "info", "environment": "street_night", "headline": "SAÍDA", "moodles": [], "chart_data": [], "start_frame": 270, "duration_frames": 90},
            ]
            events = sfx_organizer.pick_sfx_for_video(
                scenes=scenes,
                fps=30,
                template_type="pz_3d_isometric",
                sfx_dir=target_dir,
                total_duration_frames=360,
            )
            cats = {ev["category"] for ev in events}
            self.assertIn("ambience", cats)
            self.assertIn("alert", cats)
            self.assertIn("whoosh", cats)
            whooshes = [ev["rel_path"] for ev in events if ev["category"] == "whoosh"]
            self.assertEqual(len(whooshes), 2)
            self.assertNotEqual(whooshes[0], whooshes[1])
            punctual = [ev for ev in events if ev["category"] != "ambience"]
            for i in range(1, len(punctual)):
                self.assertGreaterEqual(punctual[i]["fromFrame"] - punctual[i - 1]["fromFrame"], 75)

            # 5. Rota de áudio SFX com anti-path-traversal
            with patch.dict(os.environ, {"VF_SFX_DIR": target_dir}):
                h_ok = FakeHandler()
                routes.handle_video_factory_request(
                    h_ok,
                    "GET",
                    "/api/video-factory/sfx/audio",
                    {"rel_path": [idx2["items"][0]["rel_path"]]},
                )
                self.assertEqual(h_ok.status, 200)
                self.assertEqual(h_ok.response_headers.get("Content-Type"), "audio/wav")

                for evil in ("../sfx_index.json", "..\\..\\Windows\\win.ini", "/etc/passwd"):
                    h_evil = FakeHandler()
                    routes.handle_video_factory_request(
                        h_evil,
                        "GET",
                        "/api/video-factory/sfx/audio",
                        {"rel_path": [evil]},
                    )
                    self.assertEqual(h_evil.status, 400)


if __name__ == "__main__":
    unittest.main()
