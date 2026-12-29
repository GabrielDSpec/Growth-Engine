"""Testes da arquitetura Diretor de Cena (guardrails anti-falha, anti-monotonia, SFX e cache Blender)."""

import json
import os
import tempfile
import unittest
from unittest import mock

from core.video_factory import blender_renderer as br
from core.video_factory import diorama_layout as dl
from core.video_factory import remotion_renderer as rr
from core.video_factory import script_generator as sg
from core.video_factory import script_guard as guard
from core.video_factory import sfx_organizer as sfx


class SceneDirectorTests(unittest.TestCase):
    def test_invalid_or_missing_enums_are_normalized_deterministically(self):
        raw = {
            "title": "Teste Enums",
            "scenes": [
                {
                    "id": "c1",
                    "narration": "Um alarme na rua escura atrai toda a horda imediatamente.",
                    "visual_type": "hook",
                    "headline": "PERIGO IMEDIATO NA RUA",
                    "layout_variant": "layout_inventado_99",
                    "scene_mood": "humor_invalido",
                    "environment": "marte_42",
                },
                {
                    "id": "c2",
                    "narration": "Guarde a comida na geladeira antes do corte de energia na cozinha.",
                    "visual_type": "info",
                    "headline": "PLANEJAMENTO DA COZINHA",
                },
            ],
        }
        val = guard.validate_script(raw, video_format="short_9_16")
        self.assertTrue(val["valid"])
        s1, s2 = val["sanitized_script"]["scenes"]
        self.assertIn(s1["layout_variant"], guard.VALID_LAYOUT_VARIANTS)
        self.assertEqual(s1["scene_mood"], "urgent")
        self.assertEqual(s1["environment"], "street_night")
        self.assertIn(s2["layout_variant"], guard.VALID_LAYOUT_VARIANTS)
        self.assertEqual(s2["environment"], "safehouse_kitchen")
        self.assertNotEqual(s1["layout_variant"], s2["layout_variant"])

    def test_anti_monotony_breaks_four_consecutive_identical_layouts(self):
        raw = {
            "title": "Anti Monotonia",
            "scenes": [
                {
                    "id": f"c{i + 1}",
                    "narration": f"Ponto estratégico número {i + 1} sobre sobrevivência urbana prática e eficiente.",
                    "visual_type": "info",
                    "headline": f"PONTO {i + 1}",
                    "layout_variant": "hero_text",
                }
                for i in range(4)
            ],
        }
        normalized = sg.normalize_script(raw, tema="Anti Monotonia", template_type="dna_2d", video_format="long_16_9")
        layouts = [sc["layout_variant"] for sc in normalized["scenes"]]
        for i in range(1, len(layouts)):
            self.assertNotEqual(layouts[i], layouts[i - 1], f"Monotonia detectada entre cena {i} e {i + 1}: {layouts}")

    def test_text_overflow_guard_preserves_whole_words(self):
        long_headline = "Como evitar que um único erro silencioso destrua sua base inteira em menos de dez segundos"
        scenes = [
            {
                "id": "c1",
                "narration": "Perder 95% de dano em combate acontece quando você ignora a exaustão.",
                "visual_type": "alert",
                "headline": long_headline,
                "stat_callout": {
                    "value": "-95% DE DANO CRÍTICO IMEDIATO",
                    "label": "Redução severa aplicada durante combate corpo a corpo em estado de exaustão",
                },
            }
        ]
        res_short = guard.apply_scene_director_defaults(scenes, video_format="short_9_16")[0]
        res_long = guard.apply_scene_director_defaults(scenes, video_format="long_16_9")[0]

        self.assertLessEqual(len(res_short["headline"]), 48)
        self.assertLessEqual(len(res_long["headline"]), 64)
        # Não pode terminar com fragmento de palavra do headline original
        for w in res_short["headline"].split():
            self.assertIn(w, long_headline.split())
        self.assertLessEqual(len(res_short["stat_callout"]["value"]), 12)
        self.assertLessEqual(len(res_short["stat_callout"]["label"]), 32)

    def test_highlight_words_filter_invented_and_extract_fallback(self):
        narration = "No primeiro nível de cansaço o dano cai -95% imediatamente."
        # Filtra palavras inventadas e preserva apenas as reais
        filtered = guard.normalize_highlight_words(["astronauta", "cansaço", "-95%", "inexistente"], narration)
        self.assertEqual(filtered, ["cansaço", "-95%"])

        # Fallback automático quando lista vem vazia ou só com palavras inventadas
        fallback = guard.normalize_highlight_words(["banana", "foguete"], narration)
        self.assertTrue(len(fallback) >= 1)
        self.assertIn("-95%", fallback)

    def test_legacy_script_without_new_fields_stays_compatible(self):
        legacy = {
            "title": "Roteiro Legado",
            "scenes": [
                {
                    "id": "cena_1",
                    "narration": "Este roteiro foi salvo antes dos novos campos semânticos.",
                    "visual_type": "hook",
                    "headline": "TÍTULO ANTIGO",
                    "subheadline": "Subtítulo",
                    "moodles": [],
                    "chart_data": [],
                    "camera_preset": "overview",
                    "broll_tag": "",
                }
            ],
        }
        normalized = sg.normalize_script(legacy, tema="Legado", template_type="dna_2d")
        sc = normalized["scenes"][0]
        self.assertIn(sc["layout_variant"], guard.VALID_LAYOUT_VARIANTS)
        self.assertIn(sc["scene_mood"], guard.VALID_SCENE_MOODS)
        self.assertIn(sc["environment"], guard.VALID_ENVIRONMENTS)
        self.assertIsInstance(sc["highlight_words"], list)

        props = rr.build_remotion_props(
            channel={"nome": "Canal Teste", "formato": "16:9", "dna_config_json": "{}"},
            script=normalized,
            tts_result={"total_duration_sec": 4.0, "scenes_timing": [{"start_sec": 0.0, "duration_sec": 4.0}], "captions": []},
            audio_url="",
        )
        p_scene = props["scenes"][0]
        self.assertEqual(p_scene["layout_variant"], sc["layout_variant"])
        self.assertEqual(p_scene["scene_mood"], sc["scene_mood"])

    def test_blender_hash_invalidates_on_environment_or_mood_change(self):
        base_hash = br.compute_blender_scene_hash(
            scene_spec={"id": "c1", "headline": "Teste"},
            preset={"id": "pz"},
            model_paths={},
            hdri_path="",
            width=1080,
            height=1920,
            fps=30,
            script_version="2.4",
            extra_assets={"environment": "street_night", "scene_mood": "urgent"},
        )
        diff_env = br.compute_blender_scene_hash(
            scene_spec={"id": "c1", "headline": "Teste"},
            preset={"id": "pz"},
            model_paths={},
            hdri_path="",
            width=1080,
            height=1920,
            fps=30,
            script_version="2.4",
            extra_assets={"environment": "safehouse_kitchen", "scene_mood": "urgent"},
        )
        diff_mood = br.compute_blender_scene_hash(
            scene_spec={"id": "c1", "headline": "Teste"},
            preset={"id": "pz"},
            model_paths={},
            hdri_path="",
            width=1080,
            height=1920,
            fps=30,
            script_version="2.4",
            extra_assets={"environment": "street_night", "scene_mood": "calm"},
        )
        self.assertNotEqual(base_hash, diff_env)
        self.assertNotEqual(base_hash, diff_mood)

    def test_diorama_theme_maps_explicit_environment(self):
        self.assertEqual(dl.select_diorama_theme({"environment": "safehouse_kitchen", "headline": "Qualquer"}), "safehouse_kitchen")
        self.assertEqual(dl.select_diorama_theme({"environment": "safehouse_living", "headline": "Qualquer"}), "safehouse_living")
        self.assertEqual(dl.select_diorama_theme({"environment": "street_night", "headline": "Qualquer"}), "street_exterior")
        self.assertEqual(dl.select_diorama_theme({"environment": "corridor_panic", "headline": "Qualquer"}), "corridor_panic")
        self.assertEqual(dl.select_diorama_theme({"environment": "auto", "headline": "Gerenciar comida e geladeira"}), "safehouse_kitchen")

    def test_sfx_sync_uses_chapter_big_stat_dossier_and_mood(self):
        with tempfile.TemporaryDirectory() as tmp:
            items = []
            for cat in ("riser", "impact", "ui", "alert", "whoosh"):
                d = os.path.join(tmp, cat)
                os.makedirs(d, exist_ok=True)
                fpath = os.path.join(d, f"{cat}_01.wav")
                with open(fpath, "wb") as fh:
                    fh.write(b"RIFFxxxxWAVE")
                items.append({
                    "rel_path": f"{cat}/{cat}_01.wav",
                    "category": cat,
                    "clean_name": f"{cat}_01",
                    "tags": [cat],
                    "duration_sec": 0.8,
                })
            fake_idx = {"exists": True, "target_dir": tmp, "items": items}
            scenes = [
                {
                    "id": "c1",
                    "visual_type": "info",
                    "layout_variant": "big_stat",
                    "scene_mood": "urgent",
                    "chapter_title": "CAPÍTULO 01",
                    "headline": "-95%",
                    "highlight_words": ["-95%"],
                    "start_frame": 0,
                    "duration_frames": 90,
                },
                {
                    "id": "c2",
                    "visual_type": "info",
                    "layout_variant": "dossier_card",
                    "scene_mood": "calm",
                    "headline": "REGISTRO",
                    "start_frame": 90,
                    "duration_frames": 90,
                },
            ]
            with mock.patch.object(sfx, "load_sfx_index", return_value=fake_idx):
                events = sfx.pick_sfx_for_video(scenes=scenes, fps=30, template_type="dna_2d", sfx_dir=tmp)
            ids = {ev["id"] for ev in events}
            self.assertIn("sfx_riser_0", ids)
            self.assertIn("sfx_impact_0", ids)
            self.assertIn("sfx_moodle_0", ids)
            self.assertIn("sfx_whoosh_1", ids)
            self.assertIn("sfx_ui_1", ids)


if __name__ == "__main__":
    unittest.main()
