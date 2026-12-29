"""Testes de regressão para Dossiê Vivo do PZ, coreografia multi-beat e props externos `.glb`."""

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.video_factory import blender_renderer, pz_dossier
from core.video_factory.script_guard import (
    normalize_director_beats,
    normalize_scene_director,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestPzDossierAndBeats(unittest.TestCase):
    def test_extract_local_pz_rules_from_synthetic_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            anim_actions = Path(tmp) / "media" / "AnimSets" / "player" / "actions"
            anim_idle = Path(tmp) / "media" / "AnimSets" / "player" / "idle"
            scripts_dir = Path(tmp) / "media" / "scripts"
            anim_actions.mkdir(parents=True)
            anim_idle.mkdir(parents=True)
            scripts_dir.mkdir(parents=True)

            (anim_actions / "Bandage.xml").write_text(
                """<?xml version="1.0" encoding="utf-8"?>
<animNode>
  <m_Name>Bandage</m_Name>
  <m_AnimName>Bob_Bandage</m_AnimName>
  <m_BlendTime>0.20</m_BlendTime>
  <m_Conditions><m_Name>PerformingAction</m_Name><m_Value>Bandage</m_Value></m_Conditions>
  <m_Events><m_EventName>PlaySound</m_EventName><m_ParameterValue>Bandage</m_ParameterValue></m_Events>
</animNode>""",
                encoding="utf-8",
            )
            (anim_idle / "Idle.xml").write_text(
                """<?xml version="1.0" encoding="utf-8"?>
<animNode><m_Name>Idle</m_Name><m_AnimName>Bob_Idle</m_AnimName><m_BlendTime>0.20</m_BlendTime></animNode>""",
                encoding="utf-8",
            )
            (scripts_dir / "items_test.txt").write_text(
                """module Base {
    item Extinguisher {
        DisplayCategory = Tool,
        Type = Normal,
        StaticModel = Extinguisher,
    }
    item Crowbar {
        DisplayCategory = Weapon,
        Type = Weapon,
        WorldStaticModel = Crowbar,
    }
}""",
                encoding="utf-8",
            )

            res = pz_dossier.extract_local_pz_rules(game_dir=tmp)
            self.assertTrue(res["game_detected"])
            self.assertEqual(res["animsets_scanned"], 2)
            self.assertIn("PerformingAction", res["condition_vars"])
            self.assertIn("Extinguisher", res["survival_items"])
            self.assertEqual(res["survival_items"]["Extinguisher"]["hand_item"], "extinguisher")
            self.assertEqual(res["survival_items"]["Crowbar"]["hand_item"], "crowbar")

    def test_sync_pz_wiki_summaries_mocked_and_offline_fallback(self):
        fake_payload = {
            "query": {
                "pages": {
                    "1": {"title": "Microwave", "extract": "Metal items inside a microwave cause fires."},
                }
            }
        }

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("urllib.request.urlopen", return_value=_FakeResp(json.dumps(fake_payload).encode("utf-8"))):
                sums = pz_dossier.sync_pz_wiki_summaries(topics=["Microwave"], cache_dir=tmp)
            self.assertIn("Microwave", sums)
            self.assertTrue((Path(tmp) / "pz_wiki_cache.json").is_file())

            # Falha de rede retorna cache local sem levantar exceção
            with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")):
                sums_offline = pz_dossier.sync_pz_wiki_summaries(topics=["Fire"], cache_dir=tmp)
            self.assertIn("Microwave", sums_offline)

    def test_contextual_dossier_prompt_and_script_generator_injection(self):
        prompt = pz_dossier.get_contextual_dossier_prompt("Erro do micro-ondas com metal e gerador", max_chars=900)
        self.assertIn("DOSSIÊ PZ", prompt)
        self.assertIn("Micro-ondas", prompt)
        self.assertIn("Gerador", prompt)
        self.assertLessEqual(len(prompt), 900)

        gen_src = (REPO_ROOT / "core" / "video_factory" / "script_generator.py").read_text(encoding="utf-8")
        self.assertIn("get_contextual_dossier_prompt", gen_src)
        self.assertIn('"beats":', gen_src)

    def test_validate_pz_lore_and_logic_guards(self):
        # Gerador ligado em interior com alerta de intoxicação -> fumaça automática
        fixed, warns = pz_dossier.validate_pz_lore_and_logic(
            {"headline": "GERADOR NO QUARTO", "narration": "Ligue o gerador dentro do quarto e morra por intoxicação de monóxido."},
            {"environment": "safehouse_bedroom", "hazard_state": "none", "props_tags": ["generator"]},
        )
        self.assertEqual(fixed["hazard_state"], "smoke_only")
        self.assertEqual(warns, [])

        # Gerador ligado em interior sem aviso -> warning
        _fixed2, warns2 = pz_dossier.validate_pz_lore_and_logic(
            {"headline": "ENERGIA", "narration": "Deixe o gerador ligado dentro da sala."},
            {"environment": "safehouse_living", "hazard_state": "none", "props_tags": ["generator"]},
        )
        self.assertTrue(any("monóxido" in w for w in warns2))

        # Não pode pular janela segurando extintor
        fixed3, _ = pz_dossier.validate_pz_lore_and_logic(
            {"headline": "FUGA", "narration": "Pule a janela."},
            {"environment": "safehouse_kitchen", "character_action": "climb_window", "hand_item": "extinguisher"},
        )
        self.assertEqual(fixed3["hand_item"], "none")

        # Bandagem sem ferimento limpa hand_item
        fixed4, _ = pz_dossier.validate_pz_lore_and_logic(
            {"headline": "COZINHA", "narration": "Organize a cozinha."},
            {"environment": "safehouse_kitchen", "character_action": "idle_alert", "hand_item": "bandage"},
        )
        self.assertEqual(fixed4["hand_item"], "none")

    def test_normalize_director_beats_ordering_clamp_and_fallback(self):
        base = {
            "environment": "safehouse_kitchen",
            "character_action": "idle_alert",
            "character_facing": "focal_object",
            "hazard_state": "none",
            "hand_item": "none",
        }
        sc = {"headline": "MICRO-ONDAS", "narration": "A lata solta faíscas e pega fogo no micro-ondas."}

        # Sem beats -> lista vazia (retrocompatível)
        self.assertEqual(normalize_director_beats(None, base, sc), [])

        # Desordenado e com clamping
        raw_beats = [
            {"at": 1.4, "action": "walk", "facing": "camera_3_4", "hazard": "fire_small", "step_back": True},
            {"at": 0.12, "action": "loot_mid", "facing": "focal_object", "hazard": "none", "hand_item": "canned_soup"},
            {"at": 0.16, "action": "idle_alert", "facing": "focal_object", "hazard": "sparks", "hand_item": "none"},
        ]
        norm = normalize_director_beats(raw_beats, base, sc)
        self.assertEqual(len(norm), 3)
        self.assertEqual(norm[0]["at"], 0.0)
        self.assertGreaterEqual(norm[1]["at"] - norm[0]["at"], 0.15)
        self.assertLessEqual(norm[-1]["at"], 0.95)
        self.assertEqual(norm[-1]["cell_offset"], [0, 1])

        d_out = normalize_scene_director({"environment": "safehouse_kitchen", "beats": raw_beats}, sc)
        self.assertEqual(len(d_out["beats"]), 3)

    def test_resolve_custom_glb_prop_and_traversal_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            glb = Path(tmp) / "extinguisher.glb"
            glb.write_bytes(b"glTF" + b"\x00" * 400)
            self.assertEqual(blender_renderer.resolve_custom_glb_prop("extinguisher", custom_props_dir=tmp), str(glb.resolve()))
            self.assertEqual(blender_renderer.resolve_custom_glb_prop("../secret", custom_props_dir=tmp), "")
            self.assertEqual(blender_renderer.resolve_custom_glb_prop("inexistente", custom_props_dir=tmp), "")

            gear_custom = blender_renderer._resolve_director_hand_item_gear("extinguisher", {}, custom_props_dir=tmp)
            self.assertEqual(gear_custom["hand_item"]["custom_glb_path"], str(glb.resolve()))

            # Sem GLB customizado, faz fallback transparente para extintor procedural
            with tempfile.TemporaryDirectory() as empty_dir:
                gear_fb = blender_renderer._resolve_director_hand_item_gear("extinguisher", {}, custom_props_dir=empty_dir)
                self.assertEqual(gear_fb["hand_item"]["procedural"], "extinguisher")

    def test_blender_and_remotion_multibeat_and_pzify_wiring(self):
        rig_src = (REPO_ROOT / "blender_studio" / "pz_native_rig.py").read_text(encoding="utf-8")
        dio_src = (REPO_ROOT / "blender_studio" / "render_diorama.py").read_text(encoding="utf-8")
        rem_src = (REPO_ROOT / "remotion_studio" / "src" / "compositions" / "ProjectZomboid3D.tsx").read_text(encoding="utf-8")

        self.assertIn("def apply_pz_x_multibeat_animations", rig_src)
        self.assertIn("def import_and_pzify_custom_glb", rig_src)
        self.assertIn("0.84", rig_src)
        self.assertIn("DECIMATE", rig_src)
        self.assertRegex(dio_src, r'SCRIPT_VERSION\s*=\s*"(?:4|5)\.\d+"')
        self.assertIn("hazard_timeline", dio_src)
        self.assertIn("follow_holder", dio_src)
        self.assertIn("custom_scene_props", dio_src)
        self.assertIn("sceneNoLoopMap", rem_src)
        self.assertIn("blenderNoLoop", rem_src)


if __name__ == "__main__":
    unittest.main()
